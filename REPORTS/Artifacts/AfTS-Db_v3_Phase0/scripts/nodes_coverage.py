"""Task 7: node coverage by country and mode, plus node-layer integrity summaries."""

from __future__ import annotations

import pandas as pd

from common import (
    DATA_DIR,
    ROAD_FILE,
    jsonable,
    read_layer,
    utc_now,
    value_summary,
    write_csv,
    write_json,
)

NODE_LAYERS = [
    ("africa_airport_network.gpkg", "nodes", "airport", "iso3", None),
    ("africa_airport_ourairport.gpkg", "nodes", "airport_ourairports", "iso_country", None),
    ("africa_iww_network.gpkg", "nodes", "inland_waterway", "iso3", None),
    ("africa_maritime_network.gpkg", "nodes", "maritime", "iso3", None),
    ("africa_railways_network.gpkg", "nodes", "rail", "iso3", None),
    (ROAD_FILE, "nodes", "road_sample_first_5000", "iso3", 5000),
]


def main() -> None:
    coverage_rows = []
    summaries = {}
    for file_name, layer, mode, country_col, rows in NODE_LAYERS:
        gdf = read_layer(DATA_DIR / file_name, layer, rows=rows)
        scope = "sample_first_5000" if rows is not None else "full_layer"
        summary = {
            "file": file_name,
            "layer": layer,
            "mode": mode,
            "scope": scope,
            "rows": int(len(gdf)),
            "crs": str(gdf.crs),
            "columns": list(gdf.columns),
            "unique_ids": int(gdf["id"].nunique(dropna=True)),
            "duplicate_id_rows": int(len(gdf) - gdf["id"].nunique(dropna=True)),
            "null_ids": int(gdf["id"].isna().sum()),
            "null_geometry": int(gdf.geometry.isna().sum()),
            "total_bounds": [float(v) for v in gdf.total_bounds],
            "country_column": country_col,
            "country_summary": value_summary(gdf[country_col], top_n=10),
            "id_summary": value_summary(gdf["id"], top_n=5),
        }
        if "infra" in gdf.columns:
            summary["infra_summary"] = value_summary(gdf["infra"], top_n=20)
        if "name" in gdf.columns:
            summary["name_non_null"] = int(gdf["name"].notna().sum())
        summaries[f"{mode}::{file_name}::{layer}"] = jsonable(summary)

        grouped = (
            gdf[[country_col]]
            .assign(iso3=gdf[country_col].fillna("UNKNOWN").astype(str))
            .groupby("iso3")
            .size()
            .rename("node_count")
            .reset_index()
        )
        grouped["mode"] = mode
        grouped["source_file"] = file_name
        grouped["source_column"] = country_col
        grouped["scope"] = scope
        coverage_rows.extend(grouped.to_dict(orient="records"))

    multimodal = read_layer(DATA_DIR / "africa_multimodal.gpkg", "edges")
    endpoint_parts = []
    for prefix in ("from", "to"):
        part = pd.DataFrame(
            {
                "id": multimodal[f"{prefix}_id"].astype(str),
                "iso3": multimodal[f"{prefix}_iso3"].fillna("UNKNOWN").astype(str),
            }
        )
        endpoint_parts.append(part)
    endpoints = pd.concat(endpoint_parts, ignore_index=True)
    grouped = endpoints.groupby("iso3").size().rename("node_count").reset_index()
    grouped["mode"] = "multimodal_endpoint"
    grouped["source_file"] = "africa_multimodal.gpkg::edges"
    grouped["source_column"] = "from_iso3/to_iso3"
    grouped["scope"] = "derived_from_full_edges"
    coverage_rows.extend(grouped.to_dict(orient="records"))
    summaries["multimodal_endpoints"] = {
        "endpoint_records": int(len(endpoints)),
        "unique_endpoint_ids": int(endpoints["id"].nunique()),
        "iso3_missing_count": int((endpoints["iso3"] == "UNKNOWN").sum()),
        "distinct_iso3": int(endpoints["iso3"].nunique()),
    }

    fieldnames = ["iso3", "node_count", "mode", "source_file", "source_column", "scope"]
    write_csv("nodes_per_country_mode.csv", coverage_rows, fieldnames)
    write_json("node_coverage_summary.json", {"generated_utc": utc_now(), "layers": summaries})
    print("nodes_per_country_mode.csv rows:", len(coverage_rows))


if __name__ == "__main__":
    main()
