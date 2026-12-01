"""0c-2: land-border adjacency, named candidate regions and connected-group enumeration.

Backends for the scoring step (the expensive part):
  * GPU (CuPy, batched block-diagonal connected components) - used automatically if CuPy
    and a CUDA device are available. Force with USE_GPU=1 / disable with USE_GPU=0.
  * CPU (fork-based multiprocessing, data shared copy-on-write) - fallback.
"""

from __future__ import annotations

import multiprocessing as mp
import os
from collections import Counter, defaultdict
from itertools import combinations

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
GPU_BATCH_EDGE_BUDGET = 20_000_000  # edges per GPU batch; lower this if you hit OOM on 16 GB
METRIC_FIELDS = [
    "country_count", "airports", "seaports", "iww_ports", "hubs_total", "open_rail_km",
    "secondary_above_road_km", "freight_transfer_links", "hubs_in_largest_component",
    "hub_fraction_in_largest", "hub_pairs_total", "hub_pairs_mutually_reachable",
    "hub_pair_reachability_pct",
]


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


# ----------------------------------------------------------------------------------------
# Shared context (built once; workers inherit it through fork, no per-worker reload)
# ----------------------------------------------------------------------------------------
_CTX: dict = {}


def build_context(prep: dict[str, np.ndarray]) -> dict:
    hub_country = prep["hub_country"].astype(str)
    hub_type = prep["hub_type"].astype(str)
    hub_idx = prep["hub_idx"].astype(np.int64)
    buckets = build_edge_buckets(prep)
    rail_c, rail_p = build_rail_km(prep)

    countries = np.unique(hub_country)
    hubs_by_country = {c: hub_idx[hub_country == c] for c in countries}
    type_counts = {
        c: {
            t: int(np.sum((hub_country == c) & (hub_type == t)))
            for t in ("airport", "seaport", "iww_port")
        }
        for c in countries
    }
    bucket_stats = {
        k: (float(v["km"][v["mode"] == 4].sum()), int(np.sum(v["mode"] == 5)))
        for k, v in buckets.items()
    }
    bucket_len = {k: len(v["r"]) for k, v in buckets.items()}
    n_nodes = int(max(prep["vd_r"].max(), prep["vd_c"].max(), hub_idx.max())) + 1
    return {
        "buckets": buckets,
        "bucket_stats": bucket_stats,
        "bucket_len": bucket_len,
        "rail_country": rail_c,
        "rail_pair": rail_p,
        "hubs_by_country": hubs_by_country,
        "type_counts": type_counts,
        "n_nodes": n_nodes,
    }


def group_base(countries, ctx: dict) -> dict:
    """Everything except connected components (cheap, pure-Python/numpy on small dicts)."""
    cs = sorted(set(countries))
    keys = [(c, c) for c in cs] + [pair_key(a, b) for a, b in combinations(cs, 2)]
    airports = sum(ctx["type_counts"].get(c, {}).get("airport", 0) for c in cs)
    seaports = sum(ctx["type_counts"].get(c, {}).get("seaport", 0) for c in cs)
    iww = sum(ctx["type_counts"].get(c, {}).get("iww_port", 0) for c in cs)
    parts = [ctx["hubs_by_country"][c] for c in cs if c in ctx["hubs_by_country"]]
    hub_idx = np.concatenate(parts) if parts else np.array([], dtype=np.int64)
    road_km = 0.0
    transfers = 0
    for k in keys:
        s = ctx["bucket_stats"].get(k)
        if s:
            road_km += s[0]
            transfers += s[1]
    rail_total = sum(ctx["rail_country"].get(c, 0.0) for c in cs)
    for a, b in combinations(cs, 2):
        rail_total += ctx["rail_pair"].get(pair_key(a, b), 0.0)
    return {
        "cs": cs, "keys": keys, "hub_idx": hub_idx,
        "airports": airports, "seaports": seaports, "iww_ports": iww,
        "road_km": road_km, "transfers": transfers, "rail_total": rail_total,
    }


def assemble_row(base: dict, hubs_in_largest: int, reachable: int) -> dict:
    hubs_total = base["airports"] + base["seaports"] + base["iww_ports"]
    n_hub = len(base["hub_idx"])
    pairs_total = n_hub * (n_hub - 1) // 2
    return {
        "countries": "; ".join(base["cs"]),
        "country_count": len(base["cs"]),
        "airports": base["airports"],
        "seaports": base["seaports"],
        "iww_ports": base["iww_ports"],
        "hubs_total": hubs_total,
        "open_rail_km": round(base["rail_total"], 3),
        "secondary_above_road_km": round(base["road_km"], 3),
        "freight_transfer_links": base["transfers"],
        "hubs_in_largest_component": int(hubs_in_largest),
        "hub_fraction_in_largest": float(hubs_in_largest / hubs_total) if hubs_total else 0.0,
        "hub_pairs_total": int(pairs_total),
        "hub_pairs_mutually_reachable": int(reachable),
        "hub_pair_reachability_pct": float(reachable / pairs_total * 100) if n_hub > 1 else 0.0,
    }


# ----------------------------------------------------------------------------------------
# CPU backend
# ----------------------------------------------------------------------------------------
def components_cpu(base: dict, ctx: dict) -> tuple[int, int]:
    r_parts, c_parts = [], []
    for key in base["keys"]:
        b = ctx["buckets"].get(key)
        if b is None or len(b["r"]) == 0:
            continue
        r_parts.append(b["r"])
        c_parts.append(b["c"])
    if not r_parts:
        return 0, 0
    r = np.concatenate(r_parts)
    c = np.concatenate(c_parts)
    hub_idx = base["hub_idx"]
    used, inverse = np.unique(np.concatenate([r, c]), return_inverse=True)
    inverse = inverse.ravel()
    n = len(used)
    half = len(inverse) // 2
    matrix = coo_matrix(
        (np.ones(half, dtype=np.int8), (inverse[:half], inverse[half:])), shape=(n, n)
    ).tocsr()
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
    return hubs_in_largest, reachable


def score_group_cpu(group: tuple[str, ...]) -> dict:
    base = group_base(group, _CTX)
    hl, reach = components_cpu(base, _CTX)
    return assemble_row(base, hl, reach)


# ----------------------------------------------------------------------------------------
# GPU backend: many groups -> one block-diagonal graph -> one connected_components call
# ----------------------------------------------------------------------------------------
def score_batch_gpu(groups: list[tuple[str, ...]], ctx: dict) -> list[dict]:
    import cupy as cp
    from cupyx.scipy.sparse import coo_matrix as gcoo
    from cupyx.scipy.sparse.csgraph import connected_components as gcc

    B = len(groups)
    N = ctx["n_nodes"]
    bases = [group_base(g, ctx) for g in groups]
    r_parts, c_parts, g_parts, h_parts, hg_parts = [], [], [], [], []
    for gi, base in enumerate(bases):
        for key in base["keys"]:
            b = ctx["buckets"].get(key)
            if b is None or len(b["r"]) == 0:
                continue
            r_parts.append(b["r"])
            c_parts.append(b["c"])
            g_parts.append(np.full(len(b["r"]), gi, dtype=np.int64))
        h_parts.append(base["hub_idx"])
        hg_parts.append(np.full(len(base["hub_idx"]), gi, dtype=np.int64))

    hubs_largest = np.zeros(B, dtype=np.int64)
    reachable = np.zeros(B, dtype=np.int64)
    if r_parts:
        off = cp.asarray(np.concatenate(g_parts)) * N          # group offset keeps groups disjoint
        kr = cp.asarray(np.concatenate(r_parts)) + off
        kc = cp.asarray(np.concatenate(c_parts)) + off
        used, inv = cp.unique(cp.concatenate([kr, kc]), return_inverse=True)
        inv = inv.ravel()
        n, half = int(used.size), int(kr.size)
        m = gcoo(
            (cp.ones(half, dtype=cp.float32), (inv[:half], inv[half:])), shape=(n, n)
        ).tocsr()
        ncomp, labels = gcc(m, directed=False, return_labels=True)
        labels = labels.astype(cp.int64)

        comp_group = cp.zeros(ncomp, dtype=cp.int64)
        comp_group[labels] = used // N
        comp_size = cp.bincount(labels, minlength=ncomp)

        hub_keys = cp.asarray(np.concatenate(h_parts)) + cp.asarray(np.concatenate(hg_parts)) * N
        pos = cp.searchsorted(used, hub_keys)
        pos_c = cp.minimum(pos, n - 1)
        valid = (pos < n) & (used[pos_c] == hub_keys)
        hub_counts = cp.bincount(labels[pos_c[valid]], minlength=ncomp)
        pairs = hub_counts * (hub_counts - 1) // 2

        cg = cp.asnumpy(comp_group)
        cs_ = cp.asnumpy(comp_size)
        hc = cp.asnumpy(hub_counts)
        pr = cp.asnumpy(pairs)
        reachable = np.bincount(cg, weights=pr, minlength=B).astype(np.int64)
        order = np.lexsort((-cs_, cg))                          # per group: biggest component first
        gs = cg[order]
        first = np.r_[True, gs[1:] != gs[:-1]]
        hubs_largest[gs[first]] = hc[order[first]]

        del kr, kc, used, inv, m, labels, comp_group, comp_size, hub_keys, pos, pos_c, valid
        cp.get_default_memory_pool().free_all_blocks()

    return [assemble_row(b, int(hubs_largest[i]), int(reachable[i])) for i, b in enumerate(bases)]


def score_all_gpu(groups: list[tuple[str, ...]], ctx: dict) -> list[dict]:
    out: list[dict] = []
    batch: list[tuple[str, ...]] = []
    edges = 0
    for g in groups:
        e = sum(ctx["bucket_len"].get(k, 0) for k in [(c, c) for c in g] + [pair_key(a, b) for a, b in combinations(g, 2)])
        if batch and edges + e > GPU_BATCH_EDGE_BUDGET:
            out.extend(score_batch_gpu(batch, ctx))
            batch, edges = [], 0
        batch.append(g)
        edges += e
    if batch:
        out.extend(score_batch_gpu(batch, ctx))
    return out


def gpu_available() -> bool:
    flag = os.environ.get("USE_GPU", "auto").lower()
    if flag in ("0", "false", "no"):
        return False
    try:
        import cupy as cp

        ok = cp.cuda.runtime.getDeviceCount() > 0
        if ok:
            print("GPU:", cp.cuda.runtime.getDeviceProperties(0)["name"].decode())
        return ok
    except Exception as exc:  # no cupy / no driver / unsupported arch
        if flag in ("1", "true", "yes"):
            raise
        print("GPU unavailable, using CPU:", exc)
        return False


# ----------------------------------------------------------------------------------------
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
    global _CTX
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
    _CTX = build_context(prep)
    rail_km_by_country, rail_km_by_pair = _CTX["rail_country"], _CTX["rail_pair"]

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
        base = group_base(group, _CTX)
        hl, reach = components_cpu(base, _CTX)
        metrics = assemble_row(base, hl, reach)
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
        ["region", "countries", "land_contiguous", *[f for f in METRIC_FIELDS]],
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
    use_gpu = gpu_available()
    if use_gpu:
        backend = "gpu (cupy, batched block-diagonal connected components)"
        scored = score_all_gpu(groups_only, _CTX)
    else:
        processes = min(16, os.cpu_count() or 1)
        backend = f"cpu ({processes} forked worker processes)"
        with mp.get_context("fork").Pool(processes=processes) as pool:
            scored = list(pool.imap_unordered(score_group_cpu, groups_only, chunksize=100))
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
        ["rank", "countries", "country_count", "land_contiguous", *METRIC_FIELDS[1:]],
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
                    "top10_ranking": f"exact score computed for every passing group using {backend}; sort by hubs in largest component descending, then country tuple ascending",
                    "filter": "at least 1 seaport, 1 IWW port, 1 airport and 500 km of open rail in V-D",
                },
                "top10": top10,
            }
        ),
    )
    print("backend", backend)
    print("adjacency pairs", len(adjacency_frame))
    print("enumerated", enumerated, "capped", capped, "passing", len(filtered_info), "scored", metrics_evaluated)


if __name__ == "__main__":
    main()
