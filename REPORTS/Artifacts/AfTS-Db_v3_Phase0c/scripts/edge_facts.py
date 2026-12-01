"""0c-4: directionality, maritime/rail/road edge facts and units."""

from __future__ import annotations

from collections import Counter, defaultdict

import numpy as np
import pandas as pd
import pyogrio

from common import (
    DATA_DIR,
    as_str,
    jsonable,
    metadata_index,
    read_columns,
    utc_now,
    value_counts,
    write_csv,
    write_json,
)

ROAD_OFFSETS = [0, 449364, 898729, 1348093, 1797458]
ROAD_SAMPLE_ROWS = 5000
ROAD_CLASSES = ["motorway", "trunk", "primary", "secondary", "tertiary"]


def reciprocal_stats(frame: pd.DataFrame, from_col: str = "from_id", to_col: str = "to_id") -> dict:
    pairs = list(zip(as_str(frame[from_col]), as_str(frame[to_col])))
    pair_set = set(pairs)
    with_reciprocal = sum(1 for a, b in pairs if (b, a) in pair_set)
    unordered = Counter(tuple(sorted((a, b))) for a, b in pairs)
    reciprocal_unordered = sum(1 for a, b in unordered if a != b and (b, a) in pair_set)
    return {
        "edges": len(pairs),
        "edges_with_reciprocal": int(with_reciprocal),
        "edges_with_reciprocal_pct": float(with_reciprocal / len(pairs) * 100) if pairs else 0.0,
        "unordered_pairs": len(unordered),
        "reciprocal_unordered_pairs": int(reciprocal_unordered),
        "self_loops": int(sum(1 for a, b in pairs if a == b)),
        "distinct_from_ids": int(len(set(a for a, _ in pairs))),
        "distinct_to_ids": int(len(set(b for _, b in pairs))),
    }


def metadata_cell(sheet: str, row: int, letter: str) -> str:
    for item in metadata_index():
        if item["sheet"] == sheet and item["row"] == row and item["cell"] == f"{letter}{row}":
            return item["value"]
    return "UNKNOWN"


def main() -> None:
    airline = read_columns(
        "africa_airport_network.gpkg",
        "edges",
        ["from_id", "to_id"],
    )
    airline_reciprocal = reciprocal_stats(airline)

    maritime = read_columns("africa_maritime_network.gpkg", "edges", read_geometry=False)
    maritime_reciprocal = reciprocal_stats(maritime)
    maritime_columns = list(maritime.columns)
    maritime_length_field = "distance_km" if "distance_km" in maritime_columns else "UNKNOWN"
    length_unit_row = metadata_cell("edges", 11, "A")
    length_unit_structure = metadata_cell("edges", 11, "B")
    length_unit_description = metadata_cell("edges", 11, "C")

    rail = read_columns(
        "africa_railways_network.gpkg",
        "edges",
        ["from_id", "to_id", "status", "gauge"],
    )
    open_rail = rail[rail["status"].astype(str).str.strip().str.lower() == "open"].copy()
    gauge_raw = open_rail["gauge"].copy()
    gauge_values = gauge_raw.where(gauge_raw.notna(), "UNKNOWN").astype(str).str.strip()
    gauge_counts = value_counts(gauge_values)
    gauge_edge_rows = [{"column": "gauge", "status": "open", **item} for item in gauge_counts]
    write_csv("open_rail_gauge_counts.csv", gauge_edge_rows, ["column", "status", "value", "count"])

    incident_gauges: dict[str, set[str]] = defaultdict(set)
    for a, b, gauge in zip(as_str(open_rail["from_id"]), as_str(open_rail["to_id"]), gauge_values):
        if gauge == "UNKNOWN":
            continue
        incident_gauges[a].add(gauge)
        incident_gauges[b].add(gauge)
    multi_gauge_nodes = {node: sorted(values) for node, values in incident_gauges.items() if len(values) > 1}

    road_frames = []
    for offset in ROAD_OFFSETS:
        frame = pyogrio.read_dataframe(
            DATA_DIR / "africa_roads_network.gpkg",
            layer="edges",
            columns=["tag_highway", "length_m"],
            skip_features=offset,
            max_features=ROAD_SAMPLE_ROWS,
            read_geometry=False,
        )
        frame["offset"] = offset
        road_frames.append(frame)
    road_sample = pd.concat(road_frames, ignore_index=True)
    road_class = road_sample["tag_highway"].fillna("UNKNOWN").astype(str).str.strip().str.lower()
    road_class = road_class.where(road_class.isin(ROAD_CLASSES), "other")
    length = pd.to_numeric(road_sample["length_m"], errors="coerce")
    valid = length.notna()
    total_length = float(length[valid].sum())
    road_rows = []
    for cls in [*ROAD_CLASSES, "other"]:
        cls_length = float(length[valid & (road_class == cls)].sum())
        road_rows.append(
            {
                "road_class": cls,
                "length_m": cls_length,
                "length_km": cls_length / 1000.0,
                "share_pct": cls_length / total_length * 100 if total_length else 0.0,
                "edge_count": int((road_class == cls).sum()),
            }
        )
    write_csv(
        "road_length_share_by_class.csv",
        road_rows,
        ["road_class", "length_m", "length_km", "share_pct", "edge_count"],
    )

    write_csv(
        "edge_facts_summary_rows.csv",
        [
            {"metric": "airline_edges_with_reciprocal", "value": airline_reciprocal["edges_with_reciprocal"]},
            {"metric": "airline_edges_with_reciprocal_pct", "value": airline_reciprocal["edges_with_reciprocal_pct"]},
            {"metric": "maritime_edges_with_reciprocal", "value": maritime_reciprocal["edges_with_reciprocal"]},
            {"metric": "maritime_edges_with_reciprocal_pct", "value": maritime_reciprocal["edges_with_reciprocal_pct"]},
            {"metric": "open_rail_nodes_with_different_incident_gauges", "value": len(multi_gauge_nodes)},
            {"metric": "road_sample_rows", "value": len(road_sample)},
            {"metric": "road_sample_length_m", "value": total_length},
        ],
        ["metric", "value"],
    )

    write_json(
        "edge_facts_summary.json",
        jsonable(
            {
                "task": "0c-4",
                "generated_utc": utc_now(),
                "airline_routes": airline_reciprocal,
                "maritime": {
                    "edges": len(maritime),
                    "columns": maritime_columns,
                    "length_field": maritime_length_field,
                    "length_unit_metadata": {
                        "sheet": "edges",
                        "row": 11,
                        "cell": "A11",
                        "value": length_unit_row,
                        "structure": length_unit_structure,
                        "description": length_unit_description,
                    },
                    "reciprocal": maritime_reciprocal,
                },
                "open_rail_gauge": {
                    "edges": int(len(open_rail)),
                    "distinct_values_counts": gauge_edge_rows,
                    "nodes_with_different_non_null_incident_gauges": len(multi_gauge_nodes),
                    "nodes_with_different_non_null_incident_gauges_list": [
                        {"node_id": node, "gauges": gauges} for node, gauges in sorted(multi_gauge_nodes.items())
                    ],
                },
                "road_sample": {
                    "offsets": ROAD_OFFSETS,
                    "rows_per_offset": ROAD_SAMPLE_ROWS,
                    "pooled_rows": len(road_sample),
                    "total_length_m": total_length,
                    "share_by_class": road_rows,
                },
            }
        ),
    )
    print("airline reciprocal", airline_reciprocal["edges_with_reciprocal"], airline_reciprocal["edges_with_reciprocal_pct"])
    print("maritime reciprocal", maritime_reciprocal["edges_with_reciprocal"], maritime_reciprocal["edges_with_reciprocal_pct"])
    print("multi-gauge nodes", len(multi_gauge_nodes))


if __name__ == "__main__":
    main()
