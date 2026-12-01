"""0c-2: land-border adjacency, named candidate regions and connected-group enumeration."""

from __future__ import annotations

from collections import Counter, defaultdict
from itertools import combinations

import multiprocessing as mp
import os

import numpy as np
import pandas as pd
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components

from common import (
    SEED,
    as_str,
    jsonable,
    read_columns,
    utc_now,
    write_csv,
    write_json,
)

CANDIDATES = {
    "East Africa": ("KEN", "UGA", "TZA", "RWA", "BDI"),
    "Southern Africa": ("ZAF", "MOZ", "ZWE", "ZMB", "BWA", "MWI"),
    "West Africa": ("NGA", "BEN", "TGO", "GHA", "CIV", "BFA", "NER"),
}
ENUM_CAP = 1_000_000


def pair_key(a: str, b: str) -> tuple[str, str]:
    return tuple(sorted((str(a), str(b))))


def clean_iso(frame: pd.DataFrame, col: str) -> np.ndarray:
    values = frame[col].dropna().astype(str).str.strip()
    values = values[values != ""]
    return values.to_numpy(dtype=object)


def build_adjacency() -> tuple[pd.DataFrame, dict[str, set[str]]]:
    road = read_columns("africa_roads_network.gpkg", "edges", ["from_iso3", "to_iso3"])
    rail = read_columns(
        "africa_railways_network.gpkg",
        "edges",
        ["status", "from_iso3", "to_iso3"],
    )
    road_pairs = Counter()
    for a, b in zip(clean_iso(road, "from_iso3"), clean_iso(road, "to_iso3")):
        if a != b:
            road_pairs[pair_key(a, b)] += 1
    open_rail = rail[rail["status"].astype(str).str.strip().str.lower() == "open"]
    rail_pairs = Counter()
    for a, b in zip(clean_iso(open_rail, "from_iso3"), clean_iso(open_rail, "to_iso3")):
        if a != b:
            rail_pairs[pair_key(a, b)] += 1

    rows = []
    adjacency: dict[str, set[str]] = defaultdict(set)
    for key in sorted(set(road_pairs) | set(rail_pairs)):
        a, b = key
        road_count = int(road_pairs.get(key, 0))
        rail_count = int(rail_pairs.get(key, 0))
        adjacency[a].add(b)
        adjacency[b].add(a)
        rows.append(
            {
                "iso3_a": a,
                "iso3_b": b,
                "country_pair": f"{a}|{b}",
                "cross_border_road_edges": road_count,
                "open_rail_cross_border_edges": rail_count,
                "land_adjacent": "TRUE" if road_count + rail_count > 0 else "FALSE",
            }
        )
    return pd.DataFrame(rows), {k: set(v) for k, v in adjacency.items()}


def is_induced_connected(countries, adjacency: dict[str, set[str]]) -> bool:
    cset = set(countries)
    if not cset:
        return False
    seen = {next(iter(cset))}
    stack = list(seen)
    while stack:
        node = stack.pop()
        for neighbour in adjacency.get(node, set()) & cset:
            if neighbour not in seen:
                seen.add(neighbour)
                stack.append(neighbour)
    return seen == cset


def load_prepared() -> dict[str, np.ndarray]:
    from common import ARTIFACT_DIR

    path = ARTIFACT_DIR / "prepared_graph.npz"
    with np.load(path, allow_pickle=True) as data:
        return {key: data[key] for key in data.files}


def build_edge_buckets(prep: dict[str, np.ndarray]) -> dict[tuple[str, str], dict[str, np.ndarray]]:
    buckets: dict[tuple[str, str], dict[str, list]] = defaultdict(
        lambda: {"r": [], "c": [], "km": [], "mode": []}
    )
    for a, b, r, c, km, mode in zip(
        prep["vd_from_country"].astype(str),
        prep["vd_to_country"].astype(str),
        prep["vd_r"].astype(np.int64),
        prep["vd_c"].astype(np.int64),
        prep["vd_length_km"].astype(float),
        prep["vd_mode"].astype(int),
    ):
        bucket = buckets[pair_key(a, b)]
        bucket["r"].append(int(r))
        bucket["c"].append(int(c))
        bucket["km"].append(float(km))
        bucket["mode"].append(int(mode))
    return {
        key: {
            "r": np.asarray(value["r"], dtype=np.int64),
            "c": np.asarray(value["c"], dtype=np.int64),
            "km": np.asarray(value["km"], dtype=float),
            "mode": np.asarray(value["mode"], dtype=int),
        }
        for key, value in buckets.items()
    }


def build_rail_km(prep: dict[str, np.ndarray]) -> tuple[dict[str, float], dict[tuple[str, str], float]]:
    rail_km_by_country: dict[str, float] = defaultdict(float)
    rail_km_by_pair: dict[tuple[str, str], float] = defaultdict(float)
    rail_sel = prep["vd_mode"].astype(int) == 3
    for a, b, km in zip(
        prep["vd_from_country"].astype(str)[rail_sel],
        prep["vd_to_country"].astype(str)[rail_sel],
        prep["vd_length_km"].astype(float)[rail_sel],
    ):
        if a == b:
            rail_km_by_country[a] += float(km)
        else:
            rail_km_by_pair[pair_key(a, b)] += float(km)
    return dict(rail_km_by_country), dict(rail_km_by_pair)


_WORKER_STATE: dict = {}


def init_worker() -> None:
    prep = load_prepared()
    _WORKER_STATE["prep"] = prep
    _WORKER_STATE["buckets"] = build_edge_buckets(prep)
    _WORKER_STATE["rail_country"], _WORKER_STATE["rail_pair"] = build_rail_km(prep)


def score_group(group: tuple[str, ...]) -> dict:
    return make_group_metrics(
        group,
        _WORKER_STATE["prep"],
        _WORKER_STATE["buckets"],
        _WORKER_STATE["rail_country"],
        _WORKER_STATE["rail_pair"],
    )


def make_group_metrics(
    countries,
    prep: dict[str, np.ndarray],
    edge_buckets: dict[tuple[str, str], dict[str, np.ndarray]],
    rail_km_by_country: dict[str, float],
    rail_km_by_pair: dict[tuple[str, str], float],
) -> dict:
    cset = set(countries)
    hub_country = prep["hub_country"].astype(str)
    hub_type = prep["hub_type"].astype(str)
    hub_sel = np.array([c in cset for c in hub_country])
    hub_idx = prep["hub_idx"].astype(np.int64)[hub_sel]
    airports = int(np.sum(hub_sel & (hub_type == "airport")))
    seaports = int(np.sum(hub_sel & (hub_type == "seaport")))
    iww_ports = int(np.sum(hub_sel & (hub_type == "iww_port")))

    keys = [(c, c) for c in sorted(cset)]
    keys += [pair_key(a, b) for a, b in combinations(sorted(cset), 2)]
    r_parts, c_parts, km_parts, mode_parts = [], [], [], []
    for key in keys:
        bucket = edge_buckets.get(key)
        if bucket is None or len(bucket["r"]) == 0:
            continue
        r_parts.append(bucket["r"])
        c_parts.append(bucket["c"])
        km_parts.append(bucket["km"])
        mode_parts.append(bucket["mode"])
    if r_parts:
        r = np.concatenate(r_parts)
        c = np.concatenate(c_parts)
        km = np.concatenate(km_parts)
        mode = np.concatenate(mode_parts)
    else:
        r = np.array([], dtype=np.int64)
        c = np.array([], dtype=np.int64)
        km = np.array([], dtype=float)
        mode = np.array([], dtype=int)

    open_rail_km = float(km[mode == 3].sum())
    road_km = float(km[mode == 4].sum())
    transfers = int(np.sum(mode == 5))

    if len(r):
        used, inverse = np.unique(np.concatenate([r, c]), return_inverse=True)
        n = len(used)
        half = len(inverse) // 2
        sym_r = np.concatenate([inverse[:half], inverse[half:]])
        sym_c = np.concatenate([inverse[half:], inverse[:half]])
        matrix = coo_matrix(
            (np.ones(len(sym_r), dtype=np.int8), (sym_r, sym_c)),
            shape=(n, n),
        ).tocsr()
        matrix.setdiag(0)
        matrix.eliminate_zeros()
        _, labels = connected_components(matrix, directed=False, return_labels=True)
        hub_pos = np.searchsorted(used, hub_idx)
        valid = hub_pos < n
        valid &= used[np.minimum(hub_pos, n - 1)] == hub_idx
        hub_labels = labels[hub_pos[valid]]
        component_counts = np.bincount(labels)
        largest_label = int(np.argmax(component_counts))
        hub_counts = np.bincount(hub_labels, minlength=len(component_counts))
        hubs_in_largest = int(hub_counts[largest_label]) if largest_label < len(hub_counts) else 0
        reachable = int(sum(int(v) * (int(v) - 1) // 2 for v in hub_counts))
    else:
        hubs_in_largest = 0
        reachable = 0

    rail_total = sum(rail_km_by_country.get(x, 0.0) for x in sorted(cset))
    for a, b in combinations(sorted(cset), 2):
        rail_total += rail_km_by_pair.get(pair_key(a, b), 0.0)
    hubs_total = airports + seaports + iww_ports
    return {
        "countries": "; ".join(sorted(cset)),
        "country_count": len(cset),
        "airports": airports,
        "seaports": seaports,
        "iww_ports": iww_ports,
        "hubs_total": hubs_total,
        "open_rail_km": round(rail_total, 3),
        "secondary_above_road_km": round(road_km, 3),
        "freight_transfer_links": transfers,
        "hubs_in_largest_component": hubs_in_largest,
        "hub_fraction_in_largest": float(hubs_in_largest / hubs_total) if hubs_total else 0.0,
        "hub_pairs_total": int(len(hub_idx) * (len(hub_idx) - 1) // 2),
        "hub_pairs_mutually_reachable": reachable,
        "hub_pair_reachability_pct": float(
            reachable / (len(hub_idx) * (len(hub_idx) - 1) / 2) * 100
        )
        if len(hub_idx) > 1
        else 0.0,
    }


def connected_group_generator(start: int, current: frozenset[int], candidates: set[int], adj_index: dict[int, list[int]]):
    if len(current) >= 4:
        yield current
    if len(current) >= 7 or not candidates:
        return
    for value in sorted(candidates):
        new_current = current | {value}
        new_candidates = (candidates | {j for j in adj_index[value] if j > start}) - new_current
        yield from connected_group_generator(start, new_current, new_candidates, adj_index)


def main() -> None:
    adjacency_frame, adjacency = build_adjacency()
    write_csv(
        "country_adjacency.csv",
        adjacency_frame.to_dict("records"),
        [
            "iso3_a",
            "iso3_b",
            "country_pair",
            "cross_border_road_edges",
            "open_rail_cross_border_edges",
            "land_adjacent",
        ],
    )

    prep = load_prepared()
    edge_buckets = build_edge_buckets(prep)
    rail_km_by_country, rail_km_by_pair = build_rail_km(prep)

    def rail_total_for(group) -> float:
        return sum(rail_km_by_country.get(c, 0.0) for c in group) + sum(
            rail_km_by_pair.get(pair_key(a, b), 0.0) for a, b in combinations(group, 2)
        )

    hub_country = prep["hub_country"].astype(str)
    hub_type = prep["hub_type"].astype(str)
    airports_by_country = Counter(hub_country[hub_type == "airport"])
    seaports_by_country = Counter(hub_country[hub_type == "seaport"])
    iww_by_country = Counter(hub_country[hub_type == "iww_port"])

    def passes_filter(group: tuple[str, ...]) -> bool:
        return (
            sum(seaports_by_country.get(c, 0) for c in group) >= 1
            and sum(iww_by_country.get(c, 0) for c in group) >= 1
            and sum(airports_by_country.get(c, 0) for c in group) >= 1
            and rail_total_for(group) >= 500.0
        )

    candidate_rows = []
    for name, group in CANDIDATES.items():
        metrics = make_group_metrics(group, prep, edge_buckets, rail_km_by_country, rail_km_by_pair)
        metrics.update(
            {
                "region": name,
                "land_contiguous": "TRUE" if is_induced_connected(group, adjacency) else "FALSE",
                "countries": "; ".join(group),
            }
        )
        candidate_rows.append(metrics)
    write_csv(
        "candidate_region_metrics.csv",
        candidate_rows,
        [
            "region",
            "countries",
            "land_contiguous",
            "country_count",
            "airports",
            "seaports",
            "iww_ports",
            "hubs_total",
            "open_rail_km",
            "secondary_above_road_km",
            "freight_transfer_links",
            "hubs_in_largest_component",
            "hub_fraction_in_largest",
            "hub_pairs_total",
            "hub_pairs_mutually_reachable",
            "hub_pair_reachability_pct",
        ],
    )

    countries = sorted(adjacency)
    country_index = {c: i for i, c in enumerate(countries)}
    adj_index = {
        country_index[c]: sorted(country_index[n] for n in adjacency[c] if n in country_index)
        for c in countries
    }

    seen_groups: set[tuple[str, ...]] = set()
    filtered_info: list[tuple[int, tuple[str, ...]]] = []
    enumerated = 0
    capped = False
    for start in range(len(countries)):
        if capped:
            break
        for current in connected_group_generator(
            start, frozenset({start}), {j for j in adj_index[start] if j > start}, adj_index
        ):
            if enumerated >= ENUM_CAP:
                capped = True
                break
            enumerated += 1
            group = tuple(sorted(countries[i] for i in current))
            if group in seen_groups:
                continue
            seen_groups.add(group)
            if passes_filter(group):
                hubs_total = sum(
                    airports_by_country.get(c, 0)
                    + seaports_by_country.get(c, 0)
                    + iww_by_country.get(c, 0)
                    for c in group
                )
                filtered_info.append((hubs_total, group))

    groups_only = [group for _, group in filtered_info]
    processes = min(16, os.cpu_count() or 1)
    with mp.Pool(processes=processes, initializer=init_worker) as pool:
        scored = list(pool.imap_unordered(score_group, groups_only, chunksize=100))
    metrics_evaluated = len(scored)
    scored.sort(key=lambda row: (-row["hubs_in_largest_component"], row["countries"]))
    top10 = []
    for rank, row in enumerate(scored[:10], start=1):
        item = dict(row)
        item["rank"] = rank
        item["land_contiguous"] = "TRUE"
        top10.append(item)
    write_csv(
        "top_connected_groups.csv",
        top10,
        [
            "rank",
            "countries",
            "country_count",
            "land_contiguous",
            "airports",
            "seaports",
            "iww_ports",
            "hubs_total",
            "open_rail_km",
            "secondary_above_road_km",
            "freight_transfer_links",
            "hubs_in_largest_component",
            "hub_fraction_in_largest",
            "hub_pairs_total",
            "hub_pairs_mutually_reachable",
            "hub_pair_reachability_pct",
        ],
    )
    write_json(
        "regions_summary.json",
        jsonable(
            {
                "task": "0c-2",
                "generated_utc": utc_now(),
                "seed": SEED,
                "adjacency_definition": "country pairs with road edges (all classes) or open-rail edges where from_iso3 != to_iso3; air, sea, IWW and multimodal ignored",
                "adjacency_pairs": int(len(adjacency_frame)),
                "candidate_definition": "land-contiguous means connected in the induced subgraph of country_adjacency.csv restricted to the candidate countries",
                "candidate_rows": candidate_rows,
                "enumeration": {
                    "min_countries": 4,
                    "max_countries": 7,
                    "cap": ENUM_CAP,
                    "groups_enumerated": enumerated,
                    "enumeration_capped": capped,
                    "groups_passing_filter": len(filtered_info),
                    "groups_scored_for_top10": metrics_evaluated,
                    "top10_ranking": f"exact score computed for every passing group using {min(16, os.cpu_count() or 1)} worker processes; sort by hubs in largest component descending, then country tuple ascending",
                    "filter": "at least 1 seaport, 1 IWW port, 1 airport and 500 km of open rail in V-D",
                },
                "top10": top10,
            }
        ),
    )
    print("adjacency pairs", len(adjacency_frame))
    print("enumerated", enumerated, "capped", capped, "passing", len(filtered_info), "scored", metrics_evaluated)


if __name__ == "__main__":
    main()
