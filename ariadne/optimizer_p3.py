"""Phase 6a: Policy P3 — Global Capacity-Constrained Optimiser (Google OR-Tools MILP).

Unlike sequential P2 (which routes affected shipments one-by-one in deadline-slack order),
P3 solves a Mixed-Integer Linear Program (MILP) simultaneously across all affected shipments
over their top-k disruption-avoiding candidate paths, subject to strict time-indexed
corridor and hub transfer capacity constraints (T4 / V4).

Serves as the theoretical quality ceiling to benchmark how close fast sequential P2
gets to global optimality.
"""

from __future__ import annotations

import json
import time
from typing import Any

import numpy as np
import pandas as pd
from ortools.linear_solver import pywraplp

from ariadne.cascade import CascadeResult, run_cascade_simulation
from ariadne.cost_engine import _expedite_premium_for_route, evaluate_cost_range
from ariadne.disruption import Disruption
from ariadne.rerouter import (
    PolicyRunResult,
    _build_disruption_filtered_expanded_graph,
    _commit_route_to_ledger,
    _k_candidate_routes,
    identify_affected_shipments,
)
from ariadne.shipment_generator import get_transfer_time_and_fee
from ariadne.verifier import VerificationResult, build_network_lookup, verify_route


def _route_step_footprints(
    path_hubs: list[str],
    path_modes: list[str],
    ready_time_h: float,
    lookup: dict[str, Any],
    config: dict[str, Any],
) -> tuple[list[tuple[tuple[str, str, str], int]], list[tuple[str, int]], float, float, float]:
    """Return (edge_steps, hub_steps, est_arrival_h, linehaul_per_t, transfer_per_t) for a candidate path."""
    step_h = float(config["simulation"]["step_hours"])
    corr_info = lookup["corr_info"]
    hub_lookup = lookup["hub_lookup"]

    edge_steps: list[tuple[tuple[str, str, str], int]] = []
    hub_steps: list[tuple[str, int]] = []
    t_curr = float(ready_time_h)
    linehaul_per_t = 0.0
    transfer_per_t = 0.0
    prev_mode: str | None = None

    for i, m in enumerate(path_modes):
        u, v = path_hubs[i], path_hubs[i + 1]
        ekey = (u, v, m)
        info = corr_info[ekey]

        if prev_mode is not None and prev_mode != m:
            t_xfer, fee_per_t = get_transfer_time_and_fee(hub_lookup.get(u, {}), prev_mode, m, config, cost_tier="base")
            t_xfer_end = t_curr + max(t_xfer, 1e-6)
            s0 = int(t_curr // step_h)
            s1 = max(s0 + 1, int(np.ceil(t_xfer_end / step_h)))
            for s in range(s0, s1):
                hub_steps.append((u, s))
            t_curr += t_xfer
            transfer_per_t += fee_per_t

        dt = float(info["free_flow_time_h"])
        t_leg_end = t_curr + max(dt, 1e-6)
        s0 = int(t_curr // step_h)
        s1 = max(s0 + 1, int(np.ceil(t_leg_end / step_h)))
        for s in range(s0, s1):
            edge_steps.append((ekey, s))
        t_curr += dt
        linehaul_per_t += float(info["length_km"]) * float(info["cost_rate_base"])
        prev_mode = m

    return edge_steps, hub_steps, t_curr, linehaul_per_t, transfer_per_t


def run_policy_p3_ortools(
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
    time_limit_seconds: float = 15.0,
) -> tuple[PolicyRunResult, dict[str, Any]]:
    """Solve global multi-shipment rerouting via OR-Tools MILP (Policy P3)."""
    t0 = time.perf_counter()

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
    solver_meta: dict[str, Any] = {
        "solver": "OR-Tools CBC/SCIP MILP",
        "status": "TRIVIAL_NO_AFFECTED",
        "affected_count": len(affected_ids),
        "solve_time_s": 0.0,
    }

    if affected_ids:
        # 1. Fixed baseline ledger from all UNAFFECTED shipments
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

        # 2. Build candidate pools (top-k structurally valid V1-V3 paths per affected shipment)
        filtered_graph = _build_disruption_filtered_expanded_graph(hubs_df, corridors_df, disruptions, config)
        k_paths = int(config["simulation"].get("k_shortest_paths", 5))
        shp_by_id = shipments_df.set_index("shipment_id").to_dict(orient="index")

        holding_rate = float(config["business"]["holding_rate_per_day_of_value"]["base"])
        sla_rate = float(config["business"]["sla_penalty_rate_per_late_day_of_value"]["base"])
        horizon_h = float(config["simulation"]["horizon_days"]) * 24.0
        base_arrivals = baseline_result.shipment_outcomes_df.set_index("shipment_id")["arrival_time_h"].to_dict()

        solver = pywraplp.Solver.CreateSolver("CBC")
        if solver is None:
            solver = pywraplp.Solver.CreateSolver("SCIP")
        if solver is None:
            raise RuntimeError("OR-Tools MILP solver (CBC/SCIP) is unavailable.")
        solver.SetTimeLimit(int(time_limit_seconds * 1000))

        x_vars: dict[tuple[str, int], Any] = {}
        y_vars: dict[str, Any] = {}
        cand_store: dict[tuple[str, int], tuple[list[str], list[str]]] = {}
        edge_terms: dict[tuple[tuple[str, str, str], int], list[tuple[Any, float]]] = {}
        hub_terms: dict[tuple[str, int], list[tuple[Any, float]]] = {}
        objective = solver.Objective()
        objective.SetMinimization()

        for sid in affected_ids:
            shp = shp_by_id[sid]
            vol = float(shp["volume_tonnes"])
            val = float(shp["shipment_value_usd"])
            ready_h = float(shp["ready_time_h"])
            deadline_h = float(shp["deadline_h"])
            planned_modes = json.loads(shp["planned_path_modes"])
            base_arr = float(base_arrivals.get(sid, ready_h + float(shp["planned_transit_time_h"])))

            raw_cands = _k_candidate_routes(
                filtered_graph, str(shp["origin_hub"]), str(shp["dest_hub"]), k=k_paths
            )
            valid_cands: list[tuple[list[str], list[str]]] = []
            for h_seq, m_seq in raw_cands:
                verif_struct = verify_route(
                    shipment_id=sid,
                    origin_hub=str(shp["origin_hub"]),
                    dest_hub=str(shp["dest_hub"]),
                    ready_time_h=ready_h,
                    deadline_h=deadline_h,
                    volume_tonnes=vol,
                    path_hubs=h_seq,
                    path_modes=m_seq,
                    lookup=lookup,
                    disruptions=disruptions,
                    config=config,
                )
                if verif_struct.structurally_valid:
                    valid_cands.append((h_seq, m_seq))

            y_s = solver.BoolVar(f"inf_{sid}")
            y_vars[sid] = y_s
            inf_delay_days = max(0.0, (horizon_h - ready_h) / 24.0)
            inf_late_days = max(0.0, (horizon_h - deadline_h) / 24.0)
            inf_cost = (inf_delay_days * holding_rate + inf_late_days * sla_rate) * val + 1e4
            objective.SetCoefficient(y_s, inf_cost)

            assign_ct = solver.Constraint(1.0, 1.0, f"assign_{sid}")
            assign_ct.SetCoefficient(y_s, 1.0)

            for c_idx, (h_seq, m_seq) in enumerate(valid_cands):
                e_steps, h_steps, est_arr, lh_t, xf_t = _route_step_footprints(
                    h_seq, m_seq, ready_h, lookup, config
                )
                exp_cost = _expedite_premium_for_route(planned_modes, m_seq, vol, config, tier="base")
                est_delay_h = max(0.0, est_arr - base_arr)
                est_late_h = max(0.0, est_arr - deadline_h)
                route_cost = (
                    (lh_t + xf_t) * vol
                    + exp_cost
                    + (est_delay_h / 24.0) * holding_rate * val
                    + (est_late_h / 24.0) * sla_rate * val
                )

                x_sc = solver.BoolVar(f"x_{sid}_{c_idx}")
                x_vars[(sid, c_idx)] = x_sc
                cand_store[(sid, c_idx)] = (h_seq, m_seq)
                objective.SetCoefficient(x_sc, route_cost)
                assign_ct.SetCoefficient(x_sc, 1.0)

                for ekey, step in set(e_steps):
                    edge_terms.setdefault((ekey, step), []).append((x_sc, vol))
                for hid, step in set(h_steps):
                    hub_terms.setdefault((hid, step), []).append((x_sc, vol))

        # 3. Add time-indexed corridor & hub capacity constraints (strict T4 compliance)
        corr_info = lookup["corr_info"]
        hub_cap = lookup["hub_cap"]

        for (ekey, step), terms in edge_terms.items():
            nom_cap = float(corr_info[ekey]["capacity"])
            used = float(edge_step_load.get(ekey, {}).get(step, 0.0))
            rem = max(0.0, nom_cap - used)
            ct = solver.Constraint(-solver.infinity(), rem, f"ecap_{ekey}_{step}")
            for var, vol in terms:
                ct.SetCoefficient(var, vol)

        for (hid, step), terms in hub_terms.items():
            nom_hcap = float(hub_cap.get(hid, 150.0))
            used = float(hub_step_load.get(hid, {}).get(step, 0.0))
            rem = max(0.0, nom_hcap - used)
            ct = solver.Constraint(-solver.infinity(), rem, f"hcap_{hid}_{step}")
            for var, vol in terms:
                ct.SetCoefficient(var, vol)

        status_code = solver.Solve()
        status_map = {
            pywraplp.Solver.OPTIMAL: "OPTIMAL",
            pywraplp.Solver.FEASIBLE: "FEASIBLE",
            pywraplp.Solver.INFEASIBLE: "INFEASIBLE",
            pywraplp.Solver.NOT_SOLVED: "NOT_SOLVED",
        }
        solver_meta["status"] = status_map.get(status_code, f"CODE_{status_code}")
        solver_meta["num_variables"] = int(solver.NumVariables())
        solver_meta["num_constraints"] = int(solver.NumConstraints())

        # Extract solution and independently verify every chosen route against V1-V4
        for sid in affected_ids:
            shp = shp_by_id[sid]
            chosen_pair: tuple[list[str], list[str]] | None = None
            for (s_key, c_idx), var in x_vars.items():
                if s_key == sid and var.solution_value() > 0.5:
                    chosen_pair = cand_store[(s_key, c_idx)]
                    break

            if chosen_pair is not None:
                h_seq, m_seq = chosen_pair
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

    p3_cap_violations = sum(1 for v in verifications.values() if not v.checks["V4"])
    solver_meta["solve_time_s"] = round(time.perf_counter() - t0, 4)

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

    result = PolicyRunResult(
        policy="P3",  # type: ignore[arg-type]
        affected_shipment_ids=affected_ids,
        route_overrides=route_overrides,
        infeasible_ids=infeasible_ids,
        verifications=verifications,
        cascade_result=cascade_res,
        cost_summary=cost_summary,
        capacity_violations_p2_check=p3_cap_violations,
    )
    return result, solver_meta
