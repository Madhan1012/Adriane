"""Phase 6c: Controlled Multi-OD Single-Point Cascade Stress-Test Lab.

Constructs a focused, reproducible experiment on the real 111-hub study region:
- Multiple distinct Origin hubs -> Multiple distinct Destination hubs whose planned
  routes converge through a single choke-point corridor/hub (Primary Convoy).
- A second wave of unrelated Background Shipments that NEVER touch the choke point
  but share nearby alternative bypass corridors and transfer hubs.
- Injects a single-point disruption on the choke point and cleanly separates:
    1. Primary Impact (shipments directly touching the disrupted element)
    2. Secondary Cascade / Spillover (unrelated background shipments delayed purely
       through BPR congestion and hub queueing when traffic shifts!)
- Benchmarks P0 (Wait) vs P1 (Greedy / Herding) vs P2 (Capacity-Aware) vs P3 (OR-Tools MILP).
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd

from ariadne.cascade import run_cascade_simulation
from ariadne.disruption import Disruption, make_edge_key
from ariadne.optimizer_p3 import run_policy_p3_ortools
from ariadne.rerouter import compare_policies_on_scenario
from ariadne.shipment_generator import (
    build_mode_expanded_routing_graph,
    calibrate_capacities,
    plan_route_on_expanded_graph,
)


@dataclass
class CascadeLabResult:
    choke_disruption: Disruption
    lab_shipments_df: pd.DataFrame
    comparison_df: pd.DataFrame
    anatomy_summary: dict[str, Any]


def run_multi_od_cascade_lab(
    hubs_df: pd.DataFrame,
    corridors_df: pd.DataFrame,
    shipments_df: pd.DataFrame,
    config: dict[str, Any],
    choke_edge: tuple[str, str, str] | None = None,
    n_primary: int = 24,
    n_secondary: int = 40,
    disruption_start_h: float = 24.0,
    disruption_duration_h: float = 72.0,
    seed: int = 20261201,
) -> CascadeLabResult:
    """Build and run a controlled multi-origin -> multi-destination single-point cascade experiment."""
    rng = np.random.default_rng(seed)

    # 1. Pick choke point (default: busiest maritime corridor from baseline shipments)
    if choke_edge is None:
        edge_hits: dict[tuple[str, str, str], int] = {}
        for row in shipments_df.itertuples(index=False):
            h_seq = json.loads(row.planned_path_hubs)
            m_seq = json.loads(row.planned_path_modes)
            for i, m in enumerate(m_seq):
                if m == "maritime":
                    k = (h_seq[i], h_seq[i + 1], m)
                    edge_hits[k] = edge_hits.get(k, 0) + 1
        choke_edge = max(edge_hits.items(), key=lambda kv: kv[1])[0]

    cu, cv, cm = choke_edge
    choke_disruption = Disruption(
        disruption_id="CASCADE_LAB_SINGLE_POINT",
        target_type="edge",
        target_id=make_edge_key(cu, cv, cm),
        start_time_h=disruption_start_h,
        duration_h=disruption_duration_h,
        capacity_multiplier=0.0,
        mode=cm,
        cause="controlled_cascade_lab",
    )

    # 2. Identify Primary multi-OD pairs (routes passing through choke_edge)
    #    and Secondary multi-OD pairs (routes NOT touching choke_edge, sharing nearby corridors)
    expanded = build_mode_expanded_routing_graph(hubs_df, corridors_df, config, cost_tier="base")
    primary_pool: list[tuple[str, str, dict[str, Any]]] = []
    secondary_pool: list[tuple[str, str, dict[str, Any]]] = []

    seen_od: set[tuple[str, str]] = set()
    for row in shipments_df.itertuples(index=False):
        od = (str(row.origin_hub), str(row.dest_hub))
        if od in seen_od:
            continue
        seen_od.add(od)
        h_seq = json.loads(row.planned_path_hubs)
        m_seq = json.loads(row.planned_path_modes)
        uses_choke = any(
            (h_seq[i] == cu and h_seq[i + 1] == cv and m_seq[i] == cm)
            or (h_seq[i] == cv and h_seq[i + 1] == cu and m_seq[i] == cm)
            for i in range(len(m_seq))
        )
        route = plan_route_on_expanded_graph(expanded, od[0], od[1])
        if route is None or not route["modes"]:
            continue
        if uses_choke:
            primary_pool.append((od[0], od[1], route))
        elif cu in h_seq or cv in h_seq or len(h_seq) >= 3:
            secondary_pool.append((od[0], od[1], route))

    if not primary_pool or not secondary_pool:
        raise ValueError("Insufficient primary or secondary OD pairs around the chosen choke point.")

    hub_iso = hubs_df.set_index("hub_id")["iso3"].to_dict()
    slack_base = float(config["business"]["deadline_slack_fraction"]["base"])

    # 3. Synthesize synchronized multi-OD Primary Convoy + Secondary Background Wave
    lab_rows: list[dict[str, Any]] = []
    primary_ids: set[str] = set()
    secondary_ids: set[str] = set()

    for idx in range(n_primary):
        orig, dest, route = primary_pool[idx % len(primary_pool)]
        sid = f"LAB_PRI_{idx + 1:03d}"
        primary_ids.add(sid)
        # Stagger ready times slightly inside [disruption_start_h - 6, disruption_start_h + 18]
        ready_h = max(0.0, float(disruption_start_h + int(rng.integers(-4, 18))))
        vol = float(rng.uniform(45.0, 95.0))
        val_per_t = float(rng.uniform(2000.0, 6000.0))
        transit_h = float(route["transit_time_h"])
        lh = float(route["linehaul_cost_per_t"]) * vol
        xf = float(route["transfer_cost_per_t"]) * vol
        lab_rows.append(
            {
                "shipment_id": sid,
                "cohort": "primary_choke",
                "origin_hub": orig,
                "dest_hub": dest,
                "origin_iso3": hub_iso.get(orig, "UNKNOWN"),
                "dest_iso3": hub_iso.get(dest, "UNKNOWN"),
                "ready_time_h": round(ready_h, 2),
                "volume_tonnes": round(vol, 2),
                "value_per_tonne_usd": round(val_per_t, 2),
                "shipment_value_usd": round(vol * val_per_t, 2),
                "planned_path_hubs": json.dumps(route["hubs"]),
                "planned_path_modes": json.dumps(route["modes"]),
                "planned_n_hops": len(route["modes"]),
                "planned_n_transfers": int(route["transfer_count"]),
                "planned_length_km": round(float(route["total_length_km"]), 2),
                "planned_transit_time_h": round(transit_h, 4),
                "deadline_h": round(ready_h + transit_h * (1.0 + slack_base), 4),
                "planned_linehaul_cost_usd": round(lh, 2),
                "planned_transfer_cost_usd": round(xf, 2),
                "planned_total_cost_usd": round(lh + xf, 2),
            }
        )

    for idx in range(n_secondary):
        orig, dest, route = secondary_pool[idx % len(secondary_pool)]
        sid = f"LAB_SEC_{idx + 1:03d}"
        secondary_ids.add(sid)
        ready_h = max(0.0, float(disruption_start_h + int(rng.integers(0, 36))))
        vol = float(rng.uniform(40.0, 85.0))
        val_per_t = float(rng.uniform(2000.0, 6000.0))
        transit_h = float(route["transit_time_h"])
        lh = float(route["linehaul_cost_per_t"]) * vol
        xf = float(route["transfer_cost_per_t"]) * vol
        lab_rows.append(
            {
                "shipment_id": sid,
                "cohort": "secondary_background",
                "origin_hub": orig,
                "dest_hub": dest,
                "origin_iso3": hub_iso.get(orig, "UNKNOWN"),
                "dest_iso3": hub_iso.get(dest, "UNKNOWN"),
                "ready_time_h": round(ready_h, 2),
                "volume_tonnes": round(vol, 2),
                "value_per_tonne_usd": round(val_per_t, 2),
                "shipment_value_usd": round(vol * val_per_t, 2),
                "planned_path_hubs": json.dumps(route["hubs"]),
                "planned_path_modes": json.dumps(route["modes"]),
                "planned_n_hops": len(route["modes"]),
                "planned_n_transfers": int(route["transfer_count"]),
                "planned_length_km": round(float(route["total_length_km"]), 2),
                "planned_transit_time_h": round(transit_h, 4),
                "deadline_h": round(ready_h + transit_h * (1.0 + slack_base), 4),
                "planned_linehaul_cost_usd": round(lh, 2),
                "planned_transfer_cost_usd": round(xf, 2),
                "planned_total_cost_usd": round(lh + xf, 2),
            }
        )

    lab_df = pd.DataFrame(lab_rows)

    # Calibrate tight lab capacities so bypass corridors experience real spillover when traffic herds
    cal_hubs, cal_corridors, _ = calibrate_capacities(hubs_df, corridors_df, lab_df, config)
    cal_corridors["capacity_tonnes_per_step"] = (cal_corridors["capacity_tonnes_per_step"] * 0.75).round(2)

    baseline = run_cascade_simulation(cal_hubs, cal_corridors, lab_df, config, disruptions=[])

    # Run P0, P1, P2 and P3 (OR-Tools MILP) on identical controlled lab
    pol_map = compare_policies_on_scenario(
        cal_hubs, cal_corridors, lab_df, [choke_disruption], config, baseline_result=baseline
    )
    p0_totals = pol_map["P0"].cost_summary["totals_by_tier"]
    p3_res, p3_meta = run_policy_p3_ortools(
        cal_hubs, cal_corridors, lab_df, [choke_disruption], config, baseline_result=baseline, p0_totals_by_tier=p0_totals
    )
    all_policies = {"P0": pol_map["P0"], "P1": pol_map["P1"], "P2": pol_map["P2"], "P3": p3_res}

    comp_rows: list[dict[str, Any]] = []
    for pol_name, res in all_policies.items():
        out_df = res.cascade_result.shipment_outcomes_df
        pri_df = out_df[out_df["shipment_id"].isin(primary_ids)]
        sec_df = out_df[out_df["shipment_id"].isin(secondary_ids)]

        pri_delayed = int((pri_df["delay_vs_baseline_h"].fillna(0.0) > 1e-4).sum())
        sec_delayed = int((sec_df["delay_vs_baseline_h"].fillna(0.0) > 1e-4).sum())
        pri_delay_h = float(pri_df["delay_vs_baseline_h"].fillna(0.0).sum())
        sec_delay_h = float(sec_df["delay_vs_baseline_h"].fillna(0.0).sum())

        m = res.cascade_result.metrics
        tots = res.cost_summary["totals_by_tier"]
        sav = res.cost_summary["net_saving_vs_p0"]
        comp_rows.append(
            {
                "policy": pol_name,
                "primary_delayed": pri_delayed,
                "primary_delay_h": round(pri_delay_h, 2),
                "secondary_spillover_delayed": sec_delayed,
                "secondary_spillover_delay_h": round(sec_delay_h, 2),
                "total_delay_h": round(float(m["total_delay_hours"]), 2),
                "late_shipments": int(m["late_shipments"]),
                "infeasible": int(m["infeasible_count"]),
                "overloaded_secondary_edges": int(m["overloaded_secondary_edges"]),
                "cost_base_usd": round(float(tots["base"]["total"]), 2),
                "saving_vs_p0_base_usd": round(float(sav.get("base", 0.0)), 2),
                "cap_violations": int(res.capacity_violations_p2_check),
            }
        )

    anatomy = {
        "choke_point": choke_disruption.target_id,
        "distinct_primary_origins": int(lab_df.loc[lab_df["cohort"] == "primary_choke", "origin_hub"].nunique()),
        "distinct_primary_destinations": int(lab_df.loc[lab_df["cohort"] == "primary_choke", "dest_hub"].nunique()),
        "n_primary_shipments": int(n_primary),
        "n_secondary_background_shipments": int(n_secondary),
        "p3_solver_meta": p3_meta,
    }

    return CascadeLabResult(
        choke_disruption=choke_disruption,
        lab_shipments_df=lab_df,
        comparison_df=pd.DataFrame(comp_rows),
        anatomy_summary=anatomy,
    )
