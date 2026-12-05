"""Phase 3b: Config-Driven Itemised Cost Engine (Low / Base / High).

Per-shipment cost decomposition (SPEC Section 6.6):
    total             = linehaul + transfer_handling + delay_holding + expedite_premium + sla_penalty
    linehaul          = sum over edges ( length_km * rate[mode, tier] * volume )
    transfer_handling = sum over transfers ( fee[hub, mode_pair, tier] * volume )
    delay_holding     = delay_days * holding_rate[tier] * shipment_value
    expedite_premium  = premium[mode_upgrade, tier] * volume   (only if a faster mode is chosen)
    sla_penalty       = max(0, lateness_days) * penalty_rate[tier] * shipment_value
"""

from __future__ import annotations

import json
from typing import Any

import numpy as np
import pandas as pd

from ariadne.cascade import CascadeResult
from ariadne.shipment_generator import get_transfer_time_and_fee

MODE_SPEED_RANK = {
    "iww": 1,
    "maritime": 2,
    "rail": 3,
    "road": 4,
    "air": 5,
}


def _expedite_premium_for_route(
    planned_modes: list[str],
    actual_modes: list[str],
    volume_tonnes: float,
    config: dict[str, Any],
    tier: str,
) -> float:
    if not planned_modes or not actual_modes:
        return 0.0
    planned_max = max(MODE_SPEED_RANK.get(m, 0) for m in planned_modes)
    actual_max = max(MODE_SPEED_RANK.get(m, 0) for m in actual_modes)
    if actual_max <= planned_max:
        return 0.0

    prem_cfg = config["transfers"]["expedite_premium_usd_per_tonne"]
    if actual_max == MODE_SPEED_RANK["air"] and planned_max < MODE_SPEED_RANK["air"]:
        rate = float(prem_cfg["to_air"][tier])
    elif actual_max >= MODE_SPEED_RANK["road"] and planned_max < MODE_SPEED_RANK["road"]:
        rate = float(prem_cfg["to_road_from_rail_or_water"][tier])
    else:
        rate = 0.0
    return rate * volume_tonnes


def compute_policy_costs(
    hubs_df: pd.DataFrame,
    corridors_df: pd.DataFrame,
    shipments_df: pd.DataFrame,
    cascade_result: CascadeResult,
    config: dict[str, Any],
    route_overrides: dict[str, tuple[list[str], list[str]]] | None = None,
    tier: str = "base",
) -> tuple[pd.DataFrame, dict[str, float]]:
    """Compute itemised per-shipment and total costs for a given parameter tier ('low'/'base'/'high')."""
    route_overrides = route_overrides or {}
    hub_lookup = hubs_df.set_index("hub_id").to_dict(orient="index")
    cost_col = f"cost_rate_{tier}"

    corr_lookup: dict[tuple[str, str, str], tuple[float, float]] = {}
    for row in corridors_df.itertuples(index=False):
        corr_lookup[(str(row.from_hub), str(row.to_hub), str(row.mode))] = (
            float(row.length_km),
            float(getattr(row, cost_col)),
        )

    holding_rate = float(config["business"]["holding_rate_per_day_of_value"][tier])
    sla_rate = float(config["business"]["sla_penalty_rate_per_late_day_of_value"][tier])
    horizon_h = float(config["simulation"]["horizon_days"]) * 24.0

    outcomes_by_id = cascade_result.shipment_outcomes_df.set_index("shipment_id").to_dict(orient="index")

    rows: list[dict[str, Any]] = []
    for shp in shipments_df.itertuples(index=False):
        sid = str(shp.shipment_id)
        vol = float(shp.volume_tonnes)
        val = float(shp.shipment_value_usd)
        planned_hubs = json.loads(shp.planned_path_hubs)
        planned_modes = json.loads(shp.planned_path_modes)

        out = outcomes_by_id[sid]
        status = str(out["status"])

        if sid in route_overrides:
            actual_hubs, actual_modes = route_overrides[sid]
        else:
            actual_hubs, actual_modes = planned_hubs, planned_modes

        if status == "infeasible":
            # Infeasible shipments incur no linehaul/transfer/expedite, but incur horizon-level holding & SLA penalty
            linehaul = 0.0
            transfer_handling = 0.0
            expedite_premium = 0.0
            max_lateness_days = max(0.0, (horizon_h - float(shp.deadline_h)) / 24.0)
            delay_days = max(0.0, (horizon_h - float(shp.ready_time_h)) / 24.0)
            delay_holding = delay_days * holding_rate * val
            sla_penalty = max_lateness_days * sla_rate * val
        else:
            linehaul = 0.0
            transfer_handling = 0.0
            for idx, m in enumerate(actual_modes):
                u, v = actual_hubs[idx], actual_hubs[idx + 1]
                length_km, rate = corr_lookup.get((u, v, m), (0.0, 0.0))
                linehaul += length_km * rate * vol
                if idx > 0 and actual_modes[idx - 1] != m:
                    _, fee_per_t = get_transfer_time_and_fee(
                        hub_lookup.get(u, {}), actual_modes[idx - 1], m, config, cost_tier=tier
                    )
                    transfer_handling += fee_per_t * vol

            expedite_premium = _expedite_premium_for_route(planned_modes, actual_modes, vol, config, tier)

            delay_h = float(out["delay_vs_baseline_h"]) if np.isfinite(out["delay_vs_baseline_h"]) else 0.0
            lateness_h = float(out["lateness_h"]) if np.isfinite(out["lateness_h"]) else 0.0
            delay_holding = max(0.0, delay_h / 24.0) * holding_rate * val
            sla_penalty = max(0.0, lateness_h / 24.0) * sla_rate * val

        # Round components first, then sum so V6 holds identically
        lh_r = round(linehaul, 2)
        xf_r = round(transfer_handling, 2)
        dh_r = round(delay_holding, 2)
        ex_r = round(expedite_premium, 2)
        sl_r = round(sla_penalty, 2)
        tot_r = round(lh_r + xf_r + dh_r + ex_r + sl_r, 2)

        rows.append(
            {
                "shipment_id": sid,
                "status": status,
                "linehaul": lh_r,
                "transfer_handling": xf_r,
                "delay_holding": dh_r,
                "expedite_premium": ex_r,
                "sla_penalty": sl_r,
                "total": tot_r,
            }
        )

    cost_df = pd.DataFrame(rows)
    totals = {
        "linehaul": round(float(cost_df["linehaul"].sum()), 2),
        "transfer_handling": round(float(cost_df["transfer_handling"].sum()), 2),
        "delay_holding": round(float(cost_df["delay_holding"].sum()), 2),
        "expedite_premium": round(float(cost_df["expedite_premium"].sum()), 2),
        "sla_penalty": round(float(cost_df["sla_penalty"].sum()), 2),
    }
    totals["total"] = round(
        totals["linehaul"]
        + totals["transfer_handling"]
        + totals["delay_holding"]
        + totals["expedite_premium"]
        + totals["sla_penalty"],
        2,
    )
    return cost_df, totals


def evaluate_cost_range(
    hubs_df: pd.DataFrame,
    corridors_df: pd.DataFrame,
    shipments_df: pd.DataFrame,
    cascade_result: CascadeResult,
    config: dict[str, Any],
    route_overrides: dict[str, tuple[list[str], list[str]]] | None = None,
    p0_totals_by_tier: dict[str, dict[str, float]] | None = None,
) -> dict[str, Any]:
    """Compute low / base / high itemised cost breakdown and net savings vs. P0."""
    totals_by_tier: dict[str, dict[str, float]] = {}
    base_cost_df: pd.DataFrame | None = None
    for tier in ("low", "base", "high"):
        cdf, tots = compute_policy_costs(
            hubs_df=hubs_df,
            corridors_df=corridors_df,
            shipments_df=shipments_df,
            cascade_result=cascade_result,
            config=config,
            route_overrides=route_overrides,
            tier=tier,
        )
        totals_by_tier[tier] = tots
        if tier == "base":
            base_cost_df = cdf

    net_saving_vs_p0: dict[str, float] = {}
    if p0_totals_by_tier is not None:
        for tier in ("low", "base", "high"):
            net_saving_vs_p0[tier] = round(
                float(p0_totals_by_tier[tier]["total"]) - float(totals_by_tier[tier]["total"]),
                2,
            )

    return {
        "totals_by_tier": totals_by_tier,
        "net_saving_vs_p0": net_saving_vs_p0,
        "base_cost_df": base_cost_df,
    }
