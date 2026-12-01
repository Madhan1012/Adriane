"""0b-5: cost CSV columns, metadata units, row meaning and edge join checks."""

from __future__ import annotations

import re

import pandas as pd
import pyogrio
from openpyxl import load_workbook

from common import DATA_DIR, jsonable, utc_now, write_csv, write_json

COST_FILES = ["africa_corridors_costs.csv", "africa_rails_costs.csv"]
JOIN_TARGETS = {
    "africa_corridors_costs.csv": ("corridor_name", "africa_roads_network.gpkg", "edges", "corridor_name"),
    "africa_rails_costs.csv": ("line", "africa_railways_network.gpkg", "edges", "line"),
}


def norm(value: object) -> str:
    return str(value).strip() if value is not None and not pd.isna(value) else ""


def metadata_index() -> list[dict[str, object]]:
    workbook = load_workbook(DATA_DIR / "METADATA.xlsx", read_only=True, data_only=True)
    rows = []
    for sheet in workbook.sheetnames:
        ws = workbook[sheet]
        for row in ws.iter_rows():
            for cell in row:
                value = cell.value
                if value is None:
                    continue
                rows.append(
                    {
                        "sheet": sheet,
                        "row": int(cell.row),
                        "column_letter": cell.column_letter,
                        "value": str(value).strip(),
                    }
                )
    workbook.close()
    return rows


def find_metadata(column: str, meta_rows: list[dict[str, object]]) -> dict[str, object] | None:
    target = column.strip().lower()
    for item in meta_rows:
        value = str(item["value"]).strip().lower()
        if value == target or value == target.replace("_", " "):
            return item
    # Named special case: length_km is documented as length(/distance)_m (/km).
    if target == "length_km":
        for item in meta_rows:
            if "length(/distance)_m" in str(item["value"]).lower():
                return item
    return None


def metadata_unit(item: dict[str, object] | None, column: str) -> str:
    if item is None:
        return "UNKNOWN"
    value = str(item["value"])
    if column == "length_km" or "length(/distance)_m" in value.lower():
        return "number; length in meters (/km), per METADATA row text"
    if re.search(r"cost|USD|investment|OM", column, re.I):
        return "UNKNOWN"
    return "UNKNOWN"


def main() -> None:
    meta_rows = metadata_index()
    column_rows = []
    file_summary = {}

    for file_name in COST_FILES:
        frame = pd.read_csv(DATA_DIR / file_name)
        file_columns = list(frame.columns)
        for column in file_columns:
            item = find_metadata(column, meta_rows)
            column_rows.append(
                {
                    "file": file_name,
                    "column": column,
                    "documented_unit": metadata_unit(item, column),
                    "metadata_sheet": item["sheet"] if item else "UNKNOWN",
                    "metadata_row": item["row"] if item else "UNKNOWN",
                    "metadata_cell": f"{item['column_letter']}{item['row']}" if item else "UNKNOWN",
                    "metadata_cell_value": item["value"] if item else "UNKNOWN",
                    "header_text": column,
                }
            )

        key, gpkg, layer, edge_key = JOIN_TARGETS[file_name]
        keys = frame[key].astype(str).fillna("") if key in frame.columns else pd.Series([""] * len(frame))
        edge_frame = pyogrio.read_dataframe(DATA_DIR / gpkg, layer=layer, columns=[edge_key], read_geometry=False)
        raw_edge_values = set(edge_frame[edge_key].dropna().astype(str))
        trimmed_edge_values = {v.strip() for v in raw_edge_values}
        token_edge_values = set()
        for value in raw_edge_values:
            for token in str(value).split("/"):
                token = token.strip()
                if token:
                    token_edge_values.add(token)

        raw_keys = keys.astype(str)
        trimmed_keys = keys.map(norm)
        raw_matches = int(raw_keys.isin(raw_edge_values).sum())
        trimmed_matches = int(trimmed_keys.isin(trimmed_edge_values).sum())
        token_matches = int(trimmed_keys.isin(token_edge_values).sum())
        join = {
            "cost_csv_key": key,
            "geo_package": gpkg,
            "geo_package_layer": layer,
            "geo_package_key": edge_key,
            "cost_rows": int(len(frame)),
            "cost_non_null_key_rows": int(frame[key].notna().sum()) if key in frame.columns else 0,
            "cost_distinct_keys": int(frame[key].nunique(dropna=True)) if key in frame.columns else 0,
            "geo_package_distinct_key_values": int(len(raw_edge_values)),
            "raw_exact_matches": raw_matches,
            "raw_exact_join_success_pct": float(raw_matches / len(frame) * 100),
            "trimmed_exact_matches": trimmed_matches,
            "trimmed_exact_join_success_pct": float(trimmed_matches / len(frame) * 100),
            "trimmed_token_matches_for_slash_separated_road_corridors": token_matches,
            "trimmed_token_join_success_pct": float(token_matches / len(frame) * 100),
            "join_success_rate_used": "trimmed_exact_join_success_pct",
        }

        cost_cols = [c for c in frame.columns if re.search(r"cost|investment|OM", c, re.I)]
        ratios = []
        if "length_km" in frame.columns and any("median_capital_cost" in c for c in cost_cols):
            med_col = next(c for c in cost_cols if "median_capital_cost" in c)
            length = pd.to_numeric(frame["length_km"], errors="coerce")
            cost = pd.to_numeric(frame[med_col], errors="coerce")
            valid = (length > 0) & cost.notna()
            ratios = (cost[valid] / length[valid]).tolist()

        file_summary[file_name] = {
            "rows": int(len(frame)),
            "columns": file_columns,
            "row_representation": (
                "one row per corridor_name" if file_name == "africa_corridors_costs.csv" else "one row per railway line"
            ),
            "row_key": key,
            "non_null_rows_for_key": join["cost_non_null_key_rows"],
            "distinct_keys": join["cost_distinct_keys"],
            "join": join,
            "cost_basis": {
                "result": "per cost-CSV row (corridor or railway line), not per km and not per GeoPackage edge",
                "evidence": "cost value columns are named USD_2025, length_km is separate, and no per-km cost column exists",
                "median_capital_cost_div_length_km": {
                    "count": len(ratios),
                    "min": float(min(ratios)) if ratios else None,
                    "median": float(pd.Series(ratios).median()) if ratios else None,
                    "max": float(max(ratios)) if ratios else None,
                },
            },
        }

    write_csv("cost_csv_columns_units.csv", column_rows)
    write_csv("cost_csv_join_summary.csv", [
        {"file": file_name, **{k: v for k, v in value["join"].items()}}
        for file_name, value in file_summary.items()
    ])
    write_json(
        "cost_csvs_summary.json",
        {
            "task": "0b-5",
            "generated_utc": utc_now(),
            "metadata_lookup": "METADATA.xlsx sheets edges and nodes; exact cell-value match, with length_km mapped to the documented length(/distance)_m (/km) row",
            "files": file_summary,
        },
    )
    print("cost files:", ", ".join(COST_FILES))


if __name__ == "__main__":
    main()
