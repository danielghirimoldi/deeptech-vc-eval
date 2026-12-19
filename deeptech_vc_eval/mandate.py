"""Mandate gate enforcing Pre-Seed / Seed focus on Sustainability, Electronics,
Energy Engineering, and General Tech while strictly excluding FinTech.
"""

from __future__ import annotations

import re
from typing import Dict, List, Tuple

from .models import MandateResult

ALLOWED_STAGES = {"pre-seed", "preseed", "pre_seed", "seed"}

TARGET_SECTORS = {
    "sustainability": [
        "sustainability",
        "climate",
        "carbon",
        "decarbonization",
        "recycling",
        "circular economy",
        "direct air capture",
        "dac",
        "water treatment",
        "methane",
        "bioplastics",
        "green materials",
        "lca",
        "emissions",
    ],
    "electronic_engineering": [
        "electronic",
        "semiconductor",
        "asic",
        "fpga",
        "pcb",
        "sensor",
        "mems",
        "photonics",
        "embedded",
        "silicon",
        "sic",
        "gan",
        "power electronics",
        "inverter",
        "microcontroller",
        "lidar",
        "hardware",
        "rf",
        "edge compute",
    ],
    "energy_engineering": [
        "energy",
        "battery",
        "solid-state",
        "electrolyzer",
        "hydrogen",
        "solar",
        "photovoltaic",
        "wind turbine",
        "grid",
        "microgrid",
        "bess",
        "storage",
        "nuclear",
        "fusion",
        "geothermal",
        "heat pump",
        "thermal storage",
        "power plant",
        "lcoe",
        "lcos",
    ],
    "general_tech": [
        "robotics",
        "autonomy",
        "ai",
        "machine learning",
        "materials science",
        "industrial",
        "manufacturing",
        "quantum",
        "aerospace",
        "telecom",
        "software",
        "compute",
        "saas",
        "deep tech",
        "deeptech",
    ],
}

FINTECH_EXCLUSION_PATTERNS = [
    r"\bfintech\b",
    r"\bneobank\b",
    r"\bpayment gateway\b",
    r"\bpayments platform\b",
    r"\bcrypto\b",
    r"\bdefi\b",
    r"\bblockchain trading\b",
    r"\bstablecoin\b",
    r"\binsurtech\b",
    r"\bbuy now pay later\b",
    r"\bbnpl\b",
    r"\bcredit scoring\b",
    r"\bmortgage lending\b",
    r"\bwealth management\b",
    r"\brobo-advisor\b",
    r"\bbrokerage\b",
    r"\bhigh-frequency trading\b",
    r"\bforex\b",
    r"\bopen banking\b",
    r"\bpayday loan\b",
]


def normalize_stage(stage: str) -> str:
    return re.sub(r"[\s\-_]+", "-", stage.strip().lower())


def _detect_sector(text: str, sector_hint: str) -> Tuple[str, Dict[str, int]]:
    lowered = text.lower()
    scores: Dict[str, int] = {}
    for sector, keywords in TARGET_SECTORS.items():
        scores[sector] = sum(1 for kw in keywords if kw in lowered)

    best_sector = max(scores, key=lambda k: scores[k])
    if scores[best_sector] > 0:
        return best_sector, scores
    hint_clean = sector_hint.strip().lower().replace(" ", "_")
    if hint_clean in TARGET_SECTORS:
        return hint_clean, scores
    return "general_tech", scores


def check_mandate(
    stage: str,
    sector_hint: str,
    text_corpus: str,
    llm_is_fintech: bool = False,
) -> MandateResult:
    """Evaluate whether a startup fits the Pre-Seed/Seed DeepTech/Climate mandate."""
    reasons: List[str] = []

    stage_norm = normalize_stage(stage)
    stage_match = stage_norm in {"pre-seed", "preseed", "seed"}
    if stage_match:
        reasons.append(f"Stage '{stage}' matches Pre-Seed/Seed focus.")
    else:
        reasons.append(
            f"Stage '{stage}' is outside target Pre-Seed/Seed mandate."
        )

    combined = f"{sector_hint} {text_corpus}".lower()
    matched_fintech = [
        pat for pat in FINTECH_EXCLUSION_PATTERNS if re.search(pat, combined)
    ]
    fintech_excluded = bool(matched_fintech) or llm_is_fintech or (
        "fintech" in sector_hint.strip().lower()
    )
    if fintech_excluded:
        reasons.append(
            "Hard exclusion triggered: startup appears to be FinTech / financial services."
        )

    detected_sector, scores = _detect_sector(combined, sector_hint)
    sector_match = (not fintech_excluded) and (
        detected_sector in TARGET_SECTORS
        or sum(scores.values()) > 0
    )
    if sector_match:
        reasons.append(f"Sector aligned with target vertical: '{detected_sector}'.")
    elif not fintech_excluded:
        reasons.append("No clear technical/sustainability/engineering sector alignment detected.")

    in_mandate = stage_match and sector_match and not fintech_excluded

    return MandateResult(
        in_mandate=in_mandate,
        stage_match=stage_match,
        sector_match=sector_match,
        fintech_excluded=fintech_excluded,
        detected_sector="fintech" if fintech_excluded else detected_sector,
        reasons=reasons,
    )
