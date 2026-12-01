"""0b-4: rail and IWW edge attribute inventory and targeted null checks."""

from __future__ import annotations

import re

import pyogrio

from common import DATA_DIR, jsonable, utc_now, write_csv, write_json

SOURCES = [
    ("rail", "africa_railways_network.gpkg", "edges"),
    ("inland_waterway", "africa_iww_network.gpkg", "edges"),
]
STATUS_RE = re.compile(r"(status|operational|state|open|abandon|disuse|electrified)", re.I)
TRACK_RE = re.compile(r"(track|tracks|track_count)", re.I)
IWW_FIELD_RE = re.compile(r"(speed|depth|draught|draft|capacity|throughput|tonnage)", re.I)


def main() -> None:
    summary = {
        "task": "0b-4",
        "generated_utc": utc_now(),
        "layers": {},
    }
    column_rows = []
    status_rows = []

    for mode, file_name, layer in SOURCES:
        info = pyogrio.read_info(DATA_DIR / file_name, layer=layer)
        columns = [str(v) for v in info["fields"]]
        frame = pyogrio.read_dataframe(DATA_DIR / file_name, layer=layer, read_geometry=False)
        null_pcts = {c: float(frame[c].isna().mean() * 100) for c in columns}
        for column in columns:
            column_rows.append(
                {
                    "mode": mode,
                    "file_layer": f"{file_name}::{layer}",
                    "column": column,
                    "null_pct": null_pcts[column],
                    "non_null": int(frame[column].notna().sum()),
                    "distinct": int(frame[column].nunique(dropna=True)),
                }
            )

        status_columns = [c for c in columns if STATUS_RE.search(c)]
        track_columns = [c for c in columns if TRACK_RE.search(c)]
        gauge_columns = [c for c in columns if c.lower() == "gauge" or "gauge" in c.lower()]
        speed_columns = [c for c in columns if "speed" in c.lower()]

        for column in status_columns:
            vc = frame[column].fillna("UNKNOWN").value_counts(dropna=False)
            for value, count in vc.items():
                status_rows.append(
                    {
                        "mode": mode,
                        "file_layer": f"{file_name}::{layer}",
                        "column": column,
                        "value": str(value),
                        "count": int(count),
                    }
                )

        target = {}
        for label, names in [
            ("speed", speed_columns),
            ("gauge", gauge_columns),
            ("status_operational", status_columns),
            ("track_count", track_columns),
        ]:
            if names:
                target[label] = {c: null_pcts[c] for c in names}
            else:
                target[label] = "UNKNOWN: no matching column in schema"

        layer_summary = {
            "file_layer": f"{file_name}::{layer}",
            "rows": int(len(frame)),
            "all_non_geometry_columns": columns,
            "all_column_null_pct": null_pcts,
            "targeted_null_pct": target,
            "status_distinct_values": {
                c: [{"value": str(v), "count": int(n)} for v, n in frame[c].fillna("UNKNOWN").value_counts(dropna=False).items()]
                for c in status_columns
            },
        }
        if mode == "inland_waterway":
            matching = [c for c in columns if IWW_FIELD_RE.search(c)]
            layer_summary["speed_depth_draught_capacity_fields"] = matching
            layer_summary["speed_depth_draught_capacity_result"] = (
                "UNKNOWN: no matching column in schema" if not matching else matching
            )
        summary["layers"][mode] = layer_summary

    write_csv("rail_iww_columns.csv", column_rows)
    write_csv("rail_iww_status_values.csv", status_rows)
    write_json("rail_iww_attributes_summary.json", jsonable(summary))
    print("rail/IWW layers:", ", ".join(summary["layers"]))


if __name__ == "__main__":
    main()
