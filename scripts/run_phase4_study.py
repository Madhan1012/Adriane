"""CLI runner for Phase 4: Full Backtest-Style Evaluation, Bottleneck Ranking, Figures & Exports.

Usage (from project root):
    conda run -n ard python scripts/run_phase4_study.py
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

from ariadne.config import load_config
from ariadne.evaluation import export_phase4_study


def main() -> None:
    t0 = time.perf_counter()
    cfg = load_config(ROOT / "config" / "parameters.yaml")
    sdir = ROOT / "data" / "processed" / "study_region"
    out_dir = ROOT / "data" / "processed" / "phase4"

    hubs = pd.read_csv(sdir / "hubs.csv")
    corridors = pd.read_csv(sdir / "corridors.csv")
    shipments = pd.read_csv(sdir / "shipments.csv")

    print("Running Phase 4 backtest-style study (4 scripted + 30 ML-1 random scenarios, bottlenecks, sensitivity, figures)...")
    result = export_phase4_study(
        hubs_df=hubs,
        corridors_df=corridors,
        shipments_df=shipments,
        config=cfg,
        output_dir=out_dir,
        n_random=int(cfg["simulation"]["disruption_scenarios_random_count"]),
        top_n_bottlenecks=12,
    )
    elapsed = time.perf_counter() - t0

    print(f"\nCompleted full Phase 4 study in {elapsed:.1f}s")
    print("\n=== Aggregate Policy Comparison ===")
    print(json.dumps(result["summary"], indent=2))

    print("\n=== Top 10 Network Bottlenecks (48h Full Closure) ===")
    bn = result["bottlenecks_df"].head(10)[
        [
            "element_type",
            "label",
            "mode_or_type",
            "p0_delay_hours",
            "p2_residual_delay_hours",
            "p2_delay_reduction_pct",
            "p2_infeasible",
        ]
    ]
    print(bn.to_string(index=False))

    print("\nSaved exports:")
    for k, v in result["paths"].items():
        if k == "figures":
            print(f"  - figures ({len(v)} PNGs): {out_dir / 'figures'}")
        else:
            print(f"  - {k}: {v}")


if __name__ == "__main__":
    main()
