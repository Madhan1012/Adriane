"""0b-1.1: resolve every multimodal endpoint ID to a mode node layer."""

from __future__ import annotations

import pandas as pd

from common import DATA_DIR, jsonable, read_columns, utc_now, write_csv, write_json

NODE_LAYERS = [
    ("airport", "africa_airport_network.gpkg", "nodes"),
    ("maritime", "africa_maritime_network.gpkg", "nodes"),
    ("inland_waterway", "africa_iww_network.gpkg", "nodes"),
    ("rail", "africa_railways_network.gpkg", "nodes"),
    ("road", "africa_roads_network.gpkg", "nodes"),
]


def main() -> None:
    multi = read_columns(
        "africa_multimodal.gpkg",
        "edges",
        columns=["id", "from_id", "to_id", "from_infra", "to_infra"],
    )
    endpoint_records = pd.concat(
        [
            multi[["from_id"]].rename(columns={"from_id": "endpoint_id"}).assign(side="from"),
            multi[["to_id"]].rename(columns={"to_id": "endpoint_id"}).assign(side="to"),
        ],
        ignore_index=True,
    )
    endpoint_records["endpoint_id"] = endpoint_records["endpoint_id"].astype(str)
    unique_ids = pd.Index(endpoint_records["endpoint_id"].dropna().unique())
    record_counts = endpoint_records["endpoint_id"].value_counts()

    id_sets = {}
    layer_counts = {}
    for mode, file_name, layer in NODE_LAYERS:
        node_ids = read_columns(file_name, layer, columns=["id"])["id"].dropna().astype(str)
        id_set = set(node_ids)
        id_sets[mode] = id_set
        matched = unique_ids.isin(id_set)
        layer_counts[mode] = {
            "node_layer": f"{file_name}::{layer}",
            "node_layer_ids": int(len(id_set)),
            "unique_multimodal_endpoints_matched": int(matched.sum()),
            "unique_endpoint_match_pct": float(matched.mean() * 100),
            "endpoint_records_matched": int(record_counts[record_counts.index.isin(id_set)].sum()),
            "endpoint_record_match_pct": float(
                record_counts[record_counts.index.isin(id_set)].sum() / len(endpoint_records) * 100
            ),
        }

    detail_rows = []
    resolved_any = 0
    dangling_unique = 0
    multi_layer = 0
    for endpoint_id in unique_ids:
        modes = [mode for mode, id_set in id_sets.items() if endpoint_id in id_set]
        if modes:
            resolved_any += 1
        else:
            dangling_unique += 1
        if len(modes) > 1:
            multi_layer += 1
        detail_rows.append(
            {
                "endpoint_id": endpoint_id,
                "endpoint_records": int(record_counts.get(endpoint_id, 0)),
                "resolved_layer_count": len(modes),
                "resolved_layers": modes,
                "dangling": len(modes) == 0,
            }
        )

    dangling_ids = {row["endpoint_id"] for row in detail_rows if row["dangling"]}
    dangling_records = int(endpoint_records["endpoint_id"].isin(dangling_ids).sum())
    summary = {
        "task": "0b-1.1",
        "generated_utc": utc_now(),
        "multimodal_edges": int(len(multi)),
        "endpoint_records": int(len(endpoint_records)),
        "unique_endpoints": int(len(unique_ids)),
        "resolution": {
            "unique_endpoints_resolved_any_layer": resolved_any,
            "unique_endpoint_resolution_pct": float(resolved_any / len(unique_ids) * 100),
            "unique_endpoints_dangling": dangling_unique,
            "endpoint_records_dangling": dangling_records,
            "unique_endpoints_in_multiple_layers": multi_layer,
            "layers_used": [mode for mode, _, _ in NODE_LAYERS],
            "note": "OurAirports layer not used as a resolution layer; multimodal IDs use mode-layer ID conventions.",
        },
        "per_layer": layer_counts,
        "dangling_endpoint_ids": sorted(dangling_ids)[:200],
        "dangling_endpoint_ids_truncated": dangling_unique > 200,
    }
    write_json("endpoint_resolution_summary.json", jsonable(summary))
    write_csv("endpoint_resolution_detail.csv", detail_rows)
    print("unique endpoints:", len(unique_ids), "dangling:", dangling_unique)


if __name__ == "__main__":
    main()
