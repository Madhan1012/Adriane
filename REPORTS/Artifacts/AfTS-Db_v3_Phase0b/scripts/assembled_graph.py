"""0b-1.2/1.3 and 0b-2: assembled sparse graph, hub reachability, country coverage."""

from __future__ import annotations

import heapq
import time

import numpy as np
import pandas as pd
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components

from common import jsonable, read_columns, utc_now, write_csv, write_json

AIRPORTS = ("africa_airport_network.gpkg", "nodes")
MARITIME = ("africa_maritime_network.gpkg", "nodes")
IWW = ("africa_iww_network.gpkg", "nodes")
RAIL = ("africa_railways_network.gpkg", "nodes")
ROAD = ("africa_roads_network.gpkg", "nodes")

EDGE_SOURCES = [
    ("airport", "africa_airport_network.gpkg", "edges"),
    ("maritime", "africa_maritime_network.gpkg", "edges"),
    ("inland_waterway", "africa_iww_network.gpkg", "edges"),
    ("rail", "africa_railways_network.gpkg", "edges"),
    ("road", "africa_roads_network.gpkg", "edges"),
    ("multimodal", "africa_multimodal.gpkg", "edges"),
]

MODE_MASKS = {"road": 1, "rail": 2, "air": 4, "sea": 8, "inland_waterway": 16}
FULL_MASK = 31


def as_str(series: pd.Series) -> pd.Series:
    return series.astype(str)


def main() -> None:
    started = time.perf_counter()
    edge_frames = []
    edge_rows = []
    for mode, file_name, layer in EDGE_SOURCES:
        cols = ["from_id", "to_id"]
        if file_name == "africa_iww_network.gpkg":
            cols += ["from_iso_a3", "to_iso_a3"]
        elif file_name == "africa_maritime_network.gpkg":
            pass
        else:
            cols += ["from_iso3", "to_iso3"]
        frame = read_columns(file_name, layer, columns=cols)
        frame["_mode"] = mode
        edge_frames.append(frame)
        edge_rows.append(
            {
                "mode": mode,
                "file_layer": f"{file_name}::{layer}",
                "edges": int(len(frame)),
                "null_from_id": int(frame["from_id"].isna().sum()),
                "null_to_id": int(frame["to_id"].isna().sum()),
            }
        )

    node_frames = {}
    for mode, (file_name, layer) in {
        "airport": AIRPORTS,
        "maritime": MARITIME,
        "inland_waterway": IWW,
        "rail": RAIL,
        "road": ROAD,
    }.items():
        node_frames[mode] = read_columns(file_name, layer, columns=["id"])

    all_ids = []
    for frame in edge_frames:
        all_ids.append(as_str(frame["from_id"]))
        all_ids.append(as_str(frame["to_id"]))
    for mode, frame in node_frames.items():
        all_ids.append(as_str(frame["id"]))
    combined = pd.concat(all_ids, ignore_index=True)
    codes, unique_ids = pd.factorize(combined, sort=False)
    n_nodes = len(unique_ids)

    rows = []
    cols = []
    for frame in edge_frames:
        r = unique_ids.get_indexer(as_str(frame["from_id"]))
        c = unique_ids.get_indexer(as_str(frame["to_id"]))
        valid = (r >= 0) & (c >= 0)
        rows.append(r[valid])
        cols.append(c[valid])
    row_ids = np.concatenate(rows)
    col_ids = np.concatenate(cols)
    sym_rows = np.concatenate([row_ids, col_ids])
    sym_cols = np.concatenate([col_ids, row_ids])
    matrix = coo_matrix(
        (np.ones(len(sym_rows), dtype=np.int8), (sym_rows, sym_cols)),
        shape=(n_nodes, n_nodes),
    ).tocsr()
    matrix.setdiag(0)
    matrix.eliminate_zeros()
    n_components, labels = connected_components(matrix, directed=False, return_labels=True)
    component_sizes = np.bincount(labels)
    largest_label = int(np.argmax(component_sizes))
    largest_size = int(component_sizes[largest_label])

    mode_rows = []
    mode_label_map = {}
    for mode, frame in node_frames.items():
        idx = unique_ids.get_indexer(as_str(frame["id"]))
        idx = idx[idx >= 0]
        mode_labels = labels[idx]
        mode_label_map[mode] = mode_labels
        in_largest = int((mode_labels == largest_label).sum())
        mode_rows.append(
            {
                "mode": mode,
                "node_count": int(len(idx)),
                "nodes_in_largest_component": in_largest,
                "fraction_in_largest_component": float(in_largest / len(idx)) if len(idx) else 0.0,
            }
        )

    maritime_nodes = read_columns(
        MARITIME[0], MARITIME[1], columns=["id", "iso3", "infra"]
    )
    iww_nodes = read_columns(IWW[0], IWW[1], columns=["id", "iso3", "infra"])
    airport_nodes = read_columns(AIRPORTS[0], AIRPORTS[1], columns=["id", "iso3"])
    rail_nodes = read_columns(RAIL[0], RAIL[1], columns=["id", "iso3"])

    seaports = maritime_nodes[maritime_nodes["infra"].astype(str).str.lower() == "port"].copy()
    iww_ports = iww_nodes[iww_nodes["infra"].astype(str) == "IWW port"].copy()
    hub_parts = [
        airport_nodes[["id", "iso3"]].assign(hub_type="airport"),
        seaports[["id", "iso3"]].assign(hub_type="seaport"),
        iww_ports[["id", "iso3"]].assign(hub_type="iww_port"),
    ]
    hubs = pd.concat(hub_parts, ignore_index=True)
    hub_idx = unique_ids.get_indexer(as_str(hubs["id"]))
    hubs["component"] = [int(labels[i]) if i >= 0 else -1 for i in hub_idx]
    hubs["in_largest"] = hubs["component"] == largest_label
    hub_component_sizes = hubs.groupby("component").size()
    reachable_pairs = int(sum(n * (n - 1) // 2 for n in hub_component_sizes))
    total_hub_pairs = int(len(hubs) * (len(hubs) - 1) // 2)

    country_rows = []
    all_countries = set()
    for frame in [airport_nodes, seaports, iww_ports, rail_nodes]:
        all_countries.update(frame["iso3"].dropna().astype(str))
    road_edges = next(frame for frame in edge_frames if frame["_mode"].iloc[0] == "road")
    road_iso = pd.concat([road_edges["from_iso3"], road_edges["to_iso3"]], ignore_index=True).dropna().astype(str)
    road_countries = set(road_iso)
    all_countries.update(road_countries)

    transfer_counts = {}
    for frame in edge_frames:
        if frame["_mode"].iloc[0] != "multimodal":
            continue
        a = frame["from_iso3"].dropna().astype(str)
        b = frame["to_iso3"].dropna().astype(str)
        for country in set(a) | set(b):
            transfer_counts[country] = int(((a == country) | (b == country)).sum())

    hub_counts = hubs.groupby(hubs["iso3"].dropna().astype(str)).size().to_dict()
    hub_largest_counts = hubs[hubs["in_largest"]].groupby(hubs["iso3"].dropna().astype(str)).size().to_dict()
    airport_counts = airport_nodes.groupby(airport_nodes["iso3"].dropna().astype(str)).size().to_dict()
    seaport_counts = seaports.groupby(seaports["iso3"].dropna().astype(str)).size().to_dict()
    iww_port_counts = iww_ports.groupby(iww_ports["iso3"].dropna().astype(str)).size().to_dict()
    rail_counts = rail_nodes.groupby(rail_nodes["iso3"].dropna().astype(str)).size().to_dict()

    mode_by_country = {country: 0 for country in all_countries}
    for country in set(airport_counts):
        mode_by_country[country] |= MODE_MASKS["air"]
    for country in set(seaport_counts):
        mode_by_country[country] |= MODE_MASKS["sea"]
    for country in set(iww_port_counts):
        mode_by_country[country] |= MODE_MASKS["inland_waterway"]
    for country in set(rail_counts):
        mode_by_country[country] |= MODE_MASKS["rail"]
    for country in road_countries:
        mode_by_country[country] |= MODE_MASKS["road"]

    for country in sorted(all_countries):
        hc = int(hub_counts.get(country, 0))
        hlc = int(hub_largest_counts.get(country, 0))
        mask = mode_by_country.get(country, 0)
        country_rows.append(
            {
                "iso3": country,
                "airports": int(airport_counts.get(country, 0)),
                "seaports": int(seaport_counts.get(country, 0)),
                "iww_ports": int(iww_port_counts.get(country, 0)),
                "rail_stations": int(rail_counts.get(country, 0)),
                "transfer_links_touching": int(transfer_counts.get(country, 0)),
                "road_present": 1 if mask & MODE_MASKS["road"] else 0,
                "hub_count": hc,
                "hubs_in_largest_component": hlc,
                "fraction_hubs_in_largest": float(hlc / hc) if hc else None,
                "modes_present": [name for name, bit in MODE_MASKS.items() if mask & bit],
            }
        )

    adjacency = {country: set() for country in all_countries}
    adjacency_counts = {}
    for frame in edge_frames:
        mode = frame["_mode"].iloc[0]
        if "from_iso3" in frame.columns and "to_iso3" in frame.columns:
            a = frame["from_iso3"]
            b = frame["to_iso3"]
        elif mode == "inland_waterway":
            a = frame["from_iso_a3"]
            b = frame["to_iso_a3"]
        elif mode == "maritime":
            node_iso = dict(zip(as_str(maritime_nodes["id"]), maritime_nodes["iso3"].astype(str)))
            a = as_str(frame["from_id"]).map(node_iso)
            b = as_str(frame["to_id"]).map(node_iso)
        else:
            continue
        for left, right in zip(a, b):
            if pd.isna(left) or pd.isna(right):
                continue
            left, right = str(left), str(right)
            if left == right or left not in adjacency or right not in adjacency:
                continue
            pair = tuple(sorted((left, right)))
            adjacency[left].add(right)
            adjacency[right].add(left)
            adjacency_counts[pair] = adjacency_counts.get(pair, 0) + 1

    scores = {row["iso3"]: row["hubs_in_largest_component"] for row in country_rows}
    hub_totals = {row["iso3"]: row["hub_count"] for row in country_rows}
    masks = {row["iso3"]: sum(MODE_MASKS[m] for m in row["modes_present"]) for row in country_rows}
    countries = sorted(all_countries)
    top = []
    seen_groups: set[tuple[str, ...]] = set()

    def consider(group: frozenset[str]) -> None:
        group_key = tuple(sorted(group))
        if group_key in seen_groups:
            return
        seen_groups.add(group_key)
        mask = 0
        for country in group:
            mask |= masks.get(country, 0)
        if mask != FULL_MASK or len(group) < 3:
            return
        score = sum(scores.get(country, 0) for country in group)
        hubs_total = sum(hub_totals.get(c, 0) for c in group)
        entry = (score, group_key, hubs_total, mask)
        if len(top) < 10:
            heapq.heappush(top, entry)
        elif entry > top[0]:
            heapq.heapreplace(top, entry)

    def expand(current: frozenset[str], candidates: set[str], minimum: str) -> None:
        consider(current)
        if len(current) >= 8 or not candidates:
            return
        if len(top) == 10:
            remaining = sorted((scores.get(c, 0), c) for c in candidates)
            upper = sum(scores.get(c, 0) for c in current) + sum(v for v, _ in remaining[-(8 - len(current)) :])
            if upper < top[0][0]:
                return
        greater = {c for c in countries if c > minimum}
        for country in sorted(candidates, key=lambda c: (-scores.get(c, 0), c)):
            new_current = current | {country}
            new_candidates = (candidates | (adjacency.get(country, set()) & greater)) - new_current
            expand(new_current, new_candidates, minimum)

    for start in countries:
        initial = set(adjacency.get(start, set())) & {c for c in countries if c > start}
        expand(frozenset({start}), initial, start)

    top_groups = sorted(top, reverse=True)
    group_rows = []
    for rank, (score, group, hubs_total, mask) in enumerate(top_groups, start=1):
        group_rows.append(
            {
                "rank": rank,
                "countries": "; ".join(group),
                "country_count": len(group),
                "hubs_in_largest_component": score,
                "hub_total": hubs_total,
                "modes_present": [name for name, bit in MODE_MASKS.items() if mask & bit],
                "contiguous_from_data": True,
            }
        )

    write_csv("edge_layer_counts.csv", edge_rows)
    write_csv("component_sizes_top10.csv", [
        {"rank": i + 1, "component_label": int(label), "node_count": int(component_sizes[label])}
        for i, label in enumerate(np.argsort(component_sizes)[::-1][:10])
    ])
    write_csv("mode_component_fractions.csv", mode_rows)
    write_csv("country_mode_coverage.csv", country_rows)
    write_csv("candidate_subregions.csv", group_rows)
    write_json(
        "assembled_graph_summary.json",
        {
            "task": "0b-1.2/1.3/0b-2",
            "generated_utc": utc_now(),
            "definition": "undirected graph from endpoints of all mode edge layers plus multimodal edges; all node-layer IDs included as possible isolated nodes",
            "node_count": int(n_nodes),
            "edge_records": int(len(row_ids)),
            "sparse_matrix_nonzero_entries": int(matrix.nnz),
            "connected_components": int(n_components),
            "largest_component_label": largest_label,
            "largest_component_node_count": largest_size,
            "fraction_all_nodes_in_largest": float(largest_size / n_nodes),
            "top_10_component_sizes": [int(v) for v in np.sort(component_sizes)[::-1][:10]],
            "modes": mode_rows,
            "hubs": {
                "definition": "all airports + maritime nodes with infra='port' + IWW nodes with infra='IWW port'",
                "airports": int(len(airport_nodes)),
                "seaports": int(len(seaports)),
                "iww_ports": int(len(iww_ports)),
                "total_hubs": int(len(hubs)),
                "hubs_in_largest_component": int(hubs["in_largest"].sum()),
                "hub_pairs_total": total_hub_pairs,
                "hub_pairs_mutually_reachable": reachable_pairs,
                "hub_pairs_mutually_reachable_pct": float(reachable_pairs / total_hub_pairs * 100) if total_hub_pairs else 0.0,
            },
            "country_adjacency_pair_count": int(len(adjacency_counts)),
            "candidate_group_enumeration": {
                "size_range": [3, 8],
                "require_all_five_modes": True,
                "top_groups_found": len(top_groups),
                "scoring": "sum of hubs_in_largest_component across countries in group",
            },
            "build_seconds": float(time.perf_counter() - started),
        },
    )
    print("nodes:", n_nodes, "edges:", len(row_ids), "largest fraction:", largest_size / n_nodes)


if __name__ == "__main__":
    main()
