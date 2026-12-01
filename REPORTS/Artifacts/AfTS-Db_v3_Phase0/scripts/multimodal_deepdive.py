"""Task 4: deep-dive the ready-made multimodal GeoPackage (edges layer)."""

from __future__ import annotations

import pandas as pd

from common import (
    DATA_DIR,
    OUT_DIR,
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
    path = DATA_DIR / "africa_multimodal.gpkg"
    gdf = read_layer(path, "edges")

    df = gdf.drop(columns=[gdf.geometry.name])
    df.to_csv(OUT_DIR / "multimodal_edges_no_geometry.csv", index=False)

    link_counts = (
        gdf["link_type"].fillna("UNKNOWN").value_counts().rename("edge_count").reset_index()
    )
    link_counts.columns = ["link_type", "edge_count"]
    link_counts["length_m_summary"] = link_counts["link_type"].map(
        lambda value: numeric_summary(gdf.loc[gdf["link_type"].fillna("UNKNOWN") == value, "length_m"])
    )
    usage_counts = (
        gdf["usage_type"].fillna("UNKNOWN").value_counts().rename("edge_count").reset_index()
    )
    usage_counts.columns = ["usage_type", "edge_count"]

    infra_pairs = (
        gdf.groupby(
            [gdf["from_infra"].fillna("UNKNOWN"), gdf["to_infra"].fillna("UNKNOWN")],
            dropna=False,
        )
        .size()
        .rename("edge_count")
        .reset_index()
    )
    infra_pairs["is_transfer"] = infra_pairs["from_infra"] != infra_pairs["to_infra"]

    endpoints = []
    for prefix in ("from", "to"):
        part = pd.DataFrame(
            {
                "node_id": gdf[f"{prefix}_id"].astype(str),
                "infra": gdf[f"{prefix}_infra"].fillna("UNKNOWN").astype(str),
                "iso3": gdf[f"{prefix}_iso3"].fillna("UNKNOWN").astype(str),
                "side": prefix,
            }
        )
        endpoints.append(part)
    endpoints = pd.concat(endpoints, ignore_index=True)

    cross = gdf[gdf["from_infra"] != gdf["to_infra"]]
    transfer_records = []
    for _, row in cross.iterrows():
        transfer_records.append(
            {
                "node_id": str(row["from_id"]),
                "own_infra": str(row["from_infra"]),
                "connected_infra": str(row["to_infra"]),
                "iso3": str(row["from_iso3"]),
            }
        )
        transfer_records.append(
            {
                "node_id": str(row["to_id"]),
                "own_infra": str(row["to_infra"]),
                "connected_infra": str(row["from_infra"]),
                "iso3": str(row["to_iso3"]),
            }
        )
    transfer_df = pd.DataFrame(transfer_records)
    transfer_df["all_infra_modes"] = list(
        zip(transfer_df["own_infra"], transfer_df["connected_infra"])
    )
    transfer_nodes = (
        transfer_df.groupby("node_id")
        .agg(
            cross_infra_link_records=("connected_infra", "size"),
            infra_modes=("all_infra_modes", lambda s: sorted({m for pair in s for m in pair})),
            connected_modes=("connected_infra", lambda s: sorted(set(s))),
            countries=("iso3", lambda s: sorted(set(s))),
        )
        .reset_index()
    )
    transfer_nodes["mode_count"] = transfer_nodes["infra_modes"].apply(len)
    transfer_nodes = transfer_nodes.sort_values(
        ["mode_count", "cross_infra_link_records"], ascending=False
    )

    expected_directional_link_type = gdf["from_infra"].astype(str) + "-" + gdf["to_infra"].astype(str)
    expected_unsorted_link_type = gdf[["from_infra", "to_infra"]].apply(
        lambda row: "-".join(sorted([str(row["from_infra"]), str(row["to_infra"])])), axis=1
    )
    canonical_order = ["air", "IWW", "sea", "rail", "road"]
    canonical_rank = {mode: idx for idx, mode in enumerate(canonical_order)}
    expected_canonical_link_type = gdf[["from_infra", "to_infra"]].apply(
        lambda row: "-".join(
            sorted([str(row["from_infra"]), str(row["to_infra"])], key=lambda m: canonical_rank.get(m, 99))
        ),
        axis=1,
    )
    summary = {
        "file": path.name,
        "layer": "edges",
        "generated_utc": utc_now(),
        "geometry": {
            "types": gdf.geometry.geom_type.value_counts(dropna=False).to_dict(),
            "null_count": int(gdf.geometry.isna().sum()),
            "invalid_count": int((~gdf.geometry.dropna().is_valid).sum()),
            "total_bounds": [float(v) for v in gdf.total_bounds],
            "crs": str(gdf.crs),
        },
        "rows": int(len(gdf)),
        "columns": list(gdf.columns),
        "dtypes": {str(k): str(v) for k, v in gdf.dtypes.items()},
        "id": value_summary(gdf["id"], top_n=10),
        "duplicate_id_rows": int(len(gdf) - gdf["id"].nunique(dropna=True)),
        "duplicate_from_to_pairs": int(gdf.duplicated(subset=["from_id", "to_id"]).sum()),
        "self_loops": int((gdf["from_id"] == gdf["to_id"]).sum()),
        "link_type": value_summary(gdf["link_type"], top_n=30),
        "usage_type": value_summary(gdf["usage_type"], top_n=30),
        "from_infra": value_summary(gdf["from_infra"], top_n=30),
        "to_infra": value_summary(gdf["to_infra"], top_n=30),
        "link_type_matches_directional_from_to_infra": int((gdf["link_type"] == expected_directional_link_type).sum()),
        "link_type_matches_lexicographically_sorted_infra_pair": int((gdf["link_type"] == expected_unsorted_link_type).sum()),
        "link_type_does_not_match_lexicographically_sorted_infra_pair": int((gdf["link_type"] != expected_unsorted_link_type).sum()),
        "link_type_canonical_mode_order_inferred": canonical_order,
        "link_type_matches_canonical_mode_order": int((gdf["link_type"] == expected_canonical_link_type).sum()),
        "link_type_does_not_match_canonical_mode_order": int((gdf["link_type"] != expected_canonical_link_type).sum()),
        "length_m": numeric_summary(gdf["length_m"]),
        "source": value_summary(gdf["source"], top_n=30),
        "from_iso3_missing": int(gdf["from_iso3"].isna().sum()),
        "to_iso3_missing": int(gdf["to_iso3"].isna().sum()),
        "cross_border_edges": int((gdf["from_iso3"] != gdf["to_iso3"]).sum()),
        "endpoints": {
            "records": int(len(endpoints)),
            "unique_node_ids": int(endpoints["node_id"].nunique()),
            "unique_from_ids": int(gdf["from_id"].nunique()),
            "unique_to_ids": int(gdf["to_id"].nunique()),
        },
        "multi_mode_endpoint_nodes": int(len(transfer_nodes)),
        "random_sample_seed": SEED,
        "random_sample": jsonable(
            df.sample(n=min(20, len(df)), random_state=SEED).to_dict(orient="records")
        ),
    }

    write_json("multimodal_summary.json", summary)
    write_csv("multimodal_link_type_counts.csv", link_counts.to_dict(orient="records"))
    write_csv("multimodal_usage_type_counts.csv", usage_counts.to_dict(orient="records"))
    write_csv("multimodal_infra_pairs.csv", infra_pairs.to_dict(orient="records"))
    write_csv("multimodal_transfer_nodes.csv", transfer_nodes.to_dict(orient="records"))
    print("multimodal edges:", len(gdf), "transfer nodes:", len(transfer_nodes))


if __name__ == "__main__":
    main()
