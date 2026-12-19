"""Netherlands & Randstad DeepTech/Climate VC Ecosystem & Non-Dilutive Grant Matcher.

Tailored around Utrecht (primary hub) + Amsterdam, Delft, Rotterdam, The Hague,
Wageningen (<=50 min rail), with Eindhoven/Brainport tagged as optional outer radius.
All entries are public ecosystem facts useful both for syndication/co-investor mapping
and targeted VC career outreach.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any, Dict, List


@dataclass
class DutchVCProfile:
    """Public profile of an active Pre-Seed/Seed DeepTech or Climate VC in the Netherlands."""

    name: str
    city: str
    commute_from_utrecht: str
    stages: List[str]
    sectors: List[str]
    focus_note: str
    website: str

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


DUTCH_DEEPTECH_VCS: List[DutchVCProfile] = [
    DutchVCProfile(
        name="ROM Utrecht Region",
        city="Utrecht",
        commute_from_utrecht="0–15 min (local)",
        stages=["pre-seed", "seed"],
        sectors=["sustainability", "energy_engineering", "general_tech"],
        focus_note="Regional development fund backing Utrecht-region energy transition, sustainability, and digital/health tech.",
        website="https://www.romutrechtregion.nl",
    ),
    DutchVCProfile(
        name="SET Ventures",
        city="Amsterdam",
        commute_from_utrecht="~25 min train",
        stages=["seed", "pre-seed"],
        sectors=["energy_engineering", "sustainability"],
        focus_note="Europe's leading specialist energy-transition VC (grid software, storage, electrification, smart energy).",
        website="https://www.setventures.com",
    ),
    DutchVCProfile(
        name="Forward.One",
        city="Amsterdam",
        commute_from_utrecht="~25 min train",
        stages=["pre-seed", "seed"],
        sectors=["electronic_engineering", "energy_engineering", "general_tech"],
        focus_note="Dedicated high-tech hardware, robotics, semiconductors, photonics, and industrial DeepTech VC.",
        website="https://www.forward.one",
    ),
    DutchVCProfile(
        name="Innovation Industries",
        city="Amsterdam / Eindhoven",
        commute_from_utrecht="~25 min (Amsterdam HQ)",
        stages=["pre-seed", "seed"],
        sectors=["electronic_engineering", "energy_engineering", "sustainability", "general_tech"],
        focus_note="Major Dutch DeepTech VC partnering closely with TU Delft, TU/e, UT, WUR, and TNO on hardware, semis & climate.",
        website="https://www.innovationindustries.com",
    ),
    DutchVCProfile(
        name="SHIFT Invest",
        city="Amstelveen (Amsterdam)",
        commute_from_utrecht="~35 min",
        stages=["pre-seed", "seed"],
        sectors=["sustainability", "energy_engineering"],
        focus_note="Impact VC focused on climate tech, circular materials, clean energy, and sustainable agrifood/water.",
        website="https://www.shiftinvest.com",
    ),
    DutchVCProfile(
        name="Positron Ventures",
        city="Amsterdam",
        commute_from_utrecht="~25 min train",
        stages=["pre-seed", "seed"],
        sectors=["electronic_engineering", "energy_engineering", "general_tech"],
        focus_note="European Pre-Seed DeepTech fund backing scientific founders in photonics, quantum, compute & materials.",
        website="https://www.positron.ventures",
    ),
    DutchVCProfile(
        name="Rubio Impact Ventures",
        city="Amsterdam",
        commute_from_utrecht="~25 min train",
        stages=["seed", "pre-seed"],
        sectors=["sustainability", "energy_engineering"],
        focus_note="Leading Dutch impact VC backing scalable circularity, decarbonization, and clean-tech solutions.",
        website="https://www.rubio.vc",
    ),
    DutchVCProfile(
        name="UNIIQ (Zuid-Holland Proof-of-Concept)",
        city="Delft / Rotterdam",
        commute_from_utrecht="~45 min train",
        stages=["pre-seed"],
        sectors=["sustainability", "electronic_engineering", "energy_engineering", "general_tech"],
        focus_note="€350K Pre-Seed proof-of-concept fund closely tied to TU Delft, YES!Delft, and Erasmus/Leiden spinouts.",
        website="https://www.uniiq.nl",
    ),
    DutchVCProfile(
        name="4impact",
        city="The Hague",
        commute_from_utrecht="~40 min train",
        stages=["seed", "pre-seed"],
        sectors=["sustainability", "energy_engineering", "general_tech"],
        focus_note="Digital & tech-for-good VC focusing on climate/environment and circularity across the Benelux/DACH.",
        website="https://www.4impact.vc",
    ),
    DutchVCProfile(
        name="Invest-NL",
        city="Amsterdam",
        commute_from_utrecht="~25 min train",
        stages=["seed"],
        sectors=["sustainability", "energy_engineering", "electronic_engineering"],
        focus_note="Dutch National Promotional Institution co-investing in capital-intensive energy transition & DeepTech scale-ups.",
        website="https://www.invest-nl.nl",
    ),
    DutchVCProfile(
        name="DeepTechXL",
        city="Eindhoven (Outer Radius)",
        commute_from_utrecht="~50 min direct train",
        stages=["pre-seed", "seed"],
        sectors=["electronic_engineering", "energy_engineering", "general_tech"],
        focus_note="Brainport DeepTech fund (ASML/Philips/TNO roots) backing photonics, semiconductors, and advanced hardware.",
        website="https://www.deeptechxl.com",
    ),
]


def match_dutch_vcs(
    sector: str,
    stage: str = "pre-seed",
    include_eindhoven: bool = True,
    max_results: int = 6,
) -> List[DutchVCProfile]:
    """Return the best-fitting Dutch DeepTech/Climate VCs (prioritizing Utrecht/Randstad)."""
    sec = (sector or "general_tech").strip().lower()
    stg = "seed" if "seed" in (stage or "").lower() and "pre" not in (stage or "").lower() else "pre-seed"

    scored: List[tuple] = []
    for vc in DUTCH_DEEPTECH_VCS:
        if not include_eindhoven and "eindhoven" in vc.city.lower() and "amsterdam" not in vc.city.lower():
            continue
        score = 0
        if sec in vc.sectors:
            score += 3
        if stg in vc.stages:
            score += 2
        # Slight proximity preference for Utrecht / Amsterdam / Delft / The Hague
        if "utrecht" in vc.city.lower():
            score += 2
        elif any(c in vc.city.lower() for c in ("amsterdam", "delft", "hague", "rotterdam")):
            score += 1
        if score >= 3:
            scored.append((score, vc))

    scored.sort(key=lambda x: x[0], reverse=True)
    return [vc for _, vc in scored[:max_results]]


def get_dutch_grant_stack(sector: str, stage: str = "pre-seed") -> List[str]:
    """Return high-fit Dutch + EU non-dilutive R&D grant instruments for Pre-Seed/Seed DeepTech."""
    grants = [
        "WBSO (RVO): ~36% R&D payroll tax reduction for Dutch startups (first €350K R&D wage costs).",
        "MIT Scheme (RVO / Regional): Feasibility grants (€20K) & R&D collaboration grants (up to €350K).",
    ]
    if "pre" in (stage or "").lower():
        grants.append(
            "NWO Take-off Phase 1 (€40K feasibility) & Phase 2 (€250K early-stage loan) — ideal for Dutch university spinouts (UU, TU Delft, WUR, UvA, TU/e)."
        )
        grants.append(
            "Regional Proof-of-Concept Funds: ROM Utrecht Region / UNIIQ (€350K, Delft/ZH) / InnovationQuarter."
        )
    else:
        grants.append(
            "RVO Innovation Credit (Innovatiekrediet): Risk-bearing R&D loan covering up to 35–45% of technical development costs."
        )
        grants.append(
            "Invest-NL DeepTech / Energy Transition co-investment alongside Seed equity."
        )

    if sector in {"energy_engineering", "sustainability"}:
        grants.append(
            "RVO DEI+ (Demonstratie Energie- en Klimaatinnovatie) & TSE Energy Research grants for pilot hardware."
        )
    grants.append(
        "EU EIC Pathfinder / EIC Accelerator (up to €2.5M grant + equity) & Horizon Europe Cluster 5 (Climate/Energy)."
    )
    return grants
