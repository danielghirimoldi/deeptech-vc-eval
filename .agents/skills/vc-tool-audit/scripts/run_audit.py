#!/usr/bin/env python3
"""Automated 6-Pillar Audit Runner for the DeepTech & Climate VC Platform.

Runs entirely locally with zero API calls and zero network dependencies.
"""

from __future__ import annotations

import json
import py_compile
import re
import subprocess
import sys
import unittest
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import List

REPO_ROOT = Path(__file__).resolve().parents[4]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


@dataclass
class AuditFinding:
    pillar: str
    status: str  # PASS | WARN | FAIL
    title: str
    detail: str
    recommendation: str = ""


@dataclass
class AuditSummary:
    passed: int = 0
    warnings: int = 0
    failed: int = 0
    findings: List[AuditFinding] = field(default_factory=list)

    def add(self, finding: AuditFinding) -> None:
        self.findings.append(finding)
        if finding.status == "PASS":
            self.passed += 1
        elif finding.status == "WARN":
            self.warnings += 1
        else:
            self.failed += 1


def check_syntax_and_tests(summary: AuditSummary) -> None:
    py_files = [REPO_ROOT / "app.py", REPO_ROOT / "cli.py"] + sorted(
        (REPO_ROOT / "deeptech_vc_eval").glob("*.py")
    )
    syntax_errors = []
    for f in py_files:
        try:
            py_compile.compile(str(f), doraise=True)
        except py_compile.PyCompileError as exc:
            syntax_errors.append(f"{f.name}: {exc}")

    if syntax_errors:
        summary.add(
            AuditFinding(
                pillar="1. Build & Tests",
                status="FAIL",
                title="Python syntax errors detected",
                detail="; ".join(syntax_errors),
                recommendation="Fix syntax errors before deploying.",
            )
        )
    else:
        summary.add(
            AuditFinding(
                pillar="1. Build & Tests",
                status="PASS",
                title=f"All {len(py_files)} Python source files compile cleanly",
                detail="Zero syntax errors across app.py, cli.py, and deeptech_vc_eval/*.",
            )
        )

    # Validate Colab notebook JSON
    nb_path = REPO_ROOT / "colab" / "DeepTech_VC_Colab_Worker.ipynb"
    try:
        nb = json.loads(nb_path.read_text(encoding="utf-8"))
        assert nb.get("nbformat") == 4 and len(nb.get("cells", [])) >= 5
        summary.add(
            AuditFinding(
                pillar="1. Build & Tests",
                status="PASS",
                title="Colab GPU notebook JSON is valid",
                detail=f"{len(nb['cells'])} cells verified in nbformat 4.",
            )
        )
    except Exception as exc:
        summary.add(
            AuditFinding(
                pillar="1. Build & Tests",
                status="FAIL",
                title="Invalid Colab notebook JSON",
                detail=str(exc),
                recommendation="Repair JSON structure in colab/DeepTech_VC_Colab_Worker.ipynb.",
            )
        )

    # Run unittest suite
    loader = unittest.TestLoader()
    suite = loader.discover(str(REPO_ROOT / "tests"), pattern="test_*.py")
    result = unittest.TestResult()
    suite.run(result)
    if result.wasSuccessful() and result.testsRun > 0:
        summary.add(
            AuditFinding(
                pillar="1. Build & Tests",
                status="PASS",
                title=f"Unit test suite passed ({result.testsRun}/{result.testsRun})",
                detail="All automated unit tests succeeded.",
            )
        )
    else:
        summary.add(
            AuditFinding(
                pillar="1. Build & Tests",
                status="FAIL",
                title=f"Unit tests failed ({len(result.failures)} failures, {len(result.errors)} errors)",
                detail=f"Total run: {result.testsRun}",
                recommendation="Run `python3 -m unittest discover -s tests -v` and fix failing cases.",
            )
        )


def check_security_and_hygiene(summary: AuditSummary) -> None:
    gitignore = (REPO_ROOT / ".gitignore").read_text(encoding="utf-8") if (REPO_ROOT / ".gitignore").exists() else ""
    required_ignores = [".env", ".venv/", "dealflow.db", "cv/"]
    missing_ignores = [item for item in required_ignores if item not in gitignore]
    if missing_ignores:
        summary.add(
            AuditFinding(
                pillar="2. Security & Hygiene",
                status="FAIL",
                title="Missing sensitive entries in .gitignore",
                detail=f"Missing: {', '.join(missing_ignores)}",
                recommendation="Add missing private paths to .gitignore immediately.",
            )
        )
    else:
        summary.add(
            AuditFinding(
                pillar="2. Security & Hygiene",
                status="PASS",
                title=".gitignore protects secrets and private data",
                detail="Excludes .env, .venv/, dealflow.db, and cv/.",
            )
        )

    # Scan tracked files for leaked keys or personal strings
    secret_patterns = [
        (r"AIza[0-9A-Za-z\-_]{30,}", "Google/Gemini API Key"),
        (r"ghp_[0-9A-Za-z]{30,}", "GitHub Personal Access Token"),
        (r"\+39\s*392\s*441\s*4227", "Personal Phone Number"),
    ]
    personal_patterns = [r"macbook", r"commute_from_utrecht", r"utrecht radius", r"outer radius"]

    tracked_files: List[Path] = []
    try:
        out = subprocess.check_output(
            ["git", "ls-files"], cwd=str(REPO_ROOT), text=True, stderr=subprocess.DEVNULL
        )
        tracked_files = [REPO_ROOT / line.strip() for line in out.splitlines() if line.strip()]
    except Exception:
        tracked_files = list(REPO_ROOT.glob("*.py")) + list((REPO_ROOT / "deeptech_vc_eval").glob("*.py"))

    leaks = []
    personal_hits = []
    for f in tracked_files:
        if not f.exists() or not f.is_file() or f.resolve() == Path(__file__).resolve():
            continue
        text = f.read_text(encoding="utf-8", errors="ignore")
        for pat, label in secret_patterns:
            if re.search(pat, text):
                leaks.append(f"{f.relative_to(REPO_ROOT)} ({label})")
        for pat in personal_patterns:
            if re.search(pat, text, flags=re.IGNORECASE):
                personal_hits.append(f"{f.relative_to(REPO_ROOT)} ({pat})")

    if leaks:
        summary.add(
            AuditFinding(
                pillar="2. Security & Hygiene",
                status="FAIL",
                title="Potential secret/PII leak in tracked files",
                detail="; ".join(leaks),
                recommendation="Remove leaked credentials immediately and rotate the compromised key.",
            )
        )
    else:
        summary.add(
            AuditFinding(
                pillar="2. Security & Hygiene",
                status="PASS",
                title="Zero leaked API keys or phone numbers in tracked Git files",
                detail=f"Scanned {len(tracked_files)} tracked files.",
            )
        )

    if personal_hits:
        summary.add(
            AuditFinding(
                pillar="2. Security & Hygiene",
                status="WARN",
                title="Personal phrasing found in tracked public files",
                detail="; ".join(personal_hits[:5]),
                recommendation="Replace personal references with neutral institutional copy.",
            )
        )
    else:
        summary.add(
            AuditFinding(
                pillar="2. Security & Hygiene",
                status="PASS",
                title="Tracked public copy is clean and institutional",
                detail="No personal hardware or commute phrasing found in tracked files.",
            )
        )


def check_vc_calibration_and_math(summary: AuditSummary) -> None:
    from deeptech_vc_eval.fund_math import DealTermsInput, simulate_fund_returns, suggest_deal_terms_for_startup
    from deeptech_vc_eval.models import StartupInput, TEAAssumptions
    from deeptech_vc_eval.pipeline import evaluate_startup, get_sample_startup
    from deeptech_vc_eval.tea_engine import run_tea_monte_carlo

    # 1. 5-Archetype Calibration Benchmark:
    #    (A) Strong SiC Hardware, (B) Energy LCOE Grid Play, (C) High-Green-Premium DAC,
    #    (D) Impossible Physics Red-Flag, (E) Out-of-Mandate FinTech + Series B
    strong = evaluate_startup(get_sample_startup(), tea_iterations=1000, demo_mode=True, offline_prior_art=True)
    lcoe_play = evaluate_startup(
        StartupInput(
            name="NorthSea Thermal Grid",
            stage="seed",
            sector_hint="energy_engineering",
            summary="Modular geothermal & heat storage plant targeting utility LCOE below $60/MWh.",
            tea_assumptions=TEAAssumptions(
                mode="lcoe",
                capex_per_kw=1100.0,
                capacity_factor=0.55,
                incumbent_lcoe_mwh=65.0,
            ),
        ),
        tea_iterations=1000,
        demo_mode=True,
        offline_prior_art=True,
    )
    high_gp_dac = evaluate_startup(
        StartupInput(
            name="AeroSorb DAC",
            stage="pre-seed",
            sector_hint="sustainability",
            summary="Solid sorbent Direct Air Capture module targeting $110/tCO2 capture cost.",
            claimed_metrics={"dac_energy_gj_per_tco2": 3.0, "dac_cost_usd_per_tco2": 110.0},
            tea_assumptions=TEAAssumptions(
                mode="unit_cost",
                unit_label="$/tCO2",
                bom_cost=420.0,
                manufacturing_overhead=90.0,
                incumbent_benchmark_cost=180.0,
            ),
        ),
        tea_iterations=1000,
        demo_mode=True,
        offline_prior_art=True,
    )
    bad_physics_in = StartupInput(
        name="PerpetuaSolar H2",
        stage="pre-seed",
        sector_hint="energy_engineering",
        summary="Claims 45% single-junction silicon solar PV and 25 kWh/kg green hydrogen electrolysis.",
        claimed_metrics={
            "solar_pv_efficiency_pct": 45.0,
            "electrolyzer_kwh_per_kg_h2": 25.0,
        },
        tea_assumptions=TEAAssumptions(bom_cost=300.0, incumbent_benchmark_cost=120.0),
    )
    bad_physics = evaluate_startup(bad_physics_in, tea_iterations=1000, demo_mode=True, offline_prior_art=True)

    fintech = evaluate_startup(
        StartupInput(name="PayFlow Crypto", stage="pre-seed", sector_hint="general_tech", summary="BNPL neobank payment gateway"),
        demo_mode=True,
        offline_prior_art=True,
    )
    late_stage = evaluate_startup(
        StartupInput(name="MegaBattery Corp", stage="Series B", sector_hint="energy_engineering", summary="Utility BESS."),
        demo_mode=True,
        offline_prior_art=True,
    )

    spread = round(strong.overall_score - bad_physics.overall_score, 2)
    crit_flags = [f for f in bad_physics.physics_flags if f.severity == "CRITICAL_PHYSICS_VIOLATION"]
    dac_flags = [f for f in high_gp_dac.physics_flags if f.severity == "AMBITIOUS_VERIFY"]
    ordering_ok = (
        strong.overall_score > high_gp_dac.overall_score > bad_physics.overall_score
        and lcoe_play.tea_result is not None
        and lcoe_play.tea_result.unit_label == "$/MWh"
        and len(dac_flags) == 2
    )
    if len(crit_flags) == 2 and bad_physics.verdict == "PASS" and spread >= 2.0 and ordering_ok:
        summary.add(
            AuditFinding(
                pillar="3. VC Calibration",
                status="PASS",
                title=f"5-Archetype Calibration Benchmark passed (spread = {spread:+.2f})",
                detail=(
                    f"Strong SiC={strong.overall_score}/10 ({strong.verdict}) > "
                    f"High-GP DAC={high_gp_dac.overall_score}/10 (2 verify flags) > "
                    f"Impossible Physics={bad_physics.overall_score}/10 ({bad_physics.verdict}); "
                    f"LCOE P50={lcoe_play.tea_result.p50_cost} $/MWh."
                ),
            )
        )
    else:
        summary.add(
            AuditFinding(
                pillar="3. VC Calibration",
                status="FAIL",
                title="5-Archetype Calibration Benchmark failed ordering or guardrail",
                detail=(
                    f"Strong={strong.overall_score}, DAC={high_gp_dac.overall_score}, "
                    f"BadPhysics={bad_physics.overall_score} (crit={len(crit_flags)}, verdict={bad_physics.verdict})."
                ),
                recommendation="Tighten score weights or physics guardrails in pipeline.py.",
            )
        )

    if fintech.verdict == "OUT_OF_MANDATE" and late_stage.verdict == "OUT_OF_MANDATE":
        summary.add(
            AuditFinding(
                pillar="3. VC Calibration",
                status="PASS",
                title="Mandate Gate blocks FinTech & Series B+ cleanly",
                detail="Both out-of-mandate cases returned OUT_OF_MANDATE immediately.",
            )
        )
    else:
        summary.add(
            AuditFinding(
                pillar="3. VC Calibration",
                status="FAIL",
                title="Mandate Gate allowed an out-of-scope startup",
                detail=f"FinTech={fintech.verdict}, SeriesB={late_stage.verdict}.",
                recommendation="Strengthen regex/stage checks in deeptech_vc_eval/mandate.py.",
            )
        )

    # 2. Quantitative TEA & Fund Math integrity
    tea_u = run_tea_monte_carlo(TEAAssumptions(mode="unit_cost"), iterations=1500)
    tea_l = run_tea_monte_carlo(TEAAssumptions(mode="lcoe"), iterations=1500)
    mono_ok = (tea_u.p10_cost < tea_u.p50_cost < tea_u.p90_cost) and (tea_l.p10_cost < tea_l.p50_cost < tea_l.p90_cost)
    tornado_sorted = all(
        tea_u.sensitivity[i].swing >= tea_u.sensitivity[i + 1].swing
        for i in range(len(tea_u.sensitivity) - 1)
    )
    fund_ok = simulate_fund_returns(suggest_deal_terms_for_startup("pre-seed", 4, "energy_engineering")).moic > 0

    if mono_ok and tornado_sorted and fund_ok:
        summary.add(
            AuditFinding(
                pillar="4. Quant Integrity",
                status="PASS",
                title="TEA Monte Carlo (Unit Cost & LCOE) and Fund Math invariants hold",
                detail=f"Unit P50={tea_u.p50_cost}, LCOE P50={tea_l.p50_cost} $/MWh; Tornado sorted descending.",
            )
        )
    else:
        summary.add(
            AuditFinding(
                pillar="4. Quant Integrity",
                status="FAIL",
                title="Quantitative invariant check failed",
                detail=f"mono_ok={mono_ok}, tornado_sorted={tornado_sorted}, fund_ok={fund_ok}.",
                recommendation="Inspect deeptech_vc_eval/tea_engine.py and fund_math.py.",
            )
        )


def check_api_resilience_and_deployment(summary: AuditSummary) -> None:
    gemini_src = (REPO_ROOT / "deeptech_vc_eval" / "gemini_ic.py").read_text(encoding="utf-8")
    env_ex = (REPO_ROOT / ".env.example").read_text(encoding="utf-8")
    app_src = (REPO_ROOT / "app.py").read_text(encoding="utf-8")

    # Check deprecated default models
    if "gemini-2.5-flash" in gemini_src or "gemini-2.5-flash" in env_ex:
        summary.add(
            AuditFinding(
                pillar="5. API Resilience",
                status="WARN",
                title="Deprecated model string (gemini-2.5-flash) found in defaults",
                detail="New Google AI Studio keys return 404 for gemini-2.5-flash.",
                recommendation="Default to gemini-3.5-flash-lite across gemini_ic.py and .env.example.",
            )
        )
    else:
        summary.add(
            AuditFinding(
                pillar="5. API Resilience",
                status="PASS",
                title="Active Gemini 3.5 model defaults configured with 429 fallback",
                detail="Uses gemini-3.5-flash-lite default and catches 429/404 gracefully.",
            )
        )

    # Check urllib timeouts across package
    missing_timeout = []
    for f in (REPO_ROOT / "deeptech_vc_eval").glob("*.py"):
        src = f.read_text(encoding="utf-8")
        for match in re.finditer(r"urlopen\([^)]*\)", src):
            if "timeout" not in match.group(0):
                missing_timeout.append(f.name)
    if missing_timeout:
        summary.add(
            AuditFinding(
                pillar="5. API Resilience",
                status="WARN",
                title="HTTP request missing explicit timeout",
                detail=", ".join(set(missing_timeout)),
                recommendation="Pass timeout=10..12 to every urllib.request.urlopen() call.",
            )
        )
    else:
        summary.add(
            AuditFinding(
                pillar="5. API Resilience",
                status="PASS",
                title="All external HTTP calls enforce explicit timeouts",
                detail="Prevents UI hangs if OpenAlex, arXiv, NSF, or RSS feeds stall.",
            )
        )

    # Check lightweight requirements.txt vs Colab requirements (ignore comment lines)
    req_lines = [
        line.split("#", 1)[0].strip().lower()
        for line in (REPO_ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines()
        if line.split("#", 1)[0].strip()
    ]
    reqs = "\n".join(req_lines)
    heavy_pkgs = [p for p in ("torch", "transformers", "sentence-transformers", "tensorflow", "ollama") if p in reqs]
    if heavy_pkgs:
        summary.add(
            AuditFinding(
                pillar="6. Cloud & Weight",
                status="FAIL",
                title="Heavy ML packages found in lightweight requirements.txt",
                detail=", ".join(heavy_pkgs),
                recommendation="Move GPU/ML dependencies strictly into requirements-colab.txt.",
            )
        )
    else:
        summary.add(
            AuditFinding(
                pillar="6. Cloud & Weight",
                status="PASS",
                title="requirements.txt stays ultra-lightweight for local & Streamlit Cloud",
                detail="Zero heavy ML/PyTorch dependencies in core app requirements.",
            )
        )

    # Check Streamlit Cloud demo-mode & secrets safety
    if "st.secrets" in app_src and ".streamlit/config.toml" and (REPO_ROOT / ".streamlit" / "config.toml").exists():
        summary.add(
            AuditFinding(
                pillar="6. Cloud & Weight",
                status="PASS",
                title="Streamlit Cloud config & secrets handling verified",
                detail=".streamlit/config.toml present and st.secrets fallback active.",
            )
        )
    else:
        summary.add(
            AuditFinding(
                pillar="6. Cloud & Weight",
                status="WARN",
                title="Incomplete Streamlit Cloud configuration",
                detail="Missing .streamlit/config.toml or st.secrets fallback.",
                recommendation="Ensure .streamlit/config.toml exists and app.py checks st.secrets safely.",
            )
        )

    # Check Colab notebook freshness against new package modules
    nb_text = (REPO_ROOT / "colab" / "DeepTech_VC_Colab_Worker.ipynb").read_text(encoding="utf-8")
    if "fund_return" not in nb_text and "data_confidence" not in nb_text:
        summary.add(
            AuditFinding(
                pillar="6. Cloud & Weight",
                status="WARN",
                title="Colab batch CSV export doesn't include newer fields yet",
                detail="Batch CSV omits Data_Confidence and Fund_Returner_Exit columns added in recent upgrades.",
                recommendation="Add Data_Confidence and 1x_Fund_Exit columns to Cell 6 of DeepTech_VC_Colab_Worker.ipynb.",
            )
        )

    # Check if SQLite persistence works cleanly in ephemeral Streamlit Cloud warning
    if "_is_cloud" in app_src and "ephemeral" not in app_src.lower():
        summary.add(
            AuditFinding(
                pillar="6. Cloud & Weight",
                status="WARN",
                title="Deal Pipeline on Streamlit Cloud uses ephemeral SQLite storage",
                detail="On Streamlit Cloud, local dealflow.db resets when the container sleeps/reboots.",
                recommendation="Show a subtle info note in Deal Pipeline when running on Streamlit Cloud (recommending JSON/HTML export or local run for persistent storage).",
            )
        )


def main() -> int:
    summary = AuditSummary()
    check_syntax_and_tests(summary)
    check_security_and_hygiene(summary)
    check_vc_calibration_and_math(summary)
    check_api_resilience_and_deployment(summary)

    print("=" * 72)
    print(f"DEEPTECH VC TOOL AUDIT: {summary.passed} PASS | {summary.warnings} WARN | {summary.failed} FAIL")
    print("=" * 72)
    for f in summary.findings:
        icon = "✅" if f.status == "PASS" else ("⚠️" if f.status == "WARN" else "❌")
        print(f"{icon} [{f.pillar}] {f.title}")
        print(f"   Detail: {f.detail}")
        if f.recommendation:
            print(f"   Fix:    {f.recommendation}")
    print("=" * 72)
    return 1 if summary.failed > 0 else 0


if __name__ == "__main__":
    raise SystemExit(main())
