"""0b-8: benchmark-only sparse road Dijkstra. Intentionally writes no result files."""

from __future__ import annotations

import json
import resource
import time
import traceback

import numpy as np
import pandas as pd
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import dijkstra

from common import DATA_DIR, SEED


def machine_ram() -> dict[str, object]:
    info = {}
    with open("/proc/meminfo", encoding="utf-8") as handle:
        for line in handle:
            key, value = line.split(":", 1)
            if key in {"MemTotal", "MemAvailable", "SwapTotal"}:
                info[key] = int(value.strip().split()[0]) * 1024
    return {
        "total_bytes": info.get("MemTotal", "UNKNOWN"),
        "available_bytes_at_start": info.get("MemAvailable", "UNKNOWN"),
        "swap_total_bytes": info.get("SwapTotal", "UNKNOWN"),
    }


def peak_rss() -> dict[str, object]:
    kb = int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
    return {"peak_rss_kb": kb, "peak_rss_gib": round(kb / 1024 / 1024, 3)}


def main() -> None:
    result = {
        "task": "0b-8",
        "seed": SEED,
        "machine_ram": machine_ram(),
        "method": "scipy.sparse COO/CSR undirected graph; scipy.sparse.csgraph.dijkstra from 5 seeded random road nodes",
        "writes_persisted_outputs": False,
    }
    try:
        t0 = time.perf_counter()
        import pyogrio

        edges = pyogrio.read_dataframe(
            DATA_DIR / "africa_roads_network.gpkg",
            layer="edges",
            columns=["from_id", "to_id", "length_m"],
            read_geometry=False,
        )
        from_id = edges["from_id"].astype(str)
        to_id = edges["to_id"].astype(str)
        length = pd.to_numeric(edges["length_m"], errors="coerce")
        valid = length.notna() & (length > 0)
        from_id = from_id[valid].to_numpy()
        to_id = to_id[valid].to_numpy()
        length = length[valid].to_numpy(dtype=float)
        ids = np.concatenate([from_id, to_id])
        codes, unique_ids = pd.factorize(ids, sort=False)
        unique_index = pd.Index(unique_ids)
        n = len(unique_index)
        r = codes[: len(from_id)]
        c = codes[len(from_id) :]
        symmetric = coo_matrix(
            (np.concatenate([length, length]), (np.concatenate([r, c]), np.concatenate([c, r]))),
            shape=(n, n),
        )
        graph = symmetric.tocsr()
        graph.sum_duplicates()
        build_seconds = time.perf_counter() - t0

        import pyogrio

        road_nodes = pyogrio.read_dataframe(
            DATA_DIR / "africa_roads_network.gpkg",
            layer="nodes",
            columns=["id"],
            read_geometry=False,
        )
        node_index = unique_index.get_indexer(road_nodes["id"].astype(str))
        node_index = node_index[node_index >= 0]
        rng = np.random.default_rng(SEED)
        picked = rng.choice(node_index, size=min(5, len(node_index)), replace=False)

        per_source = []
        for source in picked:
            start = time.perf_counter()
            distances = dijkstra(graph, indices=int(source), directed=False, return_predecessors=False)
            elapsed = time.perf_counter() - start
            per_source.append(
                {
                    "source_node_index": int(source),
                    "source_node_id": str(unique_index[source]),
                    "seconds": float(elapsed),
                    "reachable_nodes": int(np.isfinite(distances).sum()),
                }
            )
        result.update(
            {
                "status": "success",
                "road_edge_records_read": int(len(edges)),
                "valid_length_edges": int(len(length)),
                "graph_nodes": int(n),
                "graph_directed_nonzero_entries": int(graph.nnz),
                "build_seconds": float(build_seconds),
                "per_source": per_source,
                "mean_seconds_per_source": float(np.mean([x["seconds"] for x in per_source])),
                "max_seconds_per_source": float(max(x["seconds"] for x in per_source)),
                "peak_memory": peak_rss(),
            }
        )
    except Exception as exc:
        result.update(
            {
                "status": "failed",
                "error_type": type(exc).__name__,
                "error": str(exc),
                "traceback": traceback.format_exc(),
                "peak_memory": peak_rss(),
            }
        )
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
