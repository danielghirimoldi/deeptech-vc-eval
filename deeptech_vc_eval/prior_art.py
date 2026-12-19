"""Live scientific prior-art & founder academic footprint lookup via OpenAlex.

OpenAlex (https://api.openalex.org) is free, requires no API key, and covers
250M+ engineering, physics, energy, IEEE, and sustainability publications.
Uses Python's standard library urllib so it adds zero RAM overhead on a MacBook Air.
"""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from typing import Any, Dict, List, Optional

from .models import FounderFootprint, PriorArtPaper, PriorArtResult

OPENALEX_BASE = "https://api.openalex.org"
ARXIV_BASE = "http://export.arxiv.org/api/query"
USER_AGENT = "DeepTechVCEval/0.2 (mailto:research@deeptech-vc-eval.local)"


def _fetch_json(url: str, timeout: int = 12) -> Dict[str, Any]:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read().decode("utf-8")
        return json.loads(raw)


def parse_openalex_works(payload: Dict[str, Any]) -> List[PriorArtPaper]:
    """Parse OpenAlex /works JSON payload into clean PriorArtPaper records."""
    papers: List[PriorArtPaper] = []
    for item in payload.get("results", []):
        title = item.get("display_name") or item.get("title") or "Untitled"
        year = item.get("publication_year")
        cited = int(item.get("cited_by_count") or 0)
        primary_loc = item.get("primary_location") or {}
        source = primary_loc.get("source") or {}
        venue = source.get("display_name") or "Preprint / Unknown Venue"
        url = (
            item.get("doi")
            or primary_loc.get("landing_page_url")
            or item.get("id")
            or ""
        )
        authors = []
        for authorship in (item.get("authorships") or [])[:4]:
            author_obj = authorship.get("author") or {}
            if author_obj.get("display_name"):
                authors.append(author_obj["display_name"])
        papers.append(
            PriorArtPaper(
                title=title,
                year=year,
                cited_by_count=cited,
                venue=venue,
                url=url,
                authors=authors,
            )
        )
    return papers


def parse_arxiv_xml(xml_bytes: bytes) -> List[PriorArtPaper]:
    """Parse arXiv Atom XML response into PriorArtPaper records (free engineering/physics preprints)."""
    root = ET.fromstring(xml_bytes)
    ns = {"atom": "http://www.w3.org/2005/Atom"}
    papers: List[PriorArtPaper] = []
    for entry in root.findall("atom:entry", ns):
        title = re.sub(r"\s+", " ", (entry.findtext("atom:title", namespaces=ns) or "")).strip()
        if not title:
            continue
        published = (entry.findtext("atom:published", namespaces=ns) or "").strip()
        year: Optional[int] = None
        if len(published) >= 4 and published[:4].isdigit():
            year = int(published[:4])
        url = (entry.findtext("atom:id", namespaces=ns) or "").strip()
        authors = [
            (a.findtext("atom:name", namespaces=ns) or "").strip()
            for a in entry.findall("atom:author", ns)[:4]
            if (a.findtext("atom:name", namespaces=ns) or "").strip()
        ]
        papers.append(
            PriorArtPaper(
                title=title,
                year=year,
                cited_by_count=0,
                venue="arXiv Preprint",
                url=url,
                authors=authors,
            )
        )
    return papers


def search_prior_art(
    queries: List[str],
    founders: Optional[List[str]] = None,
    max_papers_per_query: int = 4,
    offline: bool = False,
) -> PriorArtResult:
    """Query OpenAlex for technical prior art and founder publication profiles."""
    clean_queries = [q.strip() for q in queries if q and q.strip()][:3]
    clean_founders = [f.strip() for f in (founders or []) if f and f.strip()][:4]

    if offline:
        return PriorArtResult(
            queries_used=clean_queries,
            novelty_signal="Offline mode — skipped live OpenAlex lookup.",
        )

    papers: List[PriorArtPaper] = []
    seen_titles = set()
    errors: List[str] = []

    for q in clean_queries:
        encoded = urllib.parse.urlencode(
            {
                "search": q,
                "per-page": max_papers_per_query,
                "sort": "cited_by_count:desc",
            }
        )
        url = f"{OPENALEX_BASE}/works?{encoded}"
        try:
            data = _fetch_json(url)
            for p in parse_openalex_works(data):
                key = p.title.lower()
                if key not in seen_titles:
                    seen_titles.add(key)
                    papers.append(p)
        except (urllib.error.URLError, TimeoutError, ValueError) as exc:
            errors.append(f"OpenAlex works query failed for '{q}': {exc}")

    # Also query arXiv (100% free, zero API key) for bleeding-edge physics/electronics/energy preprints
    if clean_queries:
        arxiv_q = urllib.parse.urlencode(
            {
                "search_query": f"all:{clean_queries[0]}",
                "start": 0,
                "max_results": 3,
                "sortBy": "relevance",
            }
        )
        try:
            req = urllib.request.Request(f"{ARXIV_BASE}?{arxiv_q}", headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=10) as resp:
                for p in parse_arxiv_xml(resp.read()):
                    key = p.title.lower()
                    if key not in seen_titles:
                        seen_titles.add(key)
                        papers.append(p)
        except (urllib.error.URLError, TimeoutError, ET.ParseError, ValueError) as exc:
            errors.append(f"arXiv preprint query failed: {exc}")

    founder_profiles: List[FounderFootprint] = []
    for founder_name in clean_founders:
        encoded = urllib.parse.urlencode({"search": founder_name, "per-page": 1})
        url = f"{OPENALEX_BASE}/authors?{encoded}"
        try:
            data = _fetch_json(url)
            results = data.get("results") or []
            if results:
                a = results[0]
                stats = a.get("summary_stats") or {}
                affils = a.get("affiliations") or []
                inst = "Unknown Institution"
                if affils and isinstance(affils[0], dict):
                    inst = (affils[0].get("institution") or {}).get("display_name") or inst
                founder_profiles.append(
                    FounderFootprint(
                        name=founder_name,
                        matched_display_name=a.get("display_name") or founder_name,
                        works_count=int(a.get("works_count") or 0),
                        cited_by_count=int(a.get("cited_by_count") or 0),
                        h_index=stats.get("h_index"),
                        institution=inst,
                        profile_url=a.get("id") or "",
                    )
                )
        except (urllib.error.URLError, TimeoutError, ValueError) as exc:
            errors.append(f"OpenAlex author lookup failed for '{founder_name}': {exc}")

    # Heuristic novelty/crowding signal for the IC agents
    if not papers:
        novelty_signal = "Low public academic overlap (or lookup unavailable) — verify trade secrets/patents directly."
    else:
        max_cites = max(p.cited_by_count for p in papers)
        recent_count = sum(1 for p in papers if p.year and p.year >= 2022)
        if max_cites > 200 and recent_count >= 3:
            novelty_signal = (
                "Crowded / well-researched technical space (high citations + active recent literature). "
                "Probe closely for blocking patents and real engineering differentiation."
            )
        elif recent_count >= 2:
            novelty_signal = (
                "Active emerging research frontier. Verify university spinout IP licensing and lab-to-fab gap."
            )
        else:
            novelty_signal = "Moderate prior-art footprint. Check Google Patents / Espacenet for industrial prior art."

    return PriorArtResult(
        queries_used=clean_queries,
        papers=papers,
        founders=founder_profiles,
        novelty_signal=novelty_signal,
        errors=errors,
    )
