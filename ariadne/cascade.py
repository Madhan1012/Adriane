"""Phase 2b: Deterministic Time-Stepped Cascade Simulation Engine.

Models:
- Edge travel time under load via the US Bureau of Public Roads (BPR) function:
      t = t0 * (1 + alpha * (flow / effective_capacity) ** beta)
- Hub transfer queues with per-step service capacity (overflow waits).
- Node/edge closures and partial capacity reductions over their active windows.
- Route overrides and infeasible shipment flags for Phase 3 policies (P0-P3).

Behavioral guarantees:
- T1: Zero disruption produces identical ETAs to baseline (zero delay delta).
- T2: Under P0 (fixed routes), a longer or more severe disruption never reduces total delay.
- T3: Conservation — every shipment ends as `delivered`, `held`, or `infeasible`.
- T5: Strictly deterministic given identical inputs.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

import networkx as nx
import numpy as np
import pandas as pd

from ariadne.disruption import Disruption, make_edge_key, parse_edge_key
from ariadne.shipment_generator import get_transfer_time_and_fee


@dataclass
class CascadeResult:
    shipment_outcomes_df: pd.DataFrame
    edge_peak_utilization: dict[str, float]
    hub_peak_utilization: dict[str, float]
    metrics: dict[str, Any]


def _bpr_travel_time(
    free_flow_h: float,
    flow: float,
    capacity: float,
    alpha: float,
    beta: float,
) -> float:
    if capacity <= 0.0:
        return float("inf")
    ratio = max(0.0, flow) / capacity
    return free_flow_h * (1.0 + alpha * (ratio ** beta))


def _active_multipliers_at_time(
    disruptions: list[Disruption],
    time_h: float,
) -> tuple[dict[str, float], dict[tuple[str, str, str], float]]:
    """Return worst-case (minimum) capacity multiplier for active disrupted nodes and edges."""
    node_mult: dict[str, float] = {}
    edge_mult: dict[tuple[str, str, str], float] = {}

    for d in disruptions:
        if not d.is_active(time_h):
            continue
        m_val = max(0.0, min(1.0, float(d.capacity_multiplier)))
        if d.target_type == "node":
            prev = node_mult.get(d.target_id, 1.0)
            node_mult[d.target_id] = min(prev, m_val)
        elif d.target_type == "edge":
            u, v, mode = parse_edge_key(d.target_id)
            prev = edge_mult.get((u, v, mode), 1.0)
            edge_mult[(u, v, mode)] = min(prev, m_val)
            if d.bidirectional:
                prev_rev = edge_mult.get((v, u, mode), 1.0)
                edge_mult[(v, u, mode)] = min(prev_rev, m_val)

    return node_mult, edge_mult


def _compute_cascade_depth_hops(
    corridors_df: pd.DataFrame,
    disruptions: list[Disruption],
    delayed_hubs: set[str],
) -> int:
    if not disruptions or not delayed_hubs:
        return 0
    g = nx.Graph()
    for row in corridors_df.itertuples(index=False):
        g.add_edge(str(row.from_hub), str(row.to_hub))

    seeds: set[str] = set()
    for d in disruptions:
        if d.target_type == "node":
            if d.target_id in g:
                seeds.add(d.target_id)
        else:
            u, v, _ = parse_edge_key(d.target_id)
            if u in g:
                seeds.add(u)
            if v in g:
                seeds.add(v)
    if not seeds:
        return 0

    dists = nx.multi_source_dijkstra_path_length(g, seeds)
    hops = [int(dists[h]) for h in delayed_hubs if h in dists]
    return max(hops) if hops else 0


def run_cascade_simulation(
    hubs_df: pd.DataFrame,
    corridors_df: pd.DataFrame,
    shipments_df: pd.DataFrame,
    config: dict[str, Any],
    disruptions: list[Disruption] | None = None,
    route_overrides: dict[str, tuple[list[str], list[str]]] | None = None,
    infeasible_ids: set[str] | None = None,
    baseline_result: CascadeResult | None = None,
    capacity_multiplier_global: float = 1.0,
    bpr_alpha: float | None = None,
    bpr_beta: float | None = None,
) -> CascadeResult:
    """Execute deterministic time-stepped cascade simulation across all shipments."""
    disruptions = list(disruptions or [])
    route_overrides = route_overrides or {}
    infeasible_ids = infeasible_ids or set()

    step_h = float(config["simulation"]["step_hours"])
    horizon_h = float(config["simulation"]["horizon_days"]) * 24.0
    alpha = float(bpr_alpha if bpr_alpha is not None else config["congestion_bpr"]["alpha"]["base"])
    beta = float(bpr_beta if bpr_beta is not None else config["congestion_bpr"]["beta"]["base"])
    cap_scale = float(capacity_multiplier_global)

    # Index corridor free-flow time and baseline capacity
    corr_t0: dict[tuple[str, str, str], float] = {}
    corr_cap: dict[tuple[str, str, str], float] = {}
    for row in corridors_df.itertuples(index=False):
        key = (str(row.from_hub), str(row.to_hub), str(row.mode))
        corr_t0[key] = float(row.free_flow_time_h)
        corr_cap[key] = float(getattr(row, "capacity_tonnes_per_step", 200.0)) * cap_scale

    hub_lookup = hubs_df.set_index("hub_id").to_dict(orient="index")
    hub_cap: dict[str, float] = {
        str(row.hub_id): float(getattr(row, "transfer_capacity_tonnes_per_step", 150.0)) * cap_scale
        for row in hubs_df.itertuples(index=False)
    }

    # Initialize mutable per-shipment state
    states: list[dict[str, Any]] = []
    for shp in shipments_df.itertuples(index=False):
        sid = str(shp.shipment_id)
        if sid in route_overrides:
            h_seq, m_seq = route_overrides[sid]
        else:
            h_seq = json.loads(shp.planned_path_hubs)
            m_seq = json.loads(shp.planned_path_modes)

        is_infeasible = (sid in infeasible_ids) or (len(m_seq) == 0)
        states.append(
            {
                "shipment_id": sid,
                "volume": float(shp.volume_tonnes),
                "ready_time_h": float(shp.ready_time_h),
                "deadline_h": float(shp.deadline_h),
                "hubs": h_seq,
                "modes": m_seq,
                "leg_idx": 0,
                "phase": "infeasible" if is_infeasible else "not_ready",
                "progress": 0.0,  # [0.0, 1.0] fraction completed on current leg or transfer
                "arrival_time_h": float("nan"),
                "blocked_hours": 0.0,
                "queue_wait_hours": 0.0,
                "rerouted": sid in route_overrides,
            }
        )

    edge_peak_util: dict[tuple[str, str, str], float] = {}
    hub_peak_util: dict[str, float] = {}

    n_steps = int(np.ceil(horizon_h / step_h))
    for step in range(n_steps):
        t_h = step * step_h
        node_mult, edge_mult = _active_multipliers_at_time(disruptions, t_h)

        # 1. Activate ready shipments
        for st in states:
            if st["phase"] == "not_ready" and t_h >= st["ready_time_h"]:
                st["phase"] = "in_transit"
                st["leg_idx"] = 0
                st["progress"] = 0.0

        # 2. Aggregate instantaneous load on active edges & transfer hubs
        edge_flow: dict[tuple[str, str, str], float] = {}
        hub_xfer_flow: dict[str, float] = {}
        for st in states:
            ph = st["phase"]
            if ph == "in_transit":
                idx = st["leg_idx"]
                ekey = (st["hubs"][idx], st["hubs"][idx + 1], st["modes"][idx])
                edge_flow[ekey] = edge_flow.get(ekey, 0.0) + st["volume"]
            elif ph == "transferring":
                u = st["hubs"][st["leg_idx"]]
                hub_xfer_flow[u] = hub_xfer_flow.get(u, 0.0) + st["volume"]

        # 3. Record peak utilization against nominal (undisrupted) capacity
        for ekey, flow in edge_flow.items():
            nom_cap = corr_cap.get(ekey, 200.0)
            if nom_cap > 0:
                u_val = flow / nom_cap
                if u_val > edge_peak_util.get(ekey, 0.0):
                    edge_peak_util[ekey] = u_val
        for hid, flow in hub_xfer_flow.items():
            nom_cap = hub_cap.get(hid, 150.0)
            if nom_cap > 0:
                u_val = flow / nom_cap
                if u_val > hub_peak_util.get(hid, 0.0):
                    hub_peak_util[hid] = u_val

        # 4. Advance transferring and in-transit shipments by one step
        for st in states:
            ph = st["phase"]
            if ph not in ("in_transit", "transferring"):
                continue

            idx = st["leg_idx"]
            if ph == "transferring":
                u = st["hubs"][idx]
                prev_mode = st["modes"][idx - 1]
                next_mode = st["modes"][idx]
                n_m = node_mult.get(u, 1.0)
                if n_m <= 0.0:
                    st["blocked_hours"] += step_h
                    continue

                base_xfer_h, _ = get_transfer_time_and_fee(hub_lookup.get(u, {}), prev_mode, next_mode, config)
                eff_hcap = hub_cap.get(u, 150.0) * n_m
                demand = hub_xfer_flow.get(u, st["volume"])
                # Service-rate queue slowdown when demand exceeds effective hub transfer capacity
                service_factor = min(1.0, eff_hcap / demand) if demand > 0 else 1.0
                if service_factor < 1.0:
                    st["queue_wait_hours"] += step_h * (1.0 - service_factor)
                eff_xfer_h = (base_xfer_h / service_factor) if base_xfer_h > 0 else step_h
                st["progress"] += step_h / max(eff_xfer_h, 1e-6)
                if st["progress"] >= 1.0 - 1e-9:
                    st["phase"] = "in_transit"
                    st["progress"] = 0.0

            elif ph == "in_transit":
                u = st["hubs"][idx]
                v = st["hubs"][idx + 1]
                mode = st["modes"][idx]
                ekey = (u, v, mode)

                e_m = edge_mult.get(ekey, 1.0)
                # Node closure at either endpoint blocks departures/arrivals on incident corridors
                u_m = node_mult.get(u, 1.0)
                v_m = node_mult.get(v, 1.0)
                eff_mult = min(e_m, u_m, v_m)
                if eff_mult <= 0.0:
                    st["blocked_hours"] += step_h
                    continue

                t0 = corr_t0.get(ekey, 1.0)
                eff_cap = corr_cap.get(ekey, 200.0) * eff_mult
                flow = edge_flow.get(ekey, st["volume"])
                eff_t = _bpr_travel_time(t0, flow, eff_cap, alpha=alpha, beta=beta)

                delta_prog = step_h / max(eff_t, 1e-6)
                if st["progress"] + delta_prog >= 1.0 - 1e-9:
                    # Exact fractional arrival within this step
                    rem = max(0.0, 1.0 - st["progress"])
                    frac_step = min(1.0, rem / max(delta_prog, 1e-9))
                    leg_finish_t = t_h + frac_step * step_h

                    if idx + 1 >= len(st["modes"]):
                        st["phase"] = "delivered"
                        st["arrival_time_h"] = leg_finish_t
                        st["progress"] = 1.0
                    else:
                        next_mode = st["modes"][idx + 1]
                        st["leg_idx"] = idx + 1
                        st["progress"] = 0.0
                        if next_mode != mode:
                            st["phase"] = "transferring"
                        else:
                            st["phase"] = "in_transit"
                else:
                    st["progress"] += delta_prog

    # Finalize outcomes (Conservation T3: every shipment is delivered, held, or infeasible)
    base_arrivals: dict[str, float] = {}
    if baseline_result is not None:
        base_arrivals = baseline_result.shipment_outcomes_df.set_index("shipment_id")["arrival_time_h"].to_dict()

    outcome_rows: list[dict[str, Any]] = []
    delayed_hubs: set[str] = set()
    latest_delayed_arrival = 0.0

    for st in states:
        sid = st["shipment_id"]
        if st["phase"] == "delivered":
            status = "delivered"
            arr_h = float(st["arrival_time_h"])
        elif st["phase"] == "infeasible":
            status = "infeasible"
            arr_h = float("nan")
        else:
            status = "held"
            arr_h = horizon_h  # Held past simulation horizon

        base_arr = base_arrivals.get(sid, arr_h)
        if status == "infeasible" or not np.isfinite(arr_h):
            delay_vs_base = float("nan")
            lateness_h = float("nan")
            is_late = True
        else:
            delay_vs_base = max(0.0, arr_h - base_arr) if np.isfinite(base_arr) else 0.0
            lateness_h = max(0.0, arr_h - st["deadline_h"])
            is_late = (status != "delivered") or (lateness_h > 1e-6)

        if np.isfinite(delay_vs_base) and delay_vs_base > 1e-6:
            delayed_hubs.update(st["hubs"])
            if arr_h > latest_delayed_arrival:
                latest_delayed_arrival = arr_h

        outcome_rows.append(
            {
                "shipment_id": sid,
                "status": status,
                "ready_time_h": st["ready_time_h"],
                "deadline_h": st["deadline_h"],
                "arrival_time_h": round(arr_h, 4) if np.isfinite(arr_h) else np.nan,
                "baseline_arrival_time_h": round(base_arr, 4) if np.isfinite(base_arr) else np.nan,
                "delay_vs_baseline_h": round(delay_vs_base, 4) if np.isfinite(delay_vs_base) else np.nan,
                "lateness_h": round(lateness_h, 4) if np.isfinite(lateness_h) else np.nan,
                "is_late": bool(is_late),
                "blocked_hours": round(st["blocked_hours"], 2),
                "queue_wait_hours": round(st["queue_wait_hours"], 2),
                "rerouted": bool(st["rerouted"]),
            }
        )

    outcomes_df = pd.DataFrame(outcome_rows)

    # Identify disrupted edges so we count secondary (non-disrupted) overloaded edges
    disrupted_edge_keys: set[tuple[str, str, str]] = set()
    for d in disruptions:
        if d.target_type == "edge":
            u, v, m = parse_edge_key(d.target_id)
            disrupted_edge_keys.add((u, v, m))
            if d.bidirectional:
                disrupted_edge_keys.add((v, u, m))

    overloaded_secondary = sum(
        1 for ekey, util in edge_peak_util.items() if util > 1.0 and ekey not in disrupted_edge_keys
    )

    min_disruption_start = min((d.start_time_h for d in disruptions), default=0.0)
    cascade_depth_hours = (
        max(0.0, latest_delayed_arrival - min_disruption_start)
        if disruptions and latest_delayed_arrival > 0
        else 0.0
    )
    cascade_depth_hops = _compute_cascade_depth_hops(corridors_df, disruptions, delayed_hubs)

    delivered_cnt = int((outcomes_df["status"] == "delivered").sum())
    held_cnt = int((outcomes_df["status"] == "held").sum())
    infeasible_cnt = int((outcomes_df["status"] == "infeasible").sum())
    eta_changed_cnt = int((outcomes_df["delay_vs_baseline_h"].fillna(0.0) > 1e-6).sum())
    late_cnt = int(outcomes_df["is_late"].sum())
    total_delay_h = float(outcomes_df["delay_vs_baseline_h"].fillna(0.0).sum())
    total_lateness_h = float(outcomes_df["lateness_h"].fillna(0.0).sum())

    metrics = {
        "n_shipments": int(len(outcomes_df)),
        "delivered_count": delivered_cnt,
        "held_count": held_cnt,
        "infeasible_count": infeasible_cnt,
        "conservation_ok": (delivered_cnt + held_cnt + infeasible_cnt) == len(outcomes_df),
        "eta_changed_count": eta_changed_cnt,
        "late_shipments": late_cnt,
        "total_delay_hours": round(total_delay_h, 4),
        "total_lateness_hours": round(total_lateness_h, 4),
        "overloaded_secondary_edges": int(overloaded_secondary),
        "cascade_depth_hops": int(cascade_depth_hops),
        "cascade_depth_hours": round(cascade_depth_hours, 2),
    }

    return CascadeResult(
        shipment_outcomes_df=outcomes_df,
        edge_peak_utilization={make_edge_key(*k): round(v, 4) for k, v in edge_peak_util.items()},
        hub_peak_utilization={k: round(v, 4) for k, v in hub_peak_util.items()},
        metrics=metrics,
    )
