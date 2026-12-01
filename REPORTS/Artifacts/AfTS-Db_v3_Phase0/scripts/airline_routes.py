"""Task 8: airline route and airport-node inspection, including OurAirports overlap."""

from __future__ import annotations

import pandas as pd

from common import (
    DATA_DIR,
    SEED,
    jsonable,
    numeric_summary,
    read_layer,
    utc_now,
    value_summary,
    write_csv,
    write_json,
)


def main() -> None:
    airports_path = DATA_DIR / "africa_airport_network.gpkg"
    ourairports_path = DATA_DIR / "africa_airport_ourairport.gpkg"
    nodes = read_layer(airports_path, "nodes")
    edges = read_layer(airports_path, "edges")
    ours = read_layer(ourairports_path, "nodes")

    node_ids = set(nodes["id"].dropna().astype(str))
    node_iata = set(nodes["iata_code"].dropna().astype(str))
    from_ids = edges["from_id"].astype(str)
    to_ids = edges["to_id"].astype(str)

    node_lookup = nodes.set_index(nodes["id"].astype(str))
    name_mismatch_from = 0
    name_mismatch_to = 0
    iso_mismatch_from = 0
    iso_mismatch_to = 0
    for _, row in edges.iterrows():
        for side, node_id, counter_name in (
            ("from", str(row["from_id"]), "from"),
            ("to", str(row["to_id"]), "to"),
        ):
            if node_id not in node_lookup.index:
                continue
            node = node_lookup.loc[node_id]
            if isinstance(node, pd.DataFrame):
                node = node.iloc[0]
            name_col = "name_1" if side == "from" else "name_2"
            iso_col = "from_iso3" if side == "from" else "to_iso3"
            if str(row[name_col]) != str(node["name"]):
                if counter_name == "from":
                    name_mismatch_from += 1
                else:
                    name_mismatch_to += 1
            if str(row[iso_col]) != str(node["iso3"]):
                if counter_name == "from":
                    iso_mismatch_from += 1
                else:
                    iso_mismatch_to += 1

    our_iata = set(ours["iata_code"].dropna().astype(str))
    our_ident = set(ours["ident"].dropna().astype(str))
    overlap_iata = node_iata & our_iata
    overlap_ident = node_iata & our_ident

    top_routes = (
        edges.assign(route=edges["from_id"].astype(str) + " -> " + edges["to_id"].astype(str))
        .sort_values("TotalSeats", ascending=False)
        .head(50)[
            [
                "route",
                "from_id",
                "to_id",
                "Orig",
                "Dest",
                "name_1",
                "name_2",
                "from_iso3",
                "to_iso3",
                "TotalSeats",
                "source",
            ]
        ]
    )

    airport_degree = pd.concat(
        [
            edges.groupby(edges["from_id"].astype(str)).size().rename("outgoing_edges"),
            edges.groupby(edges["to_id"].astype(str)).size().rename("incoming_edges"),
        ],
        axis=1,
    ).fillna(0)
    top_airports = (
        nodes[["id", "name", "iata_code", "country", "iso3", "TotalSeats"]]
        .assign(
            outgoing_edges=lambda d: d["id"].astype(str).map(airport_degree["outgoing_edges"]).fillna(0),
            incoming_edges=lambda d: d["id"].astype(str).map(airport_degree["incoming_edges"]).fillna(0),
        )
        .sort_values("TotalSeats", ascending=False)
        .head(50)
    )
    top_airports["degree_total"] = top_airports["outgoing_edges"] + top_airports["incoming_edges"]

    overlap_rows = []
    for iata in sorted(node_iata):
        overlap_rows.append(
            {
                "iata_code": iata,
                "in_airport_network_nodes": True,
                "in_ourairports_iata_code": iata in our_iata,
                "in_ourairports_ident": iata in our_ident,
            }
        )

    summary = {
        "generated_utc": utc_now(),
        "airport_network": {
            "file": airports_path.name,
            "nodes": {
                "rows": int(len(nodes)),
                "crs": str(nodes.crs),
                "columns": list(nodes.columns),
                "unique_ids": int(nodes["id"].nunique(dropna=True)),
                "duplicate_id_rows": int(len(nodes) - nodes["id"].nunique(dropna=True)),
                "null_iata_code": int(nodes["iata_code"].isna().sum()),
                "TotalSeats": numeric_summary(nodes["TotalSeats"]),
                "country": value_summary(nodes["country"], top_n=20),
                "iso3": value_summary(nodes["iso3"], top_n=20),
                "infra": value_summary(nodes["infra"], top_n=20),
                "source": value_summary(nodes["source"], top_n=20),
            },
            "edges": {
                "rows": int(len(edges)),
                "crs": str(edges.crs),
                "columns": list(edges.columns),
                "duplicate_id_rows": int(len(edges) - edges["id"].nunique(dropna=True)),
                "duplicate_from_to_pairs": int(edges.duplicated(subset=["from_id", "to_id"]).sum()),
                "self_loops": int((edges["from_id"] == edges["to_id"]).sum()),
                "from_id_missing_in_nodes": int((~from_ids.isin(node_ids)).sum()),
                "to_id_missing_in_nodes": int((~to_ids.isin(node_ids)).sum()),
                "from_iata_missing_in_nodes": int((~edges["Orig"].astype(str).isin(node_iata)).sum()),
                "to_iata_missing_in_nodes": int((~edges["Dest"].astype(str).isin(node_iata)).sum()),
                "name_1_mismatch_vs_nodes": name_mismatch_from,
                "name_2_mismatch_vs_nodes": name_mismatch_to,
                "from_iso3_mismatch_vs_nodes": iso_mismatch_from,
                "to_iso3_mismatch_vs_nodes": iso_mismatch_to,
                "cross_border_edges": int((edges["from_iso3"] != edges["to_iso3"]).sum()),
                "TotalSeats": numeric_summary(edges["TotalSeats"]),
                "source": value_summary(edges["source"], top_n=20),
                "random_sample_seed": SEED,
                "random_sample": jsonable(
                    edges.drop(columns=[edges.geometry.name])
                    .sample(n=min(20, len(edges)), random_state=SEED)
                    .to_dict(orient="records")
                ),
            },
        },
        "ourairports": {
            "file": ourairports_path.name,
            "rows": int(len(ours)),
            "crs": str(ours.crs),
            "columns": list(ours.columns),
            "unique_ident": int(ours["ident"].nunique(dropna=True)),
            "null_iata_code": int(ours["iata_code"].isna().sum()),
            "scheduled_service": value_summary(ours["scheduled_service"], top_n=10),
            "iso_country": value_summary(ours["iso_country"], top_n=20),
        },
        "overlap": {
            "airport_network_iata_codes": int(len(node_iata)),
            "ourairports_iata_codes": int(len(our_iata)),
            "iata_overlap_count": int(len(overlap_iata)),
            "iata_overlap_fraction_of_airport_network": float(len(overlap_iata) / len(node_iata)) if node_iata else None,
            "ident_overlap_count": int(len(overlap_ident)),
        },
    }

    write_json("airline_routes_summary.json", summary)
    write_csv("airline_top_routes.csv", top_routes.to_dict(orient="records"))
    write_csv("airline_top_airports.csv", top_airports.to_dict(orient="records"))
    write_csv("airline_ourairport_overlap.csv", overlap_rows)
    print("airport nodes:", len(nodes), "routes:", len(edges), "ourairports:", len(ours))


if __name__ == "__main__":
    main()
