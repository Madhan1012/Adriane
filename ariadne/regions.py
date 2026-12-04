"""Authoritative Natural Earth country adjacency and contiguous study-region ranking."""

from __future__ import annotations

from collections import deque
from pathlib import Path
from typing import Any

import geopandas as gpd
import pandas as pd


def load_country_boundaries(
    shapefile_path: Path | str,
    iso_columns_priority: list[str] | None = None,
    iso_overrides: dict[str, str] | None = None,
) -> gpd.GeoDataFrame:
    """Load Natural Earth Admin-0 polygons with cleaned ISO-A3 codes.

    Uses `ADM0_A3` / `ISO_A3_EH` (since `ISO_A3` is `-99` for some territories)
    and dissolves any overridden codes (e.g. Somaliland `SOL` -> `SOM`).
    """
    iso_columns_priority = iso_columns_priority or ["ADM0_A3", "ISO_A3_EH"]
    iso_overrides = iso_overrides or {"SOL": "SOM"}

    gdf = gpd.read_file(shapefile_path)
    if gdf.empty:
        raise ValueError(f"Empty Natural Earth boundary dataset: {shapefile_path}")

    iso_series = pd.Series(pd.NA, index=gdf.index, dtype="object")
    for col in iso_columns_priority:
        if col in gdf.columns:
            candidate = gdf[col].astype("object")
            valid = candidate.notna() & (~candidate.astype(str).isin(["-99", "", "nan", "None"]))
            iso_series = iso_series.where(iso_series.notna(), candidate.where(valid))

    if iso_series.isna().any() and "ISO_A3" in gdf.columns:
        fallback = gdf["ISO_A3"].astype("object")
        valid = fallback.notna() & (~fallback.astype(str).isin(["-99", "", "nan", "None"]))
        iso_series = iso_series.where(iso_series.notna(), fallback.where(valid))

    gdf = gdf.copy()
    gdf["iso3"] = iso_series.astype(str).str.strip().str.upper()
    gdf["iso3"] = gdf["iso3"].replace(iso_overrides)
    gdf = gdf[gdf["iso3"].notna() & (~gdf["iso3"].isin(["<NA>", "NAN", "NONE", "-99", ""]))].copy()

    # Dissolve duplicates (e.g. Somaliland merged into SOM) so each iso3 is a single geometry
    dissolved = gdf[["iso3", "geometry"]].dissolve(by="iso3", as_index=False)
    return dissolved


def build_country_adjacency(
    boundaries: gpd.GeoDataFrame,
    filter_iso3: set[str] | None = None,
) -> tuple[dict[str, set[str]], list[str]]:
    """Compute undirected country adjacency from Natural Earth polygon contact.

    Returns:
        (adjacency_map, missing_iso3_codes)
    """
    present_iso3 = set(boundaries["iso3"].astype(str))
    missing: list[str] = []
    if filter_iso3 is not None:
        clean_filter = {str(c).strip().upper() for c in filter_iso3 if str(c).strip() and str(c) != "UNKNOWN"}
        missing = sorted(clean_filter - present_iso3)
        sub = boundaries[boundaries["iso3"].isin(clean_filter)].reset_index(drop=True)
    else:
        sub = boundaries.reset_index(drop=True)

    adjacency: dict[str, set[str]] = {iso: set() for iso in sub["iso3"].astype(str)}
    if len(sub) < 2:
        return adjacency, missing

    sindex = sub.sindex
    geoms = sub.geometry.to_numpy()
    isos = sub["iso3"].astype(str).to_numpy()

    for idx, geom in enumerate(geoms):
        if geom is None or geom.is_empty:
            continue
        candidates = sindex.query(geom, predicate="intersects")
        iso_a = isos[idx]
        for other_idx in candidates:
            if other_idx <= idx:
                continue
            iso_b = isos[other_idx]
            if iso_a == iso_b:
                continue
            adjacency[iso_a].add(iso_b)
            adjacency[iso_b].add(iso_a)

    return adjacency, missing


def is_contiguous(countries: set[str] | list[str], adjacency: dict[str, set[str]]) -> bool:
    """Return True iff the induced subgraph over `countries` is connected."""
    group = set(countries)
    if not group:
        return False
    if len(group) == 1:
        return next(iter(group)) in adjacency

    start = next(iter(group))
    if start not in adjacency:
        return False
    visited = {start}
    queue = deque([start])
    while queue:
        curr = queue.popleft()
        for nbr in adjacency.get(curr, set()):
            if nbr in group and nbr not in visited:
                visited.add(nbr)
                queue.append(nbr)
    return len(visited) == len(group)


def enumerate_contiguous_groups(
    adjacency: dict[str, set[str]],
    min_size: int = 4,
    max_size: int = 7,
    cap: int = 250_000,
) -> tuple[list[tuple[str, ...]], bool]:
    """Enumerate all connected country subsets of size [min_size, max_size].

    Uses canonical BFS/DFS expansion (ordered by node index) so each connected
    subset is generated exactly once.
    """
    nodes = sorted(adjacency.keys())
    idx_of = {node: i for i, node in enumerate(nodes)}
    nbrs_idx = [sorted(idx_of[n] for n in adjacency[node] if n in idx_of) for node in nodes]

    results: list[tuple[str, ...]] = []
    capped = False

    def _expand(root: int, current: list[int], frontier: set[int], excluded: set[int]) -> None:
        nonlocal capped
        if capped:
            return
        if len(current) >= min_size:
            results.append(tuple(nodes[i] for i in sorted(current)))
            if len(results) >= cap:
                capped = True
                return
        if len(current) == max_size:
            return

        # Pop candidates in deterministic order
        candidates = sorted(frontier)
        local_excluded = set(excluded)
        for cand in candidates:
            if capped:
                return
            local_excluded.add(cand)
            next_frontier = (frontier - local_excluded) | {
                n for n in nbrs_idx[cand] if n > root and n not in local_excluded and n not in current
            }
            current.append(cand)
            _expand(root, current, next_frontier, local_excluded)
            current.pop()

    for root in range(len(nodes)):
        if capped:
            break
        initial_frontier = {n for n in nbrs_idx[root] if n > root}
        _expand(root, [root], initial_frontier, {root})

    return results, capped


def rank_study_regions(
    hubs_df: pd.DataFrame,
    corridors_df: pd.DataFrame,
    rail_km_by_country: dict[str, float],
    adjacency: dict[str, set[str]],
    min_countries: int = 4,
    max_countries: int = 7,
    min_seaports: int = 1,
    min_iww_ports: int = 1,
    min_airports: int = 1,
    min_open_rail_km: float = 500.0,
    top_n: int = 20,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Rank contiguous country groups by multimodal richness and hub connectivity."""
    groups, capped = enumerate_contiguous_groups(
        adjacency=adjacency,
        min_size=min_countries,
        max_size=max_countries,
    )

    hub_iso = hubs_df.set_index("hub_id")["iso3"].to_dict()
    hub_type = hubs_df.set_index("hub_id")["hub_type"].to_dict()

    hubs_by_country: dict[str, list[str]] = {}
    for hid, iso in hub_iso.items():
        hubs_by_country.setdefault(iso, []).append(hid)

    # Pre-index corridors by country pair for fast group filtering
    corridor_pairs = list(
        zip(
            corridors_df["from_hub"].astype(str),
            corridors_df["to_hub"].astype(str),
            corridors_df["mode"].astype(str),
        )
    )

    rows: list[dict[str, Any]] = []
    for group in groups:
        gset = set(group)
        rail_km = sum(rail_km_by_country.get(c, 0.0) for c in gset)
        if rail_km < min_open_rail_km:
            continue

        group_hubs: list[str] = []
        for c in gset:
            group_hubs.extend(hubs_by_country.get(c, []))
        if not group_hubs:
            continue

        n_sea = sum(1 for h in group_hubs if hub_type[h] == "seaport")
        n_iww = sum(1 for h in group_hubs if hub_type[h] == "iww_port")
        n_air = sum(1 for h in group_hubs if hub_type[h] == "airport")
        if n_sea < min_seaports or n_iww < min_iww_ports or n_air < min_airports:
            continue

        hset = set(group_hubs)
        # Induced hub connectivity inside the region
        adj_h: dict[str, set[str]] = {h: set() for h in hset}
        modes_present: set[str] = set()
        internal_corridors = 0
        for u, v, mode in corridor_pairs:
            if u in hset and v in hset:
                adj_h[u].add(v)
                adj_h[v].add(u)
                modes_present.add(mode)
                internal_corridors += 1

        # Largest connected component of hubs inside this region
        visited: set[str] = set()
        largest_comp = 0
        for h in hset:
            if h in visited:
                continue
            comp = 0
            q = deque([h])
            visited.add(h)
            while q:
                curr = q.popleft()
                comp += 1
                for nbr in adj_h[curr]:
                    if nbr not in visited:
                        visited.add(nbr)
                        q.append(nbr)
            if comp > largest_comp:
                largest_comp = comp

        hub_conn_frac = largest_comp / len(hset) if hset else 0.0
        rows.append(
            {
                "countries": ";".join(group),
                "n_countries": len(group),
                "n_hubs": len(hset),
                "hubs_in_largest_component": largest_comp,
                "hub_connectivity_frac": round(hub_conn_frac, 6),
                "n_seaports": n_sea,
                "n_iww_ports": n_iww,
                "n_airports": n_air,
                "open_rail_km": round(rail_km, 2),
                "n_modes_active": len(modes_present),
                "internal_corridors": internal_corridors,
            }
        )

    summary = {
        "enumerated_contiguous_groups": len(groups),
        "capped": capped,
        "passing_groups": len(rows),
    }

    if not rows:
        return pd.DataFrame(), summary

    ranked = (
        pd.DataFrame(rows)
        .sort_values(
            by=[
                "n_modes_active",
                "hub_connectivity_frac",
                "hubs_in_largest_component",
                "open_rail_km",
            ],
            ascending=[False, False, False, False],
        )
        .reset_index(drop=True)
    )
    return ranked.head(top_n), summary
