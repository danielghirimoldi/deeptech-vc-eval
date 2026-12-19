# ⚡ DeepTech & Climate Pre-Seed / Seed VC Platform

**Live Public Demo:** https://deeptech-vc-eval.streamlit.app/

An end-to-end Venture Capital sourcing, technical due diligence, and fund-math platform tailored specifically for **Pre-Seed & Seed** startups in **Sustainability, Electronic Engineering, Energy Engineering, and General DeepTech** (with a strict FinTech exclusion).

Standard SaaS VC templates fail on early-stage hardware, energy, and climate companies where `ARR` and `NRR` do not exist yet. This platform separates **deterministic physics, techno-economic math, and VC fund math** from **multimodal LLM reasoning**, providing transparent **Data Confidence** scoring and adversarial Investment Committee critiques.

---

## Key Capabilities

| Module | What It Does | Data Source |
| :--- | :--- | :--- |
| **🔍 Startup Discovery** | Sources Pre-Seed/Seed DeepTech deals and auto-filters out FinTech via the Mandate Gate. | EU CORDIS / Horizon Europe, US NSF SBIR/STTR (`api.nsf.gov`), Live RSS Feeds, Gemini Search |
| **⚛️ First-Principles Physics Checks** | Deterministic thermodynamic & engineering sanity checks (Shockley-Queisser PV, Betz wind, Carnot thermal, battery Wh/kg & RTE, green H2 electrolysis kWh/kg, SiC/GaN power electronics, DAC energy/cost). | Pure Python deterministic rules |
| **📈 Monte Carlo TEA & Green Premium** | 5,000–50,000 iteration Monte Carlo simulations + Sensitivity Tornado charts for **Unit-Cost / Wright's Law BOM** and **Energy LCOE (`$/MWh`)**, labeled with explicit `Verified` vs. `Estimated` provenance. | Deterministic Python / NumPy |
| **📚 Prior Art & Pedigree** | Checks competing scientific literature and founder h-index / citation profiles. | Live OpenAlex + arXiv APIs (100% free) |
| **🏢 Competitors & Valley-of-Death Audit** | Maps funded competitors + Tier-1 incumbents; audits TRL jump cost, UL/CE/IEC/grid certifications, non-dilutive grant mix, and University TTO IP traps. | Gemini Cloud Multimodal API + live website scraping |
| **⚔️ Adversarial IC Committee** | Runs 3 distinct partner critiques (Tech DD Lead, Climate/Market Partner, Bear Skeptic) → calibrated weighted scorecard, Science/Engineering/Commercial risks, and Top 10 founder questions. | Gemini API (`google-genai`) |
| **💰 Fund Math & Deal Terms** | Models SAFE/priced entry ownership, DeepTech multi-round dilution, non-dilutive grant dilution savings, MOIC, and **Fund-Returner** exit thresholds. | Deterministic Python |
| **📊 Deal Pipeline & Re-Scoring** | Local SQLite deal tracker (`dealflow.db`), side-by-side comparison, custom fund thesis weights, **Post-Founder-Call Re-Scoring**, and print-ready **Boardroom HTML/PDF IC Memos**. | SQLite + HTML/CSS print templates |
| **☁️ Google Colab GPU Worker** | Companion notebook (`colab/DeepTech_VC_Colab_Worker.ipynb`) for heavy batch deck screening & GPU semantic prior-art reranking. | Google Colab (T4/L4/A100 GPU) |

---

## Architecture (Zero-Stress Local + Cloud Split)

* **Control Plane (`app.py` / `cli.py`):** Ultra-lightweight Python/Streamlit UI (~100 MB RAM; runs silently on a 16GB fanless laptop).
* **Core Engine (`deeptech_vc_eval/`):** Clean, UI-agnostic Python package (`mandate`, `physics_checks`, `tea_engine`, `prior_art`, `discovery`, `gemini_ic`, `fund_math`, `storage`, `thesis`, `report`).
* **Heavy Compute Offload (`colab/`):** Same Python package imported inside Google Colab for GPU embeddings and 50,000-iteration batch screening.

---

## Quick Start (Local)

```bash
chmod +x setup.sh
./setup.sh
source .venv/bin/activate
streamlit run app.py
```

* Works immediately in **Demo Mode** with zero API key (running live Physics Checks, Monte Carlo TEA, NSF/EU Discovery, OpenAlex/arXiv, and Fund Math).
* For live multimodal PDF/pitch-deck analysis, paste a free **Google AI Studio API key** (`https://aistudio.google.com/apikey`) in the sidebar and click **Save Key Locally**.

---

## Deploy Free on Streamlit Community Cloud (2 Minutes)

1. Push this repository to **GitHub** (`.env`, `.venv/`, and `dealflow.db` are automatically excluded by `.gitignore`).
2. Go to [share.streamlit.io](https://share.streamlit.io/), sign in with GitHub, and click **New app**.
3. Select this repository, branch `main`, and main file path **`app.py`**.
4. Click **Deploy** — visitors can immediately test the full platform in **Demo Mode** (or paste their own Gemini API key in the sidebar).

*(Optional: Add `GEMINI_API_KEY = "AIza..."` under **App Settings → Secrets** if you want your own hosted demo to run live Gemini evaluations automatically—note that public visitors would then use your API quota.)*

---

## Tests

```bash
python3 -m unittest discover -s tests -v
```

---

*Designed and directed by Daniel Ghirimoldi with AI-assisted engineering via Google Antigravity.*
