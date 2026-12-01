"""Task 5: inspect edge attributes, units, speed/capacity/cost availability."""

from __future__ import annotations

import math

import pandas as pd

from common import (
    DATA_DIR,
    ROAD_FILE,
    jsonable,
    numeric_summary,
    read_layer,
    utc_now,
    value_summary,
    write_csv,
    write_json,
)

EDGE_LAYERS = [
    ("africa_airport_network.gpkg", "edges", None),
    ("africa_iww_network.gpkg", "edges", None),
    ("africa_maritime_network.gpkg", "edges", None),
    ("africa_multimodal.gpkg", "edges", None),
    ("africa_railways_network.gpkg", "edges", None),
    (ROAD_FILE, "edges", 5000),
]

LENGTH_FIELDS = ["length_m", "distance_km", "length_km"]
SPEED_FIELDS = ["speed_freight", "speed_passenger", "tag_maxspeed"]
CAPACITY_TOKENS = ("capacity", "throughput", "volume", "tons", "seats")
COST_TOKENS = ("cost", "fare", "tariff", "rate", "price")


def haversine_km(lon1, lat1, lon2, lat2) -> float:
    radius = 6371.0088
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * radius * math.asin(math.sqrt(a))


def main() -> None:
    summaries = {}
    attribute_rows = []
    unit_rows = []
    for file_name, layer, rows in EDGE_LAYERS:
        gdf = read_layer(DATA_DIR / file_name, layer, rows=rows)
        scope = "sample_first_5000" if rows is not None else "full_layer"
        summary = {
            "file": file_name,
            "layer": layer,
            "scope": scope,
            "rows": int(len(gdf)),
            "crs": str(gdf.crs),
            "columns": list(gdf.columns),
            "null_geometry": int(gdf.geometry.isna().sum()),
            "geometry_types": gdf.geometry.dropna().geom_type.value_counts(dropna=False).to_dict(),
            "length_fields": [c for c in LENGTH_FIELDS if c in gdf.columns],
            "speed_fields": [c for c in SPEED_FIELDS if c in gdf.columns],
            "capacity_like_fields": [
                c for c in gdf.columns if any(tok in c.lower() for tok in CAPACITY_TOKENS)
            ],
            "cost_like_fields": [
                c for c in gdf.columns if any(tok in c.lower() for tok in COST_TOKENS)
            ],
            "columns": {},
        }
        for col in gdf.columns:
            if col == gdf.geometry.name:
                summary["columns"][str(col)] = {
                    "dtype": str(gdf[col].dtype),
                    "geometry_types": gdf[col].dropna().geom_type.value_counts(dropna=False).to_dict(),
                }
                continue
            col_summary = value_summary(gdf[col], top_n=10)
            if pd.api.types.is_numeric_dtype(gdf[col]):
                col_summary["numeric"] = numeric_summary(gdf[col])
            summary["columns"][str(col)] = col_summary
            attribute_rows.append(
                {
                    "file": file_name,
                    "layer": layer,
                    "scope": scope,
                    "column": col,
                    "dtype": str(gdf[col].dtype),
                    "non_null": col_summary["non_null"],
                    "null": col_summary["null"],
                    "distinct": col_summary["distinct"],
                    "numeric_summary": col_summary.get("numeric", ""),
                    "capacity_like": col in summary["capacity_like_fields"],
                    "cost_like": col in summary["cost_like_fields"],
                    "speed_like": col in summary["speed_fields"],
                    "length_like": col in summary["length_fields"],
                }
            )

        length_col = next((c for c in LENGTH_FIELDS if c in gdf.columns), None)
        if length_col is not None and gdf.geometry.notna().all():
            coords = gdf.geometry.apply(
                lambda geom: (geom.coords[0], geom.coords[-1])
                if hasattr(geom, "coords") and len(geom.coords) >= 2
                else (None, None)
            )
            haversine = []
            for (start, end) in coords:
                if start is None or end is None:
                    haversine.append(float("nan"))
                else:
                    haversine.append(haversine_km(start[0], start[1], end[0], end[1]))
            haversine_series = pd.Series(haversine, index=gdf.index)
            reported = pd.to_numeric(gdf[length_col], errors="coerce")
            reported_km = reported / 1000.0 if length_col.endswith("_m") else reported
            ratio = reported_km / haversine_series.replace(0, float("nan"))
            unit_rows.append(
                {
                    "file": file_name,
                    "layer": layer,
                    "scope": scope,
                    "length_field": length_col,
                    "reported_km_summary": numeric_summary(reported_km),
                    "endpoint_haversine_km_summary": numeric_summary(haversine_series),
                    "reported_km_div_endpoint_haversine_km": numeric_summary(ratio),
                    "note": "Endpoint straight-line check; not route length. Ratio near/above 1 expected.",
                }
            )
        summaries[f"{file_name}::{layer}"] = jsonable(summary)

    write_json("edge_attribute_summary.json", {"generated_utc": utc_now(), "layers": summaries})
    write_csv("edge_attribute_columns.csv", attribute_rows)
    write_json("edge_length_unit_checks.json", {"generated_utc": utc_now(), "checks": unit_rows})
    print("edge layers summarized:", len(summaries))


if __name__ == "__main__":
    main()
