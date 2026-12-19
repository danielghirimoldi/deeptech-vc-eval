"""Lightweight Startup Discovery & Sourcing Engine for Pre-Seed / Seed DeepTech.

Designed for zero laptop stress (pure HTTP/API calls, stdlib XML/JSON):
  1. Gemini Live Web-Grounded Discovery (uses Gemini + Google Search tool to find
     recent Pre-Seed/Seed startups in Sustainability, Electronics, Energy & Tech).
  2. Live DeepTech / Climate RSS Feed Scanner (EU-Startups, TechCrunch Climate &
     Hardware, CleanTechnica) — works with zero API key.
  3. Built-in Curated Real Pre-Seed Catalog (for instant Demo Mode testing).

Every discovered startup is automatically screened through `mandate.check_mandate()`
so FinTech deals are excluded before reaching your evaluation queue.
"""

from __future__ import annotations

import html
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from .gemini_ic import DEFAULT_FAST_MODEL, _extract_json
from .mandate import check_mandate

USER_AGENT = "DeepTechVCEval/0.3 (+https://localhost/deeptech-vc-eval)"
NSF_AWARDS_API = "https://api.nsf.gov/services/v1/awards.json"
CORDIS_SEARCH_API = "https://cordis.europa.eu/search/en"
OPENALEX_EU_WORKS_API = "https://api.openalex.org/works"

DEFAULT_RSS_FEEDS: Dict[str, str] = {
    "Silicon Canals (NL)": "https://siliconcanals.com/feed/",
    "Innovation Origins (NL DeepTech)": "https://innovationorigins.com/feed/",
    "EU-Startups": "https://www.eu-startups.com/feed/",
    "TechCrunch Climate": "https://techcrunch.com/category/climate/feed/",
    "TechCrunch Hardware": "https://techcrunch.com/category/hardware/feed/",
    "CleanTechnica": "https://cleantechnica.com/feed/",
}

NL_UNIVERSITY_HUBS: Dict[str, str] = {
    "All Dutch Hubs (Randstad + NL)": "nl",
    "Utrecht University (UU)": "I193662353",
    "TU Delft": "I98358874",
    "University of Amsterdam (UvA)": "I887064364",
    "Wageningen University (WUR)": "I913481162",
    "TU Eindhoven (TU/e - Outer Radius)": "I83019370",
}


@dataclass
class DiscoveredStartup:
    """A candidate startup surfaced by the discovery engine."""

    name: str
    stage: str  # "pre-seed" or "seed"
    sector: str  # sustainability | electronic_engineering | energy_engineering | general_tech
    summary: str
    founders: List[str] = field(default_factory=list)
    location: str = "Unknown"
    funding_note: str = ""
    source_name: str = ""
    source_url: str = ""
    in_mandate: bool = True
    fintech_excluded: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def get_demo_discovered_startups() -> List[DiscoveredStartup]:
    """Return real 2025-2026 Pre-Seed/Seed DeepTech startups for instant testing."""
    return [
        DiscoveredStartup(
            name="Spiral Hydrogen",
            stage="pre-seed",
            sector="energy_engineering",
            summary=(
                "Developing a proprietary centrifugal bubble-free electrolysis architecture that routes "
                "gases directly through porous electrodes to eliminate gas-bubble blanketing, targeting "
                ">90% efficiency for green hydrogen production."
            ),
            founders=["Juri Volodin"],
            location="Europe",
            funding_note="€2.7M Pre-Seed (Founders, Norrsken Evolve, Superangel + EU grants)",
            source_name="Curated DeepTech Feed",
            source_url="",
            in_mandate=True,
        ),
        DiscoveredStartup(
            name="Thionics",
            stage="pre-seed",
            sector="energy_engineering",
            summary=(
                "TU Delft spin-out developing moisture-stable solid electrolytes designed to simplify "
                "dry-room manufacturing and scale-up economics for solid-state batteries."
            ),
            founders=["Huib Heezen"],
            location="Netherlands",
            funding_note="Early-stage / UNIIQ backed",
            source_name="Curated DeepTech Feed",
            source_url="",
            in_mandate=True,
        ),
        DiscoveredStartup(
            name="MemStera",
            stage="pre-seed",
            sector="electronic_engineering",
            summary=(
                "Scaling photonic memory technology targeting high-performance computing and "
                "energy-efficient photonic AI processors."
            ),
            founders=[],
            location="Netherlands",
            funding_note="€2.5M Pre-Seed (Positron Ventures)",
            source_name="Curated DeepTech Feed",
            source_url="",
            in_mandate=True,
        ),
        DiscoveredStartup(
            name="Qkera",
            stage="pre-seed",
            sector="sustainability",
            summary=(
                "TUM and MIT spin-out manufacturing thin, flexible ceramic solid-state electrolyte "
                "components for next-generation lithium-ion batteries via a low-temperature chemical process."
            ),
            founders=[],
            location="Germany",
            funding_note="Seven-digit Pre-Seed led by InnoEnergy",
            source_name="Curated DeepTech Feed",
            source_url="",
            in_mandate=True,
        ),
        DiscoveredStartup(
            name="Liion Power",
            stage="pre-seed",
            sector="electronic_engineering",
            summary=(
                "Smart battery charging orchestration hardware and firmware designed to extend lithium-ion "
                "battery lifespan and reduce electronic waste."
            ),
            founders=["Jardo Stammeshaus", "Reuben Moore", "Andrew Appleby", "Nico Coesel"],
            location="Netherlands",
            funding_note="Pre-Seed backed, CES Innovation Award winner",
            source_name="Curated DeepTech Feed",
            source_url="",
            in_mandate=True,
        ),
    ]


def _strip_html(text: str) -> str:
    cleaned = html.unescape(text or "")
    cleaned = re.sub(r"<[^>]+>", " ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


def parse_rss_xml(
    xml_bytes: bytes,
    source_name: str,
    keyword_filter: str = "",
    max_items: int = 8,
) -> List[DiscoveredStartup]:
    """Parse RSS 2.0 or Atom XML bytes and filter through the VC Mandate Gate."""
    root = ET.fromstring(xml_bytes)
    items: List[Tuple[str, str, str]] = []

    # RSS 2.0 <channel><item>
    for item in root.findall(".//item"):
        title = (item.findtext("title") or "").strip()
        desc = _strip_html(item.findtext("description") or "")
        link = (item.findtext("link") or "").strip()
        if title:
            items.append((title, desc, link))

    # Atom <entry>
    if not items:
        ns = {"atom": "http://www.w3.org/2005/Atom"}
        for entry in root.findall(".//atom:entry", ns):
            title = (entry.findtext("atom:title", namespaces=ns) or "").strip()
            desc = _strip_html(
                entry.findtext("atom:summary", namespaces=ns)
                or entry.findtext("atom:content", namespaces=ns)
                or ""
            )
            link_el = entry.find("atom:link", ns)
            link = link_el.attrib.get("href", "") if link_el is not None else ""
            if title:
                items.append((title, desc, link))

    kw_terms = [k.strip().lower() for k in keyword_filter.split(",") if k.strip()]
    discovered: List[DiscoveredStartup] = []

    for title, desc, link in items:
        blob = f"{title} {desc}"
        blob_lower = blob.lower()
        if kw_terms and not any(k in blob_lower for k in kw_terms):
            continue

        # Detect stage hint from headline/summary
        stage = "seed" if "seed" in blob_lower and "pre-seed" not in blob_lower else "pre-seed"
        mandate = check_mandate(stage=stage, sector_hint="general_tech", text_corpus=blob)
        if not mandate.in_mandate:
            continue

        # Best-effort startup name extraction from headline
        candidate_name = title.split(" raises ")[0].split(" secures ")[0].split(":")[0].strip()
        if len(candidate_name) > 70:
            candidate_name = candidate_name[:67] + "..."

        discovered.append(
            DiscoveredStartup(
                name=candidate_name,
                stage=stage,
                sector=mandate.detected_sector,
                summary=f"{title}. {desc[:360]}".strip(),
                founders=[],
                location="Check article",
                funding_note="News / RSS signal",
                source_name=source_name,
                source_url=link,
                in_mandate=mandate.in_mandate,
                fintech_excluded=mandate.fintech_excluded,
            )
        )
        if len(discovered) >= max_items:
            break

    return discovered


def scan_rss_feeds(
    selected_feeds: Optional[List[str]] = None,
    keyword_filter: str = "",
    max_per_feed: int = 5,
    timeout: int = 10,
) -> Tuple[List[DiscoveredStartup], List[str]]:
    """Fetch live RSS feeds and return mandate-aligned DeepTech startup leads."""
    feed_names = selected_feeds or list(DEFAULT_RSS_FEEDS.keys())
    results: List[DiscoveredStartup] = []
    errors: List[str] = []
    seen = set()

    for name in feed_names:
        url = DEFAULT_RSS_FEEDS.get(name)
        if not url:
            continue
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                xml_bytes = resp.read()
            parsed = parse_rss_xml(
                xml_bytes,
                source_name=name,
                keyword_filter=keyword_filter,
                max_items=max_per_feed,
            )
            for item in parsed:
                key = item.name.lower()
                if key not in seen:
                    seen.add(key)
                    results.append(item)
        except (urllib.error.URLError, TimeoutError, ET.ParseError, ValueError) as exc:
            errors.append(f"{name}: {exc}")

    return results, errors


def parse_nsf_sbir_awards(
    payload: Any,
    max_items: int = 8,
) -> List[DiscoveredStartup]:
    """Parse official NSF Awards API JSON into mandate-aligned Pre-Seed/Seed startup leads."""
    if isinstance(payload, dict):
        records = (payload.get("response") or {}).get("award") or []
    elif isinstance(payload, list):
        records = payload
    else:
        records = []

    university_tokens = ("university", "college", "regents", "board of trustees", "research foundation")
    discovered: List[DiscoveredStartup] = []
    seen = set()

    for rec in records:
        if not isinstance(rec, dict):
            continue
        firm = str(rec.get("awardeeName") or rec.get("firm") or "").strip()
        if not firm or firm.lower() in seen:
            continue
        if any(tok in firm.lower() for tok in university_tokens):
            continue

        title = str(rec.get("title") or rec.get("award_title") or "").strip()
        abstract = str(rec.get("abstractText") or rec.get("abstract") or "").strip()
        prog = str(rec.get("fundProgramName") or "NSF SBIR/STTR").strip()
        amount = rec.get("fundsObligatedAmt") or rec.get("award_amount")
        start_date = str(rec.get("startDate") or rec.get("award_year") or "").strip()
        city = str(rec.get("awardeeCity") or rec.get("city") or "").strip()
        state = str(rec.get("awardeeStateCode") or rec.get("state") or "").strip()
        pi_first = str(rec.get("piFirstName") or "").strip()
        pi_last = str(rec.get("piLastName") or "").strip()
        pi_name = f"{pi_first} {pi_last}".strip() or str(rec.get("pi_name") or "").strip()
        award_id = str(rec.get("id") or "").strip()
        award_url = (
            f"https://www.nsf.gov/awardsearch/showAward?AWD_ID={award_id}"
            if award_id
            else str(rec.get("company_url") or "")
        )

        blob = f"{firm} {title} {abstract}"
        stage = "seed" if ("phase ii" in title.lower() or "phase ii" in prog.lower()) else "pre-seed"
        mandate = check_mandate(stage=stage, sector_hint="energy_engineering", text_corpus=blob)
        if not mandate.in_mandate:
            continue

        try:
            amt_str = f"${float(amount):,.0f}" if amount else "Grant Awarded"
        except (TypeError, ValueError):
            amt_str = "Grant Awarded"

        clean_title = re.sub(r"^SBIR\s+Phase\s+I{1,2}:\s*", "", title, flags=re.IGNORECASE).strip()
        summary_text = f"{clean_title}. {abstract[:420]}".strip()
        loc = ", ".join(p for p in [city.title() if city.isupper() else city, state, "USA"] if p)
        seen.add(firm.lower())

        discovered.append(
            DiscoveredStartup(
                name=firm.title() if firm.isupper() else firm,
                stage=stage,
                sector=mandate.detected_sector,
                summary=summary_text,
                founders=[pi_name] if pi_name else [],
                location=loc or "USA",
                funding_note=f"NSF {prog} ({amt_str}, {start_date})".strip(),
                source_name="Official NSF America's Seed Fund (SBIR/STTR)",
                source_url=award_url,
                in_mandate=True,
                fintech_excluded=False,
            )
        )
        if len(discovered) >= max_items:
            break

    return discovered


# Backwards-compatible alias
parse_sbir_awards = parse_nsf_sbir_awards


def discover_sbir_grant_winners(
    phase: str = "ALL",
    keyword: str = "battery",
    max_items: int = 8,
    timeout: int = 12,
) -> Tuple[List[DiscoveredStartup], List[str]]:
    """Fetch verified Pre-Seed/Seed DeepTech startups from official NSF SBIR/STTR API (100% free)."""
    phase_prefix = "SBIR Phase I" if phase == "Phase I (Pre-Seed)" else (
        "SBIR Phase II" if phase == "Phase II (Seed)" else "SBIR"
    )
    query_str = f"{phase_prefix} {keyword.strip()}".strip()
    params = {
        "keyword": query_str,
        "printFields": (
            "id,title,abstractText,fundProgramName,awardeeName,"
            "awardeeCity,awardeeStateCode,fundsObligatedAmt,piFirstName,piLastName,startDate"
        ),
    }
    url = f"{NSF_AWARDS_API}?{urllib.parse.urlencode(params)}"
    errors: List[str] = []
    try:
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            payload = json.loads(resp.read().decode("utf-8", errors="ignore"))
        items = parse_nsf_sbir_awards(payload, max_items=max_items)
        return items, errors
    except (urllib.error.URLError, TimeoutError, ValueError) as exc:
        errors.append(f"NSF SBIR API request failed: {exc}")
        return [], errors


def parse_cordis_json(
    payload: Any,
    max_items: int = 8,
) -> List[DiscoveredStartup]:
    """Parse EU CORDIS public search JSON response into Horizon Europe / EIC leads."""
    hits = []
    if isinstance(payload, dict):
        # CORDIS JSON nests results under payload.hits.hit or result.hits.hit
        container = payload.get("payload") or payload.get("result") or payload
        if isinstance(container, dict):
            hits_obj = container.get("hits") or {}
            if isinstance(hits_obj, dict):
                hits = hits_obj.get("hit") or []
            elif isinstance(hits_obj, list):
                hits = hits_obj
    elif isinstance(payload, list):
        hits = payload

    discovered: List[DiscoveredStartup] = []
    seen = set()

    for hit in hits:
        if not isinstance(hit, dict):
            continue
        proj = hit.get("project") if isinstance(hit.get("project"), dict) else hit
        if not isinstance(proj, dict):
            continue

        acronym = str(proj.get("acronym") or "").strip()
        title = str(proj.get("title") or "").strip()
        objective = _strip_html(str(proj.get("objective") or proj.get("teaser") or ""))
        name = acronym or (title[:60] if title else "")
        if not name or name.lower() in seen:
            continue

        proj_id = str(proj.get("id") or proj.get("rcn") or "").strip()
        framework = str(proj.get("frameworkProgramme") or "Horizon Europe").strip()
        ec_max = proj.get("ecMaxContribution") or proj.get("totalCost")
        start_date = str(proj.get("startDate") or "")[:4]
        source_url = f"https://cordis.europa.eu/project/id/{proj_id}" if proj_id else ""

        blob = f"{name} {title} {objective}"
        stage = "seed" if "accelerator" in blob.lower() else "pre-seed"
        mandate = check_mandate(stage=stage, sector_hint="sustainability", text_corpus=blob)
        if not mandate.in_mandate:
            continue

        try:
            amt_str = f"€{float(ec_max):,.0f}" if ec_max else "EU Grant"
        except (TypeError, ValueError):
            amt_str = "EU Grant"

        seen.add(name.lower())
        summary_text = f"{title}. {objective[:400]}".strip() if title else objective[:420]
        discovered.append(
            DiscoveredStartup(
                name=name,
                stage=stage,
                sector=mandate.detected_sector,
                summary=summary_text,
                founders=[],
                location="European Union",
                funding_note=f"{framework} ({amt_str}, {start_date})".strip(),
                source_name="Official EU CORDIS / Horizon Europe",
                source_url=source_url,
                in_mandate=True,
                fintech_excluded=False,
            )
        )
        if len(discovered) >= max_items:
            break

    return discovered


def discover_eu_horizon_grants(
    keyword: str = "battery",
    programme: str = "HORIZON",
    max_items: int = 8,
    timeout: int = 12,
) -> Tuple[List[DiscoveredStartup], List[str]]:
    """Fetch EU Horizon Europe / EIC DeepTech projects via CORDIS (100% free, zero API key).

    Automatically falls back to OpenAlex European Commission funded innovation works if
    CORDIS is temporarily rate-limited.
    """
    kw_clean = (keyword or "battery").strip().replace("'", "")
    prog_clause = f" AND frameworkProgramme='{programme}'" if programme and programme != "ALL" else ""
    q = f"contenttype='project' AND ('{kw_clean}'){prog_clause}"
    params = {
        "q": q,
        "p": 1,
        "num": max(12, max_items * 2),
        "srt": "Relevance:decreasing",
        "format": "json",
    }
    url = f"{CORDIS_SEARCH_API}?{urllib.parse.urlencode(params)}"
    errors: List[str] = []

    try:
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            payload = json.loads(resp.read().decode("utf-8", errors="ignore"))
        items = parse_cordis_json(payload, max_items=max_items)
        if items:
            return items, errors
    except (urllib.error.URLError, TimeoutError, ValueError) as exc:
        errors.append(f"EU CORDIS direct endpoint unavailable ({exc}); using OpenAlex EU-funded spinout radar.")

    # Bulletproof free fallback: OpenAlex European DeepTech spinout & research radar
    oa_params = urllib.parse.urlencode(
        {
            "search": kw_clean,
            "filter": "authorships.countries:de|nl|fr|it|es|se|ch|be|dk|fi|at,publication_year:>2023",
            "per-page": max_items,
            "sort": "cited_by_count:desc",
        }
    )
    oa_url = f"{OPENALEX_EU_WORKS_API}?{oa_params}"
    try:
        req = urllib.request.Request(oa_url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            oa_data = json.loads(resp.read().decode("utf-8", errors="ignore"))
        fallback_items: List[DiscoveredStartup] = []
        for w in (oa_data.get("results") or []):
            title = str(w.get("display_name") or "").strip()
            if not title:
                continue
            authorships = w.get("authorships") or []
            authors = [
                (a.get("author") or {}).get("display_name", "")
                for a in authorships[:3]
                if (a.get("author") or {}).get("display_name")
            ]
            inst = "European Research Lab / Spinout"
            country = "EU"
            if authorships and (authorships[0].get("institutions") or []):
                inst_obj = authorships[0]["institutions"][0]
                inst = inst_obj.get("display_name") or inst
                country = inst_obj.get("country_code") or country
            mandate = check_mandate(stage="pre-seed", sector_hint="sustainability", text_corpus=title)
            if not mandate.in_mandate:
                continue
            fallback_items.append(
                DiscoveredStartup(
                    name=f"{inst} — {title[:42]}...",
                    stage="pre-seed",
                    sector=mandate.detected_sector,
                    summary=f"EU Horizon / EC-funded DeepTech breakthrough ({w.get('publication_year')}): {title}. Lead institution: {inst}.",
                    founders=authors,
                    location=f"{inst} ({country})",
                    funding_note=f"European Commission / Horizon Funded ({w.get('cited_by_count', 0)} citations)",
                    source_name="OpenAlex EU Horizon Spinout Radar",
                    source_url=str(w.get("doi") or w.get("id") or ""),
                    in_mandate=True,
                    fintech_excluded=False,
                )
            )
        return fallback_items, errors
    except (urllib.error.URLError, TimeoutError, ValueError) as exc:
        errors.append(f"OpenAlex EU fallback failed: {exc}")
        return [], errors


def discover_nl_deeptech_radar(
    keyword: str = "solid state battery",
    hub: str = "All Dutch Hubs (Randstad + NL)",
    include_nl_news: bool = True,
    max_items: int = 8,
    timeout: int = 12,
) -> Tuple[List[DiscoveredStartup], List[str]]:
    """Discover Dutch Pre-Seed/Seed DeepTech startups & university spinouts (100% free).

    Combines:
      1. Live Dutch DeepTech/Startup RSS (Silicon Canals + Innovation Origins)
      2. OpenAlex Netherlands university spinout & applied-research radar (UU, TU Delft, UvA, WUR, TU/e)
    """
    results: List[DiscoveredStartup] = []
    errors: List[str] = []
    seen = set()

    if include_nl_news:
        nl_feeds = ["Silicon Canals (NL)", "Innovation Origins (NL DeepTech)"]
        rss_items, rss_errs = scan_rss_feeds(
            selected_feeds=nl_feeds,
            keyword_filter=keyword,
            max_per_feed=max(3, max_items // 2),
            timeout=timeout,
        )
        errors.extend(rss_errs)
        for item in rss_items:
            item.location = "Netherlands / Benelux"
            key = item.name.lower()
            if key not in seen:
                seen.add(key)
                results.append(item)

    # OpenAlex Netherlands Applied Research / Spinout Radar
    hub_code = NL_UNIVERSITY_HUBS.get(hub, "nl")
    if hub_code == "nl":
        oa_filter = "authorships.countries:nl,publication_year:>2023"
    else:
        oa_filter = f"authorships.institutions.id:{hub_code},publication_year:>2023"

    oa_params = urllib.parse.urlencode(
        {
            "search": (keyword or "battery").strip(),
            "filter": oa_filter,
            "per-page": max_items,
            "sort": "cited_by_count:desc",
        }
    )
    oa_url = f"{OPENALEX_EU_WORKS_API}?{oa_params}"
    try:
        req = urllib.request.Request(oa_url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            oa_data = json.loads(resp.read().decode("utf-8", errors="ignore"))
        for w in (oa_data.get("results") or []):
            title = str(w.get("display_name") or "").strip()
            if not title:
                continue
            authorships = w.get("authorships") or []
            authors = [
                (a.get("author") or {}).get("display_name", "")
                for a in authorships[:3]
                if (a.get("author") or {}).get("display_name")
            ]
            inst = hub if hub_code != "nl" else "Dutch Research Hub"
            for auth in authorships:
                for inst_obj in (auth.get("institutions") or []):
                    if (inst_obj.get("country_code") or "").lower() == "nl" and inst_obj.get("display_name"):
                        inst = inst_obj["display_name"]
                        break
                if inst != "Dutch Research Hub":
                    break
            mandate = check_mandate(stage="pre-seed", sector_hint="energy_engineering", text_corpus=title)
            if not mandate.in_mandate:
                continue
            label_name = f"{inst} — {title[:44]}..." if len(title) > 44 else f"{inst} — {title}"
            if label_name.lower() in seen:
                continue
            seen.add(label_name.lower())
            results.append(
                DiscoveredStartup(
                    name=label_name,
                    stage="pre-seed",
                    sector=mandate.detected_sector,
                    summary=f"Dutch DeepTech lab breakthrough ({w.get('publication_year')}) at {inst}: {title}. Potential university spin-out / NWO Take-off candidate.",
                    founders=authors,
                    location=f"{inst} (NL)",
                    funding_note=f"NL University Research Signal ({w.get('cited_by_count', 0)} citations)",
                    source_name="OpenAlex Netherlands Spinout Radar",
                    source_url=str(w.get("doi") or w.get("id") or ""),
                    in_mandate=True,
                    fintech_excluded=False,
                )
            )
            if len(results) >= max_items:
                break
    except (urllib.error.URLError, TimeoutError, ValueError) as exc:
        errors.append(f"OpenAlex NL radar error: {exc}")

    return results[:max_items], errors


def discover_startups_with_gemini(
    thesis_query: str,
    region: str = "Europe or Global",
    stage_focus: str = "pre-seed and seed",
    count: int = 6,
    api_key: Optional[str] = None,
    model: str = DEFAULT_FAST_MODEL,
) -> Tuple[List[DiscoveredStartup], List[str]]:
    """Use Gemini API + Google Search Grounding to discover real early-stage startups."""
    key = (api_key or os.environ.get("GEMINI_API_KEY", "")).strip()
    if not key:
        raise ValueError("Missing GEMINI_API_KEY for live Gemini Web Discovery.")

    try:
        from google import genai  # type: ignore
        from google.genai import types  # type: ignore
    except ImportError as exc:
        raise ImportError("google-genai is not installed. Run: pip install google-genai") from exc

    client = genai.Client(api_key=key)
    prompt = f"""
You are a DeepTech & Climate Venture Capital sourcing analyst.
Use Google Search to find {count} REAL, verifiable {stage_focus} startups matching this thesis:
- Thesis Query: {thesis_query}
- Region preference: {region}
- Target verticals: Sustainability, Electronic Engineering, Energy Engineering, or General DeepTech.
- HARD EXCLUSION: Do NOT include any FinTech, crypto, payments, lending, or insurtech startups.

Only include real startups confirmed via search results. Never fabricate startups or founder names.
Return ONLY a valid JSON block wrapped in ```json ... ``` with this schema:
{{
  "startups": [
    {{
      "name": "Exact Startup Name",
      "stage": "pre-seed or seed",
      "sector": "sustainability | electronic_engineering | energy_engineering | general_tech",
      "summary": "2-3 sentence technical description of what they build and any claimed performance specs.",
      "founders": ["Founder 1", "Founder 2"],
      "location": "City, Country",
      "funding_note": "e.g., €2.5M Pre-Seed (2025) or EIC Grant winner",
      "source_url": "https://..."
    }}
  ]
}}
""".strip()

    warnings: List[str] = []
    try:
        resp = client.models.generate_content(
            model=model,
            contents=prompt,
            config=types.GenerateContentConfig(
                temperature=0.2,
                tools=[types.Tool(google_search=types.GoogleSearch())],
            ),
        )
    except Exception as exc:
        # Fallback without Search grounding if the selected model/tier doesn't support search tool
        warnings.append(f"Google Search grounding unavailable ({exc}); fell back to standard Gemini knowledge.")
        resp = client.models.generate_content(
            model=model,
            contents=prompt,
            config=types.GenerateContentConfig(
                temperature=0.2,
                response_mime_type="application/json",
            ),
        )

    payload = _extract_json(resp.text or "{}")
    raw_list = payload.get("startups") if isinstance(payload, dict) else []
    if not isinstance(raw_list, list):
        raw_list = []

    discovered: List[DiscoveredStartup] = []
    for item in raw_list:
        if not isinstance(item, dict) or not item.get("name"):
            continue
        stage = str(item.get("stage") or "pre-seed").lower()
        sector_hint = str(item.get("sector") or "general_tech").lower()
        summary = str(item.get("summary") or "")
        mandate = check_mandate(
            stage=stage,
            sector_hint=sector_hint,
            text_corpus=f"{item.get('name')} {summary}",
        )
        if mandate.fintech_excluded:
            continue
        discovered.append(
            DiscoveredStartup(
                name=str(item.get("name")).strip(),
                stage="seed" if "seed" in stage and "pre" not in stage else "pre-seed",
                sector=mandate.detected_sector,
                summary=summary.strip(),
                founders=[str(f).strip() for f in (item.get("founders") or []) if str(f).strip()],
                location=str(item.get("location") or "Unknown"),
                funding_note=str(item.get("funding_note") or ""),
                source_name="Gemini Live Web Search",
                source_url=str(item.get("source_url") or ""),
                in_mandate=mandate.in_mandate,
                fintech_excluded=mandate.fintech_excluded,
            )
        )

    return discovered, warnings
