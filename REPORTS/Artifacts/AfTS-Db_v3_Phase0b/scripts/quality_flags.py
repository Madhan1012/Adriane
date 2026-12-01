"""0b-7: reproduce Phase 0 quality flags verbatim and add layer/count fields."""

from __future__ import annotations

import csv
import shutil

from common import PHASE0_RESULTS, RESULTS, utc_now, write_csv, write_json

SOURCE = PHASE0_RESULTS / "quality_flags.csv"
COPY = RESULTS / "quality_flags_phase0_verbatim.csv"

LAYERS = {
    "DQ01": "africa_maritime_network.gpkg::nodes; africa_maritime_network.gpkg::edges",
    "DQ02": "africa_multimodal.gpkg",
    "DQ03": "africa_iww_network.gpkg::edges; africa_maritime_network.gpkg::edges; africa_multimodal.gpkg::edges; africa_railways_network.gpkg::edges; africa_roads_network.gpkg::edges",
    "DQ04": "africa_airport_network.gpkg::edges; africa_iww_network.gpkg::edges; africa_maritime_network.gpkg::edges; africa_multimodal.gpkg::edges; africa_railways_network.gpkg::edges; africa_roads_network.gpkg::edges",
    "DQ05": "africa_corridors_costs.csv; africa_rails_costs.csv",
    "DQ06": "africa_railways_network.gpkg::edges; africa_roads_network.gpkg::edges",
    "DQ07": "africa_multimodal.gpkg::edges",
    "DQ08": "africa_multimodal.gpkg::edges",
    "DQ09": "africa_multimodal.gpkg::edges",
    "DQ10": "africa_multimodal.gpkg::edges",
    "DQ11": "africa_airport_network.gpkg::nodes",
    "DQ12": "africa_airport_network.gpkg::nodes; africa_airport_ourairport.gpkg::nodes",
    "DQ13": "africa_rails_costs.csv",
    "DQ14": "africa_iww_network.gpkg::nodes",
    "DQ15": "africa_maritime_network.gpkg::nodes",
    "DQ16": "inspected AfTS-Db schemas",
    "DQ17": "africa_roads_network.gpkg::nodes; africa_roads_network.gpkg::edges",
}


def main() -> None:
    shutil.copyfile(SOURCE, COPY)
    with SOURCE.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    expanded = []
    for row in rows:
        flag_id = row["flag_id"]
        expanded.append(
            {
                "flag_id": flag_id,
                "severity": row["severity"],
                "layer": LAYERS.get(flag_id, "UNKNOWN"),
                "count_verbatim_from_evidence": row["evidence"],
                "description_verbatim": row["flag"],
                "task": row["task"],
                "source_outputs_verbatim": row["source_outputs"],
            }
        )
    write_csv(
        "quality_flags_0b.csv",
        expanded,
        [
            "flag_id",
            "severity",
            "layer",
            "count_verbatim_from_evidence",
            "description_verbatim",
            "task",
            "source_outputs_verbatim",
        ],
    )
    write_json(
        "quality_flags_0b_summary.json",
        {
            "task": "0b-7",
            "generated_utc": utc_now(),
            "source": str(SOURCE),
            "verbatim_copy": str(COPY),
            "flag_count": len(rows),
        },
    )
    print("quality flags copied:", len(rows))


if __name__ == "__main__":
    main()
