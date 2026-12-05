"""Phase 3d: Parameter Sensitivity Sweeps for Policy Ranking Robustness.

Sweeps uncertain assumed parameters (capacity scale and BPR congestion exponents)
and reports P0 vs P1 vs P2 delay and cost rankings across low / base / high cost tiers.
"""

from __future__ import annotations

from typing import Any

import pandas as pd

from ariadne.disruption import Disruption
from ariadne.rerouter import compare_policies_on_scenario


def run_sensitivity_sweep(
    hubs_df: pd.DataFrame,
    corridors_df: pd.DataFrame,
    shipments_df: pd.DataFrame,
    disruptions: list[Disruption],
    config: dict[str, Any],
    scenario_label: str = "scenario",
) -> pd.DataFrame:
    """Sweep capacity multipliers and BPR settings from config/parameters.yaml."""
    cap_mults = config["capacity"]["sensitivity_multipliers"]
    bpr_cfg = config["congestion_bpr"]

    sweep_grid = [
        ("cap_low", float(cap_mults["low"]), float(bpr_cfg["alpha"]["base"]), float(bpr_cfg["beta"]["base"])),
        ("base", float(cap_mults["base"]), float(bpr_cfg["alpha"]["base"]), float(bpr_cfg["beta"]["base"])),
        ("cap_high", float(cap_mults["high"]), float(bpr_cfg["alpha"]["base"]), float(bpr_cfg["beta"]["base"])),
        ("bpr_mild", float(cap_mults["base"]), float(bpr_cfg["alpha"]["low"]), float(bpr_cfg["beta"]["low"])),
        ("bpr_steep", float(cap_mults["base"]), float(bpr_cfg["alpha"]["high"]), float(bpr_cfg["beta"]["high"])),
    ]

    rows: list[dict[str, Any]] = []
    for sweep_name, cap_m, alpha, beta in sweep_grid:
        pol_results = compare_policies_on_scenario(
            hubs_df=hubs_df,
            corridors_df=corridors_df,
            shipments_df=shipments_df,
            disruptions=disruptions,
            config=config,
            capacity_multiplier_global=cap_m,
            bpr_alpha=alpha,
            bpr_beta=beta,
        )
        for pol_name, res in pol_results.items():
            m = res.cascade_result.metrics
            tots = res.cost_summary["totals_by_tier"]
            sav = res.cost_summary["net_saving_vs_p0"]
            rows.append(
                {
                    "scenario": scenario_label,
                    "sweep_point": sweep_name,
                    "cap_multiplier": cap_m,
                    "bpr_alpha": alpha,
                    "bpr_beta": beta,
                    "policy": pol_name,
                    "rerouted_count": len(res.route_overrides),
                    "infeasible_count": len(res.infeasible_ids),
                    "late_shipments": m["late_shipments"],
                    "total_delay_hours": m["total_delay_hours"],
                    "overloaded_secondary_edges": m["overloaded_secondary_edges"],
                    "cost_low_usd": tots["low"]["total"],
                    "cost_base_usd": tots["base"]["total"],
                    "cost_high_usd": tots["high"]["total"],
                    "saving_vs_p0_low_usd": sav.get("low", 0.0),
                    "saving_vs_p0_base_usd": sav.get("base", 0.0),
                    "saving_vs_p0_high_usd": sav.get("high", 0.0),
                }
            )

    return pd.DataFrame(rows)
