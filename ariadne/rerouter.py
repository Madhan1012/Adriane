"""Phase 3c: Rerouting Policies P0 (Do Nothing), P1 (Greedy), and P2 (Capacity-Aware Sequential).

Policies:
- P0: Do nothing (shipments stay on planned routes and wait for disruptions to clear).
- P1: Greedy independent rerouting — each affected shipment independently takes its
      minimum generalised-cost route avoiding active closures (V1-V3, ignoring V4).
      Demonstrates whether independent rerouting causes herding / secondary congestion.
- P2: Capacity-aware sequential assignment ordered by deadline slack ascending —
      each affected shipment searches up to k shortest disruption-avoiding paths and
      selects the lowest-cost route passing V1, V2, V3, AND V4 against a live
      time-indexed capacity ledger (guaranteeing T4: zero capacity violations).
"""

from __future__ import annotations

import itertools
import json
from dataclasses import dataclass
from typing import Any, Literal

import networkx as nx
import numpy as np
import pandas as pd

from ariadne.cascade import CascadeResult, run_cascade_simulation
from ariadne.cost_engine import evaluate_cost_range
from ariadne.disruption import Disruption, parse_edge_key
from ariadne.shipment_generator import build_mode_expanded_routing_graph, get_transfer_time_and_fee
from ariadne.verifier import VerificationResult, build_network_lookup, verify_route

PolicyName = Literal["P0", "P1", "P2"]


@dataclass
class PolicyRunResult:
    policy: PolicyName
    affected_shipment_ids: list[str]
    route_overrides: dict[str, tuple[list[str], list[str]]]
    infeasible_ids: set[str]
    verifications: dict[str, VerificationResult]
    cascade_result: CascadeResult
    cost_summary: dict[str, Any]
    capacity_violations_p2_check: int


def _commit_route_to_ledger(
    path_hubs: list[str],
    path_modes: list[str],
    ready_time_h: float,
    volume_tonnes: float,
    lookup: dict[str, Any],
    config: dict[str, Any],
    edge_step_load: dict[tuple[str, str, str], dict[int, float]],
    hub_step_load: dict[str, dict[int, float]],
) -> None:
    """Add a shipment's time-indexed load onto corridor and transfer-hub ledgers."""
    step_h = float(config["simulation"]["step_hours"])
    corr_info = lookup["corr_info"]
    hub_lookup = lookup["hub_lookup"]

    t_curr = float(ready_time_h)
    prev_mode: str | None = None
    for i, m in enumerate(path_modes):
        u, v = path_hubs[i], path_hubs[i + 1]
        ekey = (u, v, m)
        if prev_mode is not None and prev_mode != m:
            t_xfer, _ = get_transfer_time_and_fee(hub_lookup.get(u, {}), prev_mode, m, config)
            t_xfer_end = t_curr + max(t_xfer, 1e-6)
            s0 = int(t_curr // step_h)
            s1 = max(s0 + 1, int(np.ceil(t_xfer_end / step_h)))
            h_map = hub_step_load.setdefault(u, {})
            for s in range(s0, s1):
                h_map[s] = h_map.get(s, 0.0) + volume_tonnes
            t_curr += t_xfer

        dt = float(corr_info[ekey]["free_flow_time_h"])
        t_leg_end = t_curr + max(dt, 1e-6)
        s0 = int(t_curr // step_h)
        s1 = max(s0 + 1, int(np.ceil(t_leg_end / step_h)))
        e_map = edge_step_load.setdefault(ekey, {})
        for s in range(s0, s1):
            e_map[s] = e_map.get(s, 0.0) + volume_tonnes
        t_curr += dt
        prev_mode = m


def _build_disruption_filtered_expanded_graph(
    hubs_df: pd.DataFrame,
    corridors_df: pd.DataFrame,
    disruptions: list[Disruption],
    config: dict[str, Any],
) -> nx.DiGraph:
    """Build a mode-expanded routing graph removing closed elements and penalizing capacity cuts."""
    closed_nodes: set[str] = set()
    closed_edges: set[tuple[str, str, str]] = set()
    cut_edges: dict[tuple[str, str, str], float] = {}

    for d in disruptions:
        if d.target_type == "node":
            if d.is_closure:
                closed_nodes.add(d.target_id)
        elif d.target_type == "edge":
            u, v, m = parse_edge_key(d.target_id)
            if d.is_closure:
                closed_edges.add((u, v, m))
                if d.bidirectional:
                    closed_edges.add((v, u, m))
            else:
                mult = max(0.05, float(d.capacity_multiplier))
                cut_edges[(u, v, m)] = min(cut_edges.get((u, v, m), 1.0), mult)
                if d.bidirectional:
                    cut_edges[(v, u, m)] = min(cut_edges.get((v, u, m), 1.0), mult)

    keep_mask = [
        (str(r.from_hub) not in closed_nodes)
        and (str(r.to_hub) not in closed_nodes)
        and ((str(r.from_hub), str(r.to_hub), str(r.mode)) not in closed_edges)
        for r in corridors_df.itertuples(index=False)
    ]
    filtered_corridors = corridors_df[keep_mask].copy()
    if cut_edges:
        # Penalize free-flow time on partially disrupted corridors so rerouters prefer intact alternatives
        adj_times = []
        for r in filtered_corridors.itertuples(index=False):
            mult = cut_edges.get((str(r.from_hub), str(r.to_hub), str(r.mode)), 1.0)
            adj_times.append(float(r.free_flow_time_h) / mult)
        filtered_corridors["free_flow_time_h"] = adj_times

    return build_mode_expanded_routing_graph(hubs_df, filtered_corridors, config, cost_tier="base")


def _extract_hubs_modes_from_state_path(
    expanded_graph: nx.DiGraph,
    state_path: list[tuple[str, str]],
) -> tuple[list[str], list[str]]:
    origin_hub = str(state_path[0][0])
    hubs_seq: list[str] = [origin_hub]
    modes_seq: list[str] = []
    for u_state, v_state in zip(state_path[:-1], state_path[1:]):
        edata = expanded_graph[u_state][v_state]
        if edata.get("kind") == "corridor":
            hubs_seq.append(str(edata["to_hub"]))
            modes_seq.append(str(edata["mode"]))
    return hubs_seq, modes_seq


def _k_candidate_routes(
    expanded_graph: nx.DiGraph,
    origin_hub: str,
    dest_hub: str,
    k: int,
) -> list[tuple[list[str], list[str]]]:
    start_node = (origin_hub, "START")
    end_node = (dest_hub, "END")
    if start_node not in expanded_graph or end_node not in expanded_graph:
        return []
    candidates: list[tuple[list[str], list[str]]] = []
    seen: set[tuple[tuple[str, ...], tuple[str, ...]]] = set()
    try:
        gen = nx.shortest_simple_paths(expanded_graph, source=start_node, target=end_node, weight="weight")
        for state_path in itertools.islice(gen, k * 2):
            h_seq, m_seq = _extract_hubs_modes_from_state_path(expanded_graph, state_path)
            sig = (tuple(h_seq), tuple(m_seq))
            if m_seq and sig not in seen:
                seen.add(sig)
                candidates.append((h_seq, m_seq))
                if len(candidates) >= k:
                    break
    except nx.NetworkXNoPath:
        return []
    return candidates


def identify_affected_shipments(
    shipments_df: pd.DataFrame,
    lookup: dict[str, Any],
    disruptions: list[Disruption],
    config: dict[str, Any],
) -> list[str]:
    """Return shipment IDs whose planned route hits any disrupted node/edge during its active window."""
    if not disruptions:
        return []

    affected: list[str] = []
    for shp in shipments_df.itertuples(index=False):
        sid = str(shp.shipment_id)
        h_seq = json.loads(shp.planned_path_hubs)
        m_seq = json.loads(shp.planned_path_modes)

        # Check V1 (closures) or overlap with partial capacity cuts
        verif = verify_route(
            shipment_id=sid,
            origin_hub=str(shp.origin_hub),
            dest_hub=str(shp.dest_hub),
            ready_time_h=float(shp.ready_time_h),
            deadline_h=float(shp.deadline_h),
            volume_tonnes=float(shp.volume_tonnes),
            path_hubs=h_seq,
            path_modes=m_seq,
            lookup=lookup,
            disruptions=disruptions,
            config=config,
        )
        if not verif.checks["V1"]:
            affected.append(sid)
            continue

        # Also check overlap with partial capacity cuts (0 < cap_mult < 1)
        t_curr = float(shp.ready_time_h)
        corr_info = lookup["corr_info"]
        hub_lookup = lookup["hub_lookup"]
        prev_mode: str | None = None
        hit_cut = False
        for i, m in enumerate(m_seq):
            u, v = h_seq[i], h_seq[i + 1]
            if prev_mode is not None and prev_mode != m:
                t_xfer, _ = get_transfer_time_and_fee(hub_lookup.get(u, {}), prev_mode, m, config)
                t_curr += t_xfer
            dt = float(corr_info[(u, v, m)]["free_flow_time_h"])
            t_end = t_curr + max(dt, 1e-6)
            for d in disruptions:
                if d.is_closure:
                    continue
                if t_curr < d.end_time_h and t_end > d.start_time_h:
                    if d.target_type == "node" and d.target_id in (u, v):
                        hit_cut = True
                        break
                    if d.target_type == "edge":
                        du, dv, dm = parse_edge_key(d.target_id)
                        if (du == u and dv == v and dm == m) or (d.bidirectional and du == v and dv == u and dm == m):
                            hit_cut = True
                            break
            if hit_cut:
                break
            t_curr += dt
            prev_mode = m

        if hit_cut:
            affected.append(sid)

    return affected


def run_policy(
    policy: PolicyName,
    hubs_df: pd.DataFrame,
    corridors_df: pd.DataFrame,
    shipments_df: pd.DataFrame,
    disruptions: list[Disruption],
    config: dict[str, Any],
    baseline_result: CascadeResult | None = None,
    p0_totals_by_tier: dict[str, dict[str, float]] | None = None,
    capacity_multiplier_global: float = 1.0,
    bpr_alpha: float | None = None,
    bpr_beta: float | None = None,
) -> PolicyRunResult:
    """Run rerouting policy P0, P1, or P2, verify all routes, simulate cascade, and compute costs."""
    if baseline_result is None:
        baseline_result = run_cascade_simulation(
            hubs_df,
            corridors_df,
            shipments_df,
            config,
            disruptions=[],
            capacity_multiplier_global=capacity_multiplier_global,
            bpr_alpha=bpr_alpha,
            bpr_beta=bpr_beta,
        )

    lookup = build_network_lookup(hubs_df, corridors_df, capacity_multiplier_global=capacity_multiplier_global)
    affected_ids = identify_affected_shipments(shipments_df, lookup, disruptions, config)
    affected_set = set(affected_ids)

    route_overrides: dict[str, tuple[list[str], list[str]]] = {}
    infeasible_ids: set[str] = set()
    verifications: dict[str, VerificationResult] = {}
    p2_cap_violations = 0

    if policy != "P0" and affected_ids:
        filtered_graph = _build_disruption_filtered_expanded_graph(hubs_df, corridors_df, disruptions, config)
        k_paths = int(config["simulation"].get("k_shortest_paths", 5))
        shp_by_id = shipments_df.set_index("shipment_id").to_dict(orient="index")

        if policy == "P1":
            # Greedy independent rerouting: each affected shipment takes its 1st valid disruption-avoiding path
            for sid in affected_ids:
                shp = shp_by_id[sid]
                candidates = _k_candidate_routes(filtered_graph, str(shp["origin_hub"]), str(shp["dest_hub"]), k=1)
                assigned = False
                for h_seq, m_seq in candidates:
                    verif = verify_route(
                        shipment_id=sid,
                        origin_hub=str(shp["origin_hub"]),
                        dest_hub=str(shp["dest_hub"]),
                        ready_time_h=float(shp["ready_time_h"]),
                        deadline_h=float(shp["deadline_h"]),
                        volume_tonnes=float(shp["volume_tonnes"]),
                        path_hubs=h_seq,
                        path_modes=m_seq,
                        lookup=lookup,
                        disruptions=disruptions,
                        config=config,
                    )
                    if verif.structurally_valid:
                        route_overrides[sid] = (h_seq, m_seq)
                        verifications[sid] = verif
                        assigned = True
                        break
                if not assigned:
                    infeasible_ids.add(sid)

        elif policy == "P2":
            # Initialize capacity ledger with all UNAFFECTED shipments' baseline loads
            edge_step_load: dict[tuple[str, str, str], dict[int, float]] = {}
            hub_step_load: dict[str, dict[int, float]] = {}
            for shp in shipments_df.itertuples(index=False):
                sid = str(shp.shipment_id)
                if sid in affected_set:
                    continue
                _commit_route_to_ledger(
                    path_hubs=json.loads(shp.planned_path_hubs),
                    path_modes=json.loads(shp.planned_path_modes),
                    ready_time_h=float(shp.ready_time_h),
                    volume_tonnes=float(shp.volume_tonnes),
                    lookup=lookup,
                    config=config,
                    edge_step_load=edge_step_load,
                    hub_step_load=hub_step_load,
                )

            # Order affected shipments by deadline slack ascending (most urgent first)
            ordered_affected = sorted(
                affected_ids,
                key=lambda sid: (
                    float(shp_by_id[sid]["deadline_h"])
                    - (float(shp_by_id[sid]["ready_time_h"]) + float(shp_by_id[sid]["planned_transit_time_h"])),
                    sid,
                ),
            )

            for sid in ordered_affected:
                shp = shp_by_id[sid]
                candidates = _k_candidate_routes(
                    filtered_graph, str(shp["origin_hub"]), str(shp["dest_hub"]), k=k_paths
                )
                chosen: tuple[list[str], list[str], VerificationResult] | None = None
                for h_seq, m_seq in candidates:
                    verif = verify_route(
                        shipment_id=sid,
                        origin_hub=str(shp["origin_hub"]),
                        dest_hub=str(shp["dest_hub"]),
                        ready_time_h=float(shp["ready_time_h"]),
                        deadline_h=float(shp["deadline_h"]),
                        volume_tonnes=float(shp["volume_tonnes"]),
                        path_hubs=h_seq,
                        path_modes=m_seq,
                        lookup=lookup,
                        disruptions=disruptions,
                        config=config,
                        edge_step_load=edge_step_load,
                        hub_step_load=hub_step_load,
                    )
                    if verif.capacity_valid:
                        chosen = (h_seq, m_seq, verif)
                        break

                if chosen is not None:
                    h_seq, m_seq, verif = chosen
                    _commit_route_to_ledger(
                        path_hubs=h_seq,
                        path_modes=m_seq,
                        ready_time_h=float(shp["ready_time_h"]),
                        volume_tonnes=float(shp["volume_tonnes"]),
                        lookup=lookup,
                        config=config,
                        edge_step_load=edge_step_load,
                        hub_step_load=hub_step_load,
                    )
                    route_overrides[sid] = (h_seq, m_seq)
                    verifications[sid] = verif
                else:
                    infeasible_ids.add(sid)

            # T4 verification: assert no rerouted P2 shipment violated V4
            p2_cap_violations = sum(1 for v in verifications.values() if not v.checks["V4"])

    cascade_res = run_cascade_simulation(
        hubs_df=hubs_df,
        corridors_df=corridors_df,
        shipments_df=shipments_df,
        config=config,
        disruptions=disruptions,
        route_overrides=route_overrides,
        infeasible_ids=infeasible_ids,
        baseline_result=baseline_result,
        capacity_multiplier_global=capacity_multiplier_global,
        bpr_alpha=bpr_alpha,
        bpr_beta=bpr_beta,
    )

    cost_summary = evaluate_cost_range(
        hubs_df=hubs_df,
        corridors_df=corridors_df,
        shipments_df=shipments_df,
        cascade_result=cascade_res,
        config=config,
        route_overrides=route_overrides,
        p0_totals_by_tier=p0_totals_by_tier,
    )

    return PolicyRunResult(
        policy=policy,
        affected_shipment_ids=affected_ids,
        route_overrides=route_overrides,
        infeasible_ids=infeasible_ids,
        verifications=verifications,
        cascade_result=cascade_res,
        cost_summary=cost_summary,
        capacity_violations_p2_check=p2_cap_violations,
    )


def compare_policies_on_scenario(
    hubs_df: pd.DataFrame,
    corridors_df: pd.DataFrame,
    shipments_df: pd.DataFrame,
    disruptions: list[Disruption],
    config: dict[str, Any],
    policies: tuple[PolicyName, ...] = ("P0", "P1", "P2"),
    baseline_result: CascadeResult | None = None,
    capacity_multiplier_global: float = 1.0,
    bpr_alpha: float | None = None,
    bpr_beta: float | None = None,
) -> dict[PolicyName, PolicyRunResult]:
    """Evaluate P0, P1, P2 on identical disruptions with net savings anchored against P0."""
    if baseline_result is None:
        baseline_result = run_cascade_simulation(
            hubs_df,
            corridors_df,
            shipments_df,
            config,
            disruptions=[],
            capacity_multiplier_global=capacity_multiplier_global,
            bpr_alpha=bpr_alpha,
            bpr_beta=bpr_beta,
        )

    results: dict[PolicyName, PolicyRunResult] = {}
    p0_res = run_policy(
        policy="P0",
        hubs_df=hubs_df,
        corridors_df=corridors_df,
        shipments_df=shipments_df,
        disruptions=disruptions,
        config=config,
        baseline_result=baseline_result,
        capacity_multiplier_global=capacity_multiplier_global,
        bpr_alpha=bpr_alpha,
        bpr_beta=bpr_beta,
    )
    results["P0"] = p0_res
    p0_totals = p0_res.cost_summary["totals_by_tier"]

    for pol in policies:
        if pol == "P0":
            continue
        results[pol] = run_policy(
            policy=pol,
            hubs_df=hubs_df,
            corridors_df=corridors_df,
            shipments_df=shipments_df,
            disruptions=disruptions,
            config=config,
            baseline_result=baseline_result,
            p0_totals_by_tier=p0_totals,
            capacity_multiplier_global=capacity_multiplier_global,
            bpr_alpha=bpr_alpha,
            bpr_beta=bpr_beta,
        )

    return results
