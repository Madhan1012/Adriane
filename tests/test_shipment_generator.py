"""Unit and acceptance tests for Phase 1b Shipment Generator & Capacity Calibration."""

from __future__ import annotations

import json

import numpy as np
import pandas as pd
import pytest

from ariadne.config import find_project_root, load_config
from ariadne.network_builder import load_network_artifacts
from ariadne.shipment_generator import (
    build_mode_expanded_routing_graph,
    extract_region_subgraph,
    generate_synthetic_shipments,
    plan_route_on_expanded_graph,
)


def _toy_multimodal_network() -> tuple[pd.DataFrame, pd.DataFrame]:
    hubs = pd.DataFrame(
        [
            {"hub_id": "SEA_A", "name": "Port A", "iso3": "MAR", "hub_type": "seaport", "lon": -7.6, "lat": 33.6, "weight": 800.0, "sea_transfer_time_h": 36.0},
            {"hub_id": "SEA_B", "name": "Port B", "iso3": "DZA", "hub_type": "seaport", "lon": 3.05, "lat": 36.75, "weight": 600.0, "sea_transfer_time_h": 42.0},
            {"hub_id": "AIR_C", "name": "Airport C", "iso3": "TUN", "hub_type": "airport", "lon": 10.22, "lat": 36.85, "weight": 2_000_000.0, "sea_transfer_time_h": np.nan},
            {"hub_id": "IWW_D", "name": "River Port D", "iso3": "NGA", "hub_type": "iww_port", "lon": 6.77, "lat": 6.15, "weight": 1.0, "sea_transfer_time_h": np.nan},
        ]
    )
    edges = [
        ("SEA_A", "SEA_B", "maritime", 1050.0, 28.0, 1050.0 / 28.0, 0.01, 0.02, 0.03),
        ("SEA_B", "SEA_A", "maritime", 1050.0, 28.0, 1050.0 / 28.0, 0.01, 0.02, 0.03),
        ("SEA_A", "SEA_B", "road", 1200.0, 60.0, 20.0, 0.08, 0.13, 0.18),
        ("SEA_B", "SEA_A", "road", 1200.0, 60.0, 20.0, 0.08, 0.13, 0.18),
        ("SEA_B", "AIR_C", "rail", 800.0, 40.0, 20.0, 0.03, 0.055, 0.08),
        ("AIR_C", "SEA_B", "rail", 800.0, 40.0, 20.0, 0.03, 0.055, 0.08),
        ("SEA_B", "AIR_C", "road", 850.0, 55.0, 850.0 / 55.0, 0.08, 0.13, 0.18),
        ("AIR_C", "SEA_B", "road", 850.0, 55.0, 850.0 / 55.0, 0.08, 0.13, 0.18),
        ("AIR_C", "IWW_D", "road", 3500.0, 50.0, 70.0, 0.08, 0.13, 0.18),
        ("IWW_D", "AIR_C", "road", 3500.0, 50.0, 70.0, 0.08, 0.13, 0.18),
    ]
    corridors = pd.DataFrame(
        edges,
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
    return hubs, corridors


def test_mode_expanded_routing_applies_transfer_penalties() -> None:
    cfg = load_config()
    hubs, corridors = _toy_multimodal_network()
    g = build_mode_expanded_routing_graph(hubs, corridors, cfg, cost_tier="base")
    route = plan_route_on_expanded_graph(g, "SEA_A", "AIR_C")
    assert route is not None
    assert route["hubs"][0] == "SEA_A"
    assert route["hubs"][-1] == "AIR_C"
    assert route["transit_time_h"] > 0
    assert route["linehaul_cost_per_t"] > 0
    if route["transfer_count"] > 0:
        assert route["transfer_cost_per_t"] > 0


def test_shipment_generation_deterministic_and_valid() -> None:
    cfg = load_config()
    hubs, corridors = _toy_multimodal_network()

    res1 = generate_synthetic_shipments(hubs, corridors, cfg, seed=20261201, num_shipments=60)
    res2 = generate_synthetic_shipments(hubs, corridors, cfg, seed=20261201, num_shipments=60)

    # T5-style determinism check
    pd.testing.assert_frame_equal(res1.shipments_df, res2.shipments_df)
    pd.testing.assert_frame_equal(res1.corridors_df, res2.corridors_df)

    df = res1.shipments_df
    assert len(df) == 60
    assert (df["origin_hub"] != df["dest_hub"]).all()
    assert (df["deadline_h"] > df["ready_time_h"] + df["planned_transit_time_h"]).all()

    # Cost components sum to total (within rounding tolerance)
    diff = (df["planned_linehaul_cost_usd"] + df["planned_transfer_cost_usd"] - df["planned_total_cost_usd"]).abs()
    assert (diff <= 0.02).all()

    # Path validity
    for row in df.itertuples(index=False):
        h_seq = json.loads(row.planned_path_hubs)
        m_seq = json.loads(row.planned_path_modes)
        assert h_seq[0] == row.origin_hub
        assert h_seq[-1] == row.dest_hub
        assert len(h_seq) == len(m_seq) + 1

    # Calibrated capacities are strictly positive and respect target utilization ceiling
    assert (res1.corridors_df["capacity_tonnes_per_step"] > 0).all()
    assert (res1.hubs_df["transfer_capacity_tonnes_per_step"] > 0).all()
    assert res1.summary["capacity_calibration"]["max_active_corridor_p95_util"] <= (
        cfg["capacity"]["target_baseline_utilization_base"] + 1e-3
    )


def test_selected_study_region_subgraph_from_saved_network() -> None:
    root = find_project_root()
    net_dir = root / "data" / "processed" / "network"
    if not (net_dir / "hubs.csv").is_file():
        pytest.skip("Phase 1a network artifacts not built yet.")

    cfg = load_config()
    countries = cfg["network_rules"]["region_selection"]["selected_study_region"]["countries"]
    hubs_df, corridors_df, _ = load_network_artifacts(net_dir)
    reg_hubs, reg_corridors, graph = extract_region_subgraph(hubs_df, corridors_df, countries)

    assert len(reg_hubs) == 111
    assert len(reg_corridors) == 1217
    assert graph.number_of_nodes() == 111
    assert graph.number_of_edges() == 1217
