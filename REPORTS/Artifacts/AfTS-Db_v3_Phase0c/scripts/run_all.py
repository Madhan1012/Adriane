"""Run all Phase 0c checks in a deterministic order from the repo root."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent

SCRIPTS = [
    "environment.py",
    "graph_variants.py",
    "regions.py",
    "transfer_fields.py",
    "edge_facts.py",
    "unit_sanity.py",
    "build_answers.py",
]


def main() -> None:
    for name in SCRIPTS:
        print(f"[phase0c] {name}", flush=True)
        subprocess.run([sys.executable, str(HERE / name)], check=True)


if __name__ == "__main__":
    main()
