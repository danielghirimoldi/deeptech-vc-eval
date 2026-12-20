"""Deterministic VC Deal Terms, Dilution & Fund-Return Math Simulator.

Models Pre-Seed / Seed SAFE or priced-round entry ownership, DeepTech multi-round
dilution, non-dilutive grant dilution savings, MOIC, and Fund-Returner thresholds.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List


@dataclass
class DealTermsInput:
    """Inputs for VC ownership, dilution, and fund-return modeling."""

    fund_size_m: float = 50.0
    check_size_k: float = 500.0
    post_money_cap_m: float = 6.0
    future_dilution_pct: float = 55.0  # Typical DeepTech dilution Pre-Seed -> Exit
    grant_dilution_offset_pct: float = 0.0  # Dilution avoided via EIC / Horizon / SBIR grants
    target_exit_m: float = 300.0
    currency: str = "€"

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class ExitScenario:
    """Single exit outcome row for VC return sensitivity table."""

    label: str
    exit_valuation_m: float
    proceeds_m: float
    moic: float
    fund_returned_pct: float

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class FundReturnResult:
    """Complete deterministic output of VC deal terms & fund-return analysis."""

    currency: str
    initial_ownership_pct: float
    effective_dilution_pct: float
    exit_ownership_pct: float
    invested_m: float
    target_exit_m: float
    exit_proceeds_m: float
    moic: float
    fund_returned_pct: float
    exit_needed_for_10x_m: float
    exit_needed_for_fund_returner_m: float
    scenarios: List[ExitScenario] = field(default_factory=list)
    vc_notes: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            **asdict(self),
            "scenarios": [s.to_dict() for s in self.scenarios],
        }


def suggest_deal_terms_for_startup(
    stage: str,
    trl: int,
    sector: str,
    fund_size_m: float = 50.0,
    currency: str = "€",
) -> DealTermsInput:
    """Return realistic Pre-Seed/Seed DeepTech benchmark deal terms based on stage, TRL & sector."""
    is_seed = "seed" in (stage or "").lower() and "pre" not in (stage or "").lower()
    is_hardware_heavy = (sector or "").lower() in {"electronic_engineering", "energy_engineering", "sustainability"}

    if is_seed:
        check_k = 1000.0
        post_cap = 12.0 if trl >= 6 else 9.0
        dilution = 48.0 if is_hardware_heavy else 42.0
        grant_offset = 6.0 if is_hardware_heavy else 2.0
        target_exit = 400.0
    else:
        check_k = 500.0
        post_cap = 6.0 if trl >= 4 else 4.5
        dilution = 60.0 if is_hardware_heavy else 52.0
        grant_offset = 10.0 if is_hardware_heavy else 4.0
        target_exit = 300.0

    return DealTermsInput(
        fund_size_m=fund_size_m,
        check_size_k=check_k,
        post_money_cap_m=post_cap,
        future_dilution_pct=dilution,
        grant_dilution_offset_pct=grant_offset,
        target_exit_m=target_exit,
        currency=currency,
    )


def simulate_fund_returns(terms: DealTermsInput) -> FundReturnResult:
    """Calculate ownership, dilution, MOIC, and Fund-Returner exit thresholds."""
    fund_m = max(1.0, float(terms.fund_size_m))
    invested_m = max(0.01, float(terms.check_size_k) / 1000.0)
    post_cap_m = max(invested_m * 1.05, float(terms.post_money_cap_m))
    eff_dilution = max(
        0.0,
        min(90.0, float(terms.future_dilution_pct) - max(0.0, float(terms.grant_dilution_offset_pct))),
    )

    initial_own = invested_m / post_cap_m  # fraction 0-1
    exit_own = initial_own * (1.0 - (eff_dilution / 100.0))

    target_exit = max(1.0, float(terms.target_exit_m))
    proceeds_m = target_exit * exit_own
    moic = proceeds_m / invested_m
    fund_returned_pct = (proceeds_m / fund_m) * 100.0

    exit_for_10x = (10.0 * invested_m) / max(1e-6, exit_own)
    exit_for_fund = fund_m / max(1e-6, exit_own)

    scenario_defs = [
        ("Acqui-Hire / Downside", max(15.0, post_cap_m * 3.0)),
        ("Strategic Industrial M&A", max(100.0, target_exit * 0.6)),
        ("Target Exit Case", target_exit),
        ("Category Winner / Breakout", max(target_exit * 2.5, 750.0)),
        ("Unicorn Exit", max(1000.0, exit_for_fund)),
    ]
    # Deduplicate close exit values and sort ascending
    scenarios: List[ExitScenario] = []
    for label, ex_val in scenario_defs:
        p = ex_val * exit_own
        scenarios.append(
            ExitScenario(
                label=label,
                exit_valuation_m=round(ex_val, 1),
                proceeds_m=round(p, 2),
                moic=round(p / invested_m, 2),
                fund_returned_pct=round((p / fund_m) * 100.0, 1),
            )
        )

    notes: List[str] = []
    cur = terms.currency
    if initial_own * 100.0 < 5.0:
        notes.append(
            f"Low initial ownership ({initial_own * 100:.1f}%): requires a {cur}{exit_for_fund:,.0f}M exit "
            "to return the fund unless you defend ownership via Series A/B pro-rata."
        )
    elif initial_own * 100.0 >= 10.0:
        notes.append(
            f"Strong lead-investor ownership ({initial_own * 100:.1f}%): gives meaningful fund-returner leverage."
        )
    else:
        notes.append(
            f"Standard Pre-Seed/Seed co-lead ownership ({initial_own * 100:.1f}%)."
        )

    if post_cap_m > 12.0:
        notes.append(
            f"Rich entry cap ({cur}{post_cap_m:.1f}M post-money) for Pre-Seed/Seed hardware—verify TRL >= 5 or signed commercial LOIs."
        )

    if terms.grant_dilution_offset_pct > 0:
        notes.append(
            f"Non-dilutive grants (EIC / Horizon / SBIR) reduce effective dilution by {terms.grant_dilution_offset_pct:.0f} pts, "
            f"improving final exit ownership to {exit_own * 100:.2f}%."
        )

    if exit_for_fund <= 1000.0:
        notes.append(
            f"Fund-Returner Check: Passes — a {cur}{exit_for_fund:,.0f}M exit returns 100% of your {cur}{fund_m:.0f}M fund."
        )
    else:
        notes.append(
            f"Fund-Returner Check: Steep — requires a {cur}{exit_for_fund:,.0f}M+ exit to return the entire {cur}{fund_m:.0f}M fund."
        )

    return FundReturnResult(
        currency=cur,
        initial_ownership_pct=round(initial_own * 100.0, 2),
        effective_dilution_pct=round(eff_dilution, 1),
        exit_ownership_pct=round(exit_own * 100.0, 2),
        invested_m=round(invested_m, 3),
        target_exit_m=round(target_exit, 1),
        exit_proceeds_m=round(proceeds_m, 2),
        moic=round(moic, 2),
        fund_returned_pct=round(fund_returned_pct, 1),
        exit_needed_for_10x_m=round(exit_for_10x, 1),
        exit_needed_for_fund_returner_m=round(exit_for_fund, 1),
        scenarios=scenarios,
        vc_notes=notes,
    )
