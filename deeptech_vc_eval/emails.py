"""Institutional VC Founder Communication Templates (Zero-Cost, Grounded in Report).

Generates three copy-paste founder emails directly from an EvaluationReport:
  1. High-reply Cold Outreach Email (referencing technical edge / prior art)
  2. Data-Room & Diligence Request Email (listing exact missing evidence & physics checks)
  3. Constructive, Non-Bridge-Burning Pass Email
"""

from __future__ import annotations

from typing import Dict, List

from .models import EvaluationReport


def generate_founder_emails(
    report: EvaluationReport,
    fund_name: str = "Our Fund",
    sender_name: str = "[Your Name]",
) -> Dict[str, str]:
    """Build Cold Outreach, Data-Room Request, and Constructive Pass email drafts."""
    sector_label = report.sector.replace("_", " ")
    startup = report.startup_name

    # 1. Cold Outreach Email
    prior_hook = ""
    if report.prior_art and report.prior_art.papers:
        top_paper = report.prior_art.papers[0]
        prior_hook = f" (and recent research around '{top_paper.title[:70]}')"

    outreach = f"""Subject: {startup} × {fund_name} — quick intro on your {sector_label} work

Hi [Founder Name],

I came across {startup} while tracking early-stage {sector_label} teams across Europe{prior_hook}. Your approach at TRL {report.trl_estimate} caught my attention—especially how it tackles unit-cost parity and real-world deployment bottlenecks in this space.

At {fund_name}, we focus on Pre-Seed and Seed Sustainability, Energy, and DeepTech teams. Would you be open to a quick 15–20 minute intro call next week to learn more about your technical roadmap and upcoming round?

Best regards,
{sender_name}
{fund_name}"""

    # 2. Data-Room & Diligence Request Email
    missing_items: List[str] = []
    if report.tea_provenance != "VERIFIED_USER_OR_DOC":
        missing_items.append("Component-level BOM CSV / unit-cost model at pilot (100 units) vs. commercial scale (10k+ units)")
    for flag in report.physics_flags:
        if flag.severity in {"CRITICAL_PHYSICS_VIOLATION", "AMBITIOUS_VERIFY"}:
            missing_items.append(f"Certified lab test data for {flag.metric_name} ({flag.claimed_value} {flag.unit}): {flag.diligence_question}")
    if report.capital_roadmap and report.capital_roadmap.certifications_required:
        certs = ", ".join(report.capital_roadmap.certifications_required[:3])
        missing_items.append(f"Certification & regulatory timeline/budget ({certs}) plus any university TTO licensing summary")
    for q in report.diligence_questions[:3]:
        missing_items.append(q)

    bullet_block = "\n".join(f"- {item}" for item in missing_items[:6]) or "- Latest pitch deck, BOM breakdown, and lab test logs"

    data_room = f"""Subject: {startup} — follow-up & technical diligence items

Hi [Founder Name],

Thank you for sharing {startup} with us—we are excited by the problem you are tackling in {sector_label} and would love to move into deeper technical and techno-economic diligence.

Ahead of our next conversation, could you share any available materials covering the points below?
{bullet_block}

Even rough working drafts or lab logs are completely fine at {report.stage} stage. Let me know what times work next week for a 30-minute technical deep dive.

Best regards,
{sender_name}
{fund_name}"""

    # 3. Constructive Pass Email
    bear_reason = "the current technical scaling and capital-intensity risk profile relative to our fund's mandate"
    for agent in report.ic_debate:
        if agent.stance == "BEAR_SKEPTIC" and agent.headline:
            bear_reason = agent.headline.rstrip(".")
            break

    pass_email = f"""Subject: Following up on {startup}

Hi [Founder Name],

Thank you again for taking the time to share {startup} with us. We genuinely admire what your team is building in {sector_label}.

After reviewing the opportunity with our investment team, we have decided not to move forward at this stage. Specifically, our primary hesitation came down to: {bear_reason}.

Given how much can change once early field pilots and unit-cost milestones come together, we would love to stay in touch—especially once you have third-party pilot validation or signed commercial LOIs ahead of your next round. Wishing you and the team strong momentum!

Best regards,
{sender_name}
{fund_name}"""

    return {
        "cold_outreach": outreach.strip(),
        "data_room_request": data_room.strip(),
        "constructive_pass": pass_email.strip(),
    }
