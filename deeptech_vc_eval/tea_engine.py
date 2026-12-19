"""Deterministic Techno-Economic Analysis (TEA) & Monte Carlo Simulation Engine.

Supports:
  1. 'unit_cost' mode (Electronic Engineering, Hardware, Climate Materials):
     Models BOM + manufacturing overhead adjusted by yield rate and Wright's Law
     learning curve vs. incumbent benchmark cost (Green Premium).
  2. 'lcoe' mode (Energy Engineering: Generation & Storage):
     Models CAPEX, Fixed/Variable OPEX, Capacity Factor, Lifetime, and WACC into
     Levelized Cost of Energy ($/MWh) vs. incumbent benchmark.

Uses NumPy when available for fast vectorized sampling, with a pure-Python fallback
so it runs anywhere with zero heavy dependencies.
"""

from __future__ import annotations

import math
import random
from typing import List, Tuple

from .models import SensitivityItem, TEAAssumptions, TEAResult

try:
    import numpy as np  # type: ignore

    _HAS_NUMPY = True
except ImportError:
    _HAS_NUMPY = False


def _unit_cost_formula(
    bom: float,
    overhead: float,
    yield_rate: float,
    learning_rate: float,
    doublings: float,
) -> float:
    safe_yield = max(0.15, min(0.995, yield_rate))
    safe_lr = max(0.0, min(0.45, learning_rate))
    scale_factor = (1.0 - safe_lr) ** max(0.0, doublings)
    return ((max(0.01, bom) + max(0.0, overhead)) / safe_yield) * scale_factor


def _lcoe_formula(
    capex_per_kw: float,
    fixed_opex_per_kw_yr: float,
    variable_opex_per_mwh: float,
    capacity_factor: float,
    lifetime_years: int,
    wacc: float,
) -> float:
    safe_cf = max(0.05, min(0.98, capacity_factor))
    safe_wacc = max(0.01, min(0.30, wacc))
    n = max(1, int(lifetime_years))
    crf = (safe_wacc * ((1.0 + safe_wacc) ** n)) / (((1.0 + safe_wacc) ** n) - 1.0)
    annual_mwh_per_kw = 8760.0 * safe_cf / 1000.0
    annualized_cost_per_kw = max(1.0, capex_per_kw) * crf + max(0.0, fixed_opex_per_kw_yr)
    return (annualized_cost_per_kw / annual_mwh_per_kw) + max(0.0, variable_opex_per_mwh)


def _percentiles(sorted_vals: List[float]) -> Tuple[float, float, float]:
    n = len(sorted_vals)
    if n == 0:
        return 0.0, 0.0, 0.0

    def _p(q: float) -> float:
        idx = min(n - 1, max(0, int(round(q * (n - 1)))))
        return float(sorted_vals[idx])

    return _p(0.10), _p(0.50), _p(0.90)


def _run_unit_cost_sensitivity(a: TEAAssumptions) -> List[SensitivityItem]:
    delta = max(0.05, min(0.40, a.uncertainty_pct))
    params = [
        (
            "BOM Cost",
            _unit_cost_formula(a.bom_cost * (1 - delta), a.manufacturing_overhead, a.yield_rate, a.learning_rate, a.doublings_to_scale),
            _unit_cost_formula(a.bom_cost * (1 + delta), a.manufacturing_overhead, a.yield_rate, a.learning_rate, a.doublings_to_scale),
        ),
        (
            "Manufacturing Yield",
            _unit_cost_formula(a.bom_cost, a.manufacturing_overhead, min(0.99, a.yield_rate + delta * 0.5), a.learning_rate, a.doublings_to_scale),
            _unit_cost_formula(a.bom_cost, a.manufacturing_overhead, max(0.25, a.yield_rate - delta * 0.5), a.learning_rate, a.doublings_to_scale),
        ),
        (
            "Manufacturing Overhead",
            _unit_cost_formula(a.bom_cost, a.manufacturing_overhead * (1 - delta), a.yield_rate, a.learning_rate, a.doublings_to_scale),
            _unit_cost_formula(a.bom_cost, a.manufacturing_overhead * (1 + delta), a.yield_rate, a.learning_rate, a.doublings_to_scale),
        ),
        (
            "Wright's Law Learning Rate",
            _unit_cost_formula(a.bom_cost, a.manufacturing_overhead, a.yield_rate, min(0.35, a.learning_rate * (1 + delta)), a.doublings_to_scale),
            _unit_cost_formula(a.bom_cost, a.manufacturing_overhead, a.yield_rate, max(0.01, a.learning_rate * (1 - delta)), a.doublings_to_scale),
        ),
    ]
    items = [
        SensitivityItem(
            parameter=name,
            low_case_cost=round(min(low, high), 2),
            high_case_cost=round(max(low, high), 2),
            swing=round(abs(high - low), 2),
        )
        for name, low, high in params
    ]
    items.sort(key=lambda x: x.swing, reverse=True)
    return items


def _run_lcoe_sensitivity(a: TEAAssumptions) -> List[SensitivityItem]:
    delta = max(0.05, min(0.40, a.uncertainty_pct))
    params = [
        (
            "CAPEX ($/kW)",
            _lcoe_formula(a.capex_per_kw * (1 - delta), a.fixed_opex_per_kw_yr, a.variable_opex_per_mwh, a.capacity_factor, a.lifetime_years, a.wacc),
            _lcoe_formula(a.capex_per_kw * (1 + delta), a.fixed_opex_per_kw_yr, a.variable_opex_per_mwh, a.capacity_factor, a.lifetime_years, a.wacc),
        ),
        (
            "Capacity Factor",
            _lcoe_formula(a.capex_per_kw, a.fixed_opex_per_kw_yr, a.variable_opex_per_mwh, min(0.95, a.capacity_factor * (1 + delta)), a.lifetime_years, a.wacc),
            _lcoe_formula(a.capex_per_kw, a.fixed_opex_per_kw_yr, a.variable_opex_per_mwh, max(0.08, a.capacity_factor * (1 - delta)), a.lifetime_years, a.wacc),
        ),
        (
            "Discount Rate (WACC)",
            _lcoe_formula(a.capex_per_kw, a.fixed_opex_per_kw_yr, a.variable_opex_per_mwh, a.capacity_factor, a.lifetime_years, max(0.02, a.wacc * (1 - delta))),
            _lcoe_formula(a.capex_per_kw, a.fixed_opex_per_kw_yr, a.variable_opex_per_mwh, a.capacity_factor, a.lifetime_years, min(0.25, a.wacc * (1 + delta))),
        ),
        (
            "Fixed OPEX ($/kW-yr)",
            _lcoe_formula(a.capex_per_kw, a.fixed_opex_per_kw_yr * (1 - delta), a.variable_opex_per_mwh, a.capacity_factor, a.lifetime_years, a.wacc),
            _lcoe_formula(a.capex_per_kw, a.fixed_opex_per_kw_yr * (1 + delta), a.variable_opex_per_mwh, a.capacity_factor, a.lifetime_years, a.wacc),
        ),
    ]
    items = [
        SensitivityItem(
            parameter=name,
            low_case_cost=round(min(low, high), 2),
            high_case_cost=round(max(low, high), 2),
            swing=round(abs(high - low), 2),
        )
        for name, low, high in params
    ]
    items.sort(key=lambda x: x.swing, reverse=True)
    return items


def run_tea_monte_carlo(
    assumptions: TEAAssumptions,
    iterations: int = 5000,
    seed: int = 42,
) -> TEAResult:
    """Run deterministic + Monte Carlo TEA analysis."""
    n_iter = max(200, int(iterations))
    sigma = max(0.05, min(0.45, assumptions.uncertainty_pct))
    notes: List[str] = []

    if assumptions.mode == "lcoe":
        unit_label = "$/MWh"
        base_cost = _lcoe_formula(
            assumptions.capex_per_kw,
            assumptions.fixed_opex_per_kw_yr,
            assumptions.variable_opex_per_mwh,
            assumptions.capacity_factor,
            assumptions.lifetime_years,
            assumptions.wacc,
        )
        benchmark = assumptions.incumbent_lcoe_mwh

        if _HAS_NUMPY:
            rng = np.random.default_rng(seed)
            capex = np.clip(rng.normal(assumptions.capex_per_kw, assumptions.capex_per_kw * sigma, n_iter), 50.0, None)
            fopex = np.clip(rng.normal(assumptions.fixed_opex_per_kw_yr, max(1.0, assumptions.fixed_opex_per_kw_yr * sigma), n_iter), 0.0, None)
            vopex = np.clip(rng.normal(assumptions.variable_opex_per_mwh, max(0.5, assumptions.variable_opex_per_mwh * sigma), n_iter), 0.0, None)
            cf = np.clip(rng.normal(assumptions.capacity_factor, assumptions.capacity_factor * (sigma * 0.6), n_iter), 0.05, 0.96)
            wacc = np.clip(rng.normal(assumptions.wacc, assumptions.wacc * (sigma * 0.5), n_iter), 0.02, 0.25)
            n = max(1, int(assumptions.lifetime_years))
            crf = (wacc * np.power(1.0 + wacc, n)) / (np.power(1.0 + wacc, n) - 1.0)
            annual_mwh = 8.76 * cf
            costs_arr = ((capex * crf + fopex) / annual_mwh) + vopex
            p10, p50, p90 = [float(x) for x in np.percentile(costs_arr, [10, 50, 90])]
            prob_beats = float(np.mean(costs_arr <= benchmark))
            # Downsample distribution for lightweight JSON storage / plotting
            step = max(1, n_iter // 250)
            sample_dist = [round(float(x), 2) for x in costs_arr[::step][:250]]
        else:
            rng_py = random.Random(seed)
            costs: List[float] = []
            for _ in range(n_iter):
                c = _lcoe_formula(
                    max(50.0, rng_py.gauss(assumptions.capex_per_kw, assumptions.capex_per_kw * sigma)),
                    max(0.0, rng_py.gauss(assumptions.fixed_opex_per_kw_yr, max(1.0, assumptions.fixed_opex_per_kw_yr * sigma))),
                    max(0.0, rng_py.gauss(assumptions.variable_opex_per_mwh, max(0.5, assumptions.variable_opex_per_mwh * sigma))),
                    rng_py.gauss(assumptions.capacity_factor, assumptions.capacity_factor * (sigma * 0.6)),
                    assumptions.lifetime_years,
                    rng_py.gauss(assumptions.wacc, assumptions.wacc * (sigma * 0.5)),
                )
                costs.append(c)
            costs.sort()
            p10, p50, p90 = _percentiles(costs)
            prob_beats = sum(1 for c in costs if c <= benchmark) / float(len(costs))
            step = max(1, len(costs) // 250)
            sample_dist = [round(c, 2) for c in costs[::step][:250]]

        sensitivity = _run_lcoe_sensitivity(assumptions)
        notes.append(
            f"LCOE modeled over {assumptions.lifetime_years}-year asset life at {assumptions.wacc * 100:.1f}% base WACC."
        )
    else:
        unit_label = assumptions.unit_label or "$/unit"
        base_cost = _unit_cost_formula(
            assumptions.bom_cost,
            assumptions.manufacturing_overhead,
            assumptions.yield_rate,
            assumptions.learning_rate,
            assumptions.doublings_to_scale,
        )
        benchmark = assumptions.incumbent_benchmark_cost

        if _HAS_NUMPY:
            rng = np.random.default_rng(seed)
            bom = np.clip(rng.normal(assumptions.bom_cost, assumptions.bom_cost * sigma, n_iter), 1.0, None)
            ovh = np.clip(rng.normal(assumptions.manufacturing_overhead, max(1.0, assumptions.manufacturing_overhead * sigma), n_iter), 0.0, None)
            yld = np.clip(rng.normal(assumptions.yield_rate, 0.08, n_iter), 0.25, 0.995)
            lr = np.clip(rng.normal(assumptions.learning_rate, max(0.02, assumptions.learning_rate * 0.35), n_iter), 0.0, 0.38)
            costs_arr = ((bom + ovh) / yld) * np.power(1.0 - lr, max(0.0, assumptions.doublings_to_scale))
            p10, p50, p90 = [float(x) for x in np.percentile(costs_arr, [10, 50, 90])]
            prob_beats = float(np.mean(costs_arr <= benchmark))
            step = max(1, n_iter // 250)
            sample_dist = [round(float(x), 2) for x in costs_arr[::step][:250]]
        else:
            rng_py = random.Random(seed)
            costs = []
            for _ in range(n_iter):
                c = _unit_cost_formula(
                    max(1.0, rng_py.gauss(assumptions.bom_cost, assumptions.bom_cost * sigma)),
                    max(0.0, rng_py.gauss(assumptions.manufacturing_overhead, max(1.0, assumptions.manufacturing_overhead * sigma))),
                    rng_py.gauss(assumptions.yield_rate, 0.08),
                    rng_py.gauss(assumptions.learning_rate, max(0.02, assumptions.learning_rate * 0.35)),
                    assumptions.doublings_to_scale,
                )
                costs.append(c)
            costs.sort()
            p10, p50, p90 = _percentiles(costs)
            prob_beats = sum(1 for c in costs if c <= benchmark) / float(len(costs))
            step = max(1, len(costs) // 250)
            sample_dist = [round(c, 2) for c in costs[::step][:250]]

        sensitivity = _run_unit_cost_sensitivity(assumptions)
        notes.append(
            f"Modeled with {assumptions.doublings_to_scale:.1f} production doublings at "
            f"{assumptions.learning_rate * 100:.0f}% Wright's Law learning rate."
        )

    green_premium = p50 - benchmark
    if green_premium <= 0:
        notes.append(
            f"At P50 ({p50:.2f} {unit_label}), startup undercuts incumbent ({benchmark:.2f} {unit_label}) — zero Green Premium."
        )
    else:
        pct_above = (green_premium / max(0.01, benchmark)) * 100.0
        notes.append(
            f"At P50 ({p50:.2f} {unit_label}), startup carries a +{pct_above:.1f}% Green Premium over incumbent ({benchmark:.2f} {unit_label})."
        )

    if sensitivity:
        top = sensitivity[0]
        notes.append(
            f"Primary economic risk driver: {top.parameter} (cost swing of {top.swing:.2f} {unit_label})."
        )

    return TEAResult(
        mode=assumptions.mode,
        unit_label=unit_label,
        iterations=n_iter,
        base_cost=round(base_cost, 2),
        p10_cost=round(p10, 2),
        p50_cost=round(p50, 2),
        p90_cost=round(p90, 2),
        incumbent_benchmark=round(benchmark, 2),
        green_premium_p50=round(green_premium, 2),
        prob_beats_incumbent=round(prob_beats, 4),
        sample_distribution=sample_dist,
        sensitivity=sensitivity,
        notes=notes,
    )
