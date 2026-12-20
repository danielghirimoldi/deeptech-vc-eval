"""End-to-end DeepTech & Climate VC Evaluation Orchestrator.

Supports:
  - Live Gemini Mode (multimodal PDF/chart extraction + OpenAlex + Monte Carlo TEA + Adversarial IC)
  - Demo / Dry-Run Mode (runs real Mandate Gate, Physics Checks, Monte Carlo TEA, and optional OpenAlex
    with a calibrated synthetic IC synthesis so you can test the entire app without an API key)
"""

from __future__ import annotations

from datetime import datetime, timezone
import html
import re
import urllib.error
import urllib.request
from typing import Any, Dict, List, Optional, Tuple

from .bom_parser import find_first_bom
from .fund_math import simulate_fund_returns, suggest_deal_terms_for_startup
from .gemini_ic import (
    DEFAULT_FAST_MODEL,
    DEFAULT_IC_MODEL,
    GeminiICEngine,
    build_tea_assumptions_from_extraction,
    build_weighted_scorecard,
)
from .mandate import check_mandate
from .models import (
    CapitalRoadmap,
    CompetitorEntry,
    EvaluationReport,
    ICAgentPerspective,
    StartupInput,
    TEAAssumptions,
)
from .nl_ecosystem import get_dutch_grant_stack, match_dutch_vcs
from .physics_checks import run_physics_checks
from .prior_art import search_prior_art
from .tea_engine import run_tea_monte_carlo


def fetch_website_text(url: str, max_chars: int = 6000, timeout: int = 10) -> Tuple[str, Optional[str]]:
    """Fetch and clean visible text from a startup's public website (zero-cost primary data)."""
    clean_url = (url or "").strip()
    if not clean_url:
        return "", None
    if not clean_url.startswith(("http://", "https://")):
        clean_url = "https://" + clean_url
    try:
        req = urllib.request.Request(
            clean_url,
            headers={"User-Agent": "DeepTechVCEval/0.3 (+https://localhost/deeptech-vc-eval)"},
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read(200_000).decode("utf-8", errors="ignore")
        # Strip scripts/styles then HTML tags
        no_script = re.sub(r"<(script|style|noscript)[^>]*>.*?</\1>", " ", raw, flags=re.IGNORECASE | re.DOTALL)
        text = html.unescape(re.sub(r"<[^>]+>", " ", no_script))
        text = re.sub(r"\s+", " ", text).strip()
        return text[:max_chars], None
    except (urllib.error.URLError, TimeoutError, ValueError) as exc:
        return "", f"Could not fetch website ({clean_url}): {exc}"


def compute_data_confidence(
    has_documents: bool,
    has_website_text: bool,
    has_manual_metrics: bool,
    has_manual_tea: bool,
    has_prior_art: bool,
    is_live_gemini: bool,
) -> Tuple[int, str, List[str], str]:
    """Compute transparent 0-100 Data Confidence score and TEA provenance label."""
    score = 15  # Baseline for structured startup summary
    notes: List[str] = []

    if has_documents:
        score += 35
        notes.append("+35% Primary documents uploaded (Pitch Deck / Datasheet / BOM).")
    else:
        notes.append("No Pitch Deck or Datasheet uploaded — upload PDFs/CSVs to raise confidence.")

    if has_website_text:
        score += 15
        notes.append("+15% First-party startup website scraped live.")
    if has_manual_metrics or has_manual_tea:
        score += 15
        notes.append("+15% Verified numeric technical specs / TEA parameters supplied.")
    if has_prior_art:
        score += 10
        notes.append("+10% Live OpenAlex / arXiv scientific prior art retrieved.")
    if is_live_gemini:
        score += 10
        notes.append("+10% Live Gemini multimodal extraction & IC debate.")

    pct = max(10, min(100, score))
    label = "HIGH" if pct >= 75 else ("MEDIUM" if pct >= 45 else "LOW")
    tea_prov = "VERIFIED_USER_OR_DOC" if (has_manual_tea or has_documents) else "ESTIMATED"
    return pct, label, notes, tea_prov


def get_sample_startup() -> StartupInput:
    """Return a realistic Pre-Seed Electronic/Energy Engineering sample startup for Demo Mode."""
    return StartupInput(
        name="VoltGrid SiC Systems",
        stage="pre-seed",
        sector_hint="electronic_engineering",
        summary=(
            "Pre-seed university spinout building compact 1500V Silicon Carbide (SiC) bidirectional "
            "solid-state inverters for commercial microgrids and BESS. Claims 99.1% peak conversion "
            "efficiency, 40% reduction in magnetic core volume, and $118/kW projected BOM at 10k units/yr."
        ),
        founders=["Elena Rossi", "Marco Bianchi"],
        claimed_metrics={
            "power_electronics_eff_pct": 99.1,
            "battery_round_trip_eff_pct": 91.5,
        },
        tea_assumptions=TEAAssumptions(
            mode="unit_cost",
            unit_label="$/kW",
            bom_cost=118.0,
            manufacturing_overhead=32.0,
            yield_rate=0.86,
            incumbent_benchmark_cost=145.0,
            learning_rate=0.14,
            doublings_to_scale=3.0,
            uncertainty_pct=0.22,
        ),
    )


def _apply_physics_guardrails(
    scorecard: List[Any],
    total_score: float,
    physics_flags: List[Any],
    verdict: str,
) -> Tuple[List[Any], float, str]:
    """Deterministically enforce score/verdict caps when critical physics violations exist."""
    has_critical = any(f.severity == "CRITICAL_PHYSICS_VIOLATION" for f in physics_flags)
    if not has_critical:
        return scorecard, total_score, verdict

    for dim in scorecard:
        if dim.name == "Technical & Physics Feasibility" and dim.score > 3.0:
            dim.score = 3.0
    recalc = round(sum(d.score * d.weight for d in scorecard), 2)
    capped_total = min(recalc, 4.5)
    safe_verdict = "PASS" if verdict in {"STRONG_INVEST", "DEEP_DILIGENCE", "PASS"} else verdict
    return scorecard, capped_total, safe_verdict


def evaluate_startup(
    startup: StartupInput,
    api_key: Optional[str] = None,
    fast_model: str = DEFAULT_FAST_MODEL,
    ic_model: str = DEFAULT_IC_MODEL,
    tea_iterations: int = 5000,
    demo_mode: bool = False,
    offline_prior_art: bool = False,
    custom_weights: Optional[Dict[str, float]] = None,
) -> EvaluationReport:
    """Run the full VC diligence pipeline on a single startup."""
    now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")

    if demo_mode:
        return _run_demo_pipeline(
            startup=startup,
            now_utc=now_utc,
            tea_iterations=tea_iterations,
            offline_prior_art=offline_prior_art,
            custom_weights=custom_weights,
        )

    engine = GeminiICEngine(api_key=api_key, fast_model=fast_model, ic_model=ic_model)
    uploaded_files: List[Any] = []
    try:
        uploaded_files, inline_texts = engine.upload_documents(startup.document_paths)
        website_text, web_err = fetch_website_text(startup.website_url)
        if website_text:
            inline_texts.append(f"--- LIVE STARTUP WEBSITE ({startup.website_url}) ---\n{website_text}")
        extracted = engine.extract_technical_profile(startup, uploaded_files, inline_texts)

        # 1. Mandate Gate (Hard FinTech exclusion + Pre-Seed/Seed enforcement)
        text_corpus = " ".join(
            [
                startup.name,
                startup.summary,
                str(extracted.get("core_technology") or ""),
                " ".join(str(c) for c in (extracted.get("key_claims_with_citations") or [])),
            ]
        )
        mandate = check_mandate(
            stage=str(extracted.get("detected_stage") or startup.stage),
            sector_hint=str(extracted.get("detected_sector") or startup.sector_hint),
            text_corpus=text_corpus,
            llm_is_fintech=bool(extracted.get("is_fintech", False)),
        )

        if not mandate.in_mandate:
            return EvaluationReport(
                startup_name=startup.name,
                stage=startup.stage,
                sector=mandate.detected_sector,
                evaluated_at_utc=now_utc,
                mode="gemini",
                mandate=mandate,
                trl_estimate=int(extracted.get("trl_estimate") or 1),
                science_risk="HIGH",
                engineering_risk="HIGH",
                commercial_risk="HIGH",
                verdict="OUT_OF_MANDATE",
                overall_score=0.0,
                executive_summary=(
                    f"Automatic Pass (Out of Mandate): {'; '.join(mandate.reasons)} "
                    "Skipping full Investment Committee deep dive to conserve partner time and compute."
                ),
                extracted_claims=extracted,
            )

        # 2. Merge numeric claims & run First-Principles Physics Checks
        merged_metrics: Dict[str, float] = {}
        for k, v in (extracted.get("claimed_metrics") or {}).items():
            if v is not None:
                try:
                    merged_metrics[k] = float(v)
                except (TypeError, ValueError):
                    pass
        merged_metrics.update(startup.claimed_metrics)
        physics_flags = run_physics_checks(merged_metrics)

        # 3. Deterministic TEA + Monte Carlo Simulation (auto-populated if BOM CSV uploaded)
        bom_summary = find_first_bom(startup.document_paths)
        tea_assumptions = build_tea_assumptions_from_extraction(
            extracted, user_override=startup.tea_assumptions
        )
        if bom_summary and startup.tea_assumptions is None and tea_assumptions.mode == "unit_cost":
            tea_assumptions.bom_cost = bom_summary.total_bom_cost
        tea_result = run_tea_monte_carlo(tea_assumptions, iterations=tea_iterations)
        if bom_summary:
            tea_result.notes.insert(
                0,
                f"Verified BOM parsed from '{bom_summary.source_file}' ({bom_summary.line_items_count} line items, total {bom_summary.total_bom_cost:.2f}).",
            )
            tea_result.notes.extend(bom_summary.concentration_warnings)

        # 4. Live OpenAlex Prior-Art & Founder Pedigree Lookup
        queries = list(extracted.get("prior_art_queries") or [])
        if not queries:
            queries = [f"{startup.name} {startup.sector_hint}"]
        founders = startup.founders or list(extracted.get("founders_extracted") or [])
        prior_art = search_prior_art(
            queries=queries,
            founders=founders,
            offline=offline_prior_art,
        )

        # 4b. Web-Grounded Competitive Landscape Matrix
        competitors = engine.map_competitive_landscape(
            startup=startup,
            core_technology=str(extracted.get("core_technology") or startup.summary),
            sector=mandate.detected_sector,
        )

        # 5. Adversarial IC Debate & Calibrated Managing Partner Synthesis
        perspectives, synthesis = engine.run_ic_debate_and_synthesis(
            startup=startup,
            extracted=extracted,
            physics_flags=physics_flags,
            tea_result=tea_result,
            prior_art=prior_art,
            competitors=competitors,
            uploaded_files=uploaded_files,
        )
        scorecard, total_score = build_weighted_scorecard(
            synthesis.get("scorecard") or [],
            custom_weights=custom_weights,
        )

        raw_cap = synthesis.get("capital_roadmap") or {}
        trl_val = max(1, min(9, int(synthesis.get("trl_estimate") or extracted.get("trl_estimate") or 3)))
        capital_roadmap = CapitalRoadmap(
            current_trl=max(1, min(9, int(raw_cap.get("current_trl") or trl_val))),
            target_next_trl=max(1, min(9, int(raw_cap.get("target_next_trl") or min(9, trl_val + 2)))),
            estimated_months_to_next_round=str(raw_cap.get("estimated_months_to_next_round") or "18-24 months"),
            estimated_capital_needed=str(raw_cap.get("estimated_capital_needed") or "Verify BOM + pilot CapEx"),
            recommended_funding_mix=str(raw_cap.get("recommended_funding_mix") or "60% Equity / 40% Non-Dilutive Grants"),
            certifications_required=[str(c) for c in (raw_cap.get("certifications_required") or [])],
            valley_of_death_risks=[str(r) for r in (raw_cap.get("valley_of_death_risks") or [])],
            tto_ip_watchpoints=str(raw_cap.get("tto_ip_watchpoints") or "Verify clean IP assignment and any university TTO royalties."),
        )

        # Hard deterministic guardrail: critical physics violation caps Tech score, overall score & verdict
        verdict = str(synthesis.get("verdict") or "WATCHLIST")
        scorecard, total_score, verdict = _apply_physics_guardrails(
            scorecard, total_score, physics_flags, verdict
        )

        conf_pct, conf_label, conf_notes, tea_prov = compute_data_confidence(
            has_documents=bool(startup.document_paths),
            has_website_text=bool(website_text),
            has_manual_metrics=bool(startup.claimed_metrics),
            has_manual_tea=(startup.tea_assumptions is not None or bom_summary is not None),
            has_prior_art=bool(prior_art.papers or prior_art.founders),
            is_live_gemini=True,
        )
        if web_err:
            conf_notes.append(web_err)

        nl_vc_matches = [
            vc.to_dict()
            for vc in match_dutch_vcs(
                sector=mandate.detected_sector,
                stage=startup.stage,
                include_eindhoven=True,
                max_results=6,
            )
        ]
        llm_grants = [str(g) for g in (synthesis.get("grant_fit") or [])]
        nl_grants = get_dutch_grant_stack(mandate.detected_sector, startup.stage)
        merged_grants = list(dict.fromkeys(llm_grants + nl_grants))[:7]

        default_fund_ret = simulate_fund_returns(
            suggest_deal_terms_for_startup(
                stage=startup.stage,
                trl=trl_val,
                sector=mandate.detected_sector,
            )
        ).to_dict()

        return EvaluationReport(
            startup_name=startup.name,
            stage=startup.stage,
            sector=mandate.detected_sector,
            evaluated_at_utc=now_utc,
            mode="gemini",
            mandate=mandate,
            trl_estimate=trl_val,
            science_risk=str(synthesis.get("science_risk") or "MEDIUM"),
            engineering_risk=str(synthesis.get("engineering_risk") or "MEDIUM"),
            commercial_risk=str(synthesis.get("commercial_risk") or "HIGH"),
            verdict=verdict,
            overall_score=total_score,
            executive_summary=str(synthesis.get("executive_summary") or ""),
            data_confidence_pct=conf_pct,
            data_confidence_label=conf_label,
            data_confidence_notes=conf_notes,
            tea_provenance=tea_prov,
            scorecard=scorecard,
            physics_flags=physics_flags,
            tea_result=tea_result,
            prior_art=prior_art,
            competitors=competitors,
            capital_roadmap=capital_roadmap,
            dutch_vc_matches=nl_vc_matches,
            fund_return=default_fund_ret,
            bom_summary=bom_summary.to_dict() if bom_summary else None,
            ic_debate=perspectives,
            grant_fit=merged_grants,
            diligence_questions=[str(q) for q in (synthesis.get("diligence_questions") or [])],
            extracted_claims=extracted,
        )
    finally:
        engine.cleanup_documents(uploaded_files)


def _run_demo_pipeline(
    startup: StartupInput,
    now_utc: str,
    tea_iterations: int,
    offline_prior_art: bool,
    custom_weights: Optional[Dict[str, float]] = None,
) -> EvaluationReport:
    """Run real quantitative engines (Mandate, Physics, Monte Carlo TEA, OpenAlex) with mock IC text."""
    mandate = check_mandate(
        stage=startup.stage,
        sector_hint=startup.sector_hint,
        text_corpus=f"{startup.name} {startup.summary}",
    )
    if not mandate.in_mandate:
        return EvaluationReport(
            startup_name=startup.name,
            stage=startup.stage,
            sector=mandate.detected_sector,
            evaluated_at_utc=now_utc,
            mode="demo",
            mandate=mandate,
            trl_estimate=2,
            science_risk="HIGH",
            engineering_risk="HIGH",
            commercial_risk="HIGH",
            verdict="OUT_OF_MANDATE",
            overall_score=0.0,
            executive_summary=f"Automatic Pass (Out of Mandate): {'; '.join(mandate.reasons)}",
        )

    physics_flags = run_physics_checks(startup.claimed_metrics)
    bom_summary = find_first_bom(startup.document_paths)
    tea_assumptions = startup.tea_assumptions or TEAAssumptions()
    if bom_summary and startup.tea_assumptions is None and tea_assumptions.mode == "unit_cost":
        tea_assumptions.bom_cost = bom_summary.total_bom_cost
    tea_result = run_tea_monte_carlo(tea_assumptions, iterations=tea_iterations)
    if bom_summary:
        tea_result.notes.insert(
            0,
            f"Verified BOM parsed from '{bom_summary.source_file}' ({bom_summary.line_items_count} line items, total {bom_summary.total_bom_cost:.2f}).",
        )
        tea_result.notes.extend(bom_summary.concentration_warnings)
    prior_art = search_prior_art(
        queries=[startup.summary[:80] or f"{startup.sector_hint} hardware"],
        founders=startup.founders,
        offline=offline_prior_art,
    )

    has_critical = any(f.severity == "CRITICAL_PHYSICS_VIOLATION" for f in physics_flags)
    tech_score = 3.5 if has_critical else 7.4
    tea_score = 7.6 if tea_result.prob_beats_incumbent >= 0.6 else 5.5

    raw_scorecard = [
        {
            "name": "Technical & Physics Feasibility",
            "score": tech_score,
            "rationale": (
                "Critical physics flag detected — requires immediate third-party lab verification."
                if has_critical
                else "Claimed specs are ambitious yet within SiC/wide-bandgap physical limits; thermal/EMI testing needed."
            ),
            "evidence_citations": ["Demo Input / First-Principles Physics Checker"],
        },
        {
            "name": "Founder-Tech-Market Fit",
            "score": 7.2,
            "rationale": "Strong technical spinout profile; verify commercial GTM/OEM sales capability early.",
            "evidence_citations": ["Founder Background & OpenAlex Check"],
        },
        {
            "name": "Techno-Economics & Green Premium",
            "score": tea_score,
            "rationale": (
                f"Monte Carlo P50 is {tea_result.p50_cost} {tea_result.unit_label} vs. incumbent "
                f"{tea_result.incumbent_benchmark} {tea_result.unit_label} "
                f"({tea_result.prob_beats_incumbent * 100:.0f}% probability of beating incumbent)."
            ),
            "evidence_citations": ["Deterministic Monte Carlo TEA Engine"],
        },
        {
            "name": "IP Moat & Competitive Landscape",
            "score": 6.5,
            "rationale": "Differentiated topology/control firmware, but incumbents (SMA, Sungrow, Delta, TI) defend aggressively.",
            "evidence_citations": ["OpenAlex Prior-Art Scan"],
        },
        {
            "name": "Capital Path & Go-To-Market",
            "score": 6.8,
            "rationale": "Strong candidate for non-dilutive clean-tech/hardware grants to bridge UL/CE certification CapEx.",
            "evidence_citations": ["Pre-Seed Hardware Capital Benchmark"],
        },
    ]
    scorecard, total_score = build_weighted_scorecard(raw_scorecard, custom_weights=custom_weights)
    verdict = "PASS" if has_critical else ("DEEP_DILIGENCE" if total_score >= 6.5 else "WATCHLIST")
    scorecard, total_score, verdict = _apply_physics_guardrails(
        scorecard, total_score, physics_flags, verdict
    )

    perspectives = [
        ICAgentPerspective(
            role="DeepTech & Engineering DD Lead",
            stance="TECHNICAL_DD",
            headline="Promising TRL 4 prototype, but full-load thermal & EMI compliance remain unproven.",
            key_points=[
                "Wide-bandgap power stage architecture reduces passive magnetic volume meaningfully.",
                "First-principles checks highlight exact verification boundaries before scaling from bench to pilot.",
            ],
            red_flags=["Lack of independent calibrated efficiency curve across 10%-100% load."],
        ),
        ICAgentPerspective(
            role="Climate, Energy & Techno-Economics Partner",
            stance="CLIMATE_MARKET",
            headline=f"Compelling path to zero Green Premium ({tea_result.prob_beats_incumbent * 100:.0f}% Monte Carlo odds at scale).",
            key_points=[
                f"P50 modeled cost ({tea_result.p50_cost} {tea_result.unit_label}) vs. incumbent ({tea_result.incumbent_benchmark} {tea_result.unit_label}).",
                "Electrification and C&I BESS adoption create durable structural tailwinds independent of carbon credits.",
            ],
            red_flags=["BOM sensitivity to semiconductor/SiC wafer supply constraints."],
        ),
        ICAgentPerspective(
            role="Bear / Devil's Advocate IC Partner",
            stance="BEAR_SKEPTIC",
            headline="Classic hardware certification + incumbent pricing squeeze could stall Seed-to-Series A.",
            key_points=[
                "Grid interconnection and UL 1741 / CE / IEC certifications routinely take 12-18 months and drain Pre-Seed cash.",
                "University Tech Transfer Office (TTO) licensing terms or royalty stacks can deter Series A co-investors.",
            ],
            red_flags=["No signed paid pilot LOI from a Tier-1 EPC or BESS integrator yet."],
        ),
    ]

    demo_competitors = [
        CompetitorEntry(
            name="Infineon Technologies",
            category="Tier-1 Incumbent",
            stage_or_scale="Public Tier-1 (€15B+ rev)",
            differentiation="Dominant SiC/IGBT module supplier with massive fab scale, but slower to customize compact microgrid topologies.",
            threat_level="HIGH",
        ),
        CompetitorEntry(
            name="SMA Solar / Sungrow",
            category="Tier-1 Incumbent",
            stage_or_scale="Public Incumbents",
            differentiation="Global utility & C&I inverter leaders with deep EPC distribution and aggressive BOM pricing.",
            threat_level="HIGH",
        ),
        CompetitorEntry(
            name="Heron Power / Next-Gen Solid-State Transformer Startups",
            category="Funded Startup",
            stage_or_scale="Seed / Series A",
            differentiation="Competing next-gen wide-bandgap solid-state power conversion architectures targeting grid/data-center bottlenecks.",
            threat_level="MEDIUM",
        ),
    ]
    demo_capital = CapitalRoadmap(
        current_trl=4,
        target_next_trl=6,
        estimated_months_to_next_round="18-24 months",
        estimated_capital_needed="€2.0M - €3.5M (to reach certified field pilot)",
        recommended_funding_mix="60% Pre-Seed/Seed Equity / 40% Non-Dilutive Grants (EIC/Horizon)",
        certifications_required=["UL 1741 / IEEE 1547", "IEC 62109 / CE Marking", "EMC / EMI Grid Compliance"],
        valley_of_death_risks=[
            "12-18 month certification lead time can exhaust Pre-Seed runway before first commercial revenue.",
            "SiC wafer / gate-driver supply allocation at low prototype volumes inflates initial unit BOM.",
        ],
        tto_ip_watchpoints="Confirm university Tech Transfer Office follows UNL Dutch Deal Terms (<2% royalty, clean exclusive IP license, no blocking sublicensing clauses).",
    )

    conf_pct, conf_label, conf_notes, tea_prov = compute_data_confidence(
        has_documents=bool(startup.document_paths),
        has_website_text=False,
        has_manual_metrics=bool(startup.claimed_metrics),
        has_manual_tea=(startup.tea_assumptions is not None or bom_summary is not None),
        has_prior_art=bool(prior_art.papers or prior_art.founders),
        is_live_gemini=False,
    )

    demo_nl_vcs = [
        vc.to_dict()
        for vc in match_dutch_vcs(
            sector=mandate.detected_sector,
            stage=startup.stage,
            include_eindhoven=True,
            max_results=6,
        )
    ]

    demo_fund_ret = simulate_fund_returns(
        suggest_deal_terms_for_startup(
            stage=startup.stage,
            trl=4,
            sector=mandate.detected_sector,
        )
    ).to_dict()

    return EvaluationReport(
        startup_name=startup.name,
        stage=startup.stage,
        sector=mandate.detected_sector,
        evaluated_at_utc=now_utc,
        mode="demo",
        mandate=mandate,
        trl_estimate=4,
        science_risk="LOW" if not has_critical else "HIGH",
        engineering_risk="MEDIUM",
        commercial_risk="MEDIUM",
        verdict=verdict,
        overall_score=total_score,
        executive_summary=(
            f"[DEMO MODE — Quantitative engines ran live] {startup.name} fits our Pre-Seed/Seed "
            f"{mandate.detected_sector} thesis with an estimated TRL 4. Monte Carlo TEA ({tea_result.iterations:,} runs) "
            f"yields a P50 cost of {tea_result.p50_cost} {tea_result.unit_label} vs. incumbent "
            f"{tea_result.incumbent_benchmark} {tea_result.unit_label} ({tea_result.prob_beats_incumbent * 100:.1f}% parity probability). "
            "Recommend technical deep dive focused on certified test curves, BOM lock-in, Dutch/EU netcongestie deployment fit, and CE/UL timeline."
        ),
        data_confidence_pct=conf_pct,
        data_confidence_label=conf_label,
        data_confidence_notes=conf_notes,
        tea_provenance=tea_prov,
        scorecard=scorecard,
        physics_flags=physics_flags,
        tea_result=tea_result,
        prior_art=prior_art,
        competitors=demo_competitors,
        capital_roadmap=demo_capital,
        dutch_vc_matches=demo_nl_vcs,
        fund_return=demo_fund_ret,
        bom_summary=bom_summary.to_dict() if bom_summary else None,
        ic_debate=perspectives,
        grant_fit=get_dutch_grant_stack(mandate.detected_sector, startup.stage),
        diligence_questions=[
            "Provide raw power-analyzer logs across 10%-100% load including auxiliary gate-drive, EMI filter, and cooling losses.",
            "What exact equity stake, upfront fee, or revenue royalty does the university Tech Transfer Office hold on the core IP?",
            "Walk through your component-level BOM at 100 units vs. 10,000 units and identify single-source semiconductor dependencies.",
            "What is your exact timeline and cash budget to achieve UL 1741 / IEC 62109 / CE grid-interconnection certification?",
            "Which 3 commercial BESS integrators or industrial customers will sign a paid field pilot within the next 9 months?",
            "How do you plan to stack non-dilutive grants (e.g., EIC / Horizon / national R&D) so Pre-Seed equity funds commercial milestones?",
        ],
    )
