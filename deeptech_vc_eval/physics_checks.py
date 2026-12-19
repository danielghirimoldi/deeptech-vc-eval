"""First-principles physics and engineering sanity checks for Energy,
Electronic Engineering, and Sustainability startups.

Flags claims that violate thermodynamic/physical ceilings or require rigorous
experimental verification before an Investment Committee commits capital.
"""

from __future__ import annotations

from typing import Dict, List

from .models import PhysicsFlag


def run_physics_checks(claimed_metrics: Dict[str, float]) -> List[PhysicsFlag]:
    """Run deterministic engineering sanity checks on extracted numeric claims.

    Recognized metric keys (all optional):
      - solar_pv_efficiency_pct: single-junction / module efficiency (%)
      - solar_multijunction_efficiency_pct: multi-junction / tandem efficiency (%)
      - wind_cp_pct: wind turbine power coefficient Cp (%)
      - battery_energy_density_wh_kg: cell-level gravimetric energy density (Wh/kg)
      - battery_round_trip_eff_pct: storage round-trip efficiency (%)
      - electrolyzer_kwh_per_kg_h2: specific electricity consumption (kWh/kg H2)
      - power_electronics_eff_pct: inverter / DC-DC converter efficiency (%)
      - heat_engine_eff_pct: thermal-to-electric efficiency (%)
      - heat_engine_t_hot_k: hot reservoir temp (K) for Carnot check
      - heat_engine_t_cold_k: cold reservoir temp (K) for Carnot check
      - dac_energy_gj_per_tco2: Direct Air Capture energy intensity (GJ/tCO2)
      - dac_cost_usd_per_tco2: claimed Direct Air Capture cost ($/tCO2)
    """
    flags: List[PhysicsFlag] = []

    # 1. Solar PV single-junction efficiency (Shockley-Queisser limit ~33.7%)
    if "solar_pv_efficiency_pct" in claimed_metrics:
        val = float(claimed_metrics["solar_pv_efficiency_pct"])
        if val > 33.7:
            flags.append(
                PhysicsFlag(
                    metric_name="Solar PV Single-Junction Efficiency",
                    claimed_value=val,
                    unit="%",
                    severity="CRITICAL_PHYSICS_VIOLATION",
                    reference_limit="Shockley-Queisser limit (~33.7% for single-junction under AM1.5G)",
                    explanation=(
                        f"Claimed {val:.1f}% exceeds the single-junction Shockley-Queisser ceiling "
                        "unless using multi-junction/tandem optics or concentration."
                    ),
                    diligence_question=(
                        "Is this a multi-junction/tandem cell or concentrated PV? Provide NREL/Fraunhofer "
                        "certified cell-vs-module IV curves under AM1.5G."
                    ),
                )
            )
        elif val > 26.8:
            flags.append(
                PhysicsFlag(
                    metric_name="Solar PV Single-Junction Efficiency",
                    claimed_value=val,
                    unit="%",
                    severity="AMBITIOUS_VERIFY",
                    reference_limit="Commercial silicon record ~26.8-27.3% (cell), ~23-24% (module)",
                    explanation=(
                        f"Claimed {val:.1f}% is near or above the world-record silicon cell level; "
                        "verify active area, aperture area, and degradation stability."
                    ),
                    diligence_question=(
                        "Was this measured on a tiny lab cell (<1 cm2) or a full commercial module, "
                        "and what is the T80/damp-heat degradation rate?"
                    ),
                )
            )
        else:
            flags.append(
                PhysicsFlag(
                    metric_name="Solar PV Single-Junction Efficiency",
                    claimed_value=val,
                    unit="%",
                    severity="PLAUSIBLE",
                    reference_limit="<= 26.8% commercial benchmark; 33.7% theoretical limit",
                    explanation=f"Claimed {val:.1f}% sits within physically realistic silicon/thin-film ranges.",
                    diligence_question="Confirm certified module-level efficiency and cost per watt-peak ($/Wp).",
                )
            )

    # 2. Multi-junction / Tandem PV
    if "solar_multijunction_efficiency_pct" in claimed_metrics:
        val = float(claimed_metrics["solar_multijunction_efficiency_pct"])
        if val > 47.6:
            flags.append(
                PhysicsFlag(
                    metric_name="Multi-Junction Solar Efficiency",
                    claimed_value=val,
                    unit="%",
                    severity="CRITICAL_PHYSICS_VIOLATION",
                    reference_limit="NREL multi-junction record ~47.6% (under high concentration); ~34% perovskite-Si 1-sun",
                    explanation=f"Claimed {val:.1f}% exceeds current global multi-junction records.",
                    diligence_question="Provide independent lab certification and concentration ratio (suns).",
                )
            )
        elif val > 34.5:
            flags.append(
                PhysicsFlag(
                    metric_name="Multi-Junction Solar Efficiency",
                    claimed_value=val,
                    unit="%",
                    severity="AMBITIOUS_VERIFY",
                    reference_limit="~34% 1-sun perovskite-silicon tandem record",
                    explanation=f"Claimed {val:.1f}% requires multi-junction III-V or concentrator optics; check BOM viability.",
                    diligence_question="What is the projected $/W BOM at 100 MW/yr scale and encapsulation lifetime?",
                )
            )

    # 3. Wind turbine Betz limit (59.3%)
    if "wind_cp_pct" in claimed_metrics:
        val = float(claimed_metrics["wind_cp_pct"])
        if val > 59.3:
            flags.append(
                PhysicsFlag(
                    metric_name="Wind Power Coefficient (Cp)",
                    claimed_value=val,
                    unit="%",
                    severity="CRITICAL_PHYSICS_VIOLATION",
                    reference_limit="Betz limit = 59.3% (16/27)",
                    explanation=f"Claimed Cp of {val:.1f}% violates conservation of momentum (Betz limit).",
                    diligence_question="Are you normalizing power by rotor swept area or shroud/diffuser exit area?",
                )
            )
        elif val > 50.0:
            flags.append(
                PhysicsFlag(
                    metric_name="Wind Power Coefficient (Cp)",
                    claimed_value=val,
                    unit="%",
                    severity="AMBITIOUS_VERIFY",
                    reference_limit="Modern utility turbines achieve 45-50% peak Cp",
                    explanation=f"Claimed Cp of {val:.1f}% is at the absolute practical engineering frontier.",
                    diligence_question="Provide wind-tunnel or IEC 61400 power-curve telemetry across wind speeds.",
                )
            )

    # 4. Battery gravimetric energy density (Wh/kg)
    if "battery_energy_density_wh_kg" in claimed_metrics:
        val = float(claimed_metrics["battery_energy_density_wh_kg"])
        if val > 650.0:
            flags.append(
                PhysicsFlag(
                    metric_name="Battery Energy Density",
                    claimed_value=val,
                    unit="Wh/kg",
                    severity="CRITICAL_PHYSICS_VIOLATION",
                    reference_limit="Commercial Li-ion: 180-300 Wh/kg; Li-metal/SSB frontier: 350-500 Wh/kg",
                    explanation=(
                        f"Claimed {val:.0f} Wh/kg exceeds practical lithium-ion/solid-state cell limits "
                        "(only theoretical Li-air/Li-S chemistries approach this, usually with severe cycle-life issues)."
                    ),
                    diligence_question=(
                        "Is this cathode-active-material-only math or full pouch/cylindrical cell weight including "
                        "electrolyte, current collectors, and casing? What is cycle life at >=1C?"
                    ),
                )
            )
        elif val > 380.0:
            flags.append(
                PhysicsFlag(
                    metric_name="Battery Energy Density",
                    claimed_value=val,
                    unit="Wh/kg",
                    severity="AMBITIOUS_VERIFY",
                    reference_limit="Next-gen Si-anode / Li-metal / Solid-State target: 350-500 Wh/kg",
                    explanation=(
                        f"Claimed {val:.0f} Wh/kg is cutting-edge; commonly achieved on coin cells before "
                        "stack pressure, casing weight, and cycle degradation reduce pack-level density."
                    ),
                    diligence_question=(
                        "Report Ah capacity of tested cells (coin vs. >5Ah pouch), required external stack pressure (MPa), "
                        "and capacity retention at 500+ cycles."
                    ),
                )
            )
        else:
            flags.append(
                PhysicsFlag(
                    metric_name="Battery Energy Density",
                    claimed_value=val,
                    unit="Wh/kg",
                    severity="PLAUSIBLE",
                    reference_limit="Commercial Li-ion / LFP / NMC range: 160-320 Wh/kg",
                    explanation=f"Claimed {val:.0f} Wh/kg is physically realistic for commercial cell architectures.",
                    diligence_question="Verify pack-level Wh/kg, $/kWh BOM, and thermal runaway certification path.",
                )
            )

    # 5. Battery round-trip efficiency
    if "battery_round_trip_eff_pct" in claimed_metrics:
        val = float(claimed_metrics["battery_round_trip_eff_pct"])
        if val >= 98.5:
            flags.append(
                PhysicsFlag(
                    metric_name="Storage Round-Trip Efficiency (RTE)",
                    claimed_value=val,
                    unit="%",
                    severity="CRITICAL_PHYSICS_VIOLATION",
                    reference_limit="AC-AC BESS RTE typically 82-90%; DC-DC cell 92-96%",
                    explanation=f"Claimed {val:.1f}% RTE ignores inverter, BMS, thermal management, and ohmic losses.",
                    diligence_question="Clarify DC-DC vs. AC-AC RTE including auxiliary HVAC/cooling loads.",
                )
            )

    # 6. Green hydrogen electrolyzer energy consumption (kWh / kg H2)
    if "electrolyzer_kwh_per_kg_h2" in claimed_metrics:
        val = float(claimed_metrics["electrolyzer_kwh_per_kg_h2"])
        if val < 33.3:
            flags.append(
                PhysicsFlag(
                    metric_name="Electrolyzer Specific Energy",
                    claimed_value=val,
                    unit="kWh/kg H2",
                    severity="CRITICAL_PHYSICS_VIOLATION",
                    reference_limit="Thermodynamic minimum: 33.3 kWh/kg (LHV) / 39.4 kWh/kg (HHV)",
                    explanation=(
                        f"Claimed {val:.1f} kWh/kg H2 violates the first/second law of thermodynamics "
                        "(below the enthalpy of water splitting) unless external high-grade heat is excluded."
                    ),
                    diligence_question=(
                        "Does this figure exclude external thermal steam input (SOEC), rectifier losses, "
                        "or balance-of-plant compression power?"
                    ),
                )
            )
        elif val < 44.0:
            flags.append(
                PhysicsFlag(
                    metric_name="Electrolyzer Specific Energy",
                    claimed_value=val,
                    unit="kWh/kg H2",
                    severity="AMBITIOUS_VERIFY",
                    reference_limit="Commercial PEM/Alkaline system: 48-58 kWh/kg; SOEC w/ waste heat: 37-42 kWh/kg",
                    explanation=(
                        f"Claimed {val:.1f} kWh/kg is very aggressive; verify if this is stack-only at low current "
                        "density vs. full AC system-level consumption."
                    ),
                    diligence_question="What current density (A/cm2), output pressure (bar), and stack degradation (mV/kh) apply?",
                )
            )
        else:
            flags.append(
                PhysicsFlag(
                    metric_name="Electrolyzer Specific Energy",
                    claimed_value=val,
                    unit="kWh/kg H2",
                    severity="PLAUSIBLE",
                    reference_limit="Commercial PEM/Alkaline range: 48-58 kWh/kg H2",
                    explanation=f"Claimed {val:.1f} kWh/kg H2 aligns with realistic industrial electrolysis performance.",
                    diligence_question="Confirm PGM/iridium catalyst loading (mg/cm2) and CAPEX per kW.",
                )
            )

    # 7. Power Electronics Efficiency
    if "power_electronics_eff_pct" in claimed_metrics:
        val = float(claimed_metrics["power_electronics_eff_pct"])
        if val > 99.6:
            flags.append(
                PhysicsFlag(
                    metric_name="Power Electronics Conversion Efficiency",
                    claimed_value=val,
                    unit="%",
                    severity="CRITICAL_PHYSICS_VIOLATION",
                    reference_limit="State-of-the-art SiC/GaN converters peak at 98.5-99.3% under optimal load",
                    explanation=f"Claimed {val:.2f}% efficiency leaves almost no budget for switching, conduction, or magnetic core losses.",
                    diligence_question="Share full load-curve efficiency (10% to 100% load) with calibrated power analyzer logs.",
                )
            )
        elif val > 99.0:
            flags.append(
                PhysicsFlag(
                    metric_name="Power Electronics Conversion Efficiency",
                    claimed_value=val,
                    unit="%",
                    severity="AMBITIOUS_VERIFY",
                    reference_limit="Top-tier SiC/GaN peak efficiency: 98.5-99.3%",
                    explanation=f"Claimed {val:.2f}% is elite; verify switching frequency, EMI filter losses, and junction temperature.",
                    diligence_question="Does efficiency include gate-drive, EMI filtering, and cooling fan/pump power?",
                )
            )

    # 8. Carnot efficiency check (if heat engine efficiency + temperatures provided)
    if (
        "heat_engine_eff_pct" in claimed_metrics
        and "heat_engine_t_hot_k" in claimed_metrics
        and "heat_engine_t_cold_k" in claimed_metrics
    ):
        eff = float(claimed_metrics["heat_engine_eff_pct"])
        t_hot = float(claimed_metrics["heat_engine_t_hot_k"])
        t_cold = float(claimed_metrics["heat_engine_t_cold_k"])
        if t_hot > t_cold > 0:
            carnot_pct = (1.0 - (t_cold / t_hot)) * 100.0
            if eff > carnot_pct:
                flags.append(
                    PhysicsFlag(
                        metric_name="Heat Engine Thermal Efficiency",
                        claimed_value=eff,
                        unit="%",
                        severity="CRITICAL_PHYSICS_VIOLATION",
                        reference_limit=f"Carnot limit = {carnot_pct:.1f}% for Th={t_hot:.0f}K, Tc={t_cold:.0f}K",
                        explanation=f"Claimed {eff:.1f}% exceeds absolute Carnot thermodynamic ceiling ({carnot_pct:.1f}%).",
                        diligence_question="Reconcile claimed thermal efficiency with actual inlet/ambient reservoir temperatures.",
                    )
                )
            elif eff > 0.75 * carnot_pct:
                flags.append(
                    PhysicsFlag(
                        metric_name="Heat Engine Thermal Efficiency",
                        claimed_value=eff,
                        unit="%",
                        severity="AMBITIOUS_VERIFY",
                        reference_limit=f"Carnot limit = {carnot_pct:.1f}% (practical cycles typically <=60-70% of Carnot)",
                        explanation=f"Claimed {eff:.1f}% exceeds 75% of Carnot efficiency—extremely challenging in hardware.",
                        diligence_question="Provide heat-exchanger pinch-point assumptions and parasitic pumping losses.",
                    )
                )

    # 9. Direct Air Capture (DAC) energy & cost sanity check
    if "dac_energy_gj_per_tco2" in claimed_metrics:
        val = float(claimed_metrics["dac_energy_gj_per_tco2"])
        if val < 0.5:
            flags.append(
                PhysicsFlag(
                    metric_name="DAC Energy Intensity",
                    claimed_value=val,
                    unit="GJ/tCO2",
                    severity="CRITICAL_PHYSICS_VIOLATION",
                    reference_limit="Thermodynamic minimum mixing work ~0.45-0.50 GJ/tCO2; practical DAC 4.5-9.0 GJ/tCO2",
                    explanation=f"Claimed {val:.2f} GJ/tCO2 is below the minimum Gibbs free energy of separating 420 ppm CO2 from air.",
                    diligence_question="Provide complete mass & energy balance including blower work and sorbent regeneration heat.",
                )
            )
        elif val < 3.5:
            flags.append(
                PhysicsFlag(
                    metric_name="DAC Energy Intensity",
                    claimed_value=val,
                    unit="GJ/tCO2",
                    severity="AMBITIOUS_VERIFY",
                    reference_limit="Commercial/pilot DAC systems typically require 4.5-9.0 GJ/tCO2 total",
                    explanation=f"Claimed {val:.2f} GJ/tCO2 is far below leading commercial DAC benchmarks.",
                    diligence_question="Does this include ambient humidity co-adsorption penalties and vacuum/compression energy?",
                )
            )

    if "dac_cost_usd_per_tco2" in claimed_metrics:
        val = float(claimed_metrics["dac_cost_usd_per_tco2"])
        if val < 120.0:
            flags.append(
                PhysicsFlag(
                    metric_name="DAC Claimed Capture Cost",
                    claimed_value=val,
                    unit="$/tCO2",
                    severity="AMBITIOUS_VERIFY",
                    reference_limit="Current commercial DAC: $400-$1,000/tCO2; Nth-of-a-kind DOE target: $100-$200/tCO2",
                    explanation=f"Claimed ${val:.0f}/tCO2 at Pre-Seed/Seed requires extraordinary sorbent lifetime and near-free energy.",
                    diligence_question="Show FOAK vs. NOAK CAPEX, sorbent replacement cycle cost, and assumed $/MWh power price.",
                )
            )

    return flags
