"""Phase 3a: Automated Route & Cost Verifier (Checks V1-V6).

Every proposed reroute is verified against:
- V1: Avoids disrupted elements (closures) during their active windows.
- V2: Connected end-to-end from origin_hub to dest_hub over existing corridors.
- V3: Every mode change occurs at a hub that genuinely supports both modes.
- V4: No edge or transfer hub exceeds effective capacity at the time steps used.
- V5: Arrival is within deadline, or the exact shortfall (hours) is reported.
- V6: Itemised cost components sum to the reported total (within rounding tolerance).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd

from ariadne.disruption import Disruption, parse_edge_key
from ariadne.shipment_generator import get_transfer_time_and_fee


@dataclass
class VerificationResult:
    shipment_id: str
    checks: dict[str, bool]
    violations: list[str] = field(default_factory=list)
    estimated_arrival_h: float = float("nan")
    deadline_shortfall_h: float = 0.0

    @property
    def structurally_valid(self) -> bool:
        """True iff V1, V2, and V3 all pass (valid disruption-avoiding multimodal path)."""
        return bool(self.checks.get("V1", False) and self.checks.get("V2", False) and self.checks.get("V3", False))

    @property
    def capacity_valid(self) -> bool:
        """True iff V1, V2, V3, and V4 all pass (capacity-safe route required by P2/P3)."""
        return self.structurally_valid and bool(self.checks.get("V4", False))


def build_network_lookup(
    hubs_df: pd.DataFrame,
    corridors_df: pd.DataFrame,
    capacity_multiplier_global: float = 1.0,
) -> dict[str, Any]:
    """Pre-index corridor times, capacities, lengths, and hub supported modes for fast verification."""
    corr_info: dict[tuple[str, str, str], dict[str, float]] = {}
    supported_modes: dict[str, set[str]] = {str(h): set() for h in hubs_df["hub_id"]}

    for row in corridors_df.itertuples(index=False):
        u, v, m = str(row.from_hub), str(row.to_hub), str(row.mode)
        corr_info[(u, v, m)] = {
            "length_km": float(row.length_km),
            "free_flow_time_h": float(row.free_flow_time_h),
            "capacity": float(getattr(row, "capacity_tonnes_per_step", 200.0)) * capacity_multiplier_global,
            "cost_rate_low": float(row.cost_rate_low),
            "cost_rate_base": float(row.cost_rate_base),
            "cost_rate_high": float(row.cost_rate_high),
        }
        supported_modes.setdefault(u, set()).add(m)
        supported_modes.setdefault(v, set()).add(m)

    hub_lookup = hubs_df.set_index("hub_id").to_dict(orient="index")
    hub_cap = {
        str(row.hub_id): float(getattr(row, "transfer_capacity_tonnes_per_step", 150.0)) * capacity_multiplier_global
        for row in hubs_df.itertuples(index=False)
    }

    return {
        "corr_info": corr_info,
        "supported_modes": supported_modes,
        "hub_lookup": hub_lookup,
        "hub_cap": hub_cap,
    }


def _disruption_multiplier_for_node(disruptions: list[Disruption], hub_id: str, t_start: float, t_end: float) -> float:
    worst = 1.0
    for d in disruptions:
        if d.target_type != "node" or d.target_id != hub_id:
            continue
        # Overlap check: [t_start, t_end) overlaps [d.start_time_h, d.end_time_h)
        if t_start < d.end_time_h and t_end > d.start_time_h:
            worst = min(worst, float(d.capacity_multiplier))
    return worst


def _disruption_multiplier_for_edge(
    disruptions: list[Disruption],
    u: str,
    v: str,
    mode: str,
    t_start: float,
    t_end: float,
) -> float:
    worst = 1.0
    for d in disruptions:
        if d.target_type != "edge":
            continue
        du, dv, dm = parse_edge_key(d.target_id)
        matches = (du == u and dv == v and dm == mode) or (
            d.bidirectional and du == v and dv == u and dm == mode
        )
        if not matches:
            continue
        if t_start < d.end_time_h and t_end > d.start_time_h:
            worst = min(worst, float(d.capacity_multiplier))
    return worst


def verify_route(
    shipment_id: str,
    origin_hub: str,
    dest_hub: str,
    ready_time_h: float,
    deadline_h: float,
    volume_tonnes: float,
    path_hubs: list[str],
    path_modes: list[str],
    lookup: dict[str, Any],
    disruptions: list[Disruption],
    config: dict[str, Any],
    edge_step_load: dict[tuple[str, str, str], dict[int, float]] | None = None,
    hub_step_load: dict[str, dict[int, float]] | None = None,
    cost_breakdown: dict[str, float] | None = None,
) -> VerificationResult:
    """Run automated verification checks V1-V6 on a proposed route."""
    violations: list[str] = []
    step_h = float(config["simulation"]["step_hours"])
    corr_info = lookup["corr_info"]
    supported_modes = lookup["supported_modes"]
    hub_lookup = lookup["hub_lookup"]
    hub_cap = lookup["hub_cap"]

    # --- V2: Connected end-to-end over existing corridors ---
    v2_ok = True
    if not path_hubs or not path_modes or len(path_hubs) != len(path_modes) + 1:
        v2_ok = False
        violations.append("V2: Invalid hub/mode sequence lengths.")
    else:
        if path_hubs[0] != origin_hub or path_hubs[-1] != dest_hub:
            v2_ok = False
            violations.append(
                f"V2: Endpoints mismatch (expected {origin_hub}->{dest_hub}, got {path_hubs[0]}->{path_hubs[-1]})."
            )
        for i, m in enumerate(path_modes):
            ekey = (path_hubs[i], path_hubs[i + 1], m)
            if ekey not in corr_info:
                v2_ok = False
                violations.append(f"V2: Non-existent corridor {ekey}.")
                break

    # --- V3: Every mode change occurs at a valid transfer hub ---
    v3_ok = True
    if v2_ok:
        for i in range(1, len(path_modes)):
            if path_modes[i] != path_modes[i - 1]:
                u = path_hubs[i]
                modes_u = supported_modes.get(u, set())
                if path_modes[i - 1] not in modes_u or path_modes[i] not in modes_u:
                    v3_ok = False
                    violations.append(
                        f"V3: Invalid mode transfer {path_modes[i - 1]}->{path_modes[i]} at hub {u}."
                    )
                    break
    else:
        v3_ok = False

    # --- V1 (Disruption avoidance), V4 (Capacity), V5 (Deadline) ---
    v1_ok = True
    v4_ok = True
    v5_ok = False
    est_arrival_h = float("nan")
    shortfall_h = 0.0

    if v2_ok:
        t_curr = float(ready_time_h)
        prev_mode: str | None = None
        for i, m in enumerate(path_modes):
            u, v = path_hubs[i], path_hubs[i + 1]
            ekey = (u, v, m)
            info = corr_info[ekey]

            # Transfer at hub u if switching modes
            if prev_mode is not None and prev_mode != m:
                t_xfer, _ = get_transfer_time_and_fee(hub_lookup.get(u, {}), prev_mode, m, config)
                t_xfer_end = t_curr + max(t_xfer, 1e-6)
                n_mult = _disruption_multiplier_for_node(disruptions, u, t_curr, t_xfer_end)
                if n_mult <= 0.0:
                    v1_ok = False
                    violations.append(f"V1: Transfer at closed hub {u} during [{t_curr:.1f}, {t_xfer_end:.1f}].")
                if hub_step_load is not None:
                    eff_hcap = hub_cap.get(u, 150.0) * n_mult
                    s0 = int(t_curr // step_h)
                    s1 = max(s0 + 1, int(np.ceil(t_xfer_end / step_h)))
                    h_map = hub_step_load.get(u, {})
                    for s in range(s0, s1):
                        if h_map.get(s, 0.0) + volume_tonnes > eff_hcap + 1e-6:
                            v4_ok = False
                            violations.append(f"V4: Hub {u} transfer capacity exceeded at step {s}.")
                            break
                t_curr += t_xfer

            # Corridor traversal (u -> v via mode m)
            dt = float(info["free_flow_time_h"])
            t_leg_end = t_curr + max(dt, 1e-6)
            e_mult = _disruption_multiplier_for_edge(disruptions, u, v, m, t_curr, t_leg_end)
            u_mult = _disruption_multiplier_for_node(disruptions, u, t_curr, t_leg_end)
            v_mult = _disruption_multiplier_for_node(disruptions, v, t_curr, t_leg_end)
            eff_mult = min(e_mult, u_mult, v_mult)

            if eff_mult <= 0.0:
                v1_ok = False
                violations.append(f"V1: Corridor {ekey} blocked during [{t_curr:.1f}, {t_leg_end:.1f}].")

            if edge_step_load is not None:
                eff_cap = float(info["capacity"]) * eff_mult
                s0 = int(t_curr // step_h)
                s1 = max(s0 + 1, int(np.ceil(t_leg_end / step_h)))
                e_map = edge_step_load.get(ekey, {})
                for s in range(s0, s1):
                    if e_map.get(s, 0.0) + volume_tonnes > eff_cap + 1e-6:
                        v4_ok = False
                        violations.append(f"V4: Corridor {ekey} capacity exceeded at step {s}.")
                        break

            t_curr += dt
            prev_mode = m

        est_arrival_h = t_curr
        shortfall_h = max(0.0, est_arrival_h - float(deadline_h))
        v5_ok = shortfall_h <= 1e-6
        if not v5_ok:
            violations.append(f"V5: Estimated arrival exceeds deadline by {shortfall_h:.2f} h.")
    else:
        v1_ok = False
        v4_ok = False

    # --- V6: Cost components sum to reported total ---
    v6_ok = True
    if cost_breakdown is not None:
        v6_ok, v6_msg = verify_cost_breakdown(cost_breakdown)
        if not v6_ok and v6_msg:
            violations.append(v6_msg)

    return VerificationResult(
        shipment_id=shipment_id,
        checks={
            "V1": v1_ok,
            "V2": v2_ok,
            "V3": v3_ok,
            "V4": v4_ok,
            "V5": v5_ok,
            "V6": v6_ok,
        },
        violations=violations,
        estimated_arrival_h=round(est_arrival_h, 4) if np.isfinite(est_arrival_h) else float("nan"),
        deadline_shortfall_h=round(shortfall_h, 4),
    )


def verify_cost_breakdown(cost_breakdown: dict[str, float], tol: float = 0.02) -> tuple[bool, str]:
    """Check V6: all 5 cost components are non-negative and sum to `total`."""
    keys = ("linehaul", "transfer_handling", "delay_holding", "expedite_premium", "sla_penalty")
    for k in (*keys, "total"):
        if k not in cost_breakdown:
            return False, f"V6: Missing cost key '{k}'."
        if float(cost_breakdown[k]) < -1e-9:
            return False, f"V6: Negative cost component '{k}' = {cost_breakdown[k]}."
    comp_sum = sum(float(cost_breakdown[k]) for k in keys)
    total = float(cost_breakdown["total"])
    if abs(comp_sum - total) > tol:
        return False, f"V6: Cost components sum to {comp_sum:.4f}, but reported total is {total:.4f}."
    return True, ""
