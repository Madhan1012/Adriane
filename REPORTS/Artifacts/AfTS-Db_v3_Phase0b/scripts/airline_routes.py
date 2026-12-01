"""0b-6: airline-route endpoint/coordinate resolution and route attribute columns."""

from __future__ import annotations

import re

import pandas as pd
import pyogrio

from common import DATA_DIR, jsonable, utc_now, write_csv, write_json

EDGE_FILE = "africa_airport_network.gpkg"
NODE_FILE = "africa_airport_network.gpkg"


def main() -> None:
    edge_info = pyogrio.read_info(DATA_DIR / EDGE_FILE, layer="edges")
    edge_columns = [str(v) for v in edge_info["fields"]]
    edges = pyogrio.read_dataframe(DATA_DIR / EDGE_FILE, layer="edges", read_geometry=False)
    nodes = pyogrio.read_dataframe(
        DATA_DIR / NODE_FILE,
        layer="nodes",
        columns=["id"],
        read_geometry=True,
    )
    geometry_col = "geometry" if "geometry" in nodes.columns else nodes.geometry.name
    node_ids_with_geometry = set(nodes.loc[nodes[geometry_col].notna(), "id"].astype(str))
    node_ids_all = set(nodes["id"].astype(str))

    from_id = edges["from_id"].astype(str)
    to_id = edges["to_id"].astype(str)
    from_ok = from_id.isin(node_ids_with_geometry)
    to_ok = to_id.isin(node_ids_with_geometry)
    both_ok = from_ok & to_ok

    all_endpoint_ids = pd.concat([from_id, to_id], ignore_index=True)
    unique_endpoint_ids = set(all_endpoint_ids)
    unique_with_geometry = {i for i in unique_endpoint_ids if i in node_ids_with_geometry}

    all_null_pct = {c: float(edges[c].isna().mean() * 100) for c in edge_columns}
    category_patterns = {
        "seats": re.compile(r"(seat|capacity|volume)", re.I),
        "frequency": re.compile(r"(freq|flight_count|service|daily|weekly)", re.I),
        "airline": re.compile(r"(airline|carrier|operator)", re.I),
        "distance": re.compile(r"(distance|length|km|miles|mileage)", re.I),
    }
    route_categories = {}
    for label, pattern in category_patterns.items():
        matches = [c for c in edge_columns if pattern.search(c)]
        route_categories[label] = (
            {c: all_null_pct[c] for c in matches}
            if matches
            else "UNKNOWN: no matching column in schema"
        )

    column_rows = [
        {
            "file_layer": f"{EDGE_FILE}::edges",
            "column": c,
            "null_pct": all_null_pct[c],
            "non_null": int(edges[c].notna().sum()),
            "distinct": int(edges[c].nunique(dropna=True)),
        }
        for c in edge_columns
    ]
    write_csv("airline_route_columns.csv", column_rows)
    write_json(
        "airline_routes_summary.json",
        jsonable(
            {
                "task": "0b-6",
                "generated_utc": utc_now(),
                "edge_file_layer": f"{EDGE_FILE}::edges",
                "route_edges": int(len(edges)),
                "all_route_columns": edge_columns,
                "node_file_layer": f"{NODE_FILE}::nodes",
                "airport_nodes": int(len(nodes)),
                "airport_nodes_with_non_null_geometry": int(len(node_ids_with_geometry)),
                "endpoint_resolution": {
                    "from_endpoint_edges_resolved_with_coordinates": int(from_ok.sum()),
                    "to_endpoint_edges_resolved_with_coordinates": int(to_ok.sum()),
                    "both_endpoints_resolved_with_coordinates": int(both_ok.sum()),
                    "both_endpoints_resolution_pct": float(both_ok.mean() * 100),
                    "unique_endpoint_ids": int(len(unique_endpoint_ids)),
                    "unique_endpoint_ids_with_coordinates": int(len(unique_with_geometry)),
                    "unique_endpoint_resolution_pct": float(len(unique_with_geometry) / len(unique_endpoint_ids) * 100),
                    "all_node_ids_count": int(len(node_ids_all)),
                },
                "route_attribute_null_pct": all_null_pct,
                "requested_route_attribute_groups": route_categories,
            }
        ),
    )
    print("airport routes:", len(edges), "both endpoints with coordinates:", int(both_ok.sum()))


if __name__ == "__main__":
    main()
