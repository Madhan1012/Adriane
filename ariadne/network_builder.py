"""Phase 1 Network Builder: abstracts AfTS-Db v3 into a multimodal hub multigraph.

Engineering invariants:
- data/raw/afts-db/ is strictly read-only.
- Maritime nodes (EPSG:3395) are reprojected to EPSG:4326 in memory.
- Full mode graphs (~2.25M road edges) are contracted using scipy.sparse.csgraph.dijkstra;
  NetworkX is used ONLY on the abstracted hub graph (<= 470 hubs).
- All parameters come from the frozen config/parameters.yaml.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import geopandas as gpd
import networkx as nx
import numpy as np
import pandas as pd
import pyogrio
from scipy.sparse import coo_matrix, csr_matrix
from scipy.sparse.csgraph import dijkstra

from ariadne.config import find_project_root, load_config
from ariadne.regions import build_country_adjacency, load_country_boundaries, rank_study_regions


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance in km between two WGS84 points."""
    radius = 6371.0088
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return 2.0 * radius * math.asin(min(1.0, math.sqrt(max(0.0, a))))


def _road_speed_for_class(tag_highway: pd.Series, speed_map: dict[str, float]) -> np.ndarray:
    default_speed = float(speed_map.get("default_other", 25.0))
    cleaned = tag_highway.fillna("").astype(str).str.strip().str.lower()
    mapped = cleaned.map(speed_map).fillna(default_speed)
    return mapped.to_numpy(dtype=np.float64)


def _compute_seaport_transfer_hours(
    seaports: pd.DataFrame,
    transfer_cfg: dict[str, Any],
) -> tuple[np.ndarray, float]:
    """Extract per-seaport sea-to-land turnaround hours with documented median fill."""
    preferred = transfer_cfg["preferred_field"]
    fallbacks = list(transfer_cfg.get("fallback_fields", []))
    fallback_const = float(transfer_cfg.get("missing_fill_fallback_h", 40.5))

    result = pd.Series(np.nan, index=seaports.index, dtype="float64")
    for field in [preferred, *fallbacks]:
        if field in seaports.columns:
            vals = pd.to_numeric(seaports[field], errors="coerce")
            vals = vals.where(vals > 0)
            result = result.where(result.notna(), vals)

    # Compute dataset median from preferred field (or combined non-null values)
    if preferred in seaports.columns:
        pref_vals = pd.to_numeric(seaports[preferred], errors="coerce")
        pref_vals = pref_vals[pref_vals > 0]
        fill_val = float(pref_vals.median()) if len(pref_vals) > 0 else fallback_const
    else:
        valid_all = result.dropna()
        fill_val = float(valid_all.median()) if len(valid_all) > 0 else fallback_const

    filled = result.fillna(fill_val).to_numpy(dtype=np.float64)
    return filled, fill_val


def _build_sparse_weighted_graph(
    from_idx: np.ndarray,
    to_idx: np.ndarray,
    weights: np.ndarray,
    n_nodes: int,
    symmetric: bool = True,
) -> csr_matrix:
    """Build a CSR matrix keeping the minimum positive weight for duplicate edges."""
    valid = (from_idx >= 0) & (to_idx >= 0) & (from_idx != to_idx) & np.isfinite(weights) & (weights > 0)
    r = from_idx[valid]
    c = to_idx[valid]
    w = weights[valid].astype(np.float64)

    if symmetric:
        r_all = np.concatenate([r, c])
        c_all = np.concatenate([c, r])
        w_all = np.concatenate([w, w])
    else:
        r_all, c_all, w_all = r, c, w

    if len(r_all) == 0:
        return csr_matrix((n_nodes, n_nodes), dtype=np.float64)

    # Deduplicate parallel edges by taking minimum weight (avoiding COO sum)
    df = pd.DataFrame({"r": r_all, "c": c_all, "w": w_all})
    dedup = df.groupby(["r", "c"], sort=False, as_index=False)["w"].min()
    return coo_matrix(
        (dedup["w"].to_numpy(dtype=np.float64), (dedup["r"].to_numpy(), dedup["c"].to_numpy())),
        shape=(n_nodes, n_nodes),
    ).tocsr()


def contract_corridors_from_sparse(
    time_matrix: csr_matrix,
    len_matrix: csr_matrix,
    hub_node_indices: np.ndarray,
    hub_ids: list[str],
    mode: str,
    cost_cfg: dict[str, float],
    max_neighbors_per_hub: int = 8,
    prune_tolerance: float = 1.05,
) -> pd.DataFrame:
    """Contract a detailed mode graph into direct hub-to-hub corridor edges.

    For each hub u, runs single-source Dijkstra on `time_matrix` (in hours),
    computes the shortest path length along the time-optimal tree, and retains
    direct non-dominated corridors (pruning u->v if an intermediate hub w satisfies
    t(u, w) + t(w, v) <= prune_tolerance * t(u, v)) up to `max_neighbors_per_hub`.
    """
    n_hubs = len(hub_ids)
    if n_hubs < 2 or time_matrix.nnz == 0:
        return pd.DataFrame(
            columns=[
                "from_hub",
                "to_hub",
                "mode",
                "length_km",
                "speed_kmh",
                "free_flow_time_h",
                "cost_rate_low",
                "cost_rate_base",
                "cost_rate_high",
            ]
        )

    # Single-pass low-RAM Dijkstra: process one source hub at a time (~25 MB peak
    # even on 2.1M road nodes instead of allocating a multi-GB full matrix).
    hub_time = np.full((n_hubs, n_hubs), np.inf, dtype=np.float64)
    hub_len = np.full((n_hubs, n_hubs), np.nan, dtype=np.float64)
    candidate_k = max(max_neighbors_per_hub * 4, 32)
    max_steps = time_matrix.shape[0]

    for i in range(n_hubs):
        src_node = int(hub_node_indices[i])
        dist_row, pred_row = dijkstra(
            csgraph=time_matrix,
            directed=True,
            indices=src_node,
            return_predecessors=True,
        )
        t_to_hubs = dist_row[hub_node_indices]
        hub_time[i, :] = t_to_hubs

        finite_js = [j for j in range(n_hubs) if j != i and np.isfinite(t_to_hubs[j]) and t_to_hubs[j] > 0]
        finite_js.sort(key=lambda j: t_to_hubs[j])
        for j in finite_js[:candidate_k]:
            curr = int(hub_node_indices[j])
            total_km = 0.0
            steps = 0
            while curr != src_node and curr >= 0 and steps < max_steps:
                prev = int(pred_row[curr])
                if prev < 0:
                    total_km = float("nan")
                    break
                total_km += float(len_matrix[prev, curr])
                curr = prev
                steps += 1
            if curr == src_node and np.isfinite(total_km) and total_km > 0:
                hub_len[i, j] = total_km

    rows: list[dict[str, Any]] = []
    for i in range(n_hubs):
        t_row = hub_time[i]
        finite_js = [
            j
            for j in range(n_hubs)
            if j != i and np.isfinite(t_row[j]) and t_row[j] > 0 and np.isfinite(hub_len[i, j])
        ]
        if not finite_js:
            continue
        finite_js.sort(key=lambda j: t_row[j])

        kept: list[int] = []
        for j in finite_js:
            t_ij = float(t_row[j])
            # Direct-corridor pruning: skip if already well-served through a closer kept hub w
            dominated = False
            for w in kept:
                t_iw = float(t_row[w])
                t_wj = float(hub_time[w, j])
                if np.isfinite(t_wj) and (t_iw + t_wj) <= prune_tolerance * t_ij:
                    dominated = True
                    break
            if dominated:
                continue
            kept.append(j)
            if len(kept) >= max_neighbors_per_hub:
                break

        for j in kept:
            t_ij = float(t_row[j])
            length_km = float(hub_len[i, j])
            if not np.isfinite(length_km) or length_km <= 0:
                continue
            speed_kmh = length_km / t_ij
            rows.append(
                {
                    "from_hub": hub_ids[i],
                    "to_hub": hub_ids[j],
                    "mode": mode,
                    "length_km": round(length_km, 4),
                    "speed_kmh": round(speed_kmh, 3),
                    "free_flow_time_h": round(t_ij, 4),
                    "cost_rate_low": float(cost_cfg["low"]),
                    "cost_rate_base": float(cost_cfg["base"]),
                    "cost_rate_high": float(cost_cfg["high"]),
                }
            )

    return pd.DataFrame(rows)


def build_networkx_multigraph(hubs_df: pd.DataFrame, corridors_df: pd.DataFrame) -> nx.MultiDiGraph:
    """Assemble the abstracted directed multigraph (NetworkX) from hubs and corridors."""
    graph = nx.MultiDiGraph()
    for row in hubs_df.to_dict(orient="records"):
        hid = str(row["hub_id"])
        attrs = {k: v for k, v in row.items() if k != "hub_id"}
        attrs["supported_modes"] = set()
        graph.add_node(hid, **attrs)

    for row in corridors_df.to_dict(orient="records"):
        u = str(row["from_hub"])
        v = str(row["to_hub"])
        mode = str(row["mode"])
        if u not in graph or v not in graph or u == v:
            continue
        attrs = {k: val for k, val in row.items() if k not in {"from_hub", "to_hub"}}
        graph.add_edge(u, v, key=mode, **attrs)
        graph.nodes[u]["supported_modes"].add(mode)
        graph.nodes[v]["supported_modes"].add(mode)

    for node in graph.nodes:
        graph.nodes[node]["supported_modes"] = sorted(graph.nodes[node]["supported_modes"])

    return graph


def validate_hub_graph(
    hubs_df: pd.DataFrame,
    corridors_df: pd.DataFrame,
    graph: nx.MultiDiGraph | None = None,
) -> dict[str, Any]:
    """Run Phase 1 validation checks: coordinates, positivity, connectivity, road circuity."""
    if graph is None:
        graph = build_networkx_multigraph(hubs_df, corridors_df)

    # 1. Coordinate sanity (ensures maritime EPSG:3395 -> EPSG:4326 succeeded)
    lat_ok = bool(((hubs_df["lat"] >= -90.0) & (hubs_df["lat"] <= 90.0)).all())
    lon_ok = bool(((hubs_df["lon"] >= -180.0) & (hubs_df["lon"] <= 180.0)).all())

    # 2. Edge attribute positivity
    if len(corridors_df) > 0:
        pos_len = bool((corridors_df["length_km"] > 0).all())
        pos_speed = bool((corridors_df["speed_kmh"] > 0).all())
        pos_time = bool((corridors_df["free_flow_time_h"] > 0).all())
    else:
        pos_len = pos_speed = pos_time = False

    # 3. Connectivity
    undirected = graph.to_undirected()
    comps = sorted((len(c) for c in nx.connected_components(undirected)), reverse=True)
    n_hubs = graph.number_of_nodes()
    largest_comp = comps[0] if comps else 0
    orphan_hubs = [n for n in graph.nodes if graph.degree(n) == 0]

    # 4. Road circuity check (length_km / haversine_km)
    coords = hubs_df.set_index("hub_id")[["lat", "lon"]].to_dict(orient="index")
    road_df = corridors_df[corridors_df["mode"] == "road"] if len(corridors_df) else pd.DataFrame()
    ratios: list[float] = []
    for row in road_df.itertuples(index=False):
        u_c = coords.get(row.from_hub)
        v_c = coords.get(row.to_hub)
        if not u_c or not v_c:
            continue
        gc = haversine_km(u_c["lat"], u_c["lon"], v_c["lat"], v_c["lon"])
        if gc > 1.0:  # Ignore sub-km co-located hubs
            ratios.append(float(row.length_km) / gc)

    road_circuity = {
        "n_road_corridors_checked": len(ratios),
        "min_ratio": round(float(min(ratios)), 4) if ratios else None,
        "median_ratio": round(float(np.median(ratios)), 4) if ratios else None,
        "p95_ratio": round(float(np.percentile(ratios, 95)), 4) if ratios else None,
        "max_ratio": round(float(max(ratios)), 4) if ratios else None,
        "all_ge_one": bool(all(r >= 0.99 for r in ratios)) if ratios else True,
    }

    return {
        "n_hubs": int(n_hubs),
        "n_corridors": int(graph.number_of_edges()),
        "corridors_by_mode": (
            corridors_df["mode"].value_counts().to_dict() if len(corridors_df) else {}
        ),
        "coordinates_valid_wgs84": lat_ok and lon_ok,
        "edge_attributes_positive": pos_len and pos_speed and pos_time,
        "connected_components": len(comps),
        "largest_component_hubs": int(largest_comp),
        "largest_component_frac": round(largest_comp / n_hubs, 6) if n_hubs else 0.0,
        "orphan_hub_count": len(orphan_hubs),
        "road_circuity": road_circuity,
    }


@dataclass
class NetworkBuildResult:
    hubs_df: pd.DataFrame
    corridors_df: pd.DataFrame
    graph: nx.MultiDiGraph
    validation: dict[str, Any]
    region_candidates_df: pd.DataFrame
    region_summary: dict[str, Any]
    missing_ne_iso3: list[str]
    seaport_fill_h: float


def load_hubs_from_afts(data_dir: Path, config: dict[str, Any]) -> tuple[pd.DataFrame, float]:
    """Load active hubs (seaports, IWW ports, active-route airports) in WGS84."""
    rules = config["network_rules"]
    transfer_cfg = config["transfers"]["seaport_time_h"]

    # 1. Airports — Decision D3: only airports with >= min_routes airline edges
    air_edges = pyogrio.read_dataframe(
        data_dir / "africa_airport_network.gpkg",
        layer="edges",
        columns=["from_id", "to_id"],
        read_geometry=False,
    )
    route_counts = pd.concat([air_edges["from_id"].astype(str), air_edges["to_id"].astype(str)]).value_counts()
    min_routes = int(rules["hub_types"].get("airports_require_min_routes", 1))
    active_airports = set(route_counts[route_counts >= min_routes].index)

    air_nodes = gpd.read_file(data_dir / "africa_airport_network.gpkg", layer="nodes")
    air_nodes = air_nodes[air_nodes["id"].astype(str).isin(active_airports)].copy()
    if air_nodes.crs and air_nodes.crs.to_epsg() != 4326:
        air_nodes = air_nodes.to_crs(epsg=4326)

    air_df = pd.DataFrame(
        {
            "hub_id": air_nodes["id"].astype(str).to_numpy(),
            "name": air_nodes["name"].fillna("UNKNOWN").astype(str).to_numpy(),
            "iso3": air_nodes["iso3"].fillna("UNKNOWN").astype(str).str.upper().to_numpy(),
            "hub_type": "airport",
            "lon": air_nodes.geometry.x.to_numpy(dtype=np.float64),
            "lat": air_nodes.geometry.y.to_numpy(dtype=np.float64),
            "weight": pd.to_numeric(air_nodes.get("TotalSeats"), errors="coerce").fillna(1.0).clip(lower=1.0).to_numpy(dtype=np.float64),
            "sea_transfer_time_h": np.nan,
        }
    )

    # 2. Seaports — reproject EPSG:3395 -> EPSG:4326 in memory
    mar_nodes = gpd.read_file(data_dir / "africa_maritime_network.gpkg", layer="nodes")
    seaports = mar_nodes[mar_nodes["infra"].astype(str).str.lower() == str(rules["hub_types"]["seaport_infra"]).lower()].copy()
    if seaports.crs and seaports.crs.to_epsg() != 4326:
        seaports = seaports.to_crs(epsg=4326)

    sea_transfer_h, fill_val = _compute_seaport_transfer_hours(seaports, transfer_cfg)
    sea_name = seaports["name"].fillna(seaports.get("fullname")).fillna("UNKNOWN").astype(str)
    sea_df = pd.DataFrame(
        {
            "hub_id": seaports["id"].astype(str).to_numpy(),
            "name": sea_name.to_numpy(),
            "iso3": seaports["iso3"].fillna("UNKNOWN").astype(str).str.upper().to_numpy(),
            "hub_type": "seaport",
            "lon": seaports.geometry.x.to_numpy(dtype=np.float64),
            "lat": seaports.geometry.y.to_numpy(dtype=np.float64),
            "weight": pd.to_numeric(seaports.get("vessel_count_total"), errors="coerce").fillna(1.0).clip(lower=1.0).to_numpy(dtype=np.float64),
            "sea_transfer_time_h": sea_transfer_h,
        }
    )

    # 3. Inland waterway ports
    iww_nodes = gpd.read_file(data_dir / "africa_iww_network.gpkg", layer="nodes")
    iww_ports = iww_nodes[iww_nodes["infra"].astype(str) == str(rules["hub_types"]["iww_infra"])].copy()
    if iww_ports.crs and iww_ports.crs.to_epsg() != 4326:
        iww_ports = iww_ports.to_crs(epsg=4326)

    iww_df = pd.DataFrame(
        {
            "hub_id": iww_ports["id"].astype(str).to_numpy(),
            "name": iww_ports["name"].fillna("UNKNOWN").astype(str).to_numpy(),
            "iso3": iww_ports["iso3"].fillna("UNKNOWN").astype(str).str.upper().to_numpy(),
            "hub_type": "iww_port",
            "lon": iww_ports.geometry.x.to_numpy(dtype=np.float64),
            "lat": iww_ports.geometry.y.to_numpy(dtype=np.float64),
            "weight": np.ones(len(iww_ports), dtype=np.float64),
            "sea_transfer_time_h": np.nan,
        }
    )

    hubs = pd.concat([air_df, sea_df, iww_df], ignore_index=True)
    hubs = hubs.drop_duplicates(subset=["hub_id"], keep="first").reset_index(drop=True)
    return hubs, fill_val


def build_multimodal_network(
    project_root: Path | str | None = None,
    config_path: Path | str | None = None,
    include_countries: set[str] | None = None,
    max_road_neighbors: int = 8,
) -> NetworkBuildResult:
    """Build the abstracted multimodal hub graph from read-only AfTS-Db v3 files."""
    root = Path(project_root) if project_root is not None else find_project_root()
    config = load_config(config_path or (root / "config" / "parameters.yaml"))
    data_dir = root / "data" / "raw" / "afts-db"

    rules = config["network_rules"]
    speeds = config["speeds_kmh"]
    costs = config["linehaul_cost_usd_per_tkm"]

    # Fail fast if configured Natural Earth boundary shapefile is missing
    reg_cfg = rules["region_selection"]
    ne_path = root / reg_cfg["boundary_shapefile"]
    if not ne_path.is_file():
        raise FileNotFoundError(f"Natural Earth boundary shapefile not found: {ne_path}")

    # 1. Load hubs
    hubs_df, seaport_fill_h = load_hubs_from_afts(data_dir, config)
    if include_countries is not None:
        allowed_iso = {c.strip().upper() for c in include_countries}
        hubs_df = hubs_df[hubs_df["iso3"].isin(allowed_iso)].reset_index(drop=True)

    hub_set = set(hubs_df["hub_id"].astype(str))
    hub_coords = hubs_df.set_index("hub_id")[["lat", "lon"]].to_dict(orient="index")

    corridor_frames: list[pd.DataFrame] = []

    # 2. Air corridors (direct routes between active airports)
    air_edges = pyogrio.read_dataframe(
        data_dir / "africa_airport_network.gpkg",
        layer="edges",
        columns=["from_id", "to_id"],
        read_geometry=False,
    )
    air_speed = float(speeds["air"]["default_kmh"])
    air_rows: list[dict[str, Any]] = []
    for row in air_edges.itertuples(index=False):
        u, v = str(row.from_id), str(row.to_id)
        if u in hub_set and v in hub_set and u != v:
            gc = haversine_km(hub_coords[u]["lat"], hub_coords[u]["lon"], hub_coords[v]["lat"], hub_coords[v]["lon"])
            if gc > 0:
                air_rows.append(
                    {
                        "from_hub": u,
                        "to_hub": v,
                        "mode": "air",
                        "length_km": round(gc, 4),
                        "speed_kmh": air_speed,
                        "free_flow_time_h": round(gc / air_speed, 4),
                        "cost_rate_low": float(costs["air"]["low"]),
                        "cost_rate_base": float(costs["air"]["base"]),
                        "cost_rate_high": float(costs["air"]["high"]),
                    }
                )
    if air_rows:
        corridor_frames.append(
            pd.DataFrame(air_rows).drop_duplicates(subset=["from_hub", "to_hub"], keep="first")
        )

    # 3. Maritime corridors (seaport-to-seaport contraction)
    mar_edges = pyogrio.read_dataframe(
        data_dir / "africa_maritime_network.gpkg",
        layer="edges",
        columns=["from_id", "to_id", "distance_km"],
        read_geometry=False,
    )
    mar_speed = float(speeds["maritime"]["default_kmh"])
    seaport_ids = hubs_df.loc[hubs_df["hub_type"] == "seaport", "hub_id"].astype(str).tolist()
    if len(seaport_ids) >= 2 and len(mar_edges) > 0:
        m_nodes = pd.Index(
            pd.concat([mar_edges["from_id"].astype(str), mar_edges["to_id"].astype(str), pd.Series(seaport_ids)]).unique()
        )
        mr = m_nodes.get_indexer(mar_edges["from_id"].astype(str))
        mc = m_nodes.get_indexer(mar_edges["to_id"].astype(str))
        mlen = pd.to_numeric(mar_edges["distance_km"], errors="coerce").to_numpy(dtype=np.float64)
        mtime = mlen / mar_speed
        m_tmat = _build_sparse_weighted_graph(mr, mc, mtime, len(m_nodes), symmetric=True)
        m_lmat = _build_sparse_weighted_graph(mr, mc, mlen, len(m_nodes), symmetric=True)
        corridor_frames.append(
            contract_corridors_from_sparse(
                time_matrix=m_tmat,
                len_matrix=m_lmat,
                hub_node_indices=m_nodes.get_indexer(seaport_ids),
                hub_ids=seaport_ids,
                mode="maritime",
                cost_cfg=costs["maritime"],
                max_neighbors_per_hub=6,
            )
        )

    # 4. Inland waterway corridors (IWW port-to-port contraction)
    iww_edges = pyogrio.read_dataframe(
        data_dir / "africa_iww_network.gpkg",
        layer="edges",
        columns=["from_id", "to_id", "length_m"],
        read_geometry=False,
    )
    iww_speed = float(speeds["iww"]["default_kmh"])
    iww_ids = hubs_df.loc[hubs_df["hub_type"] == "iww_port", "hub_id"].astype(str).tolist()
    if len(iww_ids) >= 2 and len(iww_edges) > 0:
        i_nodes = pd.Index(
            pd.concat([iww_edges["from_id"].astype(str), iww_edges["to_id"].astype(str), pd.Series(iww_ids)]).unique()
        )
        ir = i_nodes.get_indexer(iww_edges["from_id"].astype(str))
        ic = i_nodes.get_indexer(iww_edges["to_id"].astype(str))
        ilen = pd.to_numeric(iww_edges["length_m"], errors="coerce").to_numpy(dtype=np.float64) / 1000.0
        itime = ilen / iww_speed
        i_tmat = _build_sparse_weighted_graph(ir, ic, itime, len(i_nodes), symmetric=True)
        i_lmat = _build_sparse_weighted_graph(ir, ic, ilen, len(i_nodes), symmetric=True)
        corridor_frames.append(
            contract_corridors_from_sparse(
                time_matrix=i_tmat,
                len_matrix=i_lmat,
                hub_node_indices=i_nodes.get_indexer(iww_ids),
                hub_ids=iww_ids,
                mode="iww",
                cost_cfg=costs["iww"],
                max_neighbors_per_hub=6,
            )
        )

    # Load freight-usable multimodal transfer links (connects hubs to rail & road)
    mm_edges = pyogrio.read_dataframe(
        data_dir / "africa_multimodal.gpkg",
        layer="edges",
        columns=["from_id", "to_id", "usage_type", "length_m"],
        read_geometry=False,
    )
    allowed_usage = set(rules["multimodal_allowed_usage_types"])
    mm_freight = mm_edges[mm_edges["usage_type"].astype(str).isin(allowed_usage)].copy()
    mm_len_km = pd.to_numeric(mm_freight["length_m"], errors="coerce").fillna(0.0).clip(lower=0.01).to_numpy(dtype=np.float64) / 1000.0
    mm_from = mm_freight["from_id"].astype(str).to_numpy()
    mm_to = mm_freight["to_id"].astype(str).to_numpy()

    # 5. Open Rail corridors (hub -> multimodal access -> open rail -> multimodal access -> hub)
    rail_edges = pyogrio.read_dataframe(
        data_dir / "africa_railways_network.gpkg",
        layer="edges",
        columns=["from_id", "to_id", "status", "speed_freight", "length_m", "from_iso3", "to_iso3"],
        read_geometry=False,
    )
    allowed_rail_status = set(rules["rail_allowed_status"])
    open_rail = rail_edges[rail_edges["status"].astype(str).isin(allowed_rail_status)].copy()
    rail_len_km = pd.to_numeric(open_rail["length_m"], errors="coerce").fillna(0.0).to_numpy(dtype=np.float64) / 1000.0

    # Track open rail km per country for study-region ranking
    rail_km_by_country: dict[str, float] = {}
    for iso_val, km_val in zip(open_rail["from_iso3"].fillna("UNKNOWN").astype(str).str.upper(), rail_len_km):
        if km_val > 0 and iso_val != "UNKNOWN":
            rail_km_by_country[iso_val] = rail_km_by_country.get(iso_val, 0.0) + float(km_val)

    rail_cfg = speeds["rail"]
    rail_spd = pd.to_numeric(open_rail["speed_freight"], errors="coerce")
    rail_spd = rail_spd.where(
        (rail_spd >= float(rail_cfg["min_valid_kmh"])) & (rail_spd <= float(rail_cfg["max_valid_kmh"])),
        float(rail_cfg["default_kmh"]),
    ).to_numpy(dtype=np.float64)
    rail_time_h = rail_len_km / rail_spd

    rail_node_set = set(open_rail["from_id"].astype(str)) | set(open_rail["to_id"].astype(str))
    mm_rail_mask = np.array(
        [((u in hub_set and v in rail_node_set) or (v in hub_set and u in rail_node_set)) for u, v in zip(mm_from, mm_to)],
        dtype=bool,
    )
    rail_hub_ids = sorted(
        {
            (u if u in hub_set else v)
            for u, v in zip(mm_from[mm_rail_mask], mm_to[mm_rail_mask])
        }
    )
    if len(rail_hub_ids) >= 2:
        r_nodes = pd.Index(
            pd.concat(
                [
                    open_rail["from_id"].astype(str),
                    open_rail["to_id"].astype(str),
                    pd.Series(rail_hub_ids),
                ]
            ).unique()
        )
        rr = np.concatenate([r_nodes.get_indexer(open_rail["from_id"].astype(str)), r_nodes.get_indexer(mm_from[mm_rail_mask])])
        rc = np.concatenate([r_nodes.get_indexer(open_rail["to_id"].astype(str)), r_nodes.get_indexer(mm_to[mm_rail_mask])])
        rlen = np.concatenate([rail_len_km, mm_len_km[mm_rail_mask]])
        rtime = np.concatenate([rail_time_h, mm_len_km[mm_rail_mask] / float(rail_cfg["default_kmh"])])
        r_tmat = _build_sparse_weighted_graph(rr, rc, rtime, len(r_nodes), symmetric=True)
        r_lmat = _build_sparse_weighted_graph(rr, rc, rlen, len(r_nodes), symmetric=True)
        corridor_frames.append(
            contract_corridors_from_sparse(
                time_matrix=r_tmat,
                len_matrix=r_lmat,
                hub_node_indices=r_nodes.get_indexer(rail_hub_ids),
                hub_ids=rail_hub_ids,
                mode="rail",
                cost_cfg=costs["rail"],
                max_neighbors_per_hub=6,
            )
        )

    # 6. Road corridors (all road classes with class-based speeds, via scipy.sparse)
    road_edges = pyogrio.read_dataframe(
        data_dir / "africa_roads_network.gpkg",
        layer="edges",
        columns=["from_id", "to_id", "tag_highway", "length_m"],
        read_geometry=False,
    )
    road_len_km = pd.to_numeric(road_edges["length_m"], errors="coerce").fillna(0.0).to_numpy(dtype=np.float64) / 1000.0
    road_spd = _road_speed_for_class(road_edges["tag_highway"], speeds["road_by_highway_class"])
    road_time_h = road_len_km / road_spd

    road_from = road_edges["from_id"].astype(str)
    road_to = road_edges["to_id"].astype(str)
    road_node_index = pd.Index(pd.concat([road_from, road_to]).unique())
    mm_from_in_road = road_node_index.get_indexer(mm_from) >= 0
    mm_to_in_road = road_node_index.get_indexer(mm_to) >= 0
    mm_from_in_hub = np.array([u in hub_set for u in mm_from], dtype=bool)
    mm_to_in_hub = np.array([v in hub_set for v in mm_to], dtype=bool)
    mm_road_mask = (mm_from_in_hub & mm_to_in_road) | (mm_to_in_hub & mm_from_in_road)

    road_hub_ids = sorted(
        {
            (u if u in hub_set else v)
            for u, v in zip(mm_from[mm_road_mask], mm_to[mm_road_mask])
        }
    )
    if len(road_hub_ids) >= 2:
        full_road_index = road_node_index.append(pd.Index(road_hub_ids))
        road_r = np.concatenate([full_road_index.get_indexer(road_from), full_road_index.get_indexer(mm_from[mm_road_mask])])
        road_c = np.concatenate([full_road_index.get_indexer(road_to), full_road_index.get_indexer(mm_to[mm_road_mask])])
        access_spd = float(speeds["road_by_highway_class"].get("default_other", 25.0))
        road_l = np.concatenate([road_len_km, mm_len_km[mm_road_mask]])
        road_t = np.concatenate([road_time_h, mm_len_km[mm_road_mask] / access_spd])

        # Free raw road DataFrame before sparse matrix construction to keep RAM lean
        del road_edges, road_from, road_to, road_len_km, road_spd, road_time_h

        road_tmat = _build_sparse_weighted_graph(road_r, road_c, road_t, len(full_road_index), symmetric=True)
        road_lmat = _build_sparse_weighted_graph(road_r, road_c, road_l, len(full_road_index), symmetric=True)
        corridor_frames.append(
            contract_corridors_from_sparse(
                time_matrix=road_tmat,
                len_matrix=road_lmat,
                hub_node_indices=full_road_index.get_indexer(road_hub_ids),
                hub_ids=road_hub_ids,
                mode="road",
                cost_cfg=costs["road"],
                max_neighbors_per_hub=max_road_neighbors,
            )
        )

    corridors_df = (
        pd.concat([df for df in corridor_frames if len(df) > 0], ignore_index=True)
        if any(len(df) > 0 for df in corridor_frames)
        else pd.DataFrame(
            columns=[
                "from_hub",
                "to_hub",
                "mode",
                "length_km",
                "speed_kmh",
                "free_flow_time_h",
                "cost_rate_low",
                "cost_rate_base",
                "cost_rate_high",
            ]
        )
    )

    graph = build_networkx_multigraph(hubs_df, corridors_df)
    validation = validate_hub_graph(hubs_df, corridors_df, graph)

    # 7. Authoritative Natural Earth adjacency & contiguous study-region ranking
    reg_cfg = rules["region_selection"]
    ne_path = root / reg_cfg["boundary_shapefile"]
    boundaries = load_country_boundaries(
        shapefile_path=ne_path,
        iso_columns_priority=list(reg_cfg["iso_columns_priority"]),
        iso_overrides=dict(reg_cfg["iso_overrides"]),
    )
    afts_isos = set(hubs_df["iso3"].astype(str))
    adjacency, missing_ne_iso3 = build_country_adjacency(boundaries, filter_iso3=afts_isos)
    region_candidates_df, region_summary = rank_study_regions(
        hubs_df=hubs_df,
        corridors_df=corridors_df,
        rail_km_by_country=rail_km_by_country,
        adjacency=adjacency,
        min_countries=int(reg_cfg["min_countries"]),
        max_countries=int(reg_cfg["max_countries"]),
        min_seaports=int(reg_cfg["min_seaports"]),
        min_iww_ports=int(reg_cfg["min_iww_ports"]),
        min_airports=int(reg_cfg["min_airports"]),
        min_open_rail_km=float(reg_cfg["min_open_rail_km"]),
    )

    return NetworkBuildResult(
        hubs_df=hubs_df,
        corridors_df=corridors_df,
        graph=graph,
        validation=validation,
        region_candidates_df=region_candidates_df,
        region_summary=region_summary,
        missing_ne_iso3=missing_ne_iso3,
        seaport_fill_h=seaport_fill_h,
    )


def save_network_artifacts(result: NetworkBuildResult, output_dir: Path | str) -> dict[str, Path]:
    """Persist abstracted hub graph and region candidates under data/processed/."""
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)

    hubs_path = out / "hubs.csv"
    corridors_path = out / "corridors.csv"
    regions_path = out / "region_candidates.csv"
    summary_path = out / "network_summary.json"

    result.hubs_df.to_csv(hubs_path, index=False)
    result.corridors_df.to_csv(corridors_path, index=False)
    result.region_candidates_df.to_csv(regions_path, index=False)

    summary_payload = {
        "validation": result.validation,
        "region_summary": result.region_summary,
        "missing_ne_iso3": result.missing_ne_iso3,
        "seaport_fill_h": round(result.seaport_fill_h, 4),
    }
    summary_path.write_text(json.dumps(summary_payload, indent=2), encoding="utf-8")

    return {
        "hubs": hubs_path,
        "corridors": corridors_path,
        "region_candidates": regions_path,
        "summary": summary_path,
    }


def load_network_artifacts(processed_dir: Path | str) -> tuple[pd.DataFrame, pd.DataFrame, nx.MultiDiGraph]:
    """Fast loader for downstream phases (no dependency on raw 1.6 GB road file)."""
    pdir = Path(processed_dir)
    hubs_df = pd.read_csv(pdir / "hubs.csv")
    corridors_df = pd.read_csv(pdir / "corridors.csv")
    graph = build_networkx_multigraph(hubs_df, corridors_df)
    return hubs_df, corridors_df, graph
