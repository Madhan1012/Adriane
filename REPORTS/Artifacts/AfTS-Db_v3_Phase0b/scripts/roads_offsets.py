"""0b-3: road edge schema and null/class checks at five evenly spaced offsets."""

from __future__ import annotations

import json

import pandas as pd
import pyogrio

from common import DATA_DIR, PHASE0_RESULTS, jsonable, read_columns, utc_now, write_csv, write_json

FILE = "africa_roads_network.gpkg"
LAYER = "edges"
SAMPLE_SIZE = 5000
OFFSET_COUNT = 5
NULL_COLUMNS = [
    "tag_maxspeed",
    "tag_lanes",
    "lanes",
    "tag_surface",
    "material",
    "length_m",
]
CLASS_COLUMNS = ["tag_highway", "asset_type"]


def counts(series: pd.Series) -> list[dict[str, object]]:
    vc = series.fillna("UNKNOWN").value_counts(dropna=False)
    return [{"value": str(k), "count": int(v)} for k, v in vc.items()]


def main() -> None:
    info = pyogrio.read_info(DATA_DIR / FILE, layer=LAYER)
    total = int(info["features"])
    all_columns = [str(v) for v in info["fields"]]
    offsets = [int(i * total / OFFSET_COUNT) for i in range(OFFSET_COUNT)]

    frames = {}
    null_rows = []
    class_rows = []
    summary_offsets = []
    for offset in offsets:
        frame = read_columns(FILE, LAYER, columns=all_columns, skip_features=offset, max_features=SAMPLE_SIZE)
        frames[offset] = frame
        summary_offsets.append(
            {
                "offset": offset,
                "rows": int(len(frame)),
                "first_from_id": str(frame["from_id"].iloc[0]) if len(frame) else None,
                "last_from_id": str(frame["from_id"].iloc[-1]) if len(frame) else None,
            }
        )
        for column in NULL_COLUMNS:
            null_rows.append(
                {
                    "offset": offset,
                    "rows": int(len(frame)),
                    "column": column,
                    "null_pct": float(frame[column].isna().mean() * 100) if len(frame) else 100.0,
                    "non_null": int(frame[column].notna().sum()),
                }
            )
        for column in CLASS_COLUMNS:
            for item in counts(frame[column]):
                class_rows.append(
                    {
                        "offset": offset,
                        "column": column,
                        "value": item["value"],
                        "count": item["count"],
                        "pct_of_offset": float(item["count"]) / len(frame) * 100 if len(frame) else 0.0,
                    }
                )

    pooled = pd.concat(frames.values(), ignore_index=True)
    pooled_class_counts = {
        column: {str(k): int(v) for k, v in pooled[column].fillna("UNKNOWN").value_counts(dropna=False).items()}
        for column in CLASS_COLUMNS
    }
    pooled_null_pct = {
        column: float(pooled[column].isna().mean() * 100) for column in NULL_COLUMNS
    }

    phase0 = json.loads((PHASE0_RESULTS / "roads_sample_summary.json").read_text(encoding="utf-8"))
    phase0_edges = phase0["layers"]["edges"]
    phase0_highway = {
        item["value"]: item["count"] for item in phase0_edges["sample_columns"]["tag_highway"]["top_values"]
    }
    first = frames[offsets[0]]
    first_highway = {str(k): int(v) for k, v in first["tag_highway"].fillna("UNKNOWN").value_counts().items()}
    phase0_maxspeed_non_null = phase0_edges["sample_columns"]["tag_maxspeed"]["non_null"]
    first_maxspeed_non_null = int(first["tag_maxspeed"].notna().sum())

    changed = {
        "first_offset_matches_phase0_first_5000_rows": first_highway == phase0_highway
        and first_maxspeed_non_null == phase0_maxspeed_non_null,
        "tag_highway_values_in_pooled_offsets_not_in_phase0_first_5000": sorted(
            set(pooled_class_counts["tag_highway"]) - set(phase0_highway)
        ),
        "tag_highway_values_in_phase0_first_5000_not_in_pooled_offsets": sorted(
            set(phase0_highway) - set(pooled_class_counts["tag_highway"])
        ),
        "tag_maxspeed_null_pct_first_offset": float(first["tag_maxspeed"].isna().mean() * 100),
        "tag_maxspeed_null_pct_pooled_offsets": pooled_null_pct["tag_maxspeed"],
        "tag_maxspeed_null_pct_phase0_first_5000": float(
            phase0_edges["sample_columns"]["tag_maxspeed"]["null"]
        )
        / float(phase0_edges["sample_columns"]["tag_maxspeed"]["non_null"] + phase0_edges["sample_columns"]["tag_maxspeed"]["null"])
        * 100,
    }
    changed["first_5000_result_changed"] = (
        bool(changed["tag_highway_values_in_pooled_offsets_not_in_phase0_first_5000"])
        or abs(changed["tag_maxspeed_null_pct_first_offset"] - changed["tag_maxspeed_null_pct_pooled_offsets"]) > 1e-9
    )

    write_csv("roads_columns.csv", [{"column": c} for c in all_columns], ["column"])
    write_csv("roads_offset_null_pct.csv", null_rows)
    write_csv("roads_offset_class_counts.csv", class_rows)
    write_json(
        "roads_offsets_summary.json",
        {
            "task": "0b-3",
            "generated_utc": utc_now(),
            "file": FILE,
            "layer": LAYER,
            "full_feature_count_from_read_info": total,
            "sample_size_per_offset": SAMPLE_SIZE,
            "offsets": summary_offsets,
            "method": "pyogrio.read_dataframe with skip_features and max_features; no full load",
            "all_columns": all_columns,
            "null_columns": NULL_COLUMNS,
            "class_or_type_columns": CLASS_COLUMNS,
            "pooled_rows": int(len(pooled)),
            "pooled_null_pct": pooled_null_pct,
            "pooled_class_counts": pooled_class_counts,
            "comparison_to_phase0_first_5000": changed,
        },
    )
    print("road offsets:", offsets, "pooled rows:", len(pooled))


if __name__ == "__main__":
    main()
