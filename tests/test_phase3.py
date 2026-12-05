"""Phase 3 Acceptance & Unit Tests: T4 (No P2 Capacity Violations), T6 (Cost Sums), T7 (Mutation Tests V1-V6)."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from ariadne.cascade import run_cascade_simulation
from ariadne.config import find_project_root, load_config
from ariadne.cost_engine import compute_policy_costs
from ariadne.disruption import Disruption, build_scripted_scenarios, make_edge_key
from ariadne.rerouter import compare_policies_on_scenario
from ariadne.sensitivity import run_sensitivity_sweep
from ariadne.shipment_generator import generate_synthetic_shipments
from ariadne.verifier import build_network_lookup, verify_cost_breakdown, verify_route


def _toy_herding_network():
    """4-hub diamond network with a main road corridor and two parallel alternatives (tight road + rail)."""
    cfg = load_config()
    hubs = pd.DataFrame(
        [
            {"hub_id": "A", "name": "Hub A", "iso3": "MAR", "hub_type": "seaport", "lon": -7.6, "lat": 33.6, "weight": 800.0, "sea_transfer_time_h": 12.0},
            {"hub_id": "B", "name": "Hub B", "iso3": "DZA", "hub_type": "seaport", "lon": 3.05, "lat": 36.75, "weight": 600.0, "sea_transfer_time_h": 12.0},
            {"hub_id": "C", "name": "Hub C", "iso3": "TUN", "hub_type": "airport", "lon": 10.22, "lat": 36.85, "weight": 500_000.0, "sea_transfer_time_h": np.nan},
            {"hub_id": "D", "name": "Hub D", "iso3": "LBY", "hub_type": "seaport", "lon": 13.19, "lat": 32.89, "weight": 700.0, "sea_transfer_time_h": 12.0},
        ]
    )
    corridors = pd.DataFrame(
        [
            # Primary fast path A -> B -> D (road)
            ("A", "B", "road", 300.0, 60.0, 5.0, 0.08, 0.13, 0.18),
            ("B", "A", "road", 300.0, 60.0, 5.0, 0.08, 0.13, 0.18),
            ("B", "D", "road", 300.0, 60.0, 5.0, 0.08, 0.13, 0.18),
            ("D", "B", "road", 300.0, 60.0, 5.0, 0.08, 0.13, 0.18),
            # Alternative 1: A -> C -> D (road)
            ("A", "C", "road", 450.0, 55.0, 8.2, 0.08, 0.13, 0.18),
            ("C", "A", "road", 450.0, 55.0, 8.2, 0.08, 0.13, 0.18),
            ("C", "D", "road", 450.0, 55.0, 8.2, 0.08, 0.13, 0.18),
            ("D", "C", "road", 450.0, 55.0, 8.2, 0.08, 0.13, 0.18),
            # Alternative 2: A -> D direct (maritime, slower but high capacity)
            ("A", "D", "maritime", 700.0, 28.0, 25.0, 0.01, 0.02, 0.03),
            ("D", "A", "maritime", 700.0, 28.0, 25.0, 0.01, 0.02, 0.03),
        ],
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
        ],
    )
    gen = generate_synthetic_shipments(hubs, corridors, cfg, seed=20261201, num_shipments=60)
    return cfg, gen.hubs_df, gen.corridors_df, gen.shipments_df


def test_t4_no_capacity_violation_after_p2() -> None:
    """T4: Every route assigned by P2 passes V1, V2, V3, AND V4 (zero capacity violations)."""
    cfg, hubs, corridors, shipments = _toy_herding_network()
    # Tighten alternative road capacity to stress-test P2's capacity-aware ledger
    tight_corridors = corridors.copy()
    mask_alt = (tight_corridors["from_hub"].isin(["A", "C"])) & (tight_corridors["to_hub"].isin(["C", "D"]))
    tight_corridors.loc[mask_alt, "capacity_tonnes_per_step"] = 40.0

    disruption = [
        Disruption("D_AB_OUT", "edge", make_edge_key("A", "B", "road"), start_time_h=24.0, duration_h=72.0, capacity_multiplier=0.0)
    ]
    results = compare_policies_on_scenario(hubs, tight_corridors, shipments, disruption, cfg)
    p2 = results["P2"]

    assert p2.capacity_violations_p2_check == 0
    for verif in p2.verifications.values():
        assert verif.checks["V1"] is True
        assert verif.checks["V2"] is True
        assert verif.checks["V3"] is True
        assert verif.checks["V4"] is True
    assert p2.cascade_result.metrics["conservation_ok"] is True


def test_t6_cost_components_sum_to_totals() -> None:
    """T6: Itemised cost components sum identically to reported totals across low / base / high."""
    cfg, hubs, corridors, shipments = _toy_herding_network()
    disruption = [
        Disruption("D_AB_OUT", "edge", make_edge_key("A", "B", "road"), start_time_h=24.0, duration_h=48.0, capacity_multiplier=0.0)
    ]
    results = compare_policies_on_scenario(hubs, corridors, shipments, disruption, cfg)

    for pol_name, res in results.items():
        for tier in ("low", "base", "high"):
            cdf, tots = compute_policy_costs(
                hubs, corridors, shipments, res.cascade_result, cfg, route_overrides=res.route_overrides, tier=tier
            )
            ok_tot, msg_tot = verify_cost_breakdown(tots)
            assert ok_tot, f"{pol_name}/{tier}: {msg_tot}"
            for row in cdf.to_dict(orient="records"):
                ok_row, msg_row = verify_cost_breakdown(row)
                assert ok_row, f"{pol_name}/{tier}/{row['shipment_id']}: {msg_row}"


def test_t7_mutation_test_broken_routes_caught_by_v1_to_v6() -> None:
    """T7: Deliberately broken routes and corrupted costs are caught by V1-V6."""
    cfg, hubs, corridors, _ = _toy_herding_network()
    lookup = build_network_lookup(hubs, corridors)
    closure = [
        Disruption("D_B_CLOSED", "node", "B", start_time_h=10.0, duration_h=48.0, capacity_multiplier=0.0)
    ]

    # 1. Violates V1: enters closed hub B during active window [10, 58)
    res_v1 = verify_route(
        "MUT_V1", "A", "D", ready_time_h=12.0, deadline_h=100.0, volume_tonnes=20.0,
        path_hubs=["A", "B", "D"], path_modes=["road", "road"],
        lookup=lookup, disruptions=closure, config=cfg,
    )
    assert res_v1.checks["V1"] is False

    # 2. Violates V2: non-existent edge A -> D via rail (disconnected / wrong mode)
    res_v2 = verify_route(
        "MUT_V2", "A", "D", ready_time_h=12.0, deadline_h=100.0, volume_tonnes=20.0,
        path_hubs=["A", "D"], path_modes=["rail"],
        lookup=lookup, disruptions=[], config=cfg,
    )
    assert res_v2.checks["V2"] is False

    # 3. Violates V3: hub C only supports road, not maritime (inject fake corridor check)
    lookup_v3 = build_network_lookup(hubs, corridors)
    lookup_v3["corr_info"][("C", "D", "maritime")] = lookup_v3["corr_info"][("A", "D", "maritime")]
    res_v3 = verify_route(
        "MUT_V3", "A", "D", ready_time_h=12.0, deadline_h=100.0, volume_tonnes=20.0,
        path_hubs=["A", "C", "D"], path_modes=["road", "maritime"],
        lookup=lookup_v3, disruptions=[], config=cfg,
    )
    assert res_v3.checks["V3"] is False

    # 4. Violates V4: edge A->C road already loaded near capacity
    cap_ac = lookup["corr_info"][("A", "C", "road")]["capacity"]
    heavy_ledger = {("A", "C", "road"): {s: cap_ac - 5.0 for s in range(0, 40)}}
    res_v4 = verify_route(
        "MUT_V4", "A", "D", ready_time_h=12.0, deadline_h=100.0, volume_tonnes=25.0,
        path_hubs=["A", "C", "D"], path_modes=["road", "road"],
        lookup=lookup, disruptions=[], config=cfg, edge_step_load=heavy_ledger,
    )
    assert res_v4.checks["V4"] is False

    # 5. Violates V5: impossible tight deadline (transit ~16.4h, deadline at ready+5h)
    res_v5 = verify_route(
        "MUT_V5", "A", "D", ready_time_h=12.0, deadline_h=17.0, volume_tonnes=20.0,
        path_hubs=["A", "C", "D"], path_modes=["road", "road"],
        lookup=lookup, disruptions=[], config=cfg,
    )
    assert res_v5.checks["V5"] is False
    assert res_v5.deadline_shortfall_h > 0.0

    # 6. Violates V6: corrupted total cost
    bad_cost = {
        "linehaul": 100.0,
        "transfer_handling": 20.0,
        "delay_holding": 5.0,
        "expedite_premium": 0.0,
        "sla_penalty": 10.0,
        "total": 999.0,  # Should be 135.0
    }
    ok_v6, _ = verify_cost_breakdown(bad_cost)
    assert ok_v6 is False


def test_sensitivity_sweep_and_study_region_integration() -> None:
    root = find_project_root()
    sdir = root / "data" / "processed" / "study_region"
    if not (sdir / "shipments.csv").is_file():
        pytest.skip("Phase 1b study_region artifacts not built yet.")

    cfg = load_config()
    hubs = pd.read_csv(sdir / "hubs.csv")
    corridors = pd.read_csv(sdir / "corridors.csv")
    shipments = pd.read_csv(sdir / "shipments.csv")

    scenarios = build_scripted_scenarios(hubs, corridors, shipments)
    res_map = compare_policies_on_scenario(hubs, corridors, shipments, [scenarios[0]], cfg)
    assert res_map["P2"].capacity_violations_p2_check == 0
    for pol in ("P0", "P1", "P2"):
        assert res_map[pol].cascade_result.metrics["conservation_ok"] is True

    sweep_df = run_sensitivity_sweep(hubs, corridors, shipments, [scenarios[0]], cfg, scenario_label=scenarios[0].disruption_id)
    assert len(sweep_df) == 15  # 5 sweep points * 3 policies
    assert set(sweep_df["policy"]) == {"P0", "P1", "P2"}
