"""Custom Fund Thesis & Scorecard Weights configuration (persisted locally as JSON)."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict

DEFAULT_THESIS_PATH = Path(__file__).resolve().parents[1] / "fund_thesis.json"

DEFAULT_WEIGHTS: Dict[str, float] = {
    "Technical & Physics Feasibility": 0.25,
    "Founder-Tech-Market Fit": 0.25,
    "Techno-Economics & Green Premium": 0.20,
    "IP Moat & Competitive Landscape": 0.15,
    "Capital Path & Go-To-Market": 0.15,
}


@dataclass
class FundThesisConfig:
    """User-customizable VC fund thesis and weighted scorecard rules."""

    fund_name: str = "NL / Randstad DeepTech & Climate VC"
    target_check_size: str = "€250K – €1.5M"
    target_geography: str = "Netherlands (Utrecht / Amsterdam / Delft / Rotterdam + Brainport) & Benelux"
    weights: Dict[str, float] = field(default_factory=lambda: dict(DEFAULT_WEIGHTS))

    def normalized_weights(self) -> Dict[str, float]:
        """Ensure scorecard weights always sum cleanly to 1.0."""
        raw = {k: max(0.0, float(self.weights.get(k, DEFAULT_WEIGHTS[k]))) for k in DEFAULT_WEIGHTS}
        total = sum(raw.values())
        if total <= 0:
            return dict(DEFAULT_WEIGHTS)
        return {k: round(v / total, 4) for k, v in raw.items()}

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def load_fund_thesis(path: Path = DEFAULT_THESIS_PATH) -> FundThesisConfig:
    """Load saved fund thesis from local JSON, falling back to canonical defaults."""
    if not path.exists():
        return FundThesisConfig()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        weights = dict(DEFAULT_WEIGHTS)
        if isinstance(data.get("weights"), dict):
            for k in DEFAULT_WEIGHTS:
                if k in data["weights"]:
                    weights[k] = float(data["weights"][k])
        return FundThesisConfig(
            fund_name=str(data.get("fund_name") or FundThesisConfig.fund_name),
            target_check_size=str(data.get("target_check_size") or FundThesisConfig.target_check_size),
            target_geography=str(data.get("target_geography") or FundThesisConfig.target_geography),
            weights=weights,
        )
    except Exception:
        return FundThesisConfig()


def save_fund_thesis(config: FundThesisConfig, path: Path = DEFAULT_THESIS_PATH) -> None:
    """Persist customized fund thesis to local JSON."""
    clean = FundThesisConfig(
        fund_name=config.fund_name.strip() or FundThesisConfig.fund_name,
        target_check_size=config.target_check_size.strip() or FundThesisConfig.target_check_size,
        target_geography=config.target_geography.strip() or FundThesisConfig.target_geography,
        weights=config.normalized_weights(),
    )
    path.write_text(json.dumps(clean.to_dict(), indent=2), encoding="utf-8")
