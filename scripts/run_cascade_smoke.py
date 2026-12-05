"""CLI smoke runner for Phase 2: evaluates scripted disruption scenarios under P0 (do nothing).

Usage (from project root):
    conda run -n ard python scripts/run_cascade_smoke.py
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
from ariadne.config import load_config
from ariadne.disruption import build_scripted_scenarios


def main() -> None:
    t0 = time.perf_counter()
    cfg = load_config(ROOT / "config" / "parameters.yaml")
    sdir = ROOT / "data" / "processed" / "study_region"

    hubs = pd.read_csv(sdir / "hubs.csv")
    corridors = pd.read_csv(sdir / "corridors.csv")
    shipments = pd.read_csv(sdir / "shipments.csv")

    base = run_cascade_simulation(hubs, corridors, shipments, cfg, disruptions=[])
    scenarios = build_scripted_scenarios(hubs, corridors, shipments)

    print(f"Baseline (zero disruption): delivered={base.metrics['delivered_count']}/{base.metrics['n_shipments']}, "
          f"late={base.metrics['late_shipments']}\n")

    summary_rows = []
    for scen in scenarios:
        res = run_cascade_simulation(hubs, corridors, shipments, cfg, disruptions=[scen], baseline_result=base)
        row = {
            "scenario": scen.disruption_id,
            "target": f"{scen.target_type}:{scen.target_id}",
            "dur_h": scen.duration_h,
            "cap_mult": scen.capacity_multiplier,
            "eta_changed": res.metrics["eta_changed_count"],
            "late": res.metrics["late_shipments"],
            "delay_h": round(res.metrics["total_delay_hours"], 1),
            "sec_overload": res.metrics["overloaded_secondary_edges"],
            "depth_hops": res.metrics["cascade_depth_hops"],
            "depth_h": res.metrics["cascade_depth_hours"],
        }
        summary_rows.append(row)

    print(pd.DataFrame(summary_rows).to_string(index=False))
    print(f"\nCompleted {len(scenarios)} scripted scenarios in {time.perf_counter() - t0:.2f}s")


if __name__ == "__main__":
    main()
