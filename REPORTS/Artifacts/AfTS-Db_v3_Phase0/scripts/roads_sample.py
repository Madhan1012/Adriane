"""Task 9: schema plus first-5,000-feature samples of the large road GeoPackage only."""

from __future__ import annotations

import pandas as pd

from common import (
    DATA_DIR,
    ROAD_FILE,
    jsonable,
    layer_info,
    numeric_summary,
    read_layer,
    utc_now,
    value_summary,
    write_csv,
    write_json,
)

SAMPLE_ROWS = 5000


def main() -> None:
    path = DATA_DIR / ROAD_FILE
    summaries = {}
    sample_rows = []
    for layer in ("nodes", "edges"):
        info = layer_info(path, layer)
        gdf = read_layer(path, layer, rows=SAMPLE_ROWS)
        columns = {}
        for col in gdf.columns:
            if col == gdf.geometry.name:
                columns[str(col)] = {
                    "geometry_types": gdf[col].dropna().geom_type.value_counts(dropna=False).to_dict(),
                    "null": int(gdf[col].isna().sum()),
                }
                continue
            col_summary = value_summary(gdf[col], top_n=20)
            if pd.api.types.is_numeric_dtype(gdf[col]):
                col_summary["numeric"] = numeric_summary(gdf[col])
            columns[str(col)] = col_summary
        summary = {
            "file": path.name,
            "layer": layer,
            "full_feature_count_from_read_info": info["features"],
            "sample_rows_requested": SAMPLE_ROWS,
            "sample_rows_obtained": int(len(gdf)),
            "crs": info["crs"],
            "geometry_type": info["geometry_type"],
            "full_layer_bounds": info["total_bounds"],
            "full_layer_schema": info["fields"],
            "sample_columns": columns,
            "sample_bounds": [float(v) for v in gdf.total_bounds],
            "load_policy": "schema from pyogrio.read_info plus first 5000 features only",
        }
        summaries[layer] = jsonable(summary)
        sample = gdf.drop(columns=[gdf.geometry.name]).head(20)
        for _, row in sample.iterrows():
            sample_rows.append({"layer": layer, **{str(k): v for k, v in row.items()}})

    write_json("roads_sample_summary.json", {"generated_utc": utc_now(), "layers": summaries})
    write_csv("roads_sample_rows.csv", sample_rows)
    print("roads nodes schema + sample:", summaries["nodes"]["full_feature_count_from_read_info"], summaries["nodes"]["sample_rows_obtained"])
    print("roads edges schema + sample:", summaries["edges"]["full_feature_count_from_read_info"], summaries["edges"]["sample_rows_obtained"])


if __name__ == "__main__":
    main()
