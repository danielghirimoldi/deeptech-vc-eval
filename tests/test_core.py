"""Automated unit tests for the DeepTech & Climate VC Evaluation Engine."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from deeptech_vc_eval.bom_parser import parse_bom_csv
from deeptech_vc_eval.discovery import (
    get_demo_discovered_startups,
    parse_cordis_json,
    parse_rss_xml,
    parse_sbir_awards,
)
from deeptech_vc_eval.emails import generate_founder_emails
from deeptech_vc_eval.fund_math import DealTermsInput, simulate_fund_returns
from deeptech_vc_eval.gemini_ic import build_weighted_scorecard
from deeptech_vc_eval.mandate import check_mandate
from deeptech_vc_eval.models import StartupInput, TEAAssumptions
from deeptech_vc_eval.nl_ecosystem import get_dutch_grant_stack, match_dutch_vcs
from deeptech_vc_eval.physics_checks import run_physics_checks
from deeptech_vc_eval.pipeline import compute_data_confidence, evaluate_startup, get_sample_startup
from deeptech_vc_eval.prior_art import parse_arxiv_xml, parse_openalex_works
from deeptech_vc_eval.report import render_html_memo, render_json_memo, render_markdown_memo
from deeptech_vc_eval.storage import delete_deal, get_deal_record, list_deals, save_deal, update_deal_status
from deeptech_vc_eval.tea_engine import run_tea_monte_carlo
from deeptech_vc_eval.thesis import FundThesisConfig, load_fund_thesis, save_fund_thesis


class TestMandateGate(unittest.TestCase):
    def test_accepts_preseed_energy_engineering(self) -> None:
        res = check_mandate(
            stage="Pre-Seed",
            sector_hint="energy_engineering",
            text_corpus="Solid-state battery storage and grid-forming inverter for microgrids.",
        )
        self.assertTrue(res.in_mandate)
        self.assertFalse(res.fintech_excluded)
        self.assertEqual(res.detected_sector, "energy_engineering")

    def test_rejects_fintech_hard_exclusion(self) -> None:
        res = check_mandate(
            stage="seed",
            sector_hint="general_tech",
            text_corpus="AI-powered neobank and BNPL payment gateway for SMEs.",
        )
        self.assertFalse(res.in_mandate)
        self.assertTrue(res.fintech_excluded)
        self.assertEqual(res.detected_sector, "fintech")

    def test_rejects_series_b_stage(self) -> None:
        res = check_mandate(
            stage="Series B",
            sector_hint="sustainability",
            text_corpus="Direct air capture sorbent module.",
        )
        self.assertFalse(res.in_mandate)
        self.assertFalse(res.stage_match)


class TestPhysicsChecks(unittest.TestCase):
    def test_flags_impossible_physics(self) -> None:
        flags = run_physics_checks(
            {
                "solar_pv_efficiency_pct": 38.0,  # > 33.7% Shockley-Queisser
                "wind_cp_pct": 65.0,  # > 59.3% Betz limit
                "electrolyzer_kwh_per_kg_h2": 28.0,  # < 33.3 kWh/kg LHV min
                "heat_engine_eff_pct": 60.0,
                "heat_engine_t_hot_k": 500.0,
                "heat_engine_t_cold_k": 300.0,  # Carnot = 40%
            }
        )
        severities = [f.severity for f in flags]
        self.assertEqual(len(flags), 4)
        self.assertTrue(all(s == "CRITICAL_PHYSICS_VIOLATION" for s in severities))

    def test_plausible_and_ambitious_checks(self) -> None:
        flags = run_physics_checks(
            {
                "battery_energy_density_wh_kg": 420.0,  # Ambitious solid-state
                "power_electronics_eff_pct": 99.1,  # Ambitious SiC
            }
        )
        self.assertEqual(len(flags), 2)
        self.assertTrue(all(f.severity == "AMBITIOUS_VERIFY" for f in flags))


class TestTEAEngine(unittest.TestCase):
    def test_unit_cost_monte_carlo(self) -> None:
        assumptions = TEAAssumptions(
            mode="unit_cost",
            unit_label="$/kW",
            bom_cost=100.0,
            manufacturing_overhead=25.0,
            yield_rate=0.90,
            incumbent_benchmark_cost=150.0,
            learning_rate=0.15,
            doublings_to_scale=3.0,
        )
        res = run_tea_monte_carlo(assumptions, iterations=2000, seed=7)
        self.assertEqual(res.mode, "unit_cost")
        self.assertLess(res.p10_cost, res.p50_cost)
        self.assertLess(res.p50_cost, res.p90_cost)
        self.assertGreater(res.prob_beats_incumbent, 0.80)
        self.assertEqual(len(res.sensitivity), 4)

    def test_lcoe_monte_carlo(self) -> None:
        assumptions = TEAAssumptions(
            mode="lcoe",
            capex_per_kw=1200.0,
            fixed_opex_per_kw_yr=25.0,
            variable_opex_per_mwh=3.0,
            capacity_factor=0.38,
            lifetime_years=25,
            wacc=0.07,
            incumbent_lcoe_mwh=65.0,
        )
        res = run_tea_monte_carlo(assumptions, iterations=2000, seed=11)
        self.assertEqual(res.unit_label, "$/MWh")
        self.assertLess(res.p10_cost, res.p90_cost)
        self.assertGreater(res.p50_cost, 15.0)
        self.assertLess(res.p50_cost, 100.0)


class TestPriorArtAndReporting(unittest.TestCase):
    def test_parse_openalex_works(self) -> None:
        payload = {
            "results": [
                {
                    "display_name": "High-Efficiency SiC Bidirectional Inverter",
                    "publication_year": 2024,
                    "cited_by_count": 42,
                    "doi": "https://doi.org/10.1109/test.2024",
                    "primary_location": {"source": {"display_name": "IEEE Trans. Power Electron."}},
                    "authorships": [{"author": {"display_name": "Elena Rossi"}}],
                }
            ]
        }
        papers = parse_openalex_works(payload)
        self.assertEqual(len(papers), 1)
        self.assertEqual(papers[0].cited_by_count, 42)
        self.assertEqual(papers[0].authors, ["Elena Rossi"])

    def test_weighted_scorecard_totals(self) -> None:
        dims, total = build_weighted_scorecard(
            [
                {"name": "Technical & Physics Feasibility", "score": 8.0, "rationale": "Solid"},
                {"name": "Founder-Tech-Market Fit", "score": 8.0, "rationale": "Strong"},
                {"name": "Techno-Economics & Green Premium", "score": 6.0, "rationale": "Fair"},
                {"name": "IP Moat & Competitive Landscape", "score": 7.0, "rationale": "Good"},
                {"name": "Capital Path & Go-To-Market", "score": 6.0, "rationale": "Grant fit"},
            ]
        )
        self.assertEqual(len(dims), 5)
        # 8*0.25 + 8*0.25 + 6*0.20 + 7*0.15 + 6*0.15 = 2.0 + 2.0 + 1.2 + 1.05 + 0.9 = 7.15
        self.assertAlmostEqual(total, 7.15, places=2)

    def test_demo_pipeline_and_colab_notebook_valid(self) -> None:
        report = evaluate_startup(
            get_sample_startup(),
            tea_iterations=1500,
            demo_mode=True,
            offline_prior_art=True,
        )
        self.assertTrue(report.mandate.in_mandate)
        self.assertGreater(report.overall_score, 6.0)
        md = render_markdown_memo(report)
        self.assertIn("Investment Committee Memo: VoltGrid SiC Systems", md)
        parsed = json.loads(render_json_memo(report))
        self.assertEqual(parsed["startup_name"], "VoltGrid SiC Systems")

        # Test FinTech rejection end-to-end
        fintech = StartupInput(
            name="QuickPay Crypto",
            stage="pre-seed",
            sector_hint="fintech",
            summary="Neobank and crypto payment gateway.",
        )
        ft_report = evaluate_startup(fintech, demo_mode=True, offline_prior_art=True)
        self.assertEqual(ft_report.verdict, "OUT_OF_MANDATE")

        # Verify Colab notebook JSON structure
        nb_path = Path(__file__).resolve().parents[1] / "colab" / "DeepTech_VC_Colab_Worker.ipynb"
        nb = json.loads(nb_path.read_text(encoding="utf-8"))
        self.assertEqual(nb["nbformat"], 4)
        self.assertGreaterEqual(len(nb["cells"]), 6)


class TestDiscoveryEngine(unittest.TestCase):
    def test_demo_discovered_startups_are_in_mandate(self) -> None:
        items = get_demo_discovered_startups()
        self.assertGreaterEqual(len(items), 4)
        self.assertTrue(all(i.in_mandate and not i.fintech_excluded for i in items))

    def test_rss_parser_keeps_deeptech_and_excludes_fintech(self) -> None:
        sample_rss = b"""<?xml version="1.0" encoding="UTF-8"?>
        <rss version="2.0"><channel>
          <item>
            <title>SolarGridX raises 2M pre-seed for SiC power electronics inverter</title>
            <description>Pre-seed energy engineering hardware startup for microgrids.</description>
            <link>https://example.com/solargridx</link>
          </item>
          <item>
            <title>CryptoPayBank raises 3M seed for BNPL neobank payment gateway</title>
            <description>Fintech payments platform for consumers.</description>
            <link>https://example.com/cryptopay</link>
          </item>
        </channel></rss>"""
        parsed = parse_rss_xml(sample_rss, source_name="TestFeed")
        self.assertEqual(len(parsed), 1)
        self.assertEqual(parsed[0].name, "SolarGridX")
        self.assertFalse(parsed[0].fintech_excluded)


class TestInstitutionalUpgrades(unittest.TestCase):
    def test_competitors_capital_roadmap_and_html_memo(self) -> None:
        report = evaluate_startup(
            get_sample_startup(),
            tea_iterations=1000,
            demo_mode=True,
            offline_prior_art=True,
        )
        self.assertGreaterEqual(len(report.competitors), 2)
        self.assertIsNotNone(report.capital_roadmap)
        html_out = render_html_memo(report)
        self.assertIn("<!DOCTYPE html>", html_out)
        self.assertIn("Competitive Landscape", html_out)
        self.assertIn("Hardware Valley-of-Death", html_out)

    def test_sqlite_deal_pipeline_crud(self) -> None:
        report = evaluate_startup(
            get_sample_startup(),
            tea_iterations=500,
            demo_mode=True,
            offline_prior_art=True,
        )
        with tempfile.TemporaryDirectory() as tmpdir:
            db = Path(tmpdir) / "test_dealflow.db"
            deal_id = save_deal(report, db_path=db)
            self.assertGreater(deal_id, 0)

            deals = list_deals(db_path=db)
            self.assertEqual(len(deals), 1)
            self.assertEqual(deals[0]["startup_name"], "VoltGrid SiC Systems")

            update_deal_status(deal_id, "Deep DD", "Strong founder call", db_path=db)
            rec = get_deal_record(deal_id, db_path=db)
            self.assertIsNotNone(rec)
            self.assertEqual(rec["pipeline_status"], "Deep DD")
            self.assertEqual(rec["partner_notes"], "Strong founder call")
            self.assertEqual(rec["report_dict"]["startup_name"], "VoltGrid SiC Systems")

            delete_deal(deal_id, db_path=db)
            self.assertEqual(len(list_deals(db_path=db)), 0)

    def test_sbir_parser_arxiv_parser_and_data_confidence(self) -> None:
        sbir_payload = [
            {
                "firm": "IonFlux Storage Labs",
                "award_title": "High-Rate Solid-State Electrolyte Membrane for Grid BESS",
                "abstract": "Developing ceramic solid-state battery separators for low-cost grid energy storage.",
                "agency": "DOE",
                "phase": "Phase I",
                "award_amount": 250000,
                "award_year": 2026,
                "city": "Boston",
                "state": "MA",
                "pi_name": "Dr. Alex Chen",
                "company_url": "https://ionflux.example.com",
            }
        ]
        sbir_items = parse_sbir_awards(sbir_payload)
        self.assertEqual(len(sbir_items), 1)
        self.assertEqual(sbir_items[0].name, "IonFlux Storage Labs")
        self.assertEqual(sbir_items[0].stage, "pre-seed")
        self.assertEqual(sbir_items[0].founders, ["Dr. Alex Chen"])

        arxiv_xml = b"""<?xml version="1.0" encoding="UTF-8"?>
        <feed xmlns="http://www.w3.org/2005/Atom">
          <entry>
            <id>http://arxiv.org/abs/2601.12345v1</id>
            <published>2026-01-15T00:00:00Z</published>
            <title>Low-Loss 1500V SiC Inverter Topology</title>
            <author><name>Elena Rossi</name></author>
          </entry>
        </feed>"""
        papers = parse_arxiv_xml(arxiv_xml)
        self.assertEqual(len(papers), 1)
        self.assertEqual(papers[0].year, 2026)
        self.assertEqual(papers[0].venue, "arXiv Preprint")

        pct, label, _, prov = compute_data_confidence(
            has_documents=True,
            has_website_text=True,
            has_manual_metrics=True,
            has_manual_tea=False,
            has_prior_art=True,
            is_live_gemini=True,
        )
        self.assertGreaterEqual(pct, 90)
        self.assertEqual(label, "HIGH")
        self.assertEqual(prov, "VERIFIED_USER_OR_DOC")

    def test_cordis_parser_and_custom_fund_thesis(self) -> None:
        cordis_payload = {
            "payload": {
                "hits": {
                    "hit": [
                        {
                            "project": {
                                "id": "101123456",
                                "acronym": "SOLARCELL-EU",
                                "title": "Tandem Perovskite-Silicon Photovoltaic Manufacturing",
                                "objective": "Scaling high-efficiency solar PV modules in Europe.",
                                "frameworkProgramme": "HORIZON",
                                "ecMaxContribution": 2500000,
                                "startDate": "2025-05-01",
                            }
                        }
                    ]
                }
            }
        }
        eu_items = parse_cordis_json(cordis_payload)
        self.assertEqual(len(eu_items), 1)
        self.assertEqual(eu_items[0].name, "SOLARCELL-EU")
        self.assertIn("cordis.europa.eu/project/id/101123456", eu_items[0].source_url)

        with tempfile.TemporaryDirectory() as tmpdir:
            cfg_path = Path(tmpdir) / "thesis.json"
            cfg = FundThesisConfig(
                fund_name="EuroDeepTech Ventures",
                target_check_size="€500K",
                target_geography="EU",
                weights={
                    "Technical & Physics Feasibility": 0.40,
                    "Founder-Tech-Market Fit": 0.20,
                    "Techno-Economics & Green Premium": 0.20,
                    "IP Moat & Competitive Landscape": 0.10,
                    "Capital Path & Go-To-Market": 0.10,
                },
            )
            save_fund_thesis(cfg, path=cfg_path)
            loaded = load_fund_thesis(path=cfg_path)
            self.assertEqual(loaded.fund_name, "EuroDeepTech Ventures")
            self.assertAlmostEqual(sum(loaded.normalized_weights().values()), 1.0, places=3)

            _, score = build_weighted_scorecard(
                [
                    {"name": "Technical & Physics Feasibility", "score": 10.0},
                    {"name": "Founder-Tech-Market Fit", "score": 5.0},
                    {"name": "Techno-Economics & Green Premium", "score": 5.0},
                    {"name": "IP Moat & Competitive Landscape", "score": 5.0},
                    {"name": "Capital Path & Go-To-Market", "score": 5.0},
                ],
                custom_weights=loaded.normalized_weights(),
            )
            # 10*0.4 + 5*0.6 = 7.0
            self.assertAlmostEqual(score, 7.0, places=2)

    def test_fund_return_math_and_grant_dilution_offset(self) -> None:
        res = simulate_fund_returns(
            DealTermsInput(
                fund_size_m=50.0,
                check_size_k=500.0,
                post_money_cap_m=5.0,  # 10% entry ownership
                future_dilution_pct=60.0,
                grant_dilution_offset_pct=10.0,  # effective dilution = 50% -> 5% exit ownership
                target_exit_m=300.0,
                currency="€",
            )
        )
        self.assertAlmostEqual(res.initial_ownership_pct, 10.0, places=2)
        self.assertAlmostEqual(res.exit_ownership_pct, 5.0, places=2)
        self.assertAlmostEqual(res.exit_proceeds_m, 15.0, places=2)
        self.assertAlmostEqual(res.moic, 30.0, places=2)
        self.assertAlmostEqual(res.fund_returned_pct, 30.0, places=1)
        # At 5% exit ownership, returning €50M fund requires €1,000M exit
        self.assertAlmostEqual(res.exit_needed_for_fund_returner_m, 1000.0, places=1)
        self.assertEqual(len(res.scenarios), 5)

    def test_dutch_vc_matcher_and_grant_stack(self) -> None:
        vcs_randstad_only = match_dutch_vcs(
            sector="energy_engineering",
            stage="pre-seed",
            include_eindhoven=False,
        )
        self.assertGreaterEqual(len(vcs_randstad_only), 4)
        self.assertFalse(any(v.name == "DeepTechXL" for v in vcs_randstad_only))
        self.assertTrue(any(v.city == "Utrecht" for v in vcs_randstad_only))

        grants = get_dutch_grant_stack("energy_engineering", "pre-seed")
        joined = " ".join(grants)
        self.assertIn("WBSO", joined)
        self.assertIn("NWO Take-off", joined)
        self.assertIn("ROM Utrecht", joined)

    def test_bom_csv_parser_and_founder_emails(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            bom_path = Path(tmpdir) / "inverter_bom.csv"
            bom_path.write_text(
                "Component,Qty,Unit Cost,Supplier\n"
                "SiC MOSFET Module,2,45.00,Infineon\n"
                "Gate Driver IC,2,8.50,TI\n"
                "Aluminum Enclosure,1,18.00,LocalCNC\n",
                encoding="utf-8",
            )
            parsed = parse_bom_csv(str(bom_path))
            self.assertIsNotNone(parsed)
            # 2*45 + 2*8.5 + 1*18 = 90 + 17 + 18 = 125.0
            self.assertAlmostEqual(parsed.total_bom_cost, 125.0, places=2)
            self.assertEqual(parsed.top_drivers[0].name, "SiC MOSFET Module")
            self.assertTrue(len(parsed.concentration_warnings) >= 1)

            rep = evaluate_startup(
                StartupInput(
                    name="SiC TestCo",
                    stage="pre-seed",
                    sector_hint="electronic_engineering",
                    summary="Compact SiC inverter.",
                    document_paths=[str(bom_path)],
                ),
                tea_iterations=500,
                demo_mode=True,
                offline_prior_art=True,
            )
            self.assertIsNotNone(rep.bom_summary)
            self.assertEqual(rep.tea_provenance, "VERIFIED_USER_OR_DOC")

            emails = generate_founder_emails(rep, fund_name="Test DeepTech VC")
            self.assertIn("SiC TestCo", emails["cold_outreach"])
            self.assertIn("SiC TestCo", emails["data_room_request"])
            self.assertIn("SiC TestCo", emails["constructive_pass"])


if __name__ == "__main__":
    unittest.main()
