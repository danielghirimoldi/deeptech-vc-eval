"""Core data models for the DeepTech & Sustainability VC Evaluation Engine.

Designed with standard-library dataclasses so the package remains ultra-lightweight,
Python 3.9+ compatible, and cleanly serializable to JSON/Markdown.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class TEAAssumptions:
    """Inputs for Techno-Economic Analysis (TEA) and Monte Carlo simulation."""

    mode: str = "unit_cost"  # "unit_cost" (electronics/climate hardware) or "lcoe" (energy)
    unit_label: str = "$/unit"
    # Unit-cost hardware / climate parameters
    bom_cost: float = 120.0
    manufacturing_overhead: float = 35.0
    yield_rate: float = 0.88  # 0-1
    incumbent_benchmark_cost: float = 180.0
    learning_rate: float = 0.15  # Wright's law cost drop per doubling of cumulative volume
    doublings_to_scale: float = 3.0
    # Energy LCOE / LCOS parameters
    capex_per_kw: float = 1400.0
    fixed_opex_per_kw_yr: float = 30.0
    variable_opex_per_mwh: float = 4.0
    capacity_factor: float = 0.35
    lifetime_years: int = 20
    wacc: float = 0.08
    incumbent_lcoe_mwh: float = 65.0
    # Relative uncertainty (1-sigma fraction for Monte Carlo)
    uncertainty_pct: float = 0.20

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class StartupInput:
    """Structured input provided by the user (UI, CLI, or Colab batch runner)."""

    name: str
    stage: str  # "pre-seed" or "seed"
    sector_hint: str  # sustainability | electronic_engineering | energy_engineering | general_tech
    summary: str = ""
    website_url: str = ""
    founders: List[str] = field(default_factory=list)
    document_paths: List[str] = field(default_factory=list)
    claimed_metrics: Dict[str, float] = field(default_factory=dict)
    tea_assumptions: Optional[TEAAssumptions] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class MandateResult:
    """Mandate filter output verifying Pre-Seed/Seed DeepTech fit and excluding FinTech."""

    in_mandate: bool
    stage_match: bool
    sector_match: bool
    fintech_excluded: bool
    detected_sector: str
    reasons: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class PhysicsFlag:
    """Result of a first-principles engineering/physics sanity check."""

    metric_name: str
    claimed_value: float
    unit: str
    severity: str  # "CRITICAL_PHYSICS_VIOLATION" | "AMBITIOUS_VERIFY" | "PLAUSIBLE"
    reference_limit: str
    explanation: str
    diligence_question: str

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class SensitivityItem:
    """One variable's impact on output cost for tornado charts."""

    parameter: str
    low_case_cost: float
    high_case_cost: float
    swing: float

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class TEAResult:
    """Output of deterministic + Monte Carlo Techno-Economic Analysis."""

    mode: str
    unit_label: str
    iterations: int
    base_cost: float
    p10_cost: float
    p50_cost: float
    p90_cost: float
    incumbent_benchmark: float
    green_premium_p50: float  # positive means more expensive than incumbent; <= 0 means cost-competitive
    prob_beats_incumbent: float  # 0.0 to 1.0
    sample_distribution: List[float] = field(default_factory=list)
    sensitivity: List[SensitivityItem] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class PriorArtPaper:
    """Single scientific paper or prior-art record from OpenAlex."""

    title: str
    year: Optional[int]
    cited_by_count: int
    venue: str
    url: str
    authors: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class FounderFootprint:
    """Academic publication profile for a founder (OpenAlex)."""

    name: str
    matched_display_name: str
    works_count: int
    cited_by_count: int
    h_index: Optional[int]
    institution: str
    profile_url: str

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class PriorArtResult:
    """Aggregated prior-art and founder technical pedigree lookup."""

    queries_used: List[str] = field(default_factory=list)
    papers: List[PriorArtPaper] = field(default_factory=list)
    founders: List[FounderFootprint] = field(default_factory=list)
    novelty_signal: str = "Not evaluated"
    errors: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class ScorecardDimension:
    """Single weighted dimension in the DeepTech Pre-Seed/Seed scorecard."""

    name: str
    weight: float  # sum of weights = 1.0
    score: float  # 1.0 to 10.0
    rationale: str
    evidence_citations: List[str] = field(default_factory=list)

    @property
    def weighted_score(self) -> float:
        return round(self.score * self.weight, 2)

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["weighted_score"] = self.weighted_score
        return d


@dataclass
class ICAgentPerspective:
    """Output from one specialist agent in the adversarial Investment Committee."""

    role: str
    stance: str  # "TECHNICAL_DD" | "CLIMATE_MARKET" | "BEAR_SKEPTIC"
    headline: str
    key_points: List[str] = field(default_factory=list)
    red_flags: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class CompetitorEntry:
    """Direct startup competitor or Tier-1 incumbent in the competitive landscape."""

    name: str
    category: str  # "Funded Startup" | "Tier-1 Incumbent"
    stage_or_scale: str
    differentiation: str
    threat_level: str  # "HIGH" | "MEDIUM" | "LOW"
    source_url: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class CapitalRoadmap:
    """Hardware Valley-of-Death & Capital-to-Milestone assessment."""

    current_trl: int
    target_next_trl: int
    estimated_months_to_next_round: str
    estimated_capital_needed: str
    recommended_funding_mix: str  # e.g., "60% Equity / 40% Non-Dilutive Grants"
    certifications_required: List[str] = field(default_factory=list)
    valley_of_death_risks: List[str] = field(default_factory=list)
    tto_ip_watchpoints: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class EvaluationReport:
    """Complete Investment Committee evaluation output for a startup."""

    startup_name: str
    stage: str
    sector: str
    evaluated_at_utc: str
    mode: str  # "gemini" | "demo"
    mandate: MandateResult
    trl_estimate: int  # 1-9
    science_risk: str  # LOW | MEDIUM | HIGH
    engineering_risk: str  # LOW | MEDIUM | HIGH
    commercial_risk: str  # LOW | MEDIUM | HIGH
    verdict: str  # STRONG_INVEST | DEEP_DILIGENCE | WATCHLIST | PASS | OUT_OF_MANDATE
    overall_score: float  # 0.0 to 10.0
    executive_summary: str
    data_confidence_pct: int = 50  # 0-100 score reflecting primary evidence quality
    data_confidence_label: str = "MEDIUM"  # LOW | MEDIUM | HIGH
    data_confidence_notes: List[str] = field(default_factory=list)
    tea_provenance: str = "ESTIMATED"  # "VERIFIED_USER_OR_DOC" | "ESTIMATED"
    scorecard: List[ScorecardDimension] = field(default_factory=list)
    physics_flags: List[PhysicsFlag] = field(default_factory=list)
    tea_result: Optional[TEAResult] = None
    prior_art: Optional[PriorArtResult] = None
    competitors: List[CompetitorEntry] = field(default_factory=list)
    capital_roadmap: Optional[CapitalRoadmap] = None
    dutch_vc_matches: List[Dict[str, Any]] = field(default_factory=list)
    fund_return: Optional[Dict[str, Any]] = None
    bom_summary: Optional[Dict[str, Any]] = None
    ic_debate: List[ICAgentPerspective] = field(default_factory=list)
    grant_fit: List[str] = field(default_factory=list)
    diligence_questions: List[str] = field(default_factory=list)
    extracted_claims: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "startup_name": self.startup_name,
            "stage": self.stage,
            "sector": self.sector,
            "evaluated_at_utc": self.evaluated_at_utc,
            "mode": self.mode,
            "mandate": self.mandate.to_dict(),
            "trl_estimate": self.trl_estimate,
            "science_risk": self.science_risk,
            "engineering_risk": self.engineering_risk,
            "commercial_risk": self.commercial_risk,
            "verdict": self.verdict,
            "overall_score": self.overall_score,
            "executive_summary": self.executive_summary,
            "data_confidence_pct": self.data_confidence_pct,
            "data_confidence_label": self.data_confidence_label,
            "data_confidence_notes": self.data_confidence_notes,
            "tea_provenance": self.tea_provenance,
            "scorecard": [s.to_dict() for s in self.scorecard],
            "physics_flags": [f.to_dict() for f in self.physics_flags],
            "tea_result": self.tea_result.to_dict() if self.tea_result else None,
            "prior_art": self.prior_art.to_dict() if self.prior_art else None,
            "competitors": [c.to_dict() for c in self.competitors],
            "capital_roadmap": self.capital_roadmap.to_dict() if self.capital_roadmap else None,
            "dutch_vc_matches": self.dutch_vc_matches,
            "fund_return": self.fund_return,
            "bom_summary": self.bom_summary,
            "ic_debate": [p.to_dict() for p in self.ic_debate],
            "grant_fit": self.grant_fit,
            "diligence_questions": self.diligence_questions,
            "extracted_claims": self.extracted_claims,
        }
