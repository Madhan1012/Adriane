"""CLI entrypoint for Phase 1 Network Builder.

Usage (from project root):
    conda run -n ard python scripts/build_network.py
    conda run -n ard python scripts/build_network.py --countries KEN UGA TZA RWA BDI
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ariadne.network_builder import build_multimodal_network, save_network_artifacts


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build Ariadne Phase 1 multimodal hub network.")
    parser.add_argument(
        "--countries",
        nargs="+",
        default=None,
        help="Optional ISO3 country codes to restrict hub contraction (e.g. KEN UGA TZA RWA BDI).",
    )
    parser.add_argument(
        "--max-road-neighbors",
        type=int,
        default=8,
        help="Maximum direct road corridors retained per hub (default: 8).",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=ROOT / "data" / "processed" / "network",
        help="Output directory for abstracted hub graph CSV/JSON files.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    t0 = time.perf_counter()
    include_countries = set(args.countries) if args.countries else None

    print("Building Ariadne Phase 1 multimodal hub graph (read-only AfTS-Db v3)...")
    result = build_multimodal_network(
        project_root=ROOT,
        include_countries=include_countries,
        max_road_neighbors=args.max_road_neighbors,
    )
    paths = save_network_artifacts(result, args.output_dir)
    elapsed = time.perf_counter() - t0

    print(f"\nCompleted in {elapsed:.1f}s")
    print("Saved artifacts:")
    for name, path in paths.items():
        print(f"  - {name}: {path}")

    print("\nValidation summary:")
    print(json.dumps(result.validation, indent=2))

    if result.missing_ne_iso3:
        print(f"\nAfTS-Db ISO3 codes not found in Natural Earth: {result.missing_ne_iso3}")

    if len(result.region_candidates_df) > 0:
        print("\nTop 10 contiguous study-region candidates (Natural Earth adjacency):")
        print(result.region_candidates_df.head(10).to_string(index=False))
    else:
        print("\nNo multi-country candidates ranked (e.g., single-region filter or <4 countries).")


if __name__ == "__main__":
    main()
