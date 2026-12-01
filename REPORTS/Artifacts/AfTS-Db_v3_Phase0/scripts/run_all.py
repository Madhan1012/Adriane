"""Run all Phase 0 inspection scripts in a deterministic order from the repo root."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent

SCRIPTS = [
    "probe_layers.py",
    "inventory.py",
    "metadata_dump.py",
    "cost_csvs.py",
    "inventory_columns.py",
    "nodes_coverage.py",
    "multimodal_deepdive.py",
    "edge_attributes.py",
    "airline_routes.py",
    "roads_sample.py",
    "quality_flags.py",
]


def main() -> None:
    for name in SCRIPTS:
        script = HERE / name
        print(f"[phase0] {name}", flush=True)
        subprocess.run([sys.executable, str(script)], check=True)


if __name__ == "__main__":
    main()
