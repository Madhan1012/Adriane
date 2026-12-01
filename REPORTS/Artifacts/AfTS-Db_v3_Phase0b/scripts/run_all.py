"""Run all Phase 0b checks in a deterministic order from the repo root."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent

SCRIPTS = [
    "environment.py",
    "endpoint_resolution.py",
    "assembled_graph.py",
    "roads_offsets.py",
    "rail_iww_attributes.py",
    "cost_csvs.py",
    "airline_routes.py",
    "quality_flags.py",
    "build_answers.py",
]


def main() -> None:
    for name in SCRIPTS:
        print(f"[phase0b] {name}", flush=True)
        subprocess.run([sys.executable, str(HERE / name)], check=True)


if __name__ == "__main__":
    main()
