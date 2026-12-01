"""0c-3: transfer-field coverage and units for seaports, IWW ports and airports."""

from __future__ import annotations

import re

import numpy as np
import pandas as pd

from common import (
    jsonable,
    metadata_index,
    non_null_pct,
    numeric_summary,
    read_columns,
    utc_now,
    write_csv,
    write_json,
)

SEAPORT_GROUPS = {
    "capacity": [f"capacity_{x}_tons" for x in ("container", "drybulk", "generalcargo", "roro", "tanker")],
    "time": [f"time_{x}_h" for x in ("container", "drybulk", "generalcargo", "roro", "tanker")],
    "vessel_count": [
        "vessel_count_total",
        "vessel_count_container",
        "vessel_count_drybulk",
        "vessel_count_generalcargo",
        "vessel_count_roro",
        "vessel_count_tanker",
    ],
    "share": ["share_country_maritime_import", "share_country_maritime_export"],
}


def build_metadata_lookup() -> dict[str, dict]:
    rows = metadata_index()
    cells = {(item["sheet"], item["row"], item["cell"]): item["value"] for item in rows}

    def cell(sheet: str, row: int, letter: str) -> str:
        return cells.get((sheet, row, f"{letter}{row}"), "UNKNOWN")

    lookup: dict[str, dict] = {}
    for item in rows:
        if item["sheet"] != "nodes":
            continue
        match = re.fullmatch(r"([A-Z]+)(\d+)", item["cell"])
        if not match:
            continue
        letter, row = match.group(1), int(match.group(2))
        target = item["value"].strip().lower()
        if letter == "B" and row >= 13 and target not in lookup:
            lookup[target] = {
                "metadata_sheet": "nodes",
                "metadata_row": row,
                "metadata_cell": item["cell"],
                "documented_unit": cell("nodes", row, "C"),
                "metadata_description": cell("nodes", row, "D"),
            }
        elif letter == "A" and row <= 12 and target not in lookup and target not in {
            "column name",
            "common indexes",
            "infrastructure-specific indexes",
            "dataset name",
            "nodes",
        }:
            lookup[target] = {
                "metadata_sheet": "nodes",
                "metadata_row": row,
                "metadata_cell": item["cell"],
                "documented_unit": cell("nodes", row, "B"),
                "metadata_description": cell("nodes", row, "C"),
            }
    return lookup


def cite(lookup: dict[str, dict], column: str) -> dict:
    return lookup.get(
        column.strip().lower(),
        {
            "metadata_sheet": "UNKNOWN",
            "metadata_row": "UNKNOWN",
            "metadata_cell": "UNKNOWN",
            "documented_unit": "UNKNOWN",
            "metadata_description": "UNKNOWN",
        },
    )


def main() -> None:
    lookup = build_metadata_lookup()
    maritime_nodes = read_columns("africa_maritime_network.gpkg", "nodes", read_geometry=False)
    seaports = maritime_nodes[maritime_nodes["infra"].astype(str).str.lower() == "port"].copy()

    seaport_rows = []
    group_non_null: dict[str, list[float]] = {g: [] for g in SEAPORT_GROUPS}
    group_any = {g: np.zeros(len(seaports), dtype=bool) for g in SEAPORT_GROUPS}
    for group, columns in SEAPORT_GROUPS.items():
        for column in columns:
            series = seaports[column]
            stats = numeric_summary(series)
            pct = non_null_pct(series)
            group_non_null[group].append(pct)
            group_any[group] |= series.notna().to_numpy()
            seaport_rows.append(
                {
                    "field_group": group,
                    "field": column,
                    "seaports": len(seaports),
                    "non_null": stats["non_null"],
                    "non_null_pct": round(pct, 6),
                    "min": stats["min"],
                    "median": stats["median"],
                    "max": stats["max"],
                    **cite(lookup, column),
                }
            )
    write_csv(
        "seaport_transfer_fields.csv",
        seaport_rows,
        [
            "field_group",
            "field",
            "seaports",
            "non_null",
            "non_null_pct",
            "min",
            "median",
            "max",
            "documented_unit",
            "metadata_sheet",
            "metadata_row",
            "metadata_cell",
            "metadata_description",
        ],
    )

    iww_nodes = read_columns("africa_iww_network.gpkg", "nodes", read_geometry=False)
    iww_ports = iww_nodes[iww_nodes["infra"].astype(str) == "IWW port"].copy()
    iww_rows = []
    for column in iww_ports.columns:
        if column == "id":
            continue
        series = iww_ports[column]
        iww_rows.append(
            {
                "field": column,
                "iww_ports": len(iww_ports),
                "non_null": int(series.notna().sum()),
                "non_null_pct": round(non_null_pct(series), 6),
                **cite(lookup, column),
            }
        )
    write_csv(
        "iww_port_attributes.csv",
        iww_rows,
        [
            "field",
            "iww_ports",
            "non_null",
            "non_null_pct",
            "documented_unit",
            "metadata_sheet",
            "metadata_row",
            "metadata_cell",
            "metadata_description",
        ],
    )

    airports = read_columns("africa_airport_network.gpkg", "nodes", ["TotalSeats"], read_geometry=False)
    seats = numeric_summary(airports["TotalSeats"])
    seats_row = {
        "field": "TotalSeats",
        "airports": len(airports),
        "non_null": seats["non_null"],
        "non_null_pct": round(non_null_pct(airports["TotalSeats"]), 6),
        "min": seats["min"],
        "median": seats["median"],
        "max": seats["max"],
        **cite(lookup, "TotalSeats"),
    }
    write_csv(
        "airport_seats.csv",
        [seats_row],
        [
            "field",
            "airports",
            "non_null",
            "non_null_pct",
            "min",
            "median",
            "max",
            "documented_unit",
            "metadata_sheet",
            "metadata_row",
            "metadata_cell",
            "metadata_description",
        ],
    )

    group_summary = {}
    for group, values in group_non_null.items():
        group_summary[group] = {
            "fields": SEAPORT_GROUPS[group],
            "mean_field_non_null_pct": float(np.mean(values)),
            "min_field_non_null_pct": float(np.min(values)),
            "max_field_non_null_pct": float(np.max(values)),
            "seaports_with_any_field_non_null": int(group_any[group].sum()),
            "seaports_with_any_field_non_null_pct": float(group_any[group].mean() * 100),
            "field_non_null_pct": {col: pct for col, pct in zip(SEAPORT_GROUPS[group], values)},
        }
    write_json(
        "transfer_fields_summary.json",
        jsonable(
            {
                "task": "0c-3",
                "generated_utc": utc_now(),
                "seaport_definition": "africa_maritime_network.gpkg::nodes with infra='port' (case-insensitive)",
                "seaports": len(seaports),
                "iww_port_definition": "africa_iww_network.gpkg::nodes with infra='IWW port'",
                "iww_ports": len(iww_ports),
                "seaport_groups": group_summary,
                "airport_seats": seats_row,
            }
        ),
    )
    print("seaports", len(seaports), "IWW ports", len(iww_ports))
    for group in ("time", "capacity"):
        item = group_summary[group]
        print(group, round(item["mean_field_non_null_pct"], 3), round(item["min_field_non_null_pct"], 3))


if __name__ == "__main__":
    main()
