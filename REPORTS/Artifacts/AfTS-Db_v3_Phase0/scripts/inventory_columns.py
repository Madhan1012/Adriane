"""Tasks 3/5: layer-by-layer schema inventory without loading the road network."""

from __future__ import annotations

import pandas as pd
from openpyxl import load_workbook

from common import (
    DATA_DIR,
    ROAD_FILE,
    layer_info,
    layer_names,
    utc_now,
    write_csv,
    write_json,
)


def main() -> None:
    layers = {}
    column_rows = []

    for path in sorted(DATA_DIR.glob("*.gpkg")):
        for layer in layer_names(path):
            info = layer_info(path, layer)
            layers[f"{path.name}::{layer}"] = info
            for column, dtype in info["fields"].items():
                column_rows.append(
                    {
                        "source_file": path.name,
                        "layer_or_sheet": layer,
                        "column": column,
                        "dtype": dtype,
                        "geometry_type": info["geometry_type"],
                        "crs": info["crs"],
                        "feature_count": info["features"],
                        "load_policy": "schema only" if path.name == ROAD_FILE else "schema from pyogrio.read_info",
                    }
                )

    for path in sorted(DATA_DIR.glob("*.csv")):
        df = pd.read_csv(path, nrows=0)
        for column in df.columns:
            column_rows.append(
                {
                    "source_file": path.name,
                    "layer_or_sheet": "",
                    "column": str(column),
                    "dtype": "UNKNOWN (full CSV inspected in cost_csv_summary.json)",
                    "geometry_type": "",
                    "crs": "",
                    "feature_count": "",
                    "load_policy": "header only",
                }
            )

    metadata_path = DATA_DIR / "METADATA.xlsx"
    wb = load_workbook(metadata_path, read_only=True, data_only=True)
    for ws in wb.worksheets:
        header = [cell.value for cell in next(ws.iter_rows(min_row=1, max_row=1))]
        for idx, value in enumerate(header, start=1):
            if value is not None:
                column_rows.append(
                    {
                        "source_file": metadata_path.name,
                        "layer_or_sheet": ws.title,
                        "column": str(value),
                        "dtype": "UNKNOWN (full dump in metadata_dump.md)",
                        "geometry_type": "",
                        "crs": "",
                        "feature_count": ws.max_row - 1,
                        "load_policy": "header only",
                    }
                )

    write_csv("column_inventory.csv", column_rows)
    write_json("layer_inventory.json", {"generated_utc": utc_now(), "layers": layers})
    print("column_inventory.csv rows:", len(column_rows))


if __name__ == "__main__":
    main()
