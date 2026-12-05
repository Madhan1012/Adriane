"""CLI evaluation runner for Phase 3: P0 vs P1 vs P2 across scripted scenarios + sensitivity sweep.

Usage (from project root):
    conda run -n ard python scripts/run_phase3_eval.py
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ariadne.config import load_config
from ariadne.disruption import build_scripted_scenarios
from ariadne.rerouter import compare_policies_on_scenario
from ariadne.sensitivity import run_sensitivity_sweep


def main() -> None:
    t0 = time.perf_counter()
    cfg = load_config(ROOT / "config" / "parameters.yaml")
    sdir = ROOT / "data" / "processed" / "study_region"
    out_dir = ROOT / "data" / "processed" / "phase3"
    out_dir.mkdir(parents=True, exist_ok=True)

    hubs = pd.read_csv(sdir / "hubs.csv")
    corridors = pd.read_csv(sdir / "corridors.csv")
    shipments = pd.read_csv(sdir / "shipments.csv")

    scenarios = build_scripted_scenarios(hubs, corridors, shipments)
    comp_rows = []

    for scen in scenarios:
        pol_map = compare_policies_on_scenario(hubs, corridors, shipments, [scen], cfg)
        for pol, res in pol_map.items():
            m = res.cascade_result.metrics
            tots = res.cost_summary["totals_by_tier"]
            sav = res.cost_summary["net_saving_vs_p0"]
            comp_rows.append(
                {
                    "scenario": scen.disruption_id,
                    "policy": pol,
                    "affected": len(res.affected_shipment_ids),
                    "rerouted": len(res.route_overrides),
                    "infeasible": len(res.infeasible_ids),
                    "late": m["late_shipments"],
                    "delay_h": round(m["total_delay_hours"], 1),
                    "sec_overload": m["overloaded_secondary_edges"],
                    "cost_base_usd": round(tots["base"]["total"], 0),
                    "save_low": round(sav.get("low", 0.0), 0),
                    "save_base": round(sav.get("base", 0.0), 0),
                    "save_high": round(sav.get("high", 0.0), 0),
                }
            )

    comp_df = pd.DataFrame(comp_rows)
    comp_df.to_csv(out_dir / "scripted_policy_comparison.csv", index=False)

    print("=== Scripted Scenario Policy Comparison (P0 vs P1 vs P2) ===")
    print(comp_df.to_string(index=False))

    # Run sensitivity sweep on the highest-impact scripted scenario (maritime corridor closure)
    target_scen = next(
        (s for s in scenarios if "MARITIME_CORRIDOR" in s.disruption_id),
        scenarios[0],
    )
    print(f"\n=== Sensitivity Sweep on {target_scen.disruption_id} ===")
    sweep_df = run_sensitivity_sweep(hubs, corridors, shipments, [target_scen], cfg, scenario_label=target_scen.disruption_id)
    sweep_df.to_csv(out_dir / "sensitivity_sweep.csv", index=False)
    print(
        sweep_df[
            [
                "sweep_point",
                "policy",
                "rerouted_count",
                "infeasible_count",
                "late_shipments",
                "total_delay_hours",
                "overloaded_secondary_edges",
                "saving_vs_p0_base_usd",
            ]
        ].to_string(index=False)
    )

    print(f"\nSaved Phase 3 outputs to {out_dir} in {time.perf_counter() - t0:.2f}s")


if __name__ == "__main__":
    main()
