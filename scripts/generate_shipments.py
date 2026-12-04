"""CLI entrypoint for Phase 1b: Study-Region Extraction, Synthetic Shipments & Capacity Calibration.

Usage (from project root):
    conda run -n ard python scripts/generate_shipments.py
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ariadne.shipment_generator import build_study_region_dataset


def main() -> None:
    t0 = time.perf_counter()
    print("Extracting locked study region & generating synthetic shipments (seed=20261201)...")
    result, paths = build_study_region_dataset(project_root=ROOT)
    elapsed = time.perf_counter() - t0

    print(f"\nCompleted in {elapsed:.2f}s")
    print("Saved artifacts:")
    for name, path in paths.items():
        print(f"  - {name}: {path}")

    print("\nStudy-region & shipment summary:")
    print(json.dumps(result.summary, indent=2))


if __name__ == "__main__":
    main()
