"""Lightweight Streamlit Web UI for the DeepTech & Climate VC Evaluation Platform.

Designed for ultra-lightweight local or cloud deployment:
  - Runs at ~80-130 MB RAM (zero local LLMs, zero local PyTorch overhead).
  - Multimodal PDF/datasheet/chart reading runs in the cloud via Gemini API.
  - Heavy batch / GPU embedding workloads offload cleanly to the companion Colab notebook.

Run locally:
    streamlit run app.py
"""

from __future__ import annotations

import json
import os
import tempfile
import urllib.parse
from pathlib import Path
from typing import Dict, List, Optional

import streamlit as st

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:
    pass

try:
    import plotly.graph_objects as go

    HAS_PLOTLY = True
except ImportError:
    HAS_PLOTLY = False

from deeptech_vc_eval.discovery import (
    DEFAULT_RSS_FEEDS,
    NL_UNIVERSITY_HUBS,
    DiscoveredStartup,
    discover_eu_horizon_grants,
    discover_nl_deeptech_radar,
    discover_sbir_grant_winners,
    discover_startups_with_gemini,
    get_demo_discovered_startups,
    scan_rss_feeds,
)
from deeptech_vc_eval.emails import generate_founder_emails
from deeptech_vc_eval.fund_math import DealTermsInput, simulate_fund_returns, suggest_deal_terms_for_startup
from deeptech_vc_eval.models import EvaluationReport, StartupInput, TEAAssumptions
from deeptech_vc_eval.pipeline import evaluate_startup, get_sample_startup
from deeptech_vc_eval.report import render_html_memo, render_json_memo, render_markdown_memo
from deeptech_vc_eval.storage import (
    PIPELINE_STATUSES,
    delete_deal,
    get_deal_record,
    list_deals,
    save_deal,
    update_deal_report,
    update_deal_status,
)
from deeptech_vc_eval.thesis import (
    DEFAULT_WEIGHTS,
    FundThesisConfig,
    load_fund_thesis,
    save_fund_thesis,
)

st.set_page_config(
    page_title="DeepTech & Climate VC Evaluator",
    page_icon="⚡",
    layout="wide",
    initial_sidebar_state="expanded",
)

# Subtle dark-friendly VC dashboard polish
st.markdown(
    """
    <style>
      .verdict-card {
        padding: 1rem 1.25rem;
        border-radius: 0.75rem;
        border: 1px solid rgba(128,128,128,0.25);
        margin-bottom: 1rem;
      }
      .badge {
        display: inline-block;
        padding: 0.2rem 0.6rem;
        border-radius: 999px;
        font-weight: 600;
        font-size: 0.85rem;
        margin-right: 0.4rem;
      }
      .badge-green { background: rgba(16,185,129,0.18); color: #10b981; }
      .badge-amber { background: rgba(245,158,11,0.18); color: #f59e0b; }
      .badge-red { background: rgba(239,68,68,0.18); color: #ef4444; }
      .badge-blue { background: rgba(59,130,246,0.18); color: #3b82f6; }
    </style>
    """,
    unsafe_allow_html=True,
)


def _risk_badge(label: str, level: str) -> str:
    lvl = level.upper()
    cls = "badge-green" if lvl == "LOW" else ("badge-amber" if lvl == "MEDIUM" else "badge-red")
    return f'<span class="badge {cls}">{label}: {lvl}</span>'


def _verdict_badge(verdict: str) -> str:
    v = verdict.upper()
    if v in {"STRONG_INVEST", "DEEP_DILIGENCE"}:
        cls = "badge-green"
    elif v == "WATCHLIST":
        cls = "badge-amber"
    else:
        cls = "badge-red"
    return f'<span class="badge {cls}">VERDICT: {v}</span>'


def _render_scorecard_chart(report: EvaluationReport) -> None:
    if not report.scorecard:
        return
    names = [d.name for d in report.scorecard]
    scores = [d.score for d in report.scorecard]
    if HAS_PLOTLY:
        fig = go.Figure(
            go.Bar(
                x=scores,
                y=names,
                orientation="h",
                text=[f"{s:.1f}/10 ({int(d.weight*100)}%)" for s, d in zip(scores, report.scorecard)],
                textposition="outside",
                marker_color=[
                    "#10b981" if s >= 7.0 else ("#f59e0b" if s >= 5.5 else "#ef4444")
                    for s in scores
                ],
            )
        )
        fig.update_layout(
            xaxis=dict(range=[0, 11], title="Score (1-10)"),
            yaxis=dict(autorange="reversed"),
            height=300,
            margin=dict(l=10, r=40, t=10, b=30),
        )
        st.plotly_chart(fig, use_container_width=True)
    else:
        for d in report.scorecard:
            st.progress(min(1.0, d.score / 10.0), text=f"{d.name} ({int(d.weight*100)}%): {d.score:.1f}/10")


def _render_tea_charts(report: EvaluationReport) -> None:
    tea = report.tea_result
    if not tea:
        return
    col_a, col_b = st.columns(2)
    with col_a:
        st.subheader("Monte Carlo Cost Distribution")
        if HAS_PLOTLY and tea.sample_distribution:
            fig = go.Figure()
            fig.add_trace(
                go.Histogram(
                    x=tea.sample_distribution,
                    nbinsx=28,
                    name="Simulated Cost",
                    marker_color="#3b82f6",
                    opacity=0.8,
                )
            )
            fig.add_vline(
                x=tea.incumbent_benchmark,
                line_dash="dash",
                line_color="#ef4444",
                annotation_text=f"Incumbent ({tea.incumbent_benchmark})",
            )
            fig.add_vline(
                x=tea.p50_cost,
                line_dash="solid",
                line_color="#10b981",
                annotation_text=f"P50 ({tea.p50_cost})",
            )
            fig.update_layout(
                xaxis_title=f"Projected Cost ({tea.unit_label})",
                yaxis_title="Frequency",
                height=320,
                margin=dict(l=10, r=20, t=25, b=30),
            )
            st.plotly_chart(fig, use_container_width=True)
        else:
            st.write(f"P10: {tea.p10_cost} | P50: {tea.p50_cost} | P90: {tea.p90_cost} {tea.unit_label}")

    with col_b:
        st.subheader("Sensitivity Tornado (Top Cost Drivers)")
        if HAS_PLOTLY and tea.sensitivity:
            params = [s.parameter for s in tea.sensitivity]
            lows = [s.low_case_cost - tea.base_cost for s in tea.sensitivity]
            highs = [s.high_case_cost - tea.base_cost for s in tea.sensitivity]
            fig_t = go.Figure()
            fig_t.add_trace(
                go.Bar(
                    y=params,
                    x=lows,
                    base=tea.base_cost,
                    orientation="h",
                    name="Favorable Case",
                    marker_color="#10b981",
                )
            )
            fig_t.add_trace(
                go.Bar(
                    y=params,
                    x=highs,
                    base=tea.base_cost,
                    orientation="h",
                    name="Adverse Case",
                    marker_color="#ef4444",
                )
            )
            fig_t.update_layout(
                barmode="overlay",
                xaxis_title=f"Cost Impact ({tea.unit_label})",
                yaxis=dict(autorange="reversed"),
                height=320,
                margin=dict(l=10, r=20, t=25, b=30),
            )
            st.plotly_chart(fig_t, use_container_width=True)
        else:
            for s in tea.sensitivity:
                st.write(f"- **{s.parameter}**: {s.low_case_cost} – {s.high_case_cost} {tea.unit_label} (swing {s.swing})")


@st.cache_data(ttl=600, show_spinner=False)
def _list_available_gemini_models(key: str) -> List[str]:
    """Query Google AI Studio for active Gemini models available to this API key."""
    fallback = ["gemini-3.5-flash-lite", "gemini-3.1-pro", "gemini-2.5-pro"]
    if not key:
        return fallback
    try:
        from google import genai  # type: ignore

        client = genai.Client(api_key=key)
        found: List[str] = []
        skip_tokens = ("embedding", "imagen", "veo", "tts", "aqa", "bison", "gecko", "learnlm")
        for m in client.models.list():
            raw_name = getattr(m, "name", "") or ""
            short = raw_name.replace("models/", "").strip()
            if not short.startswith("gemini-"):
                continue
            if any(tok in short.lower() for tok in skip_tokens):
                continue
            actions = getattr(m, "supported_actions", None) or []
            if actions and "generateContent" not in actions:
                continue
            if short not in found:
                found.append(short)
        if not found:
            return fallback
        # Put gemini-3.5-flash-lite first if present, otherwise sort newest first
        found.sort(reverse=True)
        if "gemini-3.5-flash-lite" in found:
            found.remove("gemini-3.5-flash-lite")
            found.insert(0, "gemini-3.5-flash-lite")
        return found
    except Exception:
        return fallback


def _save_key_to_dotenv(key: str) -> None:
    """Persist GEMINI_API_KEY to local .env so the user never has to re-enter it."""
    env_path = Path(__file__).resolve().parent / ".env"
    lines: List[str] = []
    if env_path.exists():
        lines = env_path.read_text(encoding="utf-8").splitlines()
    updated = False
    new_lines: List[str] = []
    for line in lines:
        if line.strip().startswith("GEMINI_API_KEY="):
            new_lines.append(f"GEMINI_API_KEY={key}")
            updated = True
        else:
            new_lines.append(line)
    if not updated:
        new_lines.insert(0, f"GEMINI_API_KEY={key}")
    env_path.write_text("\n".join(new_lines) + "\n", encoding="utf-8")
    os.environ["GEMINI_API_KEY"] = key


# ---------------- Sidebar Configuration ----------------
_raw_env_key = os.environ.get("GEMINI_API_KEY", "").strip()
if not _raw_env_key:
    try:
        _raw_env_key = str(st.secrets.get("GEMINI_API_KEY", "")).strip()
    except Exception:
        _raw_env_key = ""
_env_api_key = "" if _raw_env_key in {"", "your_gemini_api_key_here"} else _raw_env_key
_is_cloud = bool(os.environ.get("STREAMLIT_SHARING_MODE") or os.environ.get("STREAMLIT_CLOUD"))

with st.sidebar:
    st.title("⚡ VC Engine Config")
    st.caption("Mandate: **Pre-Seed & Seed** · Sustainability, Electronic Eng., Energy Eng., DeepTech · **No FinTech**")

    demo_mode = st.toggle(
        "Demo Mode (No API Key Needed)",
        value=not bool(_env_api_key),
        help="Runs real Mandate Gate, Physics Checks, 5,000-iteration Monte Carlo TEA & OpenAlex with a mock IC synthesis.",
    )

    api_key = st.text_input(
        "Gemini API Key",
        value=_env_api_key,
        type="password",
        disabled=demo_mode,
        placeholder="AIza...",
        help="Create a free/pay-as-you-go key at aistudio.google.com/apikey",
    )

    if not _is_cloud and not demo_mode and api_key.strip() and api_key.strip() != _env_api_key:
        if st.button("💾 Save Key Locally (Don't Ask Again)", use_container_width=True):
            _save_key_to_dotenv(api_key.strip())
            st.success("Saved to .env — will auto-load next time!")
            st.rerun()

    available_models = _list_available_gemini_models(api_key.strip() if not demo_mode else "")

    fast_model = st.selectbox(
        "Extraction & Specialist Model",
        options=available_models,
        index=0,
        disabled=demo_mode,
    )
    ic_model = st.selectbox(
        "Managing Partner IC Model",
        options=available_models,
        index=0,
        disabled=demo_mode,
        help="Use gemini-3.5-flash-lite on Google AI Studio Free Tier; switch to a Pro model if billing is enabled.",
    )

    tea_iterations = st.slider(
        "Monte Carlo TEA Iterations",
        min_value=1000,
        max_value=20000,
        value=5000,
        step=1000,
        help="Even 20,000 iterations takes <0.2s on standard CPUs.",
    )
    offline_prior_art = st.checkbox(
        "Skip live OpenAlex prior-art lookup",
        value=False,
    )

    fund_thesis = load_fund_thesis()
    with st.expander("🎯 Custom Fund Thesis & Weights", expanded=False):
        t_name = st.text_input("Fund / Syndicate Name", value=fund_thesis.fund_name)
        t_check = st.text_input("Target Check Size", value=fund_thesis.target_check_size)
        t_geo = st.text_input("Target Geography", value=fund_thesis.target_geography)
        st.caption("Scorecard Weights (auto-normalized to 100%):")
        custom_w: Dict[str, float] = {}
        for dim_k in DEFAULT_WEIGHTS:
            pct_default = int(round(fund_thesis.weights.get(dim_k, DEFAULT_WEIGHTS[dim_k]) * 100))
            custom_w[dim_k] = st.slider(dim_k, min_value=5, max_value=50, value=pct_default, step=5) / 100.0
        if st.button("💾 Save Fund Thesis", use_container_width=True):
            save_fund_thesis(
                FundThesisConfig(
                    fund_name=t_name,
                    target_check_size=t_check,
                    target_geography=t_geo,
                    weights=custom_w,
                )
            )
            st.success("Saved custom fund thesis!")
            st.rerun()

    active_weights = load_fund_thesis().normalized_weights()

    st.divider()
    st.markdown(
        "**Heavy Batch / GPU Compute?**\n\n"
        "Use `colab/DeepTech_VC_Colab_Worker.ipynb` in Google Colab for batch deck scoring "
        "or GPU semantic prior-art reranking—offloaded to cloud GPUs."
    )


# ---------------- Main Header & Navigation ----------------
st.title(f"⚡ {fund_thesis.fund_name}")
st.caption(
    f"Check Size: **{fund_thesis.target_check_size}** · Geography: **{fund_thesis.target_geography}** · "
    "Live EU/US Grant Discovery · Gemini Cloud DD · First-Principles Physics · Monte Carlo TEA · OpenAlex & arXiv"
)

sample = get_sample_startup()

_VIEW_OPTIONS = [
    "🔍 Discover Startups",
    "⚡ Evaluate Startup (IC Committee)",
    "📊 Deal Pipeline & Compare",
    "💰 Fund Math & Deal Terms",
]
if "active_view" not in st.session_state or st.session_state["active_view"] not in _VIEW_OPTIONS:
    st.session_state["active_view"] = _VIEW_OPTIONS[0]
if "prefill_startup" not in st.session_state:
    st.session_state["prefill_startup"] = None

active_view = st.radio(
    "Workspace View",
    options=_VIEW_OPTIONS,
    index=_VIEW_OPTIONS.index(st.session_state["active_view"]),
    horizontal=True,
    label_visibility="collapsed",
)
st.session_state["active_view"] = active_view


def _send_to_evaluator(item: DiscoveredStartup) -> None:
    st.session_state["prefill_startup"] = item
    st.session_state["active_view"] = "⚡ Evaluate Startup (IC Committee)"


# ==============================================================================
# VIEW 1: STARTUP DISCOVERY & DEALFLOW SOURCING ENGINE
# ==============================================================================
if active_view == "🔍 Discover Startups":
    st.subheader("🔍 Pre-Seed & Seed DeepTech Dealflow Discovery")
    st.caption(
        "Auto-filtered through your Mandate Gate (Sustainability, Electronic Eng., Energy Eng., Tech — FinTech excluded). "
        "Click **Send to VC Evaluator** on any card to run full IC diligence."
    )

    src_tab_nl, src_tab_eu, src_tab1, src_tab2, src_tab3 = st.tabs(
        [
            "🇳🇱 NL / Randstad Radar (Free)",
            "🇪🇺 EU Horizon / CORDIS (Free)",
            "🏛️ US NSF SBIR (Free)",
            "📡 Live RSS Feeds (Free)",
            "🌐 Gemini Web Discovery",
        ]
    )

    with src_tab_nl:
        nc1, nc2, nc3 = st.columns([1.4, 1.6, 1])
        nl_hub = nc1.selectbox("Dutch Research / Startup Hub", options=list(NL_UNIVERSITY_HUBS.keys()), index=0)
        nl_kw = nc2.text_input(
            "Technology Keyword",
            value="battery, energy, photonics, solar",
            placeholder="e.g., solid state battery, inverter, electrolyzer, semiconductor, grid",
        )
        nl_max = nc3.slider("Max NL Leads", min_value=3, max_value=12, value=8)
        include_nl_news = st.checkbox(
            "Include live Silicon Canals (NL) & Tech.eu funding news",
            value=True,
        )
        if st.button("🇳🇱 Scan Netherlands / Randstad DeepTech Radar", type="primary", use_container_width=True):
            with st.spinner("Scanning Silicon Canals, Tech.eu & Dutch university hubs (UU, TU Delft, UvA, WUR, TU/e)..."):
                first_kw = nl_kw.split(",")[0].strip() or "battery"
                found, errs = discover_nl_deeptech_radar(
                    keyword=first_kw,
                    hub=nl_hub,
                    include_nl_news=include_nl_news,
                    max_items=nl_max,
                )
                st.session_state["discovered_startups"] = found
                if errs:
                    with st.expander("NL Feed notices"):
                        for e in errs:
                            st.caption(e)
                if not found and not errs:
                    st.warning("No matching NL leads found — try a broader term like 'energy', 'battery', or 'photonics'.")

    with src_tab_eu:
        ec1, ec2, ec3 = st.columns([1, 2, 1])
        eu_prog = ec1.selectbox("EU Programme", options=["HORIZON", "H2020", "ALL"], index=0)
        eu_kw = ec2.text_input(
            "EU DeepTech Keyword",
            value="solid state battery",
            placeholder="e.g., electrolyzer, SiC inverter, photonics, direct air capture, solar",
        )
        eu_max = ec3.slider("Max EU Projects", min_value=3, max_value=12, value=6)
        if st.button("🇪🇺 Fetch EU Horizon / EIC Projects", type="primary", use_container_width=True):
            with st.spinner("Querying official EU CORDIS / Horizon Europe open data (100% free)..."):
                found, errs = discover_eu_horizon_grants(
                    keyword=eu_kw,
                    programme=eu_prog,
                    max_items=eu_max,
                )
                st.session_state["discovered_startups"] = found
                if errs:
                    for e in errs:
                        st.info(e)
                if not found and not errs:
                    st.warning("No matching EU projects returned for that keyword — try 'battery', 'hydrogen', or 'photonics'.")

    with src_tab1:
        sc1, sc2, sc3 = st.columns([1, 2, 1])
        sbir_phase = sc1.selectbox("Grant Phase", options=["ALL", "Phase I (Pre-Seed)", "Phase II (Seed)"], index=0)
        sbir_kw = sc2.text_input(
            "Technology Keyword",
            value="battery",
            placeholder="e.g., electrolyzer, inverter, solar, photonics, carbon capture, semiconductor",
        )
        sbir_max = sc3.slider("Max Awards", min_value=3, max_value=12, value=6)
        if st.button("🏛️ Fetch Official NSF SBIR Startups", type="primary", use_container_width=True):
            with st.spinner("Querying official NSF America's Seed Fund (SBIR/STTR) database (100% free)..."):
                found, errs = discover_sbir_grant_winners(
                    phase=sbir_phase,
                    keyword=sbir_kw,
                    max_items=sbir_max,
                )
                st.session_state["discovered_startups"] = found
                if errs:
                    for e in errs:
                        st.warning(e)
                if not found and not errs:
                    st.warning("No matching NSF SBIR awards returned for that keyword — try 'energy', 'solar', 'sensor', or 'grid'.")

    with src_tab2:
        rc1, rc2 = st.columns([2, 1])
        selected_feeds = rc1.multiselect(
            "Select RSS Feeds (Works with ZERO API key)",
            options=list(DEFAULT_RSS_FEEDS.keys()),
            default=list(DEFAULT_RSS_FEEDS.keys()),
        )
        rss_keywords = rc2.text_input(
            "Optional Keyword Filter (comma-separated)",
            value="energy, battery, solar, chip, hardware, climate, hydrogen, photonics",
        )
        if st.button("📡 Scan Live RSS Feeds", type="primary", use_container_width=True):
            with st.spinner("Fetching live RSS feeds and filtering out FinTech..."):
                found, errs = scan_rss_feeds(
                    selected_feeds=selected_feeds,
                    keyword_filter=rss_keywords,
                    max_per_feed=5,
                )
                st.session_state["discovered_startups"] = found
                if errs:
                    with st.expander("Feed notices"):
                        for e in errs:
                            st.caption(e)
                if not found:
                    st.warning("No matching RSS articles found right now — try clearing the keyword filter.")

    with src_tab3:
        dc1, dc2, dc3 = st.columns([3, 1, 1])
        thesis_query = dc1.text_input(
            "Thesis / Technology Search Query",
            value="pre-seed solid-state batteries, electrolyzers, SiC power electronics, or photonic chips",
            placeholder="e.g., grid-forming inverters, direct air capture, silicon photonics",
        )
        region = dc2.selectbox("Region Focus", ["Europe", "Europe & US", "Global", "North America"], index=0)
        count = dc3.slider("Max Startups", min_value=3, max_value=10, value=5)

        if st.button("🔎 Discover Startups", type="primary", use_container_width=True):
            if demo_mode or not api_key.strip():
                st.session_state["discovered_startups"] = get_demo_discovered_startups()
                st.info(
                    "Showing curated real 2025-2026 Pre-Seed startups (Demo Mode). "
                    "Turn off Demo Mode & add your Gemini API key in the sidebar for live search."
                )
            else:
                with st.spinner("Searching via Gemini + filtering through Mandate Gate..."):
                    try:
                        found, warnings = discover_startups_with_gemini(
                            thesis_query=thesis_query,
                            region=region,
                            count=count,
                            api_key=api_key.strip(),
                            model=fast_model,
                        )
                        st.session_state["discovered_startups"] = found
                        for w in warnings:
                            st.warning(w)
                    except Exception as exc:
                        st.error(f"Discovery failed: {exc}")

    discovered: List[DiscoveredStartup] = st.session_state.get("discovered_startups") or []
    if discovered:
        st.divider()
        st.markdown(f"### Found {len(discovered)} Mandate-Aligned Startups")
        for idx, item in enumerate(discovered):
            with st.container(border=True):
                top_l, top_r = st.columns([4, 1])
                with top_l:
                    st.markdown(f"#### {item.name}")
                    meta = f"`{item.stage.upper()}` · `{item.sector}` · 📍 {item.location}"
                    if item.funding_note:
                        meta += f" · 💰 {item.funding_note}"
                    st.caption(meta)
                    st.write(item.summary)
                    if item.founders:
                        st.caption(f"Founders: {', '.join(item.founders)}")
                    if item.source_url:
                        st.caption(f"Source ({item.source_name}): {item.source_url}")
                    elif item.source_name:
                        st.caption(f"Source: {item.source_name}")
                with top_r:
                    st.button(
                        "⚡ Send to Evaluator",
                        key=f"send_eval_{idx}_{item.name}",
                        type="primary",
                        use_container_width=True,
                        on_click=_send_to_evaluator,
                        args=(item,),
                    )
    else:
        st.info("Click **🔎 Discover Startups** or **📡 Scan Live RSS Feeds** above to pull fresh Pre-Seed/Seed DeepTech leads.")

    st.stop()


# ==============================================================================
# VIEW 3: PERSISTENT DEAL PIPELINE & SIDE-BY-SIDE COMPARISON
# ==============================================================================
if active_view == "📊 Deal Pipeline & Compare":
    st.subheader("📊 Saved Deal Pipeline & Side-by-Side IC Comparison")
    if _is_cloud:
        st.caption(
            "☁️ Cloud demo note: Streamlit Community Cloud uses ephemeral storage that resets after idle sleep. "
            "Download your Boardroom HTML/JSON IC Memos or run locally for permanent SQLite persistence."
        )
    deals = list_deals()
    public_snap_path = Path(__file__).resolve().parent / "data" / "public_demo_deals.json"
    if not deals and public_snap_path.is_file():
        try:
            snap = json.loads(public_snap_path.read_text(encoding="utf-8"))
            snap_deals = snap.get("deals") or []
            if snap_deals:
                st.success(
                    f"📡 **Live Automated Pre-Seed Radar & Timestamped Track Record** — "
                    f"Synced daily from private DeepTech sourcing engine (`{snap.get('updated_at_utc', 'recent')}`)."
                )
                p1, p2, p3 = st.columns(3)
                p1.metric("Tracked Pre-Seed/Seed Deals", len(snap_deals))
                p2.metric(
                    "Deep DD / Strong Invest",
                    sum(1 for d in snap_deals if d.get("verdict") in {"STRONG_INVEST", "DEEP_DILIGENCE"}),
                )
                avg_s = sum(float(d.get("overall_score") or 0) for d in snap_deals) / len(snap_deals)
                p3.metric("Avg Weighted Score", f"{avg_s:.2f} / 10")
                st.dataframe(
                    [
                        {
                            "Startup": d.get("startup_name"),
                            "Stage": d.get("stage"),
                            "Sector": d.get("sector"),
                            "Verdict": d.get("verdict"),
                            "Score": d.get("overall_score"),
                            "TRL": d.get("trl_estimate"),
                            "Parity %": f"{float(d['parity_prob'])*100:.0f}%" if d.get("parity_prob") is not None else "n/a",
                            "Timestamp (UTC)": d.get("evaluated_at_utc"),
                        }
                        for d in snap_deals
                    ],
                    use_container_width=True,
                    hide_index=True,
                )
                with st.expander("📝 Executive Summaries (Sanitized Public Track Record)", expanded=False):
                    for d in snap_deals[:10]:
                        st.markdown(
                            f"**{d.get('startup_name')}** — `{d.get('verdict')}` "
                            f"(`{d.get('overall_score')}/10`, TRL {d.get('trl_estimate')}, `{d.get('evaluated_at_utc')}`)\n\n"
                            f"{d.get('summary') or ''}"
                        )
                        st.divider()
                st.stop()
        except Exception:
            pass

    if not deals:
        st.info("No startups saved yet. Run an evaluation in **⚡ Evaluate Startup** and it will be saved here automatically.")
        st.stop()

    # Pipeline Summary Metrics
    p1, p2, p3, p4 = st.columns(4)
    p1.metric("Total Evaluated", len(deals))
    p2.metric("Deep DD / Strong Invest", sum(1 for d in deals if d["verdict"] in {"STRONG_INVEST", "DEEP_DILIGENCE"}))
    avg_score = sum(d["overall_score"] for d in deals) / len(deals)
    p3.metric("Avg Weighted Score", f"{avg_score:.2f} / 10")
    p4.metric("In Active Pipeline", sum(1 for d in deals if d["pipeline_status"] not in {"Pass"}))

    st.dataframe(
        [
            {
                "ID": d["id"],
                "Startup": d["startup_name"],
                "Stage": d["stage"],
                "Sector": d["sector"],
                "Verdict": d["verdict"],
                "Score": d["overall_score"],
                "TRL": d["trl_estimate"],
                "Parity %": f"{d['parity_prob']*100:.0f}%" if d["parity_prob"] is not None else "n/a",
                "Status": d["pipeline_status"],
                "Evaluated": d["evaluated_at_utc"],
            }
            for d in deals
        ],
        use_container_width=True,
        hide_index=True,
    )

    st.divider()
    st.subheader("⚖️ Side-by-Side Startup Comparison")
    label_map = {f"#{d['id']} — {d['startup_name']} ({d['overall_score']:.1f}/10)": d["id"] for d in deals}
    selected_labels = st.multiselect(
        "Select 2 to 4 startups to compare side-by-side",
        options=list(label_map.keys()),
        default=list(label_map.keys())[: min(3, len(label_map))],
        max_selections=4,
    )
    if len(selected_labels) >= 2:
        cols = st.columns(len(selected_labels))
        for col, lbl in zip(cols, selected_labels):
            rec = get_deal_record(label_map[lbl])
            if not rec:
                continue
            rep_d = rec["report_dict"]
            with col:
                with st.container(border=True):
                    st.markdown(f"#### {rec['startup_name']}")
                    st.caption(f"`{rec['stage']}` · `{rec['sector']}`")
                    st.metric("Weighted Score", f"{rec['overall_score']:.2f} / 10", delta=rec["verdict"])
                    st.write(f"**TRL:** `{rec['trl_estimate']}/9` | **Status:** `{rec['pipeline_status']}`")
                    st.write(
                        f"**Risks:** Sci `{rec['science_risk']}` · Eng `{rec['engineering_risk']}` · Comm `{rec['commercial_risk']}`"
                    )
                    tea_d = rep_d.get("tea_result")
                    if tea_d:
                        st.write(
                            f"**TEA P50:** `{tea_d['p50_cost']} {tea_d['unit_label']}` "
                            f"({tea_d['prob_beats_incumbent']*100:.0f}% parity)"
                        )
                    cap_d = rep_d.get("capital_roadmap")
                    if cap_d:
                        st.write(f"**Capital Needed:** {cap_d.get('estimated_capital_needed', 'n/a')}")
                    for sc in rep_d.get("scorecard") or []:
                        st.progress(min(1.0, float(sc["score"]) / 10.0), text=f"{sc['name'][:22]}: {sc['score']:.1f}")

    st.divider()
    st.subheader("📝 Manage Pipeline Status & Partner Notes")
    manage_lbl = st.selectbox("Select deal to update", options=list(label_map.keys()))
    manage_id = label_map[manage_lbl]
    manage_rec = get_deal_record(manage_id)
    if manage_rec:
        mc1, mc2 = st.columns([1, 2])
        cur_idx = (
            PIPELINE_STATUSES.index(manage_rec["pipeline_status"])
            if manage_rec["pipeline_status"] in PIPELINE_STATUSES
            else 0
        )
        new_status = mc1.selectbox("Pipeline Stage", options=PIPELINE_STATUSES, index=cur_idx)
        new_notes = mc2.text_area("Partner Notes (founder call takeaways, next steps)", value=manage_rec["partner_notes"], height=80)
        b1, b2 = st.columns([1, 1])
        if b1.button("💾 Save Status & Notes", type="primary", use_container_width=True):
            update_deal_status(manage_id, new_status, new_notes)
            st.success("Updated pipeline record!")
            st.rerun()
        if b2.button("🗑️ Delete Deal Record", use_container_width=True):
            delete_deal(manage_id)
            st.warning("Deleted deal from pipeline.")
            st.rerun()

        st.divider()
        st.subheader("📞 Post-Founder-Call Re-Scoring (Before vs. After Call Delta)")
        st.caption(
            "Paste answers from your founder call (confirmed BOM quotes, lab efficiency logs, UL/CE timeline, customer LOIs) "
            "to re-run the Investment Committee and measure how conviction changed."
        )
        call_notes = st.text_area(
            f"New Diligence Evidence for {manage_rec['startup_name']}",
            height=110,
            placeholder="e.g., Founder shared Fraunhofer test log confirming 98.8% efficiency across 20-100% load; Tier-1 BESS integrator signed €150K paid pilot LOI; university TTO royalty capped at 1.5%.",
        )
        if st.button("🔄 Re-Evaluate With Founder Call Evidence", type="primary", use_container_width=True):
            if not call_notes.strip():
                st.error("Paste at least one concrete founder call update before re-scoring.")
            else:
                orig_rep = manage_rec["report_dict"]
                old_score = float(manage_rec["overall_score"])
                old_verdict = str(manage_rec["verdict"])
                old_conf = int(orig_rep.get("data_confidence_pct", 50))
                combined_summary = (
                    f"ORIGINAL SUMMARY: {orig_rep.get('executive_summary', '')}\n\n"
                    f"POST-FOUNDER-CALL VERIFIED EVIDENCE:\n{call_notes.strip()}"
                )
                rescore_input = StartupInput(
                    name=manage_rec["startup_name"],
                    stage=manage_rec["stage"],
                    sector_hint=manage_rec["sector"],
                    summary=combined_summary,
                )
                with st.spinner("Re-running Investment Committee with post-call evidence..."):
                    try:
                        new_report = evaluate_startup(
                            startup=rescore_input,
                            api_key=api_key.strip() or None,
                            fast_model=fast_model,
                            ic_model=ic_model,
                            tea_iterations=tea_iterations,
                            demo_mode=demo_mode,
                            offline_prior_art=offline_prior_art,
                            custom_weights=active_weights,
                        )
                        new_id = save_deal(new_report, pipeline_status="Deep DD")
                        update_deal_status(new_id, "Deep DD", f"Post-call re-score: {call_notes.strip()[:300]}")
                        st.session_state["last_report"] = new_report
                        delta_score = round(new_report.overall_score - old_score, 2)
                        st.success(f"Saved updated post-call evaluation as Deal #{new_id}!")
                        dc1, dc2, dc3 = st.columns(3)
                        dc1.metric("Score (After Call)", f"{new_report.overall_score:.2f} / 10", delta=f"{delta_score:+.2f} vs Before")
                        dc2.metric("Verdict Change", f"{old_verdict} → {new_report.verdict}")
                        dc3.metric("Data Confidence", f"{new_report.data_confidence_pct}%", delta=f"{new_report.data_confidence_pct - old_conf:+d}%")
                    except Exception as exc:
                        st.error(f"Re-scoring failed: {exc}")

    st.stop()


# ==============================================================================
# VIEW 4: VC DEAL TERMS, DILUTION & FUND-RETURN SIMULATOR
# ==============================================================================
if active_view == "💰 Fund Math & Deal Terms":
    st.subheader("💰 Pre-Seed / Seed Deal Terms, DeepTech Dilution & Fund-Return Simulator")
    st.caption(
        "Test whether a startup's entry valuation cap, DeepTech multi-round dilution, and non-dilutive grant leverage "
        "actually clear your fund's MOIC and Fund-Returner math."
    )

    last_rep: Optional[EvaluationReport] = st.session_state.get("last_report")
    if last_rep:
        suggested = suggest_deal_terms_for_startup(
            stage=last_rep.stage,
            trl=last_rep.trl_estimate,
            sector=last_rep.sector,
        )
        st.info(
            f"Auto-calibrated defaults for **{last_rep.startup_name}** (`{last_rep.stage}`, TRL {last_rep.trl_estimate}/9, "
            f"`{last_rep.sector}`, IC Score {last_rep.overall_score:.2f}/10)"
        )
    else:
        suggested = DealTermsInput()

    fm1, fm2, fm3 = st.columns(3)
    with fm1:
        currency = st.selectbox("Currency", options=["€", "$"], index=0)
        fund_size_m = st.number_input(f"Fund Size ({currency}M)", min_value=5.0, max_value=1000.0, value=float(suggested.fund_size_m), step=5.0)
        check_size_k = st.number_input(f"Initial Check Size ({currency}K)", min_value=50.0, max_value=10000.0, value=float(suggested.check_size_k), step=50.0)
    with fm2:
        post_cap_m = st.number_input(f"Post-Money Valuation / SAFE Cap ({currency}M)", min_value=1.0, max_value=100.0, value=float(suggested.post_money_cap_m), step=0.5)
        future_dil = st.slider(
            "Expected Future Dilution to Exit (%)",
            min_value=15.0,
            max_value=80.0,
            value=float(suggested.future_dilution_pct),
            step=2.5,
            help="DeepTech hardware/energy typically sees 50-65% cumulative dilution from Pre-Seed to Exit.",
        )
    with fm3:
        grant_offset = st.slider(
            "Dilution Saved via Non-Dilutive Grants (%)",
            min_value=0.0,
            max_value=25.0,
            value=float(suggested.grant_dilution_offset_pct),
            step=1.0,
            help="EIC Accelerator / Horizon / NSF SBIR grants reduce early equity burn.",
        )
        target_exit_m = st.number_input(f"Target Exit Valuation ({currency}M)", min_value=20.0, max_value=5000.0, value=float(suggested.target_exit_m), step=25.0)

    f_res = simulate_fund_returns(
        DealTermsInput(
            fund_size_m=fund_size_m,
            check_size_k=check_size_k,
            post_money_cap_m=post_cap_m,
            future_dilution_pct=future_dil,
            grant_dilution_offset_pct=grant_offset,
            target_exit_m=target_exit_m,
            currency=currency,
        )
    )

    st.divider()
    rk1, rk2, rk3, rk4, rk5 = st.columns(5)
    rk1.metric("Entry Ownership", f"{f_res.initial_ownership_pct:.2f}%")
    rk2.metric("Exit Ownership", f"{f_res.exit_ownership_pct:.2f}%", delta=f"-{f_res.effective_dilution_pct:.0f}% dil.", delta_color="off")
    rk3.metric("Target MOIC", f"{f_res.moic:.1f}x", delta=f"{currency}{f_res.exit_proceeds_m:.1f}M proceeds")
    rk4.metric("% of Fund Returned", f"{f_res.fund_returned_pct:.1f}%")
    rk5.metric("Exit for 1x Fund", f"{currency}{f_res.exit_needed_for_fund_returner_m:,.0f}M")

    st.caption(
        f"Exit needed for **10x Deal MOIC**: `{currency}{f_res.exit_needed_for_10x_m:,.0f}M` · "
        f"Exit needed to **Return 100% of {currency}{fund_size_m:.0f}M Fund**: `{currency}{f_res.exit_needed_for_fund_returner_m:,.0f}M`"
    )

    col_tbl, col_ch = st.columns([1.1, 1])
    with col_tbl:
        st.subheader("Exit Scenarios Table")
        st.dataframe(
            [
                {
                    "Scenario": s.label,
                    f"Exit ({currency}M)": s.exit_valuation_m,
                    f"Proceeds ({currency}M)": s.proceeds_m,
                    "MOIC": f"{s.moic:.1f}x",
                    "% Fund Returned": f"{s.fund_returned_pct:.1f}%",
                }
                for s in f_res.scenarios
            ],
            use_container_width=True,
            hide_index=True,
        )
    with col_ch:
        st.subheader("MOIC Across Exit Valuations")
        if HAS_PLOTLY:
            fig_m = go.Figure(
                go.Bar(
                    x=[f"{currency}{s.exit_valuation_m:.0f}M" for s in f_res.scenarios],
                    y=[s.moic for s in f_res.scenarios],
                    text=[f"{s.moic:.1f}x ({s.fund_returned_pct:.0f}% fund)" for s in f_res.scenarios],
                    textposition="outside",
                    marker_color=["#6b7280", "#3b82f6", "#10b981", "#059669", "#8b5cf6"],
                )
            )
            fig_m.update_layout(
                xaxis_title="Exit Valuation",
                yaxis_title="Deal MOIC (x)",
                height=320,
                margin=dict(l=10, r=20, t=20, b=30),
            )
            st.plotly_chart(fig_m, use_container_width=True)

    st.subheader("Partner Deal-Terms Sanity Check")
    for note in f_res.vc_notes:
        st.markdown(f"- {note}")

    if last_rep:
        st.divider()
        if st.button(f"📎 Attach These Terms to {last_rep.startup_name}'s IC Memo", type="primary", use_container_width=True):
            last_rep.fund_return = f_res.to_dict()
            st.session_state["last_report"] = last_rep
            last_deal_id = st.session_state.get("last_deal_id")
            if last_deal_id:
                update_deal_report(int(last_deal_id), last_rep)
            st.success(
                f"Attached custom Deal Terms ({f_res.moic:.1f}x MOIC, {currency}{f_res.exit_needed_for_fund_returner_m:,.0f}M Fund-Returner) "
                f"to **{last_rep.startup_name}**'s Boardroom HTML/Markdown Memo and saved Deal Pipeline record!"
            )

    st.stop()


# ==============================================================================
# VIEW 2: VC INVESTMENT COMMITTEE EVALUATOR
# ==============================================================================
prefill: Optional[DiscoveredStartup] = st.session_state.get("prefill_startup")
if prefill:
    st.success(f"Loaded **{prefill.name}** from Startup Discovery — review details below and click **Run VC Investment Committee Evaluation**.")

sector_options = [
    "sustainability",
    "electronic_engineering",
    "energy_engineering",
    "general_tech",
    "fintech (test exclusion)",
]
default_name = prefill.name if prefill else (sample.name if demo_mode else "")
default_stage_idx = 1 if (prefill and prefill.stage == "seed") else 0
default_sector = prefill.sector if prefill else ("electronic_engineering" if demo_mode else "sustainability")
default_sector_idx = sector_options.index(default_sector) if default_sector in sector_options else 0
default_founders = (
    ", ".join(prefill.founders)
    if prefill
    else (", ".join(sample.founders) if demo_mode else "")
)
default_summary = prefill.summary if prefill else (sample.summary if demo_mode else "")

with st.expander("📋 Startup Submission & Technical Data Room", expanded=True):
    c1, c2, c3 = st.columns([2, 1, 1])
    with c1:
        startup_name = st.text_input(
            "Startup Name",
            value=default_name,
            placeholder="e.g., VoltGrid SiC Systems",
        )
    with c2:
        stage = st.selectbox(
            "Funding Stage",
            options=["pre-seed", "seed", "series-a (test mandate gate)"],
            index=default_stage_idx,
        )
    with c3:
        sector_hint = st.selectbox(
            "Primary Vertical",
            options=sector_options,
            index=default_sector_idx,
        )

    f_col1, f_col2 = st.columns([1, 1])
    with f_col1:
        founders_raw = st.text_input(
            "Founder Names (comma-separated — OpenAlex academic check)",
            value=default_founders,
            placeholder="e.g., Dr. Elena Rossi, Marco Bianchi",
        )
    with f_col2:
        default_url = prefill.source_url if (prefill and prefill.source_url) else ""
        website_url = st.text_input(
            "Startup Website URL (optional — scraped live for free first-party data)",
            value=default_url,
            placeholder="https://example-startup.com",
        )

    summary = st.text_area(
        "Pitch Summary / Core Technical Claims",
        value=default_summary,
        height=100,
        placeholder="Paste executive summary, claimed specs (efficiency, Wh/kg, $/kWh, BOM), TRL, and customer traction...",
    )

    uploaded_docs = st.file_uploader(
        "Upload Pitch Deck (PDF) + Optional Technical Papers, Datasheets, or BOM (PDF/PNG/CSV/TXT)",
        type=["pdf", "png", "jpg", "jpeg", "csv", "txt", "md"],
        accept_multiple_files=True,
        help="In live Gemini mode, files are read directly by Gemini Vision in the cloud — zero local OCR load.",
    )

    with st.expander("⚙️ Optional: Manual Physics Specs & TEA Overrides", expanded=False):
        st.caption("Leave at 0 to let Gemini extract metrics automatically from your pitch deck.")
        m1, m2, m3, m4 = st.columns(4)
        with m1:
            pe_eff = st.number_input("Power Electronics Eff (%)", min_value=0.0, max_value=100.0, value=99.1 if demo_mode else 0.0, step=0.1)
            solar_eff = st.number_input("Solar PV Single-J Eff (%)", min_value=0.0, max_value=100.0, value=0.0, step=0.1)
        with m2:
            batt_wh = st.number_input("Battery Density (Wh/kg)", min_value=0.0, max_value=2000.0, value=0.0, step=10.0)
            batt_rte = st.number_input("Storage RTE (%)", min_value=0.0, max_value=100.0, value=91.5 if demo_mode else 0.0, step=0.5)
        with m3:
            h2_kwh = st.number_input("Electrolyzer (kWh/kg H2)", min_value=0.0, max_value=120.0, value=0.0, step=0.5)
            wind_cp = st.number_input("Wind Cp (%)", min_value=0.0, max_value=100.0, value=0.0, step=0.5)
        with m4:
            dac_gj = st.number_input("DAC Energy (GJ/tCO2)", min_value=0.0, max_value=30.0, value=0.0, step=0.2)
            dac_cost = st.number_input("DAC Cost ($/tCO2)", min_value=0.0, max_value=2000.0, value=0.0, step=10.0)

        use_custom_tea = st.checkbox("Override TEA / Monte Carlo Inputs", value=demo_mode)
        tea_override: Optional[TEAAssumptions] = None
        if use_custom_tea:
            t_mode = st.radio("TEA Model Mode", options=["unit_cost", "lcoe"], horizontal=True)
            if t_mode == "unit_cost":
                tc1, tc2, tc3, tc4 = st.columns(4)
                unit_label = tc1.text_input("Unit Label", value="$/kW")
                bom = tc1.number_input("BOM Cost", value=118.0, min_value=1.0)
                ovh = tc2.number_input("Mfg Overhead", value=32.0, min_value=0.0)
                yld = tc2.slider("Mfg Yield Rate", 0.30, 0.99, 0.86)
                inc = tc3.number_input("Incumbent Benchmark Cost", value=145.0, min_value=1.0)
                lr = tc3.slider("Wright's Law Learning Rate", 0.0, 0.30, 0.14)
                doublings = tc4.number_input("Production Doublings to Scale", value=3.0, min_value=0.0, max_value=10.0)
                unc = tc4.slider("Uncertainty (1-sigma)", 0.05, 0.40, 0.22)
                tea_override = TEAAssumptions(
                    mode="unit_cost",
                    unit_label=unit_label,
                    bom_cost=bom,
                    manufacturing_overhead=ovh,
                    yield_rate=yld,
                    incumbent_benchmark_cost=inc,
                    learning_rate=lr,
                    doublings_to_scale=doublings,
                    uncertainty_pct=unc,
                )
            else:
                tc1, tc2, tc3, tc4 = st.columns(4)
                capex = tc1.number_input("CAPEX ($/kW)", value=1400.0, min_value=50.0)
                fopex = tc1.number_input("Fixed OPEX ($/kW-yr)", value=30.0, min_value=0.0)
                vopex = tc2.number_input("Variable OPEX ($/MWh)", value=4.0, min_value=0.0)
                cf = tc2.slider("Capacity Factor", 0.10, 0.95, 0.35)
                life = tc3.number_input("Asset Lifetime (yrs)", value=20, min_value=1, max_value=50)
                wacc = tc3.slider("WACC", 0.03, 0.20, 0.08)
                inc_lcoe = tc4.number_input("Incumbent LCOE ($/MWh)", value=65.0, min_value=5.0)
                unc = tc4.slider("Uncertainty (1-sigma)", 0.05, 0.40, 0.20)
                tea_override = TEAAssumptions(
                    mode="lcoe",
                    unit_label="$/MWh",
                    capex_per_kw=capex,
                    fixed_opex_per_kw_yr=fopex,
                    variable_opex_per_mwh=vopex,
                    capacity_factor=cf,
                    lifetime_years=int(life),
                    wacc=wacc,
                    incumbent_lcoe_mwh=inc_lcoe,
                    uncertainty_pct=unc,
                )

    run_btn = st.button("🚀 Run VC Investment Committee Evaluation", type="primary", use_container_width=True)


# ---------------- Run Evaluation ----------------
if run_btn:
    if not startup_name.strip():
        st.error("Please enter a Startup Name.")
        st.stop()
    if not demo_mode and not api_key.strip():
        st.error("Please enter your Gemini API key in the sidebar, or turn on Demo Mode.")
        st.stop()

    claimed_metrics: Dict[str, float] = {}
    metric_inputs = {
        "power_electronics_eff_pct": pe_eff,
        "solar_pv_efficiency_pct": solar_eff,
        "battery_energy_density_wh_kg": batt_wh,
        "battery_round_trip_eff_pct": batt_rte,
        "electrolyzer_kwh_per_kg_h2": h2_kwh,
        "wind_cp_pct": wind_cp,
        "dac_energy_gj_per_tco2": dac_gj,
        "dac_cost_usd_per_tco2": dac_cost,
    }
    for k, v in metric_inputs.items():
        if v and v > 0:
            claimed_metrics[k] = float(v)

    founders_list = [f.strip() for f in founders_raw.split(",") if f.strip()]
    clean_stage = stage.split(" ")[0]
    clean_sector = sector_hint.split(" ")[0]

    temp_paths: List[str] = []
    temp_dir_obj = tempfile.TemporaryDirectory()
    try:
        for uf in uploaded_docs or []:
            dest = Path(temp_dir_obj.name) / uf.name
            dest.write_bytes(uf.getvalue())
            temp_paths.append(str(dest))

        startup_input = StartupInput(
            name=startup_name.strip(),
            stage=clean_stage,
            sector_hint=clean_sector,
            summary=summary.strip(),
            website_url=website_url.strip(),
            founders=founders_list,
            document_paths=temp_paths,
            claimed_metrics=claimed_metrics,
            tea_assumptions=tea_override,
        )

        with st.spinner("Running Mandate Gate → Physics Checks → Monte Carlo TEA → OpenAlex → Competitor Map → Adversarial IC..."):
            report = evaluate_startup(
                startup=startup_input,
                api_key=api_key.strip() or None,
                fast_model=fast_model,
                ic_model=ic_model,
                tea_iterations=tea_iterations,
                demo_mode=demo_mode,
                offline_prior_art=offline_prior_art,
                custom_weights=active_weights,
            )
            st.session_state["last_report"] = report
            deal_id = save_deal(report)
            st.session_state["last_deal_id"] = deal_id
            st.toast(f"Saved {report.startup_name} to Deal Pipeline (#{deal_id})")
    except Exception as exc:
        st.error(f"Evaluation failed: {exc}")
    finally:
        temp_dir_obj.cleanup()


# ---------------- Render Results Dashboard ----------------
report: Optional[EvaluationReport] = st.session_state.get("last_report")
if report:
    st.divider()
    badges_html = (
        _verdict_badge(report.verdict)
        + f'<span class="badge badge-blue">TRL {report.trl_estimate}/9</span>'
        + _risk_badge("Science Risk", report.science_risk)
        + _risk_badge("Engineering Risk", report.engineering_risk)
        + _risk_badge("Commercial Risk", report.commercial_risk)
    )
    st.markdown(f'<div class="verdict-card">{badges_html}</div>', unsafe_allow_html=True)

    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Overall Weighted Score", f"{report.overall_score:.2f} / 10")
    k2.metric("Data Confidence", f"{report.data_confidence_pct}% ({report.data_confidence_label})")
    if report.tea_result:
        k3.metric(
            f"TEA P50 ({report.tea_result.unit_label})",
            f"{report.tea_result.p50_cost}",
            delta=f"{report.tea_result.green_premium_p50:+.2f} vs incumbent",
            delta_color="inverse",
        )
        k4.metric("Parity Probability", f"{report.tea_result.prob_beats_incumbent * 100:.1f}%")
    else:
        k3.metric("Mandate Status", "IN MANDATE" if report.mandate.in_mandate else "OUT OF MANDATE")
        k4.metric("Sector", report.sector)

    if report.data_confidence_notes:
        with st.expander(f"🔎 Data Confidence Breakdown ({report.data_confidence_pct}% — {report.data_confidence_label})"):
            for cn in report.data_confidence_notes:
                st.markdown(f"- {cn}")

    tab1, tab2, tab3, tab4, tab5, tab6, tab7 = st.tabs(
        [
            "📊 Executive & Scorecard",
            "🏢 Competitors & Capital Plan",
            "⚛️ Physics & Engineering",
            "📈 TEA & Monte Carlo",
            "📚 Prior Art (OpenAlex)",
            "⚔️ IC Debate",
            "📄 Full IC Memo & Export",
        ]
    )

    with tab1:
        st.subheader("Executive Summary")
        st.write(report.executive_summary)
        st.subheader("Weighted Pre-Seed / Seed DeepTech Scorecard")
        _render_scorecard_chart(report)
        for dim in report.scorecard:
            with st.expander(f"{dim.name} — {dim.score:.1f}/10 (Weight: {int(dim.weight*100)}%)"):
                st.write(dim.rationale)
                if dim.evidence_citations:
                    st.caption("Citations: " + " · ".join(dim.evidence_citations))
        if report.grant_fit:
            st.subheader("🇳🇱 Dutch & EU Non-Dilutive Grant Stack")
            for g in report.grant_fit:
                st.markdown(f"- {g}")

        if report.dutch_vc_matches:
            st.subheader("🇳🇱 Netherlands / Benelux Co-Investor Syndication Map")
            st.caption("Ranked by vertical and stage alignment across active Dutch Pre-Seed/Seed DeepTech and Climate funds.")
            st.dataframe(
                [
                    {
                        "VC Fund": vc.get("name", ""),
                        "Hub": vc.get("city", ""),
                        "Stage Focus": " / ".join(s.title() for s in (vc.get("stages") or [])),
                        "Mandate Focus": vc.get("focus_note", ""),
                        "Website": vc.get("website", ""),
                    }
                    for vc in report.dutch_vc_matches
                ],
                use_container_width=True,
                hide_index=True,
            )

    with tab2:
        st.subheader("🏢 Competitive Landscape & Comps Matrix")
        if report.competitors:
            for comp in report.competitors:
                with st.container(border=True):
                    cl, cr = st.columns([4, 1])
                    cl.markdown(f"**{comp.name}** · `{comp.category}` · *{comp.stage_or_scale}*")
                    cl.write(comp.differentiation)
                    if comp.source_url:
                        cl.caption(comp.source_url)
                    cr.markdown(_risk_badge("Threat", comp.threat_level), unsafe_allow_html=True)
        else:
            st.info("No competitive landscape entries generated.")

        st.divider()
        st.subheader("🏗️ Hardware Valley-of-Death & Capital-to-Milestone Audit")
        if report.capital_roadmap:
            cap = report.capital_roadmap
            cc1, cc2, cc3, cc4 = st.columns(4)
            cc1.metric("TRL Progression", f"TRL {cap.current_trl} → {cap.target_next_trl}")
            cc2.metric("Runway to Next Round", cap.estimated_months_to_next_round)
            cc3.metric("Capital Needed", cap.estimated_capital_needed)
            cc4.metric("Recommended Mix", cap.recommended_funding_mix)
            if cap.certifications_required:
                st.markdown("**Required Certifications:** " + " · ".join(f"`{c}`" for c in cap.certifications_required))
            if cap.tto_ip_watchpoints:
                st.warning(f"**University TTO / IP Watchpoints:** {cap.tto_ip_watchpoints}")
            if cap.valley_of_death_risks:
                st.markdown("**Key Valley-of-Death Risks:**")
                for r in cap.valley_of_death_risks:
                    st.markdown(f"- 🚩 {r}")
        else:
            st.info("Capital roadmap not generated for out-of-mandate deals.")

    with tab3:
        st.subheader("First-Principles Physics & Engineering Checks")
        if not report.physics_flags:
            st.info("No numeric physical specs triggered built-in ceiling checks (enter or upload technical metrics to check).")
        for flag in report.physics_flags:
            if flag.severity == "CRITICAL_PHYSICS_VIOLATION":
                st.error(f"**[{flag.severity}] {flag.metric_name}: {flag.claimed_value} {flag.unit}**\n\n{flag.explanation}\n\n*Reference:* {flag.reference_limit}\n\n*Ask Founder:* {flag.diligence_question}")
            elif flag.severity == "AMBITIOUS_VERIFY":
                st.warning(f"**[{flag.severity}] {flag.metric_name}: {flag.claimed_value} {flag.unit}**\n\n{flag.explanation}\n\n*Reference:* {flag.reference_limit}\n\n*Ask Founder:* {flag.diligence_question}")
            else:
                st.success(f"**[{flag.severity}] {flag.metric_name}: {flag.claimed_value} {flag.unit}**\n\n{flag.explanation}\n\n*Reference:* {flag.reference_limit}")

    with tab4:
        if report.tea_result:
            if report.tea_provenance == "VERIFIED_USER_OR_DOC":
                st.success("**TEA Input Provenance:** Grounded in uploaded Pitch Deck / BOM or manual user parameters.")
            else:
                st.warning(
                    "**TEA Input Provenance: ESTIMATED (Directional Only).** No BOM/financial sheet was uploaded, so "
                    "cost inputs were estimated from the startup summary. Upload a BOM CSV or pitch deck for audit-grade precision."
                )
            _render_tea_charts(report)
            if report.bom_summary:
                bs = report.bom_summary
                st.subheader(f"🧾 Parsed BOM Breakdown (`{bs['source_file']}` — Total: `{bs['total_bom_cost']}`)")
                st.dataframe(
                    [
                        {
                            "Component": c["name"],
                            "Qty": c["quantity"],
                            "Unit Cost": c["unit_cost"],
                            "Line Total": c["line_total"],
                            "BOM Share %": f"{c['share_pct']:.1f}%",
                            "Supplier": c.get("supplier", ""),
                        }
                        for c in (bs.get("top_drivers") or [])
                    ],
                    use_container_width=True,
                    hide_index=True,
                )
                for w in (bs.get("concentration_warnings") or []):
                    st.warning(w)
            for note in report.tea_result.notes:
                st.markdown(f"- {note}")
        else:
            st.info("TEA simulation was skipped (startup did not pass Mandate Gate).")

    with tab5:
        st.subheader("🔎 Public Patent Search Shortcuts (100% Free & Open)")
        patent_q = urllib.parse.quote_plus(
            f"{report.startup_name} {report.sector.replace('_', ' ')}"
        )
        pl1, pl2 = st.columns(2)
        pl1.link_button(
            "🇪🇺 Search Espacenet (European Patent Office)",
            f"https://worldwide.espacenet.com/patent/search?q={patent_q}",
            use_container_width=True,
        )
        pl2.link_button(
            "🌐 Search Google Patents",
            f"https://patents.google.com/?q={patent_q}",
            use_container_width=True,
        )
        st.divider()
        pa = report.prior_art
        if pa:
            st.info(f"**Novelty / Crowding Signal:** {pa.novelty_signal}")
            if pa.founders:
                st.subheader("Founder Academic Footprint")
                for f in pa.founders:
                    st.markdown(
                        f"- **{f.name}** (*{f.institution}*) — `{f.works_count}` publications, "
                        f"`{f.cited_by_count}` citations, h-index `{f.h_index}`"
                    )
            if pa.papers:
                st.subheader("Top Matching Scientific Prior Art")
                for p in pa.papers:
                    link = f" ([link]({p.url}))" if p.url else ""
                    st.markdown(
                        f"- **{p.title}** ({p.year or 'n/a'}, *{p.venue}*) — `{p.cited_by_count}` citations{link}"
                    )
            if pa.errors:
                with st.expander("OpenAlex lookup notices"):
                    for err in pa.errors:
                        st.caption(err)
        else:
            st.info("Prior-art lookup not executed.")

    with tab6:
        st.subheader("Adversarial Investment Committee Perspectives")
        for agent in report.ic_debate:
            with st.container(border=True):
                st.markdown(f"### {agent.role}")
                st.markdown(f"*{agent.headline}*")
                for pt in agent.key_points:
                    st.markdown(f"- {pt}")
                if agent.red_flags:
                    st.markdown("**Red Flags:**")
                    for rf in agent.red_flags:
                        st.markdown(f"- 🚩 {rf}")

    with tab7:
        md_memo = render_markdown_memo(report)
        html_memo = render_html_memo(report)
        json_memo = render_json_memo(report)
        dl1, dl2, dl3 = st.columns(3)
        safe_slug = report.startup_name.lower().replace(" ", "_")
        dl1.download_button(
            "🖨️ Boardroom Memo (.html → Print to PDF)",
            data=html_memo,
            file_name=f"{safe_slug}_boardroom_ic_memo.html",
            mime="text/html",
            type="primary",
            use_container_width=True,
        )
        dl2.download_button(
            "⬇️ Markdown IC Memo (.md)",
            data=md_memo,
            file_name=f"{safe_slug}_ic_memo.md",
            mime="text/markdown",
            use_container_width=True,
        )
        dl3.download_button(
            "⬇️ Structured Report (.json)",
            data=json_memo,
            file_name=f"{safe_slug}_evaluation.json",
            mime="application/json",
            use_container_width=True,
        )
        st.caption("Tip: Open the downloaded `.html` file in Safari/Chrome and press `Cmd + P → Save as PDF` for a crisp boardroom PDF.")

        with st.expander("✉️ 1-Click Founder Emails (Cold Outreach · Data-Room Request · Constructive Pass)", expanded=False):
            emails = generate_founder_emails(report, fund_name=fund_thesis.fund_name)
            em_tab1, em_tab2, em_tab3 = st.tabs(["📩 Cold Outreach", "📂 Data-Room Request", "🤝 Constructive Pass"])
            with em_tab1:
                st.code(emails["cold_outreach"], language="text")
            with em_tab2:
                st.code(emails["data_room_request"], language="text")
            with em_tab3:
                st.code(emails["constructive_pass"], language="text")

        st.markdown(md_memo)
