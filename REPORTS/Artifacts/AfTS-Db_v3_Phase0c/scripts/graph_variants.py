"""0c-1: build V-A to V-D graph variants with freight-realistic restrictions."""

from __future__ import annotations

import json
import os

import numpy as np
import pandas as pd
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components as cpu_connected_components

try:
    import cupy as cp
    import cupyx.scipy.sparse as csp
    from cupyx.scipy.sparse.csgraph import connected_components as gpu_connected_components
except Exception:
    cp = None
    csp = None
    gpu_connected_components = None

from common import (
    ARTIFACT_DIR,
    DATA_DIR,
    FREIGHT_USAGE,
    HIGH_ROAD_CLASSES,
    HIGH_ROAD_CLASSES_WITH_TERTIARY,
    PHASE0B_RESULTS,
    RESULTS,
    as_str,
    jsonable,
    read_columns,
    utc_now,
    value_counts,
    write_csv,
    write_json,
)

MODES = ["airport", "maritime", "iww", "rail", "road", "multimodal"]
NODE_MODES = ["airport", "maritime", "iww", "rail", "road"]


def _gpu_available() -> bool:
    return (
        os.environ.get("PHASE0C_DISABLE_GPU", "").lower() not in {"1", "true", "yes"}
        and cp is not None
        and csp is not None
        and gpu_connected_components is not None
        and cp.cuda.runtime.getDeviceCount() > 0
    )


def _connected_components(matrix, n_nodes: int):
    if _gpu_available():
        try:
            gpu_matrix = csp.csr_matrix(matrix)
            n_components, labels_gpu = gpu_connected_components(
                gpu_matrix, directed=False, return_labels=True
            )
            labels = cp.asnumpy(labels_gpu).astype(np.int64, copy=False)
            del labels_gpu, gpu_matrix
            cp.get_default_memory_pool().free_all_blocks()
            return int(n_components), labels, "gpu"
        except Exception as exc:
            print(f"GPU connected_components failed, falling back to CPU: {type(exc).__name__}: {exc}")
    n_components, labels = cpu_connected_components(matrix, directed=False, return_labels=True)
    return int(n_components), np.asarray(labels, dtype=np.int64), "cpu"


def component_metrics(matrix, hub_idx: np.ndarray, n_nodes: int) -> dict:
    n_components, labels, backend = _connected_components(matrix, n_nodes)
    sizes = np.bincount(labels)
    largest_label = int(np.argmax(sizes))
    hub_labels = labels[hub_idx]
    hub_label_counts = np.bincount(hub_labels, minlength=n_components)
    reachable = int(sum(int(n) * (int(n) - 1) // 2 for n in hub_label_counts))
    total_pairs = int(len(hub_idx) * (len(hub_idx) - 1) // 2)
    return {
        "nodes": int(n_nodes),
        "edge_records": None,
        "unique_undirected_edges": int(matrix.nnz // 2),
        "connected_components": int(n_components),
        "largest_component_label": largest_label,
        "largest_component_nodes": int(sizes[largest_label]),
        "largest_component_node_fraction": float(sizes[largest_label] / n_nodes),
        "top_10_component_sizes": [int(v) for v in np.sort(sizes)[::-1][:10]],
        "hubs_total": int(len(hub_idx)),
        "hubs_in_largest_component": int(hub_label_counts[largest_label]),
        "hub_pairs_total": total_pairs,
        "hub_pairs_mutually_reachable": reachable,
        "hub_pairs_mutually_reachable_pct": float(reachable / total_pairs * 100) if total_pairs else 0.0,
        "backend": backend,
        "_labels": labels,
    }


def main() -> None:
    edge_frames = {
        "airport": read_columns("africa_airport_network.gpkg", "edges", ["from_id", "to_id", "from_iso3", "to_iso3"]),
        "maritime": read_columns("africa_maritime_network.gpkg", "edges", ["from_id", "to_id", "distance_km"]),
        "iww": read_columns(
            "africa_iww_network.gpkg",
            "edges",
            ["from_id", "to_id", "from_iso_a3", "to_iso_a3", "length_m"],
        ),
        "rail": read_columns(
            "africa_railways_network.gpkg",
            "edges",
            ["from_id", "to_id", "status", "gauge", "length_m", "from_iso3", "to_iso3"],
        ),
        "road": read_columns(
            "africa_roads_network.gpkg",
            "edges",
            ["from_id", "to_id", "from_iso3", "to_iso3", "tag_highway", "length_m"],
        ),
        "multimodal": read_columns(
            "africa_multimodal.gpkg",
            "edges",
            ["from_id", "to_id", "usage_type", "from_iso3", "to_iso3", "length_m"],
        ),
    }
    node_frames = {
        "airport": read_columns("africa_airport_network.gpkg", "nodes", ["id", "name", "iso3"]),
        "maritime": read_columns("africa_maritime_network.gpkg", "nodes", ["id", "name", "fullname", "infra", "iso3"]),
        "iww": read_columns("africa_iww_network.gpkg", "nodes", ["id", "name", "infra", "iso3"]),
        "rail": read_columns("africa_railways_network.gpkg", "nodes", ["id", "iso3"]),
        "road": read_columns("africa_roads_network.gpkg", "nodes", ["id", "iso3"]),
    }

    endpoint_ids = []
    for mode in MODES:
        endpoint_ids.append(as_str(edge_frames[mode]["from_id"]))
        endpoint_ids.append(as_str(edge_frames[mode]["to_id"]))
    for mode in NODE_MODES:
        endpoint_ids.append(as_str(node_frames[mode]["id"]))
    combined = pd.concat(endpoint_ids, ignore_index=True)
    codes, unique_ids = pd.factorize(combined, sort=False)
    unique_index = pd.Index(unique_ids)
    n_nodes = len(unique_index)

    node_country = np.full(n_nodes, "UNKNOWN", dtype=object)
    for mode in NODE_MODES:
        idx = unique_index.get_indexer(as_str(node_frames[mode]["id"]))
        valid = idx >= 0
        node_country[idx[valid]] = node_frames[mode]["iso3"].astype(str).to_numpy()[valid]

    edge_r = {}
    edge_c = {}
    edge_len_km = {}
    edge_from_country = {}
    edge_to_country = {}
    for mode in MODES:
        frame = edge_frames[mode]
        r = unique_index.get_indexer(as_str(frame["from_id"]))
        c = unique_index.get_indexer(as_str(frame["to_id"]))
        edge_r[mode] = r.astype(np.int32)
        edge_c[mode] = c.astype(np.int32)
        if mode == "maritime":
            iso_map = dict(zip(as_str(node_frames["maritime"]["id"]), node_frames["maritime"]["iso3"].astype(str)))
            from_country = as_str(frame["from_id"]).map(iso_map).fillna("UNKNOWN").to_numpy(dtype=object)
            to_country = as_str(frame["to_id"]).map(iso_map).fillna("UNKNOWN").to_numpy(dtype=object)
        elif mode == "iww":
            from_country = frame["from_iso_a3"].astype(str).to_numpy(dtype=object)
            to_country = frame["to_iso_a3"].astype(str).to_numpy(dtype=object)
        else:
            from_country = frame["from_iso3"].astype(str).to_numpy(dtype=object)
            to_country = frame["to_iso3"].astype(str).to_numpy(dtype=object)
        if mode == "airport":
            lengths = np.zeros(len(frame), dtype=float)
        elif mode == "maritime":
            lengths = pd.to_numeric(frame["distance_km"], errors="coerce").fillna(0).to_numpy(dtype=float)
        else:
            lengths = pd.to_numeric(frame["length_m"], errors="coerce").fillna(0).to_numpy(dtype=float) / 1000.0
        edge_len_km[mode] = lengths
        edge_from_country[mode] = from_country
        edge_to_country[mode] = to_country

    hub_parts = []
    airport_nodes = node_frames["airport"]
    hub_parts.append(
        pd.DataFrame(
            {
                "id": as_str(airport_nodes["id"]).to_numpy(),
                "name": airport_nodes["name"].fillna("UNKNOWN").astype(str).to_numpy(),
                "country": airport_nodes["iso3"].fillna("UNKNOWN").astype(str).to_numpy(),
                "hub_type": "airport",
            }
        )
    )
    maritime_nodes = node_frames["maritime"]
    seaports = maritime_nodes[maritime_nodes["infra"].astype(str).str.lower() == "port"].copy()
    maritime_name = seaports["name"].fillna(seaports["fullname"]).fillna("UNKNOWN").astype(str)
    hub_parts.append(
        pd.DataFrame(
            {
                "id": as_str(seaports["id"]).to_numpy(),
                "name": maritime_name.to_numpy(),
                "country": seaports["iso3"].fillna("UNKNOWN").astype(str).to_numpy(),
                "hub_type": "seaport",
            }
        )
    )
    iww_nodes = node_frames["iww"]
    iww_ports = iww_nodes[iww_nodes["infra"].astype(str) == "IWW port"].copy()
    hub_parts.append(
        pd.DataFrame(
            {
                "id": as_str(iww_ports["id"]).to_numpy(),
                "name": iww_ports["name"].fillna("UNKNOWN").astype(str).to_numpy(),
                "country": iww_ports["iso3"].fillna("UNKNOWN").astype(str).to_numpy(),
                "hub_type": "iww_port",
            }
        )
    )
    hubs = pd.concat(hub_parts, ignore_index=True)
    hubs["idx"] = unique_index.get_indexer(as_str(hubs["id"]))
    hub_idx = hubs["idx"].to_numpy(dtype=np.int64)

    all_mask = {mode: np.ones(len(edge_frames[mode]), dtype=bool) for mode in MODES}
    rail_open = edge_frames["rail"]["status"].astype(str).eq("open").to_numpy()
    rail_open_rehab = edge_frames["rail"]["status"].astype(str).isin(["open", "rehabilitation"]).to_numpy()
    multimodal_freight = edge_frames["multimodal"]["usage_type"].astype(str).isin(FREIGHT_USAGE).to_numpy()
    road_high = edge_frames["road"]["tag_highway"].astype(str).isin(HIGH_ROAD_CLASSES).to_numpy()
    road_high_tertiary = edge_frames["road"]["tag_highway"].astype(str).isin(HIGH_ROAD_CLASSES_WITH_TERTIARY).to_numpy()

    variants = {
        "V-A": dict(all_mask),
        "V-B-open": {**all_mask, "rail": rail_open},
        "V-B-open-rehabilitation": {**all_mask, "rail": rail_open_rehab},
        "V-C": {**all_mask, "rail": rail_open, "multimodal": multimodal_freight},
        "V-D": {**all_mask, "rail": rail_open, "multimodal": multimodal_freight, "road": road_high},
        "V-D-plus-tertiary": {
            **all_mask,
            "rail": rail_open,
            "multimodal": multimodal_freight,
            "road": road_high_tertiary,
        },
    }

    variant_results = {}
    saved_labels = {}
    for name, mask in variants.items():
        rows = np.concatenate([edge_r[m][mask[m]] for m in MODES])
        cols = np.concatenate([edge_c[m][mask[m]] for m in MODES])
        sym_rows = np.concatenate([rows, cols])
        sym_cols = np.concatenate([cols, rows])
        matrix = coo_matrix(
            (np.ones(len(sym_rows), dtype=np.int8), (sym_rows, sym_cols)),
            shape=(n_nodes, n_nodes),
        ).tocsr()
        matrix.setdiag(0)
        matrix.eliminate_zeros()
        metrics = component_metrics(matrix, hub_idx, n_nodes)
        metrics["edge_records"] = int(len(rows))
        metrics["variant_definition"] = {
            mode: {
                "edges_included": int(mask[mode].sum()),
                "edges_excluded": int(len(mask[mode]) - mask[mode].sum()),
            }
            for mode in MODES
        }
        saved_labels[name] = metrics.pop("_labels")
        variant_results[name] = metrics
        print(name, metrics["largest_component_node_fraction"], metrics["hubs_in_largest_component"], metrics.get("backend"))

    phase0b = json.loads((PHASE0B_RESULTS / "assembled_graph_summary.json").read_text(encoding="utf-8"))
    va = variant_results["V-A"]
    reproduction = {
        "criterion": "exact equality of largest-component node fraction, hubs in largest component, and mutually reachable hub-pair percentage",
        "phase0b": {
            "largest_component_node_fraction": phase0b["fraction_all_nodes_in_largest"],
            "hubs_in_largest_component": phase0b["hubs"]["hubs_in_largest_component"],
            "hub_pairs_mutually_reachable_pct": phase0b["hubs"]["hub_pairs_mutually_reachable_pct"],
        },
        "v_a": {
            "largest_component_node_fraction": va["largest_component_node_fraction"],
            "hubs_in_largest_component": va["hubs_in_largest_component"],
            "hub_pairs_mutually_reachable_pct": va["hub_pairs_mutually_reachable_pct"],
        },
    }
    reproduction["differences"] = {
        key: {
            "phase0b": reproduction["phase0b"][key],
            "v_a": reproduction["v_a"][key],
            "difference": reproduction["v_a"][key] - reproduction["phase0b"][key],
        }
        for key in reproduction["phase0b"]
    }
    reproduction["exact"] = all(item["difference"] == 0 for item in reproduction["differences"].values())

    outside = hubs.loc[hubs["idx"] >= 0].copy()
    outside["component"] = saved_labels["V-D"][outside["idx"].to_numpy()]
    outside_largest = variant_results["V-D"]["largest_component_label"]
    outside = outside[outside["component"] != outside_largest]
    outside_rows = outside[["id", "name", "country", "hub_type", "component"]].to_dict("records")

    vd_mask = variants["V-D"]
    freight_hubs = set()
    for mode in ["multimodal"]:
        sel = edge_frames[mode].loc[multimodal_freight]
        freight_hubs.update(as_str(sel["from_id"]).tolist())
        freight_hubs.update(as_str(sel["to_id"]).tolist())
    hub_ids_set = set(as_str(hubs["id"]))
    freight_transfer_hubs = len(freight_hubs & hub_ids_set)

    usage_counts = value_counts(edge_frames["multimodal"]["usage_type"])
    write_csv("multimodal_usage_counts.csv", [
        {"column": "usage_type", **item} for item in usage_counts
    ])
    write_csv("variant_metrics.csv", [
        {"variant": name, **{k: v for k, v in item.items() if k not in {"variant_definition"}}}
        for name, item in variant_results.items()
    ])
    write_csv("hubs_outside_vd.csv", outside_rows)
    write_csv("variant_definitions.csv", [
        {"variant": name, "mode": mode, **values}
        for name, item in variant_results.items()
        for mode, values in item["variant_definition"].items()
    ])
    write_json(
        "graph_variants_summary.json",
        jsonable(
            {
                "task": "0c-1",
                "generated_utc": utc_now(),
                "node_universe": {
                    "definition": "all endpoints of all mode edge layers plus all mode node-layer IDs",
                    "nodes": n_nodes,
                },
                "hub_definition": "all airports + maritime nodes with infra='port' + IWW nodes with infra='IWW port'",
                "usage_column": "usage_type",
                "usage_distinct_values_counts": usage_counts,
                "freight_usable_usage_values": sorted(FREIGHT_USAGE),
                "freight_usable_transfer_links": int(multimodal_freight.sum()),
                "freight_usable_transfer_hubs": freight_transfer_hubs,
                "v_a_reproduction": reproduction,
                "variants": variant_results,
                "v_d_hubs_outside_largest_component": outside_rows,
                "gpu": {
                    "requested": os.environ.get("PHASE0C_DISABLE_GPU", "").lower() not in {"1", "true", "yes"},
                    "cupy_available": cp is not None,
                    "device_count": int(cp.cuda.runtime.getDeviceCount()) if cp is not None else 0,
                },
            }
        ),
    )

    np.savez(
        ARTIFACT_DIR / "prepared_graph.npz",
        node_ids=unique_index.to_numpy(dtype=object),
        node_country=node_country.astype(object),
        hub_idx=hub_idx,
        hub_id=as_str(hubs["id"]).to_numpy(dtype=object),
        hub_name=hubs["name"].astype(str).to_numpy(dtype=object),
        hub_country=hubs["country"].astype(str).to_numpy(dtype=object),
        hub_type=hubs["hub_type"].to_numpy(dtype=object),
        vd_r=np.concatenate([edge_r[m][vd_mask[m]] for m in MODES]).astype(np.int32),
        vd_c=np.concatenate([edge_c[m][vd_mask[m]] for m in MODES]).astype(np.int32),
        vd_length_km=np.concatenate([edge_len_km[m][vd_mask[m]] for m in MODES]).astype(float),
        vd_from_country=np.concatenate([edge_from_country[m][vd_mask[m]] for m in MODES]).astype(object),
        vd_to_country=np.concatenate([edge_to_country[m][vd_mask[m]] for m in MODES]).astype(object),
        vd_mode=np.concatenate(
            [np.full(int(vd_mask[m].sum()), i, dtype=np.int8) for i, m in enumerate(MODES)]
        ),
        road_r=edge_r["road"].astype(np.int32),
        road_c=edge_c["road"].astype(np.int32),
        road_length_km=edge_len_km["road"].astype(float),
        road_from_country=edge_from_country["road"].astype(object),
        road_to_country=edge_to_country["road"].astype(object),
        road_class=edge_frames["road"]["tag_highway"].fillna("UNKNOWN").astype(str).to_numpy(dtype=object),
        open_rail_r=edge_r["rail"][rail_open].astype(np.int32),
        open_rail_c=edge_c["rail"][rail_open].astype(np.int32),
        open_rail_length_km=edge_len_km["rail"][rail_open].astype(float),
        open_rail_from_country=edge_from_country["rail"][rail_open].astype(object),
        open_rail_to_country=edge_to_country["rail"][rail_open].astype(object),
    )
    print("saved", RESULTS / "graph_variants_summary.json")


if __name__ == "__main__":
    main()
