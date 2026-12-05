"""CLI runner for Phase 6 Stretch Components:
1. P3 OR-Tools Global MILP Benchmark (P0 vs P1 vs P2 vs P3 across scripted scenarios)
2. Multi-OD Single-Point Cascade Stress-Test Lab (Primary vs Secondary Spillover)
3. ML-2 Gradient-Boosted Cascade Surrogate (120 scenarios, held-out R² / MAE / Spearman)

Usage (from project root):
    conda run -n ard python scripts/run_phase6_stretch.py
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ariadne.cascade import run_cascade_simulation
from ariadne.cascade_lab import run_multi_od_cascade_lab
from ariadne.config import load_config
from ariadne.disruption import build_scripted_scenarios
from ariadne.optimizer_p3 import run_policy_p3_ortools
from ariadne.rerouter import compare_policies_on_scenario
from ariadne.surrogate_ml2 import train_and_evaluate_surrogate


def main() -> None:
    t0 = time.perf_counter()
    cfg = load_config(ROOT / "config" / "parameters.yaml")
    sdir = ROOT / "data" / "processed" / "study_region"
    out_dir = ROOT / "data" / "processed" / "phase6"
    out_dir.mkdir(parents=True, exist_ok=True)

    hubs = pd.read_csv(sdir / "hubs.csv")
    corridors = pd.read_csv(sdir / "corridors.csv")
    shipments = pd.read_csv(sdir / "shipments.csv")

    # ------------------------------------------------------------------
    # 1. P0 vs P1 vs P2 vs P3 (OR-Tools MILP) on Scripted Scenarios
    # ------------------------------------------------------------------
    print("=== 1. Benchmarking P0 vs P1 vs P2 vs P3 (OR-Tools MILP) ===")
    baseline = run_cascade_simulation(hubs, corridors, shipments, cfg, disruptions=[])
    scenarios = build_scripted_scenarios(hubs, corridors, shipments)
    p3_rows = []
    for scen in scenarios:
        pol_map = compare_policies_on_scenario(hubs, corridors, shipments, [scen], cfg, baseline_result=baseline)
        p0_tots = pol_map["P0"].cost_summary["totals_by_tier"]
        p3_res, p3_meta = run_policy_p3_ortools(
            hubs, corridors, shipments, [scen], cfg, baseline_result=baseline, p0_totals_by_tier=p0_tots
        )
        all_pols = {**pol_map, "P3": p3_res}
        for pol_name, res in all_pols.items():
            m = res.cascade_result.metrics
            tots = res.cost_summary["totals_by_tier"]
            sav = res.cost_summary["net_saving_vs_p0"]
            p3_rows.append(
                {
                    "scenario": scen.disruption_id,
                    "policy": pol_name,
                    "rerouted": len(res.route_overrides),
                    "infeasible": len(res.infeasible_ids),
                    "late": m["late_shipments"],
                    "delay_h": round(m["total_delay_hours"], 1),
                    "sec_overload": m["overloaded_secondary_edges"],
                    "cost_base_usd": round(tots["base"]["total"], 0),
                    "save_base_usd": round(sav.get("base", 0.0), 0),
                    "cap_violations": res.capacity_violations_p2_check,
                    "solver_status": p3_meta["status"] if pol_name == "P3" else "-",
                }
            )
    p3_df = pd.DataFrame(p3_rows)
    p3_df.to_csv(out_dir / "p3_benchmark_comparison.csv", index=False)
    print(p3_df.to_string(index=False))

    # ------------------------------------------------------------------
    # 2. Controlled Multi-OD Single-Point Cascade Stress-Test Lab
    # ------------------------------------------------------------------
    print("\n=== 2. Controlled Multi-OD Single-Point Cascade Lab ===")
    lab = run_multi_od_cascade_lab(hubs, corridors, shipments, cfg, n_primary=24, n_secondary=40)
    lab.comparison_df.to_csv(out_dir / "cascade_lab_comparison.csv", index=False)
    lab.lab_shipments_df.to_csv(out_dir / "cascade_lab_shipments.csv", index=False)
    print(json.dumps(lab.anatomy_summary, indent=2))
    print("\n" + lab.comparison_df.to_string(index=False))

    # ------------------------------------------------------------------
    # 3. ML-2 Gradient-Boosted Cascade Surrogate (120 scenarios)
    # ------------------------------------------------------------------
    print("\n=== 3. Training & Evaluating ML-2 Cascade Surrogate (120 scenarios) ===")
    ml2 = train_and_evaluate_surrogate(hubs, corridors, shipments, cfg, n_samples=120, test_fraction=0.25)
    ml2.predictions_df.to_csv(out_dir / "ml2_held_out_predictions.csv", index=False)
    summary_payload = {
        "cascade_lab_anatomy": lab.anatomy_summary,
        "ml2_metrics": ml2.metrics,
        "ml2_top_feature_importances": dict(list(ml2.feature_importances.items())[:8]),
    }
    (out_dir / "phase6_summary.json").write_text(json.dumps(summary_payload, indent=2), encoding="utf-8")
    print(json.dumps(ml2.metrics, indent=2))
    print("\nTop ML-2 Feature Importances:")
    for k, v in list(ml2.feature_importances.items())[:6]:
        print(f"  - {k}: {v:.4f}")

    print(f"\nCompleted all Phase 6 stretch components in {time.perf_counter() - t0:.1f}s -> {out_dir}")


if __name__ == "__main__":
    main()
