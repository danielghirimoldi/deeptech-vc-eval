"""Gemini Multimodal Extraction & Adversarial Investment Committee Engine.

Uses the official `google-genai` SDK to:
  1. Read PDF pitch decks, datasheets, schematics, and BOM files directly in the cloud
     (zero local OCR/VLM load on lightweight hardware).
  2. Extract structured technical specs, TRL, TEA parameters, and prior-art queries.
  3. Run three specialized IC perspectives (Technical DD, Climate/Market, Bear Skeptic)
     grounded in deterministic physics flags, Monte Carlo TEA, and OpenAlex prior art.
  4. Synthesize a calibrated Pre-Seed/Seed DeepTech Investment Memo & Scorecard.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .models import (
    CapitalRoadmap,
    CompetitorEntry,
    ICAgentPerspective,
    PhysicsFlag,
    PriorArtResult,
    ScorecardDimension,
    StartupInput,
    TEAAssumptions,
    TEAResult,
)

DEFAULT_FAST_MODEL = os.environ.get("GEMINI_FAST_MODEL", "gemini-3.5-flash-lite")
DEFAULT_IC_MODEL = os.environ.get("GEMINI_IC_MODEL", "gemini-3.5-flash-lite")

SCORECARD_WEIGHTS: Dict[str, float] = {
    "Technical & Physics Feasibility": 0.25,
    "Founder-Tech-Market Fit": 0.25,
    "Techno-Economics & Green Premium": 0.20,
    "IP Moat & Competitive Landscape": 0.15,
    "Capital Path & Go-To-Market": 0.15,
}


def _extract_json(text: str) -> Dict[str, Any]:
    """Robustly parse JSON returned by an LLM (handles fenced code blocks)."""
    cleaned = text.strip()
    fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", cleaned, flags=re.DOTALL)
    if fence:
        cleaned = fence.group(1).strip()
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start != -1 and end != -1 and end > start:
            return json.loads(cleaned[start : end + 1])
        raise


class GeminiICEngine:
    """Cloud-hosted Gemini reasoning engine for DeepTech/Climate VC diligence."""

    def __init__(
        self,
        api_key: Optional[str] = None,
        fast_model: str = DEFAULT_FAST_MODEL,
        ic_model: str = DEFAULT_IC_MODEL,
    ) -> None:
        self.api_key = api_key or os.environ.get("GEMINI_API_KEY", "").strip()
        if not self.api_key:
            raise ValueError(
                "Missing GEMINI_API_KEY. Get one at https://aistudio.google.com/apikey "
                "and set it in .env or the sidebar."
            )
        try:
            from google import genai  # type: ignore
            from google.genai import types  # type: ignore
        except ImportError as exc:
            raise ImportError(
                "google-genai is not installed. Run: pip install google-genai"
            ) from exc

        self._genai = genai
        self._types = types
        self.client = genai.Client(api_key=self.api_key)
        self.fast_model = fast_model
        self.ic_model = ic_model

    def upload_documents(self, paths: List[str]) -> Tuple[List[Any], List[str]]:
        """Upload PDFs/images/technical docs to Gemini Files API; return handles + inline text."""
        uploaded_files: List[Any] = []
        inline_texts: List[str] = []

        for raw_path in paths:
            p = Path(raw_path)
            if not p.exists() or not p.is_file():
                continue
            suffix = p.suffix.lower()
            if suffix in {".txt", ".md", ".csv", ".json"}:
                content = p.read_text(encoding="utf-8", errors="ignore")[:30000]
                inline_texts.append(f"--- FILE: {p.name} ---\n{content}")
            else:
                uploaded = self.client.files.upload(file=str(p))
                uploaded_files.append(uploaded)
        return uploaded_files, inline_texts

    def cleanup_documents(self, uploaded_files: List[Any]) -> None:
        for f in uploaded_files:
            try:
                self.client.files.delete(name=f.name)
            except Exception:
                pass

    def _call_json(
        self,
        model: str,
        prompt: str,
        uploaded_files: Optional[List[Any]] = None,
        temperature: float = 0.2,
    ) -> Dict[str, Any]:
        contents: List[Any] = []
        if uploaded_files:
            contents.extend(uploaded_files)
        contents.append(prompt)

        try:
            resp = self.client.models.generate_content(
                model=model,
                contents=contents,
                config=self._types.GenerateContentConfig(
                    temperature=temperature,
                    response_mime_type="application/json",
                ),
            )
        except Exception as exc:
            err_msg = str(exc)
            if model != self.fast_model and ("429" in err_msg or "RESOURCE_EXHAUSTED" in err_msg or "404" in err_msg):
                resp = self.client.models.generate_content(
                    model=self.fast_model,
                    contents=contents,
                    config=self._types.GenerateContentConfig(
                        temperature=temperature,
                        response_mime_type="application/json",
                    ),
                )
            else:
                raise
        return _extract_json(resp.text or "{}")

    def extract_technical_profile(
        self,
        startup: StartupInput,
        uploaded_files: List[Any],
        inline_texts: List[str],
    ) -> Dict[str, Any]:
        """Step 1: Multimodal extraction of claims, TRL, FinTech screen, TEA params & search queries."""
        inline_block = "\n\n".join(inline_texts) if inline_texts else "None"
        prompt = f"""
You are a DeepTech & Climate Venture Capital technical analyst specializing in Pre-Seed and Seed startups
in Sustainability, Electronic Engineering, Energy Engineering, and General Tech (STRICTLY NO FinTech).

Inspect ALL attached pitch decks, charts, datasheets, schematics, and text below carefully.
Extract verifiable facts and numbers with page/slide citations where visible.

Startup Name: {startup.name}
Stated Stage: {startup.stage}
Sector Hint: {startup.sector_hint}
Founders Provided: {", ".join(startup.founders) if startup.founders else "Not provided"}
User Summary: {startup.summary or "Not provided"}
Inline Text Files:
{inline_block}

Return STRICT JSON with this exact schema:
{{
  "is_fintech": false,
  "detected_stage": "pre-seed or seed or series-a+",
  "detected_sector": "sustainability | electronic_engineering | energy_engineering | general_tech | fintech",
  "core_technology": "2-3 sentence engineering summary of how the technology actually works",
  "trl_estimate": 4,
  "founders_extracted": ["Founder Name 1"],
  "prior_art_queries": ["specific technical query 1", "specific technical query 2"],
  "claimed_metrics": {{
    "solar_pv_efficiency_pct": null,
    "solar_multijunction_efficiency_pct": null,
    "wind_cp_pct": null,
    "battery_energy_density_wh_kg": null,
    "battery_round_trip_eff_pct": null,
    "electrolyzer_kwh_per_kg_h2": null,
    "power_electronics_eff_pct": null,
    "heat_engine_eff_pct": null,
    "heat_engine_t_hot_k": null,
    "heat_engine_t_cold_k": null,
    "dac_energy_gj_per_tco2": null,
    "dac_cost_usd_per_tco2": null
  }},
  "tea_suggestion": {{
    "mode": "unit_cost or lcoe",
    "unit_label": "$/unit or $/MWh or $/kWh",
    "bom_cost": 120.0,
    "manufacturing_overhead": 35.0,
    "yield_rate": 0.88,
    "incumbent_benchmark_cost": 180.0,
    "learning_rate": 0.15,
    "doublings_to_scale": 3.0,
    "capex_per_kw": 1400.0,
    "fixed_opex_per_kw_yr": 30.0,
    "variable_opex_per_mwh": 4.0,
    "capacity_factor": 0.35,
    "lifetime_years": 20,
    "wacc": 0.08,
    "incumbent_lcoe_mwh": 65.0
  }},
  "key_claims_with_citations": [
    "Slide 4: Claims 99.1% inverter efficiency using custom SiC topology"
  ],
  "missing_critical_data": [
    "No independent third-party test report or BOM breakdown provided"
  ]
}}
Only populate numbers in claimed_metrics if the startup actually claims them; otherwise set to null.
""".strip()

        return self._call_json(self.fast_model, prompt, uploaded_files=uploaded_files, temperature=0.1)

    def map_competitive_landscape(
        self,
        startup: StartupInput,
        core_technology: str,
        sector: str,
    ) -> List[CompetitorEntry]:
        """Web-grounded competitive landscape mapping (funded startups + Tier-1 incumbents)."""
        prompt = f"""
You are a DeepTech & Climate VC analyst mapping the competitive landscape for a {startup.stage} startup.
Startup: {startup.name}
Sector: {sector}
Core Technology: {core_technology or startup.summary}

Use Google Search to identify 4 to 5 REAL competitors: a mix of (a) direct venture-backed startups and
(b) Tier-1 industrial incumbents (e.g., Infineon, Wolfspeed, Siemens, CATL, Bosch, Climeworks, etc., relevant to this niche).
Never fabricate companies.

Return ONLY a JSON block wrapped in ```json ... ``` with this schema:
{{
  "competitors": [
    {{
      "name": "Company Name",
      "category": "Funded Startup | Tier-1 Incumbent",
      "stage_or_scale": "e.g., Series B ($45M raised) or Public Tier-1 ($15B rev)",
      "differentiation": "1-2 sentences comparing their tech/moat vs. {startup.name}",
      "threat_level": "HIGH | MEDIUM | LOW",
      "source_url": "https://..."
    }}
  ]
}}
""".strip()
        try:
            resp = self.client.models.generate_content(
                model=self.fast_model,
                contents=prompt,
                config=self._types.GenerateContentConfig(
                    temperature=0.2,
                    tools=[self._types.Tool(google_search=self._types.GoogleSearch())],
                ),
            )
            data = _extract_json(resp.text or "{}")
        except Exception:
            try:
                data = self._call_json(self.fast_model, prompt, temperature=0.2)
            except Exception:
                return []

        entries: List[CompetitorEntry] = []
        for item in (data.get("competitors") or []):
            if not isinstance(item, dict) or not item.get("name"):
                continue
            entries.append(
                CompetitorEntry(
                    name=str(item.get("name")).strip(),
                    category=str(item.get("category") or "Funded Startup"),
                    stage_or_scale=str(item.get("stage_or_scale") or "Unknown"),
                    differentiation=str(item.get("differentiation") or ""),
                    threat_level=str(item.get("threat_level") or "MEDIUM").upper(),
                    source_url=str(item.get("source_url") or ""),
                )
            )
        return entries

    def run_ic_debate_and_synthesis(
        self,
        startup: StartupInput,
        extracted: Dict[str, Any],
        physics_flags: List[PhysicsFlag],
        tea_result: TEAResult,
        prior_art: PriorArtResult,
        competitors: List[CompetitorEntry],
        uploaded_files: List[Any],
    ) -> Tuple[List[ICAgentPerspective], Dict[str, Any]]:
        """Step 2 & 3: Adversarial 3-agent IC debate followed by calibrated Partner synthesis."""
        evidence_bundle = json.dumps(
            {
                "startup": {
                    "name": startup.name,
                    "stage": startup.stage,
                    "sector": extracted.get("detected_sector", startup.sector_hint),
                    "trl_estimate": extracted.get("trl_estimate", 3),
                    "core_technology": extracted.get("core_technology", startup.summary),
                    "key_claims_with_citations": extracted.get("key_claims_with_citations", []),
                    "missing_critical_data": extracted.get("missing_critical_data", []),
                },
                "physics_checks": [f.to_dict() for f in physics_flags],
                "tea_monte_carlo": {
                    "mode": tea_result.mode,
                    "unit_label": tea_result.unit_label,
                    "p10_cost": tea_result.p10_cost,
                    "p50_cost": tea_result.p50_cost,
                    "p90_cost": tea_result.p90_cost,
                    "incumbent_benchmark": tea_result.incumbent_benchmark,
                    "green_premium_p50": tea_result.green_premium_p50,
                    "prob_beats_incumbent": tea_result.prob_beats_incumbent,
                    "top_sensitivity_drivers": [s.to_dict() for s in tea_result.sensitivity[:3]],
                    "notes": tea_result.notes,
                },
                "prior_art": {
                    "novelty_signal": prior_art.novelty_signal,
                    "top_papers": [p.to_dict() for p in prior_art.papers[:6]],
                    "founders": [f.to_dict() for f in prior_art.founders],
                },
                "competitive_landscape": [c.to_dict() for c in competitors],
            },
            indent=2,
        )

        # Pass A: Adversarial 3-Agent Debate (Tech DD, Climate/Market, Bear Skeptic)
        debate_prompt = f"""
You are running an adversarial DeepTech & Climate VC Investment Committee debate for a Pre-Seed/Seed deal.
Ground EVERY argument strictly in the quantitative evidence bundle and attached documents. Do NOT invent metrics.

EVIDENCE BUNDLE:
{evidence_bundle}

Produce three distinct, sharp, non-generic partner critiques in STRICT JSON:
{{
  "perspectives": [
    {{
      "role": "DeepTech & Engineering DD Lead",
      "stance": "TECHNICAL_DD",
      "headline": "1-sentence engineering verdict on TRL, physics, manufacturability & IP",
      "key_points": ["3-5 concrete technical observations referencing specs/physics/prior art"],
      "red_flags": ["specific technical or lab-to-fab risks"]
    }},
    {{
      "role": "Climate, Energy & Techno-Economics Partner",
      "stance": "CLIMATE_MARKET",
      "headline": "1-sentence verdict on Green Premium, BOM/LCOE trajectory, real impact & customer pull",
      "key_points": ["3-5 concrete observations citing Monte Carlo TEA P50/P90, incumbent parity, regulatory tailwinds"],
      "red_flags": ["subsidy dependence, greenwashing risk, long utility/OEM sales cycles"]
    }},
    {{
      "role": "Bear / Devil's Advocate IC Partner",
      "stance": "BEAR_SKEPTIC",
      "headline": "1-sentence hardest kill-case for why this startup dies before Series B",
      "key_points": ["3-5 brutal, realistic failure modes: hardware valley of death, CapEx trap, university TTO royalties, UL/CE/grid certification delays, incumbent crushing"],
      "red_flags": ["top deal-killer risks"]
    }}
  ]
}}
""".strip()

        debate_json = self._call_json(
            self.fast_model,
            debate_prompt,
            uploaded_files=uploaded_files,
            temperature=0.35,
        )
        perspectives = [
            ICAgentPerspective(
                role=p.get("role", "IC Partner"),
                stance=p.get("stance", "TECHNICAL_DD"),
                headline=p.get("headline", ""),
                key_points=list(p.get("key_points") or []),
                red_flags=list(p.get("red_flags") or []),
            )
            for p in (debate_json.get("perspectives") or [])
        ]

        # Pass B: Final Calibrated Managing Partner IC Synthesis (using Pro model)
        synthesis_prompt = f"""
You are the Managing Partner of a top-tier Netherlands / European Pre-Seed & Seed DeepTech, Sustainability,
Electronics & Energy VC fund (operating across Utrecht, Amsterdam, Delft, Rotterdam, Brainport & Benelux).
Synthesize the evidence bundle and the 3-agent IC debate into a disciplined, calibrated Investment Committee decision.

NETHERLANDS & EUROPEAN DEEPTECH LENS (APPLY WHERE RELEVANT):
- For energy/electrification/grid startups: evaluate Dutch/EU grid congestion ("Netcongestie" / TenneT & DSO queues) as either a strong commercial tailwind (storage, power electronics, grid-flex) or an execution bottleneck (power-hungry electrolyzers/DAC).
- For university spinouts: verify compliance with UNL "Dutch Deal Terms" (clean IP licensing without predatory TTO royalties).
- For non-dilutive capital efficiency: consider Dutch & EU instruments (WBSO, MIT, RVO Innovatiekrediet, DEI+, NWO Take-off Phase 1/2, ROM Utrecht / UNIIQ / Invest-NL, EU EIC Accelerator & Horizon Europe).

CALIBRATION RULES (CRITICAL — AVOID SCORE INFLATION):
- 1.0–4.5: Fundamental flaw, physics violation, uninvestable economics, or weak founder fit (PASS).
- 4.6–6.2: Average Pre-Seed/Seed pitch with major unproven assumptions (PASS or WATCHLIST).
- 6.3–7.7: Compelling technical edge and credible team worth partner deep diligence (DEEP_DILIGENCE).
- 7.8–10.0: Rare top-decile outlier with verified technical breakthrough, strong founder pedigree, and credible path to zero Green Premium (STRONG_INVEST).
- If there is any CRITICAL_PHYSICS_VIOLATION in physics_checks, Technical & Physics Feasibility CANNOT exceed 4.0 and verdict CANNOT be STRONG_INVEST.

EVIDENCE BUNDLE:
{evidence_bundle}

IC DEBATE:
{json.dumps([p.to_dict() for p in perspectives], indent=2)}

Return STRICT JSON matching this exact schema:
{{
  "trl_estimate": 4,
  "science_risk": "LOW | MEDIUM | HIGH",
  "engineering_risk": "LOW | MEDIUM | HIGH",
  "commercial_risk": "LOW | MEDIUM | HIGH",
  "verdict": "STRONG_INVEST | DEEP_DILIGENCE | WATCHLIST | PASS",
  "executive_summary": "Sharp 4-5 sentence IC memo summary explaining the thesis, key quantitative proof, and primary kill-risk.",
  "scorecard": [
    {{
      "name": "Technical & Physics Feasibility",
      "score": 6.5,
      "rationale": "Concise evidence-backed rationale",
      "evidence_citations": ["Slide/source citation"]
    }},
    {{
      "name": "Founder-Tech-Market Fit",
      "score": 7.0,
      "rationale": "...",
      "evidence_citations": ["..."]
    }},
    {{
      "name": "Techno-Economics & Green Premium",
      "score": 6.0,
      "rationale": "...",
      "evidence_citations": ["..."]
    }},
    {{
      "name": "IP Moat & Competitive Landscape",
      "score": 6.5,
      "rationale": "...",
      "evidence_citations": ["..."]
    }},
    {{
      "name": "Capital Path & Go-To-Market",
      "score": 6.0,
      "rationale": "...",
      "evidence_citations": ["..."]
    }}
  ],
  "capital_roadmap": {{
    "current_trl": 4,
    "target_next_trl": 6,
    "estimated_months_to_next_round": "18-24 months",
    "estimated_capital_needed": "€2.5M - €4.0M total to reach Series A pilot proof",
    "recommended_funding_mix": "60% Equity / 40% Non-Dilutive Grants",
    "certifications_required": ["e.g., UL 1741 / CE / IEC 62109 / Automotive AEC-Q101 / Grid Interconnection"],
    "valley_of_death_risks": ["2-3 concrete hardware scaling, CapEx, foundry lead-time, or pilot bottlenecks"],
    "tto_ip_watchpoints": "Key university Tech Transfer Office licensing / patent assignment risks to verify"
  }},
  "grant_fit": [
    "Specific non-dilutive grant programs this startup fits (e.g., EIC Accelerator, Horizon Europe, ARPA-E, DOE SBIR, national clean-tech grants) and why"
  ],
  "diligence_questions": [
    "Top 8-10 razor-sharp technical, BOM, IP, and customer diligence questions for the founder call"
  ]
}}
""".strip()

        synthesis_json = self._call_json(
            self.ic_model,
            synthesis_prompt,
            uploaded_files=None,  # Already extracted + cited; keeps Pro token usage lean & fast
            temperature=0.2,
        )
        return perspectives, synthesis_json


def build_tea_assumptions_from_extraction(
    extracted: Dict[str, Any],
    user_override: Optional[TEAAssumptions] = None,
) -> TEAAssumptions:
    """Merge user overrides with Gemini-extracted TEA assumptions safely."""
    if user_override is not None:
        return user_override
    raw = extracted.get("tea_suggestion") or {}

    def _f(key: str, default: float) -> float:
        try:
            v = raw.get(key)
            return float(v) if v is not None else default
        except (TypeError, ValueError):
            return default

    mode = str(raw.get("mode") or "unit_cost").lower()
    if mode not in {"unit_cost", "lcoe"}:
        mode = "unit_cost"

    return TEAAssumptions(
        mode=mode,
        unit_label=str(raw.get("unit_label") or ("$/MWh" if mode == "lcoe" else "$/unit")),
        bom_cost=_f("bom_cost", 120.0),
        manufacturing_overhead=_f("manufacturing_overhead", 35.0),
        yield_rate=max(0.2, min(0.99, _f("yield_rate", 0.88))),
        incumbent_benchmark_cost=_f("incumbent_benchmark_cost", 180.0),
        learning_rate=max(0.0, min(0.35, _f("learning_rate", 0.15))),
        doublings_to_scale=max(0.0, min(10.0, _f("doublings_to_scale", 3.0))),
        capex_per_kw=_f("capex_per_kw", 1400.0),
        fixed_opex_per_kw_yr=_f("fixed_opex_per_kw_yr", 30.0),
        variable_opex_per_mwh=_f("variable_opex_per_mwh", 4.0),
        capacity_factor=max(0.05, min(0.95, _f("capacity_factor", 0.35))),
        lifetime_years=max(1, int(_f("lifetime_years", 20.0))),
        wacc=max(0.02, min(0.25, _f("wacc", 0.08))),
        incumbent_lcoe_mwh=_f("incumbent_lcoe_mwh", 65.0),
    )


def build_weighted_scorecard(
    raw_scorecard: List[Dict[str, Any]],
    custom_weights: Optional[Dict[str, float]] = None,
) -> Tuple[List[ScorecardDimension], float]:
    """Attach DeepTech VC weights (default or custom fund thesis) and compute weighted total score."""
    weights = dict(SCORECARD_WEIGHTS)
    if custom_weights:
        cleaned = {k: max(0.0, float(custom_weights.get(k, weights[k]))) for k in SCORECARD_WEIGHTS}
        s = sum(cleaned.values())
        if s > 0:
            weights = {k: v / s for k, v in cleaned.items()}

    by_name = {str(item.get("name", "")): item for item in raw_scorecard}
    dimensions: List[ScorecardDimension] = []

    for dim_name, weight in weights.items():
        item = by_name.get(dim_name, {})
        raw_score = item.get("score", 5.0)
        try:
            score = max(1.0, min(10.0, float(raw_score)))
        except (TypeError, ValueError):
            score = 5.0
        dimensions.append(
            ScorecardDimension(
                name=dim_name,
                weight=round(weight, 4),
                score=round(score, 2),
                rationale=str(item.get("rationale") or "No rationale provided."),
                evidence_citations=[str(c) for c in (item.get("evidence_citations") or [])],
            )
        )

    total = round(sum(d.score * d.weight for d in dimensions), 2)
    return dimensions, total
