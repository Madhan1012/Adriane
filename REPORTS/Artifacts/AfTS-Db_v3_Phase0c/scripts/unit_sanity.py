"""0c-5: five seeded East Africa hub pairs, V-D road km vs great-circle km."""

from __future__ import annotations

import os
from itertools import combinations

import numpy as np
import pandas as pd
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components as cpu_connected_components
from scipy.sparse.csgraph import dijkstra as cpu_dijkstra

try:
    import cupy as cp
    import cupyx.scipy.sparse as csp
    from cupyx.scipy.sparse.csgraph import connected_components as gpu_connected_components
    from cupyx.scipy.sparse.csgraph import dijkstra as gpu_dijkstra
except Exception:
    cp = None
    csp = None
    gpu_connected_components = None
    gpu_dijkstra = None

from common import (
    ARTIFACT_DIR,
    SEED,
    as_str,
    haversine_km,
    jsonable,
    read_columns,
    utc_now,
    write_csv,
    write_json,
)

EAST_AFRICA = ("KEN", "UGA", "TZA", "RWA", "BDI")


def coordinate_map(file_name: str, layer: str, crs_to_4326: bool) -> dict[str, tuple[float, float]]:
    frame = read_columns(file_name, layer, ["id"], read_geometry=True)
    if crs_to_4326:
        frame = frame.to_crs(epsg=4326)
    result = {}
    for node_id, geom in zip(as_str(frame["id"]), frame.geometry):
        if geom is None or geom.is_empty:
            continue
        point = geom if hasattr(geom, "x") else geom.centroid
        lon, lat = float(point.x), float(point.y)
        if np.isfinite(lon) and np.isfinite(lat):
            result[node_id] = (lat, lon)
    return result


def _gpu_available() -> bool:
    return (
        os.environ.get("PHASE0C_DISABLE_GPU", "").lower() not in {"1", "true", "yes"}
        and cp is not None
        and csp is not None
        and gpu_connected_components is not None
        and gpu_dijkstra is not None
        and cp.cuda.runtime.getDeviceCount() > 0
    )


def _connected_components(matrix):
    if _gpu_available():
        try:
            gpu_matrix = csp.csr_matrix(matrix)
            n_components, labels_gpu = gpu_connected_components(gpu_matrix, directed=False, return_labels=True)
            labels = cp.asnumpy(labels_gpu).astype(np.int64, copy=False)
            del labels_gpu, gpu_matrix
            cp.get_default_memory_pool().free_all_blocks()
            return int(n_components), labels, "gpu"
        except Exception as exc:
            print(f"GPU connected_components failed, falling back to CPU: {type(exc).__name__}: {exc}")
    n_components, labels = cpu_connected_components(matrix, directed=False, return_labels=True)
    return int(n_components), np.asarray(labels, dtype=np.int64), "cpu"


def _dijkstra(matrix, indices):
    if _gpu_available():
        try:
            gpu_matrix = csp.csr_matrix(matrix)
            dist_gpu = gpu_dijkstra(gpu_matrix, directed=False, indices=int(indices))
            dist = cp.asnumpy(dist_gpu)
            del dist_gpu, gpu_matrix
            cp.get_default_memory_pool().free_all_blocks()
            return dist, "gpu"
        except Exception as exc:
            print(f"GPU dijkstra failed, falling back to CPU: {type(exc).__name__}: {exc}")
    return cpu_dijkstra(matrix, directed=False, indices=int(indices)), "cpu"


def main() -> None:
    with np.load(ARTIFACT_DIR / "prepared_graph.npz", allow_pickle=True) as data:
        prep = {key: data[key] for key in data.files}

    hub_country = prep["hub_country"].astype(str)
    hub_type = prep["hub_type"].astype(str)
    hub_idx = prep["hub_idx"].astype(np.int64)
    hub_id = prep["hub_id"].astype(str)
    sel = np.array([c in EAST_AFRICA for c in hub_country])
    east_hubs = pd.DataFrame(
        {
            "hub_id": hub_id[sel],
            "hub_idx": hub_idx[sel],
            "country": hub_country[sel],
            "hub_type": hub_type[sel],
        }
    ).sort_values("hub_id", kind="stable").reset_index(drop=True)

    coords = {}
    coords.update(coordinate_map("africa_airport_network.gpkg", "nodes", False))
    coords.update(coordinate_map("africa_maritime_network.gpkg", "nodes", True))
    coords.update(coordinate_map("africa_iww_network.gpkg", "nodes", False))
    east_hubs["coordinate"] = east_hubs["hub_id"].map(coords)
    east_hubs["has_coordinate"] = east_hubs["coordinate"].notna()

    usable = east_hubs[east_hubs["has_coordinate"]].reset_index(drop=True)
    all_pairs = list(combinations(range(len(usable)), 2))

    mode = prep["vd_mode"].astype(int)
    length_km = prep["vd_length_km"].astype(float)

    def build_weighted_matrix(selection: np.ndarray) -> tuple:
        r = prep["vd_r"].astype(np.int64)[selection]
        c = prep["vd_c"].astype(np.int64)[selection]
        km = length_km[selection]
        valid_mask = np.isfinite(km) & (km >= 0)
        r, c, km = r[valid_mask], c[valid_mask], km[valid_mask]
        edges = pd.DataFrame({"r": r, "c": c, "km": km}).groupby(["r", "c"], as_index=False)["km"].min()
        nodes, inverse = np.unique(
            np.concatenate([edges["r"].to_numpy(), edges["c"].to_numpy()]),
            return_inverse=True,
        )
        half = len(inverse) // 2
        sym_r = np.concatenate([inverse[:half], inverse[half:]])
        sym_c = np.concatenate([inverse[half:], inverse[:half]])
        sym_km = np.concatenate([edges["km"].to_numpy(), edges["km"].to_numpy()])
        graph = coo_matrix((sym_km, (sym_r, sym_c)), shape=(len(nodes), len(nodes))).tocsr()
        graph.setdiag(0)
        graph.eliminate_zeros()
        return graph, nodes

    hub_idx_array = usable["hub_idx"].to_numpy(dtype=np.int64)
    backend_used = {"connected_components": set(), "dijkstra": set()}

    road_only_graph, road_only_nodes = build_weighted_matrix(mode == 4)
    _, road_only_labels, backend = _connected_components(road_only_graph)
    backend_used["connected_components"].add(backend)
    road_pos = np.searchsorted(road_only_nodes, hub_idx_array)
    hub_on_road_only = (road_pos < len(road_only_nodes)) & (
        road_only_nodes[np.minimum(road_pos, len(road_only_nodes) - 1)] == hub_idx_array
    )
    road_only_hub_labels = np.full(len(usable), -1, dtype=np.int64)
    road_only_hub_labels[hub_on_road_only] = road_only_labels[road_pos[hub_on_road_only]]
    road_only_reachable_pairs = int(
        sum(
            1
            for i, j in all_pairs
            if hub_on_road_only[i] and hub_on_road_only[j] and road_only_hub_labels[i] == road_only_hub_labels[j]
        )
    )

    matrix, used_nodes = build_weighted_matrix(np.isin(mode, [3, 4, 5]))
    _, labels, backend = _connected_components(matrix)
    backend_used["connected_components"].add(backend)
    hub_positions = np.searchsorted(used_nodes, hub_idx_array)
    hub_on_graph = (hub_positions < len(used_nodes)) & (
        used_nodes[np.minimum(hub_positions, len(used_nodes) - 1)] == hub_idx_array
    )
    hub_labels = np.full(len(usable), -1, dtype=np.int64)
    hub_labels[hub_on_graph] = labels[hub_positions[hub_on_graph]]
    reachable_pairs = [
        (i, j)
        for i, j in all_pairs
        if hub_on_graph[i] and hub_on_graph[j] and hub_labels[i] == hub_labels[j]
    ]
    pair_pool = reachable_pairs if reachable_pairs else all_pairs
    pair_pool_definition = (
        "hub pairs mutually reachable on V-D land edges (open rail, restricted roads, freight-usable multimodal access links)"
        if reachable_pairs
        else "all East Africa hub pairs (no reachable pairs found on V-D land edges)"
    )
    rng = np.random.default_rng(SEED)
    chosen_positions = rng.choice(len(pair_pool), size=min(5, len(pair_pool)), replace=False)
    chosen = sorted(int(p) for p in chosen_positions)
    pairs = pair_pool

    rows = []
    for pair_position in chosen:
        i, j = pairs[pair_position]
        a, b = usable.iloc[i], usable.iloc[j]
        lat1, lon1 = a["coordinate"]
        lat2, lon2 = b["coordinate"]
        gc_km = haversine_km(lat1, lon1, lat2, lon2)
        pos_a = np.searchsorted(used_nodes, int(a["hub_idx"]))
        pos_b = np.searchsorted(used_nodes, int(b["hub_idx"]))
        reachable = (
            pos_a < len(used_nodes)
            and pos_b < len(used_nodes)
            and used_nodes[pos_a] == int(a["hub_idx"])
            and used_nodes[pos_b] == int(b["hub_idx"])
        )
        if reachable:
            dist_row, backend = _dijkstra(matrix, int(pos_a))
            backend_used["dijkstra"].add(backend)
            dist = dist_row[int(pos_b)]
            road_km = float(dist) if np.isfinite(dist) else None
        else:
            road_km = None
        rows.append(
            {
                "pair_rank": len(rows) + 1,
                "from_hub_id": a["hub_id"],
                "from_country": a["country"],
                "from_hub_type": a["hub_type"],
                "to_hub_id": b["hub_id"],
                "to_country": b["country"],
                "to_hub_type": b["hub_type"],
                "road_km": road_km,
                "great_circle_km": gc_km,
                "ratio": road_km / gc_km if road_km is not None and gc_km > 0 else None,
                "reachable_on_vd_road": "TRUE" if road_km is not None else "FALSE",
            }
        )
    write_csv(
        "unit_sanity_pairs.csv",
        rows,
        [
            "pair_rank",
            "from_hub_id",
            "from_country",
            "from_hub_type",
            "to_hub_id",
            "to_country",
            "to_hub_type",
            "road_km",
            "great_circle_km",
            "ratio",
            "reachable_on_vd_road",
        ],
    )
    write_json(
        "unit_sanity_summary.json",
        jsonable(
            {
                "task": "0c-5",
                "generated_utc": utc_now(),
                "seed": SEED,
                "candidate_set": list(EAST_AFRICA),
                "hubs_in_set": int(len(east_hubs)),
                "hubs_with_coordinates": int(len(usable)),
                "all_hub_pairs": int(len(all_pairs)),
                "hub_pairs_reachable_on_vd_road": int(len(reachable_pairs)),
                "pair_pool_definition": pair_pool_definition,
                "pair_pool": int(len(pair_pool)),
                "selected_pair_positions": chosen,
                "graph": "V-D land edges (open rail, motorway/trunk/primary/secondary roads, freight-usable multimodal access links), symmetric minimum length per node pair",
                "road_only_hubs_present": int(hub_on_road_only.sum()),
                "road_only_reachable_hub_pairs": int(road_only_reachable_pairs),
                "hubs_present_on_path_graph": int(hub_on_graph.sum()),
                "pairs": rows,
                "all_ratios_between_1_and_2": bool(
                    len(rows) == 5 and all(r["ratio"] is not None and 1.0 <= r["ratio"] <= 2.0 for r in rows)
                ),
                "gpu": {
                    "requested": os.environ.get("PHASE0C_DISABLE_GPU", "").lower() not in {"1", "true", "yes"},
                    "cupy_available": cp is not None,
                    "device_count": int(cp.cuda.runtime.getDeviceCount()) if cp is not None else 0,
                    "connected_components_backends": sorted(backend_used["connected_components"]),
                    "dijkstra_backends": sorted(backend_used["dijkstra"]),
                },
            }
        ),
    )
    print("hubs", len(east_hubs), "with coords", len(usable), "pairs", len(pairs))
    for row in rows:
        print(row["pair_rank"], row["road_km"], row["great_circle_km"], row["ratio"])


if __name__ == "__main__":
    main()
