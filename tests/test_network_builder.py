"""Unit and acceptance tests for Phase 1 Network Builder, Config, and Regions."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from ariadne.config import find_project_root, load_config
from ariadne.network_builder import (
    _build_sparse_weighted_graph,
    _compute_seaport_transfer_hours,
    build_networkx_multigraph,
    contract_corridors_from_sparse,
    haversine_km,
    load_network_artifacts,
    save_network_artifacts,
    validate_hub_graph,
)
from ariadne.regions import (
    build_country_adjacency,
    enumerate_contiguous_groups,
    is_contiguous,
    load_country_boundaries,
)


def test_load_frozen_config() -> None:
    cfg = load_config()
    assert cfg["meta"]["seed"] == 20261201
    assert cfg["network_rules"]["rail_allowed_status"] == ["open"]
    assert cfg["network_rules"]["road_keep_all_classes"] is True
    assert set(cfg["network_rules"]["multimodal_allowed_usage_types"]) == {"freight", "freight/passenger"}
    assert cfg["congestion_bpr"]["alpha"]["base"] == pytest.approx(0.15)
    assert cfg["congestion_bpr"]["beta"]["base"] == pytest.approx(4.0)


def test_seaport_transfer_hours_fill_rule() -> None:
    df = pd.DataFrame(
        {
            "time_container_h": [30.0, np.nan, 50.0, np.nan],
            "time_generalcargo_h": [40.0, 48.0, np.nan, np.nan],
        }
    )
    transfer_cfg = {
        "preferred_field": "time_container_h",
        "fallback_fields": ["time_generalcargo_h"],
        "missing_fill_fallback_h": 40.5,
    }
    filled, fill_val = _compute_seaport_transfer_hours(df, transfer_cfg)
    assert fill_val == pytest.approx(40.0)  # median of [30.0, 50.0]
    assert filled.tolist() == pytest.approx([30.0, 48.0, 50.0, 40.0])


def test_corridor_contraction_prunes_dominated_shortcut() -> None:
    """Linear chain H0 --(100km,2h)-- M --(100km,2h)-- H1 --(100km,2h)-- H2.

    H0->H2 (4h via H1) should be pruned because t(H0,H1) + t(H1,H2) == t(H0,H2).
    """
    # Nodes: 0=H0, 1=M, 2=H1, 3=H2
    r = np.array([0, 1, 2], dtype=np.int32)
    c = np.array([1, 2, 3], dtype=np.int32)
    t = np.array([1.0, 1.0, 2.0], dtype=np.float64)
    l = np.array([50.0, 50.0, 100.0], dtype=np.float64)

    tmat = _build_sparse_weighted_graph(r, c, t, n_nodes=4, symmetric=True)
    lmat = _build_sparse_weighted_graph(r, c, l, n_nodes=4, symmetric=True)

    corridors = contract_corridors_from_sparse(
        time_matrix=tmat,
        len_matrix=lmat,
        hub_node_indices=np.array([0, 2, 3], dtype=np.int64),
        hub_ids=["H0", "H1", "H2"],
        mode="road",
        cost_cfg={"low": 0.08, "base": 0.13, "high": 0.18},
        max_neighbors_per_hub=8,
        prune_tolerance=1.05,
    )

    pairs = set(zip(corridors["from_hub"], corridors["to_hub"]))
    assert ("H0", "H1") in pairs
    assert ("H1", "H2") in pairs
    assert ("H0", "H2") not in pairs  # Pruned because H1 is directly on the path
    row_01 = corridors[(corridors["from_hub"] == "H0") & (corridors["to_hub"] == "H1")].iloc[0]
    assert row_01["length_km"] == pytest.approx(100.0)
    assert row_01["free_flow_time_h"] == pytest.approx(2.0)
    assert row_01["speed_kmh"] == pytest.approx(50.0)


def test_validate_hub_graph_and_roundtrip(tmp_path) -> None:
    hubs_df = pd.DataFrame(
        [
            {"hub_id": "H1", "name": "Port A", "iso3": "KEN", "hub_type": "seaport", "lon": 39.66, "lat": -4.05, "weight": 100.0, "sea_transfer_time_h": 40.0},
            {"hub_id": "H2", "name": "Airport B", "iso3": "KEN", "hub_type": "airport", "lon": 36.92, "lat": -1.32, "weight": 500.0, "sea_transfer_time_h": np.nan},
        ]
    )
    gc = haversine_km(-4.05, 39.66, -1.32, 36.92)
    corridors_df = pd.DataFrame(
        [
            {
                "from_hub": "H1",
                "to_hub": "H2",
                "mode": "road",
                "length_km": round(gc * 1.25, 4),
                "speed_kmh": 60.0,
                "free_flow_time_h": round(gc * 1.25 / 60.0, 4),
                "cost_rate_low": 0.08,
                "cost_rate_base": 0.13,
                "cost_rate_high": 0.18,
            },
            {
                "from_hub": "H2",
                "to_hub": "H1",
                "mode": "road",
                "length_km": round(gc * 1.25, 4),
                "speed_kmh": 60.0,
                "free_flow_time_h": round(gc * 1.25 / 60.0, 4),
                "cost_rate_low": 0.08,
                "cost_rate_base": 0.13,
                "cost_rate_high": 0.18,
            },
        ]
    )

    graph = build_networkx_multigraph(hubs_df, corridors_df)
    val = validate_hub_graph(hubs_df, corridors_df, graph)
    assert val["coordinates_valid_wgs84"] is True
    assert val["edge_attributes_positive"] is True
    assert val["orphan_hub_count"] == 0
    assert val["largest_component_frac"] == pytest.approx(1.0)
    assert val["road_circuity"]["median_ratio"] == pytest.approx(1.25, abs=0.01)

    # Roundtrip persistence check
    from ariadne.network_builder import NetworkBuildResult

    dummy = NetworkBuildResult(
        hubs_df=hubs_df,
        corridors_df=corridors_df,
        graph=graph,
        validation=val,
        region_candidates_df=pd.DataFrame(),
        region_summary={},
        missing_ne_iso3=[],
        seaport_fill_h=40.5,
    )
    save_network_artifacts(dummy, tmp_path)
    h2, c2, g2 = load_network_artifacts(tmp_path)
    assert len(h2) == 2
    assert len(c2) == 2
    assert g2.number_of_nodes() == 2
    assert g2.number_of_edges() == 2


def test_contiguous_enumeration_and_natural_earth_east_africa() -> None:
    adj = {"A": {"B"}, "B": {"A", "C"}, "C": {"B", "D"}, "D": {"C"}}
    groups, capped = enumerate_contiguous_groups(adj, min_size=2, max_size=3)
    assert capped is False
    assert ("A", "B") in groups
    assert ("A", "C") not in groups
    assert is_contiguous({"A", "B", "C"}, adj) is True
    assert is_contiguous({"A", "D"}, adj) is False

    # Verify Natural Earth boundaries configured in config/parameters.yaml
    root = find_project_root()
    cfg = load_config()
    ne_path = root / cfg["network_rules"]["region_selection"]["boundary_shapefile"]
    assert ne_path.is_file(), f"Missing configured Natural Earth shapefile: {ne_path}"
    bounds = load_country_boundaries(ne_path)
    ne_adj, missing = build_country_adjacency(bounds, filter_iso3={"KEN", "UGA", "TZA", "RWA", "BDI", "COD"})
    assert missing == []
    assert is_contiguous({"KEN", "UGA", "TZA", "RWA", "BDI"}, ne_adj) is True
    # Lake Tanganyika border is preserved in ne_10m_admin_0_countries.shp (lakes filled in)
    assert "COD" in ne_adj["TZA"]
