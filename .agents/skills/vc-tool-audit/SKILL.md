---
name: vc-tool-audit
description: >-
  Audits the DeepTech & Climate Pre-Seed/Seed VC Evaluation Platform across
  code health, security/secrets hygiene, VC analytical rigor and score
  calibration, quantitative physics/TEA/fund-math integrity, free-tier API
  resilience, and Streamlit Cloud deployment readiness. Use this skill whenever
  the user asks to audit, review, stress-test, calibrate, or suggest fixes and
  improvements for the VC tool.
---

# DeepTech VC Tool Audit Skill

Run a structured 6-pillar audit of the `deeptech-vc-eval` platform to surface
bugs, security/privacy leaks, scoring/calibration weaknesses, free-tier API
risks, and high-ROI VC product improvements.

## Audit Workflow

### Step 1: Run the Automated 6-Pillar Audit Script
Execute the bundled deterministic audit script from the repository root:

```bash
python3 .agents/skills/vc-tool-audit/scripts/run_audit.py
```

Review the JSON/summary output across all 6 checks:
1. **Build, Syntax & Unit Tests** (`py_compile`, notebook JSON validity, `unittest`).
2. **Security, Secrets & Public-Repo Hygiene** (leaked `AIza`/`ghp_` tokens, `.gitignore` coverage for `.env`/`cv/`/`dealflow.db`, accidental personal phrasing).
3. **VC Mandate & Score Calibration Stress Test** (strong Pre-Seed hardware vs. impossible-physics claim vs. FinTech exclusion vs. Series B stage rejection, verifying score spread and verdict guardrails).
4. **Quantitative Engine Sanity** (Monte Carlo `P10 < P50 < P90`, Tornado sensitivity sorting, Fund Math edge cases, Data Confidence separation).
5. **Free-Tier API & Model Resilience** (checks for deprecated model IDs, missing timeouts on `urllib`, and `429` fallback coverage).
6. **Lightweight Deployment & Streamlit Cloud Readiness** (ensures heavy ML packages like `torch`/`sentence-transformers` stay strictly in `requirements-colab.txt`, never `requirements.txt`).

### Step 2: Inspect Code & UX Qualitative Gaps
After the script finishes, inspect any `WARN` or `FAIL` checks directly in the
relevant source files (`app.py`, `deeptech_vc_eval/*.py`, `README.md`), plus
evaluate 3 qualitative VC-Partner dimensions:
* **Investment Judgment Depth:** Are prompts forcing citations, exposing missing data, and avoiding generic praise?
* **Workflow Friction:** Are there redundant clicks, Streamlit module-cache pitfalls, or broken state handoffs between Discovery → Evaluate → Fund Math → Pipeline → Memo?
* **Data Provenance Honesty:** Is estimated vs. verified data clearly labeled everywhere?

### Step 3: Present a Prioritized Audit Report
Deliver a concise, actionable report grouped strictly by priority:
* **P0 — Critical Fixes (Bugs, Security, Broken Flows):** Must fix before pushing or sharing.
* **P1 — VC Accuracy & Calibration Improvements:** Changes that directly raise real-world investor usefulness.
* **P2 — UX, Performance & Portfolio Polish:** Nice-to-have refinements that keep the app lightweight and `$0`.

For every item, include: **File/Location**, **Why It Matters**, and the **Exact Fix**—then ask the user which items they want applied immediately.
