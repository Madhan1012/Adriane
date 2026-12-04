"""Phase 1b: Synthetic Shipment Generator, Planned Multimodal Routing & Capacity Calibration.

Declared limitation:
- AfTS-Db v3 contains no observed shipment demand or corridor capacities.
- Demand is synthetic (gravity model over normalized hub weights) and baseline
  corridor/hub capacities are calibrated to the frozen target baseline utilization
  (config/parameters.yaml) before any disruption experiments are run.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import networkx as nx
import numpy as np
import pandas as pd

from ariadne.config import find_project_root, load_config
from ariadne.network_builder import build_networkx_multigraph, haversine_km, load_network_artifacts


def extract_region_subgraph(
    hubs_df: pd.DataFrame,
    corridors_df: pd.DataFrame,
    countries: list[str] | set[str],
) -> tuple[pd.DataFrame, pd.DataFrame, nx.MultiDiGraph]:
    """Filter continental hubs and corridors to the selected study region."""
    iso_set = {str(c).strip().upper() for c in countries}
    reg_hubs = hubs_df[hubs_df["iso3"].astype(str).str.upper().isin(iso_set)].copy().reset_index(drop=True)
    hset = set(reg_hubs["hub_id"].astype(str))
    reg_corridors = corridors_df[
        corridors_df["from_hub"].astype(str).isin(hset) & corridors_df["to_hub"].astype(str).isin(hset)
    ].copy().reset_index(drop=True)
    graph = build_networkx_multigraph(reg_hubs, reg_corridors)
    return reg_hubs, reg_corridors, graph


def _transfer_pair_key(mode_a: str, mode_b: str) -> str:
    pair = {mode_a, mode_b}
    if "maritime" in pair:
        return "sea_land"
    if "air" in pair:
        return "air_land"
    if pair == {"rail", "iww"}:
        return "rail_iww"
    if "iww" in pair:
        return "iww_land"
    if pair == {"rail", "road"}:
        return "rail_road"
    return "default_other"


def get_transfer_time_and_fee(
    hub_row: dict[str, Any],
    from_mode: str,
    to_mode: str,
    config: dict[str, Any],
    cost_tier: str = "base",
) -> tuple[float, float]:
    """Return (transfer_time_h, handling_fee_usd_per_tonne) for a mode change at a hub."""
    if from_mode == to_mode:
        return 0.0, 0.0

    transfers = config["transfers"]
    pair_key = _transfer_pair_key(from_mode, to_mode)

    if pair_key == "sea_land":
        sea_h = hub_row.get("sea_transfer_time_h")
        if sea_h is not None and pd.notna(sea_h) and float(sea_h) > 0:
            time_h = float(sea_h)
        else:
            time_h = float(transfers["seaport_time_h"]["missing_fill_fallback_h"])
    else:
        time_map = transfers["mode_transfer_time_h"]
        time_h = float(time_map.get(pair_key, time_map.get("default_other", 12.0)))

    fee_map = transfers["handling_fee_usd_per_tonne"]
    fee_group = fee_map.get(pair_key, fee_map["default_other"])
    fee_usd_per_t = float(fee_group[cost_tier])
    return time_h, fee_usd_per_t


def build_mode_expanded_routing_graph(
    hubs_df: pd.DataFrame,
    corridors_df: pd.DataFrame,
    config: dict[str, Any],
    cost_tier: str = "base",
) -> nx.DiGraph:
    """Build a mode-expanded DiGraph so shortest paths account for intermodal transfer penalties.

    State nodes:
    - `(hub_id, "START")` and `(hub_id, "END")` for trip origin/destination
    - `(hub_id, mode)` for arriving at `hub_id` via `mode`
    """
    w_time = float(config["business"]["generalised_cost_weights"]["w_time_usd_per_hour_per_tonne"])
    w_cost = float(config["business"]["generalised_cost_weights"]["w_cost"])

    hub_lookup = hubs_df.set_index("hub_id").to_dict(orient="index")
    cost_col = f"cost_rate_{cost_tier}"

    g = nx.DiGraph()
    modes_at_hub: dict[str, set[str]] = {str(h): set() for h in hubs_df["hub_id"]}

    for row in corridors_df.itertuples(index=False):
        u = str(row.from_hub)
        v = str(row.to_hub)
        mode = str(row.mode)
        length_km = float(row.length_km)
        time_h = float(row.free_flow_time_h)
        rate = float(getattr(row, cost_col))
        linehaul_per_t = length_km * rate
        gen_cost = w_time * time_h + w_cost * linehaul_per_t

        modes_at_hub.setdefault(u, set()).add(mode)
        modes_at_hub.setdefault(v, set()).add(mode)

        g.add_edge(
            (u, mode),
            (v, mode),
            kind="corridor",
            from_hub=u,
            to_hub=v,
            mode=mode,
            length_km=length_km,
            time_h=time_h,
            cost_per_t=linehaul_per_t,
            weight=gen_cost,
        )

    # Add START/END connectors and mode-to-mode transfer edges at each hub
    for hid, modes in modes_at_hub.items():
        hub_row = hub_lookup.get(hid, {})
        mode_list = sorted(modes)
        for m in mode_list:
            g.add_edge((hid, "START"), (hid, m), kind="start", time_h=0.0, cost_per_t=0.0, weight=0.0)
            g.add_edge((hid, m), (hid, "END"), kind="end", time_h=0.0, cost_per_t=0.0, weight=0.0)
        for m_in in mode_list:
            for m_out in mode_list:
                if m_in == m_out:
                    continue
                t_h, fee_per_t = get_transfer_time_and_fee(hub_row, m_in, m_out, config, cost_tier=cost_tier)
                g.add_edge(
                    (hid, m_in),
                    (hid, m_out),
                    kind="transfer",
                    hub_id=hid,
                    from_mode=m_in,
                    to_mode=m_out,
                    time_h=t_h,
                    cost_per_t=fee_per_t,
                    weight=w_time * t_h + w_cost * fee_per_t,
                )

    return g


def compute_normalized_hub_weights(hubs_df: pd.DataFrame) -> np.ndarray:
    """Normalize hub weights within each hub_type so all modes participate in gravity demand.

    Raw airport TotalSeats (~1e6) are orders of magnitude larger than seaport
    vessel counts (~1e2) and IWW ports (1.0). Within-type log scaling keeps
    relative hub hierarchy intact while preventing air-only demand collapse.
    """
    raw = pd.to_numeric(hubs_df["weight"], errors="coerce").fillna(1.0).clip(lower=1.0)
    log_w = np.log1p(raw.to_numpy(dtype=np.float64))
    norm = np.ones(len(hubs_df), dtype=np.float64)

    for htype in hubs_df["hub_type"].astype(str).unique():
        mask = (hubs_df["hub_type"].astype(str) == htype).to_numpy()
        mean_val = float(log_w[mask].mean()) if mask.any() else 1.0
        norm[mask] = log_w[mask] / mean_val if mean_val > 0 else 1.0

    # Slight realistic freight volume weighting by hub role (seaports > airports > IWW)
    type_scale = {"seaport": 1.4, "airport": 1.0, "iww_port": 0.7}
    scales = hubs_df["hub_type"].astype(str).map(type_scale).fillna(1.0).to_numpy(dtype=np.float64)
    return norm * scales


def plan_route_on_expanded_graph(
    expanded_graph: nx.DiGraph,
    origin_hub: str,
    dest_hub: str,
) -> dict[str, Any] | None:
    """Find minimum generalised-cost multimodal route between two hubs."""
    start_node = (origin_hub, "START")
    end_node = (dest_hub, "END")
    if start_node not in expanded_graph or end_node not in expanded_graph:
        return None
    try:
        state_path = nx.shortest_path(expanded_graph, source=start_node, target=end_node, weight="weight")
    except nx.NetworkXNoPath:
        return None

    hubs_seq: list[str] = [origin_hub]
    modes_seq: list[str] = []
    transit_time_h = 0.0
    linehaul_cost_per_t = 0.0
    transfer_cost_per_t = 0.0
    transfer_count = 0
    total_length_km = 0.0

    for u_state, v_state in zip(state_path[:-1], state_path[1:]):
        edata = expanded_graph[u_state][v_state]
        kind = edata.get("kind")
        if kind == "corridor":
            hubs_seq.append(str(edata["to_hub"]))
            modes_seq.append(str(edata["mode"]))
            transit_time_h += float(edata["time_h"])
            linehaul_cost_per_t += float(edata["cost_per_t"])
            total_length_km += float(edata["length_km"])
        elif kind == "transfer":
            transit_time_h += float(edata["time_h"])
            transfer_cost_per_t += float(edata["cost_per_t"])
            transfer_count += 1

    return {
        "hubs": hubs_seq,
        "modes": modes_seq,
        "transit_time_h": transit_time_h,
        "linehaul_cost_per_t": linehaul_cost_per_t,
        "transfer_cost_per_t": transfer_cost_per_t,
        "transfer_count": transfer_count,
        "total_length_km": total_length_km,
    }


def calibrate_capacities(
    hubs_df: pd.DataFrame,
    corridors_df: pd.DataFrame,
    shipments_df: pd.DataFrame,
    config: dict[str, Any],
) -> tuple[pd.DataFrame, pd.DataFrame, dict[str, Any]]:
    """Calibrate corridor and hub transfer capacities to the frozen target baseline utilization."""
    cap_cfg = config["capacity"]
    target_util = float(cap_cfg["target_baseline_utilization_base"])
    min_corr_cap = float(cap_cfg["min_corridor_capacity_tonnes_per_step"])
    min_hub_cap = float(cap_cfg["min_hub_transfer_capacity_tonnes_per_step"])
    step_h = float(config["simulation"]["step_hours"])

    # Build lookup for corridor free-flow time
    corr_time: dict[tuple[str, str, str], float] = {}
    for row in corridors_df.itertuples(index=False):
        corr_time[(str(row.from_hub), str(row.to_hub), str(row.mode))] = float(row.free_flow_time_h)

    hub_lookup = hubs_df.set_index("hub_id").to_dict(orient="index")

    # Accumulate baseline tonnes per time step on each corridor and transfer hub
    edge_step_load: dict[tuple[str, str, str], dict[int, float]] = {}
    hub_step_load: dict[str, dict[int, float]] = {}

    for shp in shipments_df.itertuples(index=False):
        hubs_seq = json.loads(shp.planned_path_hubs)
        modes_seq = json.loads(shp.planned_path_modes)
        vol = float(shp.volume_tonnes)
        t_curr = float(shp.ready_time_h)

        prev_mode: str | None = None
        for idx, mode in enumerate(modes_seq):
            u = hubs_seq[idx]
            v = hubs_seq[idx + 1]

            if prev_mode is not None and prev_mode != mode:
                t_xfer, _ = get_transfer_time_and_fee(hub_lookup.get(u, {}), prev_mode, mode, config)
                start_step = int(t_curr // step_h)
                end_step = max(start_step + 1, int(np.ceil((t_curr + t_xfer) / step_h)))
                h_map = hub_step_load.setdefault(u, {})
                for s in range(start_step, end_step):
                    h_map[s] = h_map.get(s, 0.0) + vol
                t_curr += t_xfer

            dt = corr_time.get((u, v, mode), 1.0)
            start_step = int(t_curr // step_h)
            end_step = max(start_step + 1, int(np.ceil((t_curr + dt) / step_h)))
            e_map = edge_step_load.setdefault((u, v, mode), {})
            for s in range(start_step, end_step):
                e_map[s] = e_map.get(s, 0.0) + vol
            t_curr += dt
            prev_mode = mode

    # Calibrate corridor capacities using 95th percentile of active-step load / target_util
    corr_caps: list[float] = []
    active_utils: list[float] = []
    for row in corridors_df.itertuples(index=False):
        key = (str(row.from_hub), str(row.to_hub), str(row.mode))
        loads = list(edge_step_load.get(key, {}).values())
        if loads:
            ref_load = float(np.percentile(loads, 95))
            cap = max(min_corr_cap, ref_load / target_util)
            active_utils.append(ref_load / cap)
        else:
            cap = min_corr_cap
        corr_caps.append(round(cap, 2))

    cal_corridors = corridors_df.copy()
    cal_corridors["capacity_tonnes_per_step"] = corr_caps

    # Calibrate hub transfer capacities
    hub_caps: list[float] = []
    for row in hubs_df.itertuples(index=False):
        hid = str(row.hub_id)
        loads = list(hub_step_load.get(hid, {}).values())
        if loads:
            ref_load = float(np.percentile(loads, 95))
            cap = max(min_hub_cap, ref_load / target_util)
        else:
            cap = min_hub_cap
        hub_caps.append(round(cap, 2))

    cal_hubs = hubs_df.copy()
    cal_hubs["transfer_capacity_tonnes_per_step"] = hub_caps

    cal_summary = {
        "target_baseline_utilization": target_util,
        "corridors_with_baseline_flow": len(active_utils),
        "median_active_corridor_p95_util": round(float(np.median(active_utils)), 4) if active_utils else 0.0,
        "max_active_corridor_p95_util": round(float(max(active_utils)), 4) if active_utils else 0.0,
        "hubs_with_baseline_transfers": len(hub_step_load),
    }
    return cal_hubs, cal_corridors, cal_summary


@dataclass
class ShipmentGenerationResult:
    hubs_df: pd.DataFrame
    corridors_df: pd.DataFrame
    shipments_df: pd.DataFrame
    summary: dict[str, Any]


def generate_synthetic_shipments(
    hubs_df: pd.DataFrame,
    corridors_df: pd.DataFrame,
    config: dict[str, Any],
    seed: int | None = None,
    num_shipments: int | None = None,
) -> ShipmentGenerationResult:
    """Generate deterministic gravity-model synthetic shipments with planned routes & calibrated capacities."""
    seed_val = int(seed if seed is not None else config["meta"]["seed"])
    rng = np.random.default_rng(seed_val)

    sim_cfg = config["simulation"]
    biz_cfg = config["business"]
    n_shipments = int(num_shipments if num_shipments is not None else sim_cfg["num_shipments"])
    step_h = float(sim_cfg["step_hours"])
    horizon_h = float(sim_cfg["horizon_days"]) * 24.0
    max_ready_h = horizon_h * 0.60
    gamma = float(sim_cfg["gravity_distance_exponent"])
    slack_base = float(biz_cfg["deadline_slack_fraction"]["base"])

    expanded_graph = build_mode_expanded_routing_graph(hubs_df, corridors_df, config, cost_tier="base")

    # Precompute gravity probabilities over all ordered OD pairs
    hub_ids = hubs_df["hub_id"].astype(str).tolist()
    hub_isos = hubs_df["iso3"].astype(str).tolist()
    lats = hubs_df["lat"].to_numpy(dtype=np.float64)
    lons = hubs_df["lon"].to_numpy(dtype=np.float64)
    norm_w = compute_normalized_hub_weights(hubs_df)
    n_h = len(hub_ids)

    pair_origins: list[int] = []
    pair_dests: list[int] = []
    pair_scores: list[float] = []
    for i in range(n_h):
        for j in range(n_h):
            if i == j:
                continue
            d_km = max(haversine_km(lats[i], lons[i], lats[j], lons[j]), 25.0)
            score = (norm_w[i] * norm_w[j]) / (d_km ** gamma)
            pair_origins.append(i)
            pair_dests.append(j)
            pair_scores.append(score)

    scores_arr = np.asarray(pair_scores, dtype=np.float64)
    probs = scores_arr / scores_arr.sum()

    # Sample volumes & values (lognormal around frozen medians, clipped to bounds)
    vol_cfg = sim_cfg["shipment_volume_tonnes"]
    val_cfg = sim_cfg["shipment_value_usd_per_tonne"]

    route_cache: dict[tuple[str, str], dict[str, Any] | None] = {}
    records: list[dict[str, Any]] = []
    attempts = 0
    max_attempts = n_shipments * 10

    while len(records) < n_shipments and attempts < max_attempts:
        batch_size = min((n_shipments - len(records)) * 2, 2000)
        chosen_indices = rng.choice(len(pair_origins), size=batch_size, replace=True, p=probs)
        for idx in chosen_indices:
            attempts += 1
            i, j = pair_origins[idx], pair_dests[idx]
            orig, dest = hub_ids[i], hub_ids[j]
            key = (orig, dest)
            if key not in route_cache:
                route_cache[key] = plan_route_on_expanded_graph(expanded_graph, orig, dest)
            route = route_cache[key]
            if route is None or not route["modes"]:
                continue

            ready_step = int(rng.integers(0, max(1, int(max_ready_h // step_h))))
            ready_time_h = ready_step * step_h

            vol = float(np.clip(rng.lognormal(mean=np.log(float(vol_cfg["median"])), sigma=0.65), float(vol_cfg["min"]), float(vol_cfg["max"])))
            val_per_t = float(np.clip(rng.lognormal(mean=np.log(float(val_cfg["median"])), sigma=0.70), float(val_cfg["min"]), float(val_cfg["max"])))
            ship_val = vol * val_per_t

            transit_h = float(route["transit_time_h"])
            deadline_h = ready_time_h + transit_h * (1.0 + slack_base)
            lh_cost = float(route["linehaul_cost_per_t"]) * vol
            xf_cost = float(route["transfer_cost_per_t"]) * vol

            shp_num = len(records) + 1
            records.append(
                {
                    "shipment_id": f"SHP_{shp_num:04d}",
                    "origin_hub": orig,
                    "dest_hub": dest,
                    "origin_iso3": hub_isos[i],
                    "dest_iso3": hub_isos[j],
                    "ready_time_h": round(ready_time_h, 2),
                    "volume_tonnes": round(vol, 2),
                    "value_per_tonne_usd": round(val_per_t, 2),
                    "shipment_value_usd": round(ship_val, 2),
                    "planned_path_hubs": json.dumps(route["hubs"]),
                    "planned_path_modes": json.dumps(route["modes"]),
                    "planned_n_hops": len(route["modes"]),
                    "planned_n_transfers": int(route["transfer_count"]),
                    "planned_length_km": round(float(route["total_length_km"]), 2),
                    "planned_transit_time_h": round(transit_h, 4),
                    "deadline_h": round(deadline_h, 4),
                    "planned_linehaul_cost_usd": round(lh_cost, 2),
                    "planned_transfer_cost_usd": round(xf_cost, 2),
                    "planned_total_cost_usd": round(lh_cost + xf_cost, 2),
                }
            )
            if len(records) >= n_shipments:
                break

    shipments_df = pd.DataFrame(records)
    cal_hubs, cal_corridors, cal_summary = calibrate_capacities(hubs_df, corridors_df, shipments_df, config)

    # Mode usage statistics across planned routes
    mode_leg_counts: dict[str, int] = {}
    for m_json in shipments_df["planned_path_modes"]:
        for m in json.loads(m_json):
            mode_leg_counts[m] = mode_leg_counts.get(m, 0) + 1

    summary = {
        "seed": seed_val,
        "n_shipments": int(len(shipments_df)),
        "multimodal_shipments": int((shipments_df["planned_n_transfers"] > 0).sum()),
        "multimodal_share_pct": round(float((shipments_df["planned_n_transfers"] > 0).mean() * 100.0), 2),
        "cross_border_shipments": int((shipments_df["origin_iso3"] != shipments_df["dest_iso3"]).sum()),
        "median_transit_time_h": round(float(shipments_df["planned_transit_time_h"].median()), 2),
        "median_volume_tonnes": round(float(shipments_df["volume_tonnes"].median()), 2),
        "total_planned_cost_usd": round(float(shipments_df["planned_total_cost_usd"].sum()), 2),
        "planned_mode_leg_counts": mode_leg_counts,
        "capacity_calibration": cal_summary,
    }
    return ShipmentGenerationResult(
        hubs_df=cal_hubs,
        corridors_df=cal_corridors,
        shipments_df=shipments_df,
        summary=summary,
    )


def build_study_region_dataset(
    project_root: Path | str | None = None,
    config_path: Path | str | None = None,
    network_dir: Path | str | None = None,
    output_dir: Path | str | None = None,
) -> tuple[ShipmentGenerationResult, dict[str, Path]]:
    """Extract the locked study region, generate synthetic shipments, calibrate capacities, and save."""
    root = Path(project_root) if project_root is not None else find_project_root()
    config = load_config(config_path or (root / "config" / "parameters.yaml"))
    net_dir = Path(network_dir) if network_dir is not None else (root / "data" / "processed" / "network")
    out_dir = Path(output_dir) if output_dir is not None else (root / "data" / "processed" / "study_region")

    hubs_df, corridors_df, _ = load_network_artifacts(net_dir)
    selected = config["network_rules"]["region_selection"]["selected_study_region"]
    reg_hubs, reg_corridors, _ = extract_region_subgraph(hubs_df, corridors_df, selected["countries"])

    result = generate_synthetic_shipments(reg_hubs, reg_corridors, config)
    result.summary["study_region_name"] = selected["name"]
    result.summary["study_region_countries"] = list(selected["countries"])
    result.summary["n_region_hubs"] = int(len(result.hubs_df))
    result.summary["n_region_corridors"] = int(len(result.corridors_df))

    out_dir.mkdir(parents=True, exist_ok=True)
    paths = {
        "hubs": out_dir / "hubs.csv",
        "corridors": out_dir / "corridors.csv",
        "shipments": out_dir / "shipments.csv",
        "summary": out_dir / "study_region_summary.json",
    }
    result.hubs_df.to_csv(paths["hubs"], index=False)
    result.corridors_df.to_csv(paths["corridors"], index=False)
    result.shipments_df.to_csv(paths["shipments"], index=False)
    paths["summary"].write_text(json.dumps(result.summary, indent=2), encoding="utf-8")

    return result, paths
