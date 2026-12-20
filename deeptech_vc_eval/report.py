"""Executive Markdown, JSON, and Print-to-PDF HTML Investment Committee Memo renderer."""

from __future__ import annotations

import html
import json
from typing import List

from .models import EvaluationReport


def render_markdown_memo(report: EvaluationReport) -> str:
    """Render an executive-grade VC Investment Committee Memo in Markdown."""
    lines: List[str] = [
        f"# Investment Committee Memo: {report.startup_name}",
        "",
        f"**Verdict:** `{report.verdict}` | **Weighted Score:** `{report.overall_score:.2f} / 10.0` | "
        f"**Data Confidence:** `{report.data_confidence_pct}% ({report.data_confidence_label})` | "
        f"**Stage:** `{report.stage}` | **Sector:** `{report.sector}`",
        f"**TRL Estimate:** `TRL {report.trl_estimate}/9` | "
        f"**Risk Profile:** Science `{report.science_risk}` · Engineering `{report.engineering_risk}` · Commercial `{report.commercial_risk}`",
        f"**Evaluated (UTC):** `{report.evaluated_at_utc}` | **Engine Mode:** `{report.mode}`",
        "",
        "---",
        "",
        "## 1. Executive Summary",
        report.executive_summary,
        "",
        "## 2. Mandate Fit Check",
        f"- **In Mandate:** `{'YES' if report.mandate.in_mandate else 'NO'}`",
        f"- **FinTech Exclusion Triggered:** `{'YES (EXCLUDED)' if report.mandate.fintech_excluded else 'No'}`",
    ]
    for r in report.mandate.reasons:
        lines.append(f"- {r}")

    if report.scorecard:
        lines.extend(
            [
                "",
                "## 3. Pre-Seed / Seed DeepTech Scorecard",
                "",
                "| Dimension | Weight | Score (/10) | Weighted | Key Rationale |",
                "| :--- | :---: | :---: | :---: | :--- |",
            ]
        )
        for dim in report.scorecard:
            rationale_clean = dim.rationale.replace("\n", " ").replace("|", "/")
            lines.append(
                f"| **{dim.name}** | {int(dim.weight * 100)}% | {dim.score:.1f} | {dim.weighted_score:.2f} | {rationale_clean} |"
            )

    if report.competitors:
        lines.extend(
            [
                "",
                "## 4. Competitive Landscape & Comps Matrix",
                "",
                "| Company | Category | Stage / Scale | Threat | Differentiation vs. Target |",
                "| :--- | :--- | :--- | :---: | :--- |",
            ]
        )
        for c in report.competitors:
            diff_clean = c.differentiation.replace("\n", " ").replace("|", "/")
            lines.append(
                f"| **{c.name}** | {c.category} | {c.stage_or_scale} | `{c.threat_level}` | {diff_clean} |"
            )

    if report.capital_roadmap:
        cap = report.capital_roadmap
        lines.extend(
            [
                "",
                "## 5. Hardware Valley-of-Death & Capital Roadmap",
                f"- **TRL Progression:** `TRL {cap.current_trl}` → `TRL {cap.target_next_trl}`",
                f"- **Estimated Runway to Next Inflection:** `{cap.estimated_months_to_next_round}`",
                f"- **Estimated Capital Required:** `{cap.estimated_capital_needed}`",
                f"- **Recommended Funding Mix:** `{cap.recommended_funding_mix}`",
            ]
        )
        if cap.certifications_required:
            lines.append("- **Required Certifications:** " + ", ".join(cap.certifications_required))
        if cap.tto_ip_watchpoints:
            lines.append(f"- **University TTO / IP Watchpoints:** {cap.tto_ip_watchpoints}")
        for risk in cap.valley_of_death_risks:
            lines.append(f"- **Valley-of-Death Risk:** {risk}")

    if report.physics_flags:
        lines.extend(["", "## 6. First-Principles Physics & Engineering Checks"])
        for flag in report.physics_flags:
            lines.append(
                f"- **[{flag.severity}] {flag.metric_name}:** Claimed `{flag.claimed_value} {flag.unit}` "
                f"*(Reference: {flag.reference_limit})*. {flag.explanation}"
            )
            lines.append(f"  - *Verify:* {flag.diligence_question}")

    if report.tea_result:
        t = report.tea_result
        lines.extend(
            [
                "",
                f"## 7. Techno-Economic Analysis (Monte Carlo, {t.iterations:,} iterations)",
                f"- **Input Provenance:** `{report.tea_provenance}`",
                f"- **Model Mode:** `{t.mode}` ({t.unit_label})",
                f"- **Cost Distribution:** P10 `{t.p10_cost}` | **P50 `{t.p50_cost}`** | P90 `{t.p90_cost}` {t.unit_label}",
                f"- **Incumbent Benchmark:** `{t.incumbent_benchmark}` {t.unit_label}",
                f"- **Green Premium (P50 - Incumbent):** `{t.green_premium_p50:+.2f}` {t.unit_label}",
                f"- **Probability of Beating Incumbent:** `{t.prob_beats_incumbent * 100:.1f}%`",
            ]
        )
        if t.sensitivity:
            lines.extend(["", "**Top Sensitivity Drivers (Tornado Swing):**"])
            for s in t.sensitivity:
                lines.append(
                    f"- **{s.parameter}:** `{s.low_case_cost}` to `{s.high_case_cost}` {t.unit_label} (swing: `{s.swing}`)"
                )
        for note in t.notes:
            lines.append(f"- {note}")

    if report.prior_art:
        pa = report.prior_art
        lines.extend(
            [
                "",
                "## 8. Scientific Prior Art & Founder Pedigree (OpenAlex)",
                f"- **Novelty / Crowding Signal:** {pa.novelty_signal}",
            ]
        )
        if pa.founders:
            lines.append("- **Founder Academic Profiles:**")
            for f in pa.founders:
                h_str = f", h-index {f.h_index}" if f.h_index is not None else ""
                lines.append(
                    f"  - **{f.name}** ({f.institution}): {f.works_count} works, {f.cited_by_count} citations{h_str}"
                )
        if pa.papers:
            lines.append("- **Relevant Prior-Art Literature:**")
            for p in pa.papers[:6]:
                lines.append(
                    f"  - *{p.title}* ({p.year or 'n/a'}, {p.venue}) — {p.cited_by_count} citations"
                )

    if report.ic_debate:
        lines.extend(["", "## 9. Adversarial Investment Committee Debate"])
        for agent in report.ic_debate:
            lines.append(f"### {agent.role}")
            lines.append(f"> {agent.headline}")
            for pt in agent.key_points:
                lines.append(f"- {pt}")
            if agent.red_flags:
                lines.append("- **Red Flags:** " + "; ".join(agent.red_flags))
            lines.append("")

    if report.grant_fit:
        lines.extend(["## 10. Dutch & EU Non-Dilutive Grant Stack"])
        for g in report.grant_fit:
            lines.append(f"- {g}")

    if report.dutch_vc_matches:
        lines.extend(
            [
                "",
                "## 11. Netherlands / Benelux Co-Investor Syndication Map",
                "",
                "| VC Fund | Hub | Stage Focus | Thesis Fit |",
                "| :--- | :--- | :--- | :--- |",
            ]
        )
        for vc in report.dutch_vc_matches:
            stage_str = " / ".join(s.title() for s in (vc.get("stages") or []))
            lines.append(
                f"| **{vc.get('name', '')}** | {vc.get('city', '')} | {stage_str} | {vc.get('focus_note', '')} |"
            )

    if report.fund_return:
        fr = report.fund_return
        cur = fr.get("currency", "€")
        lines.extend(
            [
                "",
                "## 12. Proposed Deal Terms & Fund-Return Math",
                f"- **Initial Check / Entry Ownership:** `{cur}{fr.get('invested_m', 0)*1000:.0f}K` → `{fr.get('initial_ownership_pct', 0):.2f}%` entry (`{fr.get('exit_ownership_pct', 0):.2f}%` post-{fr.get('effective_dilution_pct', 0):.0f}% effective dilution)",
                f"- **Target Exit (`{cur}{fr.get('target_exit_m', 0):.0f}M`):** `{cur}{fr.get('exit_proceeds_m', 0):.2f}M` proceeds · **`{fr.get('moic', 0):.1f}x MOIC`** · `{fr.get('fund_returned_pct', 0):.1f}%` of fund returned",
                f"- **Thresholds:** `10x MOIC` needs `{cur}{fr.get('exit_needed_for_10x_m', 0):,.0f}M` exit · **`1x Fund-Returner` needs `{cur}{fr.get('exit_needed_for_fund_returner_m', 0):,.0f}M` exit**",
            ]
        )

    if report.diligence_questions:
        lines.extend(["", "## 13. Top Founder Call Diligence Questions"])
        for idx, q in enumerate(report.diligence_questions, start=1):
            lines.append(f"{idx}. {q}")

    lines.append("")
    return "\n".join(lines)


def render_json_memo(report: EvaluationReport) -> str:
    return json.dumps(report.to_dict(), indent=2)


def _esc(text: object) -> str:
    return html.escape(str(text or ""))


def _pill_color(level: str) -> str:
    lvl = level.upper()
    if lvl in {"STRONG_INVEST", "DEEP_DILIGENCE", "LOW", "PLAUSIBLE"}:
        return "#059669"
    if lvl in {"WATCHLIST", "MEDIUM", "AMBITIOUS_VERIFY"}:
        return "#d97706"
    return "#dc2626"


def render_html_memo(report: EvaluationReport) -> str:
    """Render a boardroom-ready, print-to-PDF HTML Investment Committee Memo."""
    verdict_bg = _pill_color(report.verdict)

    scorecard_rows = ""
    for dim in report.scorecard:
        bar_w = max(5, min(100, int(dim.score * 10)))
        bar_color = "#059669" if dim.score >= 7.0 else ("#d97706" if dim.score >= 5.5 else "#dc2626")
        scorecard_rows += f"""
        <tr>
          <td><strong>{_esc(dim.name)}</strong></td>
          <td style="text-align:center;">{int(dim.weight * 100)}%</td>
          <td style="text-align:center;"><strong>{dim.score:.1f}</strong>/10
            <div class="bar-bg"><div class="bar-fill" style="width:{bar_w}%;background:{bar_color};"></div></div>
          </td>
          <td>{_esc(dim.rationale)}</td>
        </tr>"""

    competitor_rows = ""
    for c in report.competitors:
        c_col = _pill_color("HIGH" if c.threat_level == "HIGH" else ("MEDIUM" if c.threat_level == "MEDIUM" else "LOW"))
        competitor_rows += f"""
        <tr>
          <td><strong>{_esc(c.name)}</strong></td>
          <td>{_esc(c.category)}</td>
          <td>{_esc(c.stage_or_scale)}</td>
          <td><span class="pill" style="background:{c_col};">{_esc(c.threat_level)}</span></td>
          <td>{_esc(c.differentiation)}</td>
        </tr>"""

    capital_html = ""
    if report.capital_roadmap:
        cap = report.capital_roadmap
        certs = ", ".join(_esc(x) for x in cap.certifications_required) or "Verify sector certifications"
        risks_li = "".join(f"<li>{_esc(r)}</li>" for r in cap.valley_of_death_risks)
        capital_html = f"""
        <div class="section">
          <h2>Hardware Valley-of-Death &amp; Capital Roadmap</h2>
          <div class="kpi-grid">
            <div class="kpi"><div class="kpi-label">TRL Jump</div><div class="kpi-val">TRL {cap.current_trl} → {cap.target_next_trl}</div></div>
            <div class="kpi"><div class="kpi-label">Runway Needed</div><div class="kpi-val">{_esc(cap.estimated_months_to_next_round)}</div></div>
            <div class="kpi"><div class="kpi-label">Capital Needed</div><div class="kpi-val">{_esc(cap.estimated_capital_needed)}</div></div>
            <div class="kpi"><div class="kpi-label">Target Mix</div><div class="kpi-val">{_esc(cap.recommended_funding_mix)}</div></div>
          </div>
          <p><strong>Certifications Required:</strong> {certs}</p>
          <p><strong>University TTO / IP Watchpoints:</strong> {_esc(cap.tto_ip_watchpoints)}</p>
          <ul>{risks_li}</ul>
        </div>"""

    tea_html = ""
    if report.tea_result:
        t = report.tea_result
        sens_li = "".join(
            f"<li><strong>{_esc(s.parameter)}:</strong> {s.low_case_cost} – {s.high_case_cost} {_esc(t.unit_label)} (swing {s.swing})</li>"
            for s in t.sensitivity
        )
        tea_html = f"""
        <div class="section">
          <h2>Techno-Economic Analysis (Monte Carlo · {t.iterations:,} Runs)</h2>
          <div class="kpi-grid">
            <div class="kpi"><div class="kpi-label">P10 / P50 / P90 ({_esc(t.unit_label)})</div><div class="kpi-val">{t.p10_cost} / <strong>{t.p50_cost}</strong> / {t.p90_cost}</div></div>
            <div class="kpi"><div class="kpi-label">Incumbent Benchmark</div><div class="kpi-val">{t.incumbent_benchmark} {_esc(t.unit_label)}</div></div>
            <div class="kpi"><div class="kpi-label">Green Premium (P50)</div><div class="kpi-val">{t.green_premium_p50:+.2f} {_esc(t.unit_label)}</div></div>
            <div class="kpi"><div class="kpi-label">Parity Probability</div><div class="kpi-val">{t.prob_beats_incumbent * 100:.1f}%</div></div>
          </div>
          <ul>{sens_li}</ul>
        </div>"""

    debate_html = ""
    for ag in report.ic_debate:
        pts = "".join(f"<li>{_esc(p)}</li>" for p in ag.key_points)
        rfs = "".join(f"<li class='rf'>🚩 {_esc(r)}</li>" for r in ag.red_flags)
        debate_html += f"""
        <div class="card">
          <h3>{_esc(ag.role)}</h3>
          <p class="headline">{_esc(ag.headline)}</p>
          <ul>{pts}{rfs}</ul>
        </div>"""

    fund_html = ""
    if report.fund_return:
        fr = report.fund_return
        cur = _esc(fr.get("currency", "€"))
        fund_html = f"""
        <div class="section">
          <h2>Proposed Deal Terms &amp; Fund-Return Math</h2>
          <div class="kpi-grid">
            <div class="kpi"><div class="kpi-label">Entry → Exit Ownership</div><div class="kpi-val">{fr.get('initial_ownership_pct', 0):.2f}% → {fr.get('exit_ownership_pct', 0):.2f}%</div></div>
            <div class="kpi"><div class="kpi-label">Target MOIC ({cur}{fr.get('target_exit_m', 0):.0f}M Exit)</div><div class="kpi-val">{fr.get('moic', 0):.1f}x ({cur}{fr.get('exit_proceeds_m', 0):.1f}M)</div></div>
            <div class="kpi"><div class="kpi-label">% of Fund Returned</div><div class="kpi-val">{fr.get('fund_returned_pct', 0):.1f}%</div></div>
            <div class="kpi"><div class="kpi-label">1x Fund-Returner Exit</div><div class="kpi-val">{cur}{fr.get('exit_needed_for_fund_returner_m', 0):,.0f}M</div></div>
          </div>
        </div>"""

    questions_li = "".join(f"<li>{_esc(q)}</li>" for q in report.diligence_questions)
    grants_li = "".join(f"<li>{_esc(g)}</li>" for g in report.grant_fit)
    nl_vc_rows = ""
    for vc in report.dutch_vc_matches:
        stage_str = " / ".join(s.title() for s in (vc.get("stages") or []))
        nl_vc_rows += f"""
        <tr>
          <td><strong>{_esc(vc.get('name'))}</strong></td>
          <td>{_esc(vc.get('city'))}</td>
          <td>{_esc(stage_str)}</td>
          <td>{_esc(vc.get('focus_note'))}</td>
        </tr>"""

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<title>IC Memo — {_esc(report.startup_name)}</title>
<style>
  body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; color: #111827; max-width: 920px; margin: 28px auto; padding: 0 24px; line-height: 1.5; }}
  .header {{ border-bottom: 3px solid #111827; padding-bottom: 14px; margin-bottom: 20px; display: flex; justify-content: space-between; align-items: flex-start; gap: 16px; }}
  .title {{ font-size: 26px; font-weight: 800; margin: 0 0 6px 0; }}
  .meta {{ font-size: 13px; color: #4b5563; }}
  .pill {{ display: inline-block; color: #fff; font-weight: 700; font-size: 12px; padding: 4px 10px; border-radius: 999px; margin-right: 6px; }}
  .score-box {{ text-align: right; min-width: 150px; }}
  .score-big {{ font-size: 32px; font-weight: 800; color: #111827; line-height: 1.1; }}
  h2 {{ font-size: 17px; text-transform: uppercase; letter-spacing: 0.04em; color: #1f2937; border-bottom: 1px solid #e5e7eb; padding-bottom: 4px; margin-top: 24px; }}
  h3 {{ font-size: 15px; margin: 0 0 4px 0; }}
  table {{ width: 100%; border-collapse: collapse; margin-top: 10px; font-size: 13px; }}
  th, td {{ border: 1px solid #e5e7eb; padding: 8px 10px; text-align: left; vertical-align: top; }}
  th {{ background: #f9fafb; font-weight: 700; }}
  .bar-bg {{ width: 80px; height: 6px; background: #e5e7eb; border-radius: 3px; margin: 4px auto 0; }}
  .bar-fill {{ height: 6px; border-radius: 3px; }}
  .kpi-grid {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 10px; margin: 12px 0; }}
  .kpi {{ border: 1px solid #e5e7eb; border-radius: 8px; padding: 10px; background: #f9fafb; }}
  .kpi-label {{ font-size: 11px; color: #6b7280; text-transform: uppercase; }}
  .kpi-val {{ font-size: 14px; font-weight: 700; margin-top: 3px; }}
  .card {{ border: 1px solid #e5e7eb; border-radius: 8px; padding: 12px 14px; margin-bottom: 10px; page-break-inside: avoid; }}
  .headline {{ font-style: italic; color: #374151; margin: 4px 0 8px 0; }}
  .rf {{ color: #b91c1c; }}
  .section {{ page-break-inside: avoid; }}
  @media print {{
    body {{ margin: 0; max-width: 100%; }}
    .no-print {{ display: none; }}
  }}
</style>
</head>
<body>
  <div class="header">
    <div>
      <div class="meta">INVESTMENT COMMITTEE MEMORANDUM · DEEPTECH &amp; CLIMATE PRE-SEED / SEED</div>
      <h1 class="title">{_esc(report.startup_name)}</h1>
      <div style="margin-top:6px;">
        <span class="pill" style="background:{verdict_bg};">{_esc(report.verdict)}</span>
        <span class="pill" style="background:#2563eb;">TRL {report.trl_estimate}/9</span>
        <span class="pill" style="background:{_pill_color(report.science_risk)};">Science: {_esc(report.science_risk)}</span>
        <span class="pill" style="background:{_pill_color(report.engineering_risk)};">Eng: {_esc(report.engineering_risk)}</span>
        <span class="pill" style="background:{_pill_color(report.commercial_risk)};">Comm: {_esc(report.commercial_risk)}</span>
      </div>
      <div class="meta" style="margin-top:8px;">Stage: <strong>{_esc(report.stage)}</strong> · Sector: <strong>{_esc(report.sector)}</strong> · Data Confidence: <strong>{report.data_confidence_pct}% ({_esc(report.data_confidence_label)})</strong> · Evaluated: {_esc(report.evaluated_at_utc)}</div>
    </div>
    <div class="score-box">
      <div class="meta">WEIGHTED SCORE</div>
      <div class="score-big">{report.overall_score:.2f}<span style="font-size:15px;color:#6b7280;"> / 10</span></div>
    </div>
  </div>

  <div class="section">
    <h2>Executive Summary</h2>
    <p>{_esc(report.executive_summary)}</p>
  </div>

  <div class="section">
    <h2>Pre-Seed / Seed DeepTech Scorecard</h2>
    <table>
      <thead><tr><th>Dimension</th><th style="text-align:center;">Weight</th><th style="text-align:center;">Score</th><th>Evidence-Backed Rationale</th></tr></thead>
      <tbody>{scorecard_rows}</tbody>
    </table>
  </div>

  {f'<div class="section"><h2>Competitive Landscape &amp; Comps Matrix</h2><table><thead><tr><th>Company</th><th>Category</th><th>Stage / Scale</th><th>Threat</th><th>Differentiation</th></tr></thead><tbody>{competitor_rows}</tbody></table></div>' if competitor_rows else ''}

  {capital_html}
  {tea_html}

  <div class="section">
    <h2>Adversarial Investment Committee Debate</h2>
    {debate_html}
  </div>

  {f'<div class="section"><h2>Dutch &amp; EU Non-Dilutive Grant Stack</h2><ul>{grants_li}</ul></div>' if grants_li else ''}

  {f'<div class="section"><h2>Netherlands / Benelux Co-Investor Syndication Map</h2><table><thead><tr><th>Fund</th><th>Hub</th><th>Stage Focus</th><th>Mandate Fit</th></tr></thead><tbody>{nl_vc_rows}</tbody></table></div>' if nl_vc_rows else ''}
  {fund_html}

  <div class="section">
    <h2>Top Founder Call Diligence Questions</h2>
    <ol>{questions_li}</ol>
  </div>
</body>
</html>"""
