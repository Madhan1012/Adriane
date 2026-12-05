"""Phase 2 Acceptance & Unit Tests: Disruption Injector (ML-1) & Cascade Engine (T1, T2, T3, T5)."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from ariadne.cascade import run_cascade_simulation
from ariadne.config import find_project_root, load_config
from ariadne.disruption import (
    DelaySeverityModel,
    Disruption,
    build_scripted_scenarios,
    make_edge_key,
    sample_random_disruptions,
)
from ariadne.shipment_generator import generate_synthetic_shipments


def _toy_study_region():
    cfg = load_config()
    hubs = pd.DataFrame(
        [
            {"hub_id": "H1", "name": "Port 1", "iso3": "MAR", "hub_type": "seaport", "lon": -7.6, "lat": 33.6, "weight": 800.0, "sea_transfer_time_h": 12.0},
            {"hub_id": "H2", "name": "Port 2", "iso3": "DZA", "hub_type": "seaport", "lon": 3.05, "lat": 36.75, "weight": 600.0, "sea_transfer_time_h": 12.0},
            {"hub_id": "H3", "name": "Airport 3", "iso3": "TUN", "hub_type": "airport", "lon": 10.22, "lat": 36.85, "weight": 1_000_000.0, "sea_transfer_time_h": np.nan},
        ]
    )
    corridors = pd.DataFrame(
        [
            ("H1", "H2", "road", 600.0, 60.0, 10.0, 0.08, 0.13, 0.18),
            ("H2", "H1", "road", 600.0, 60.0, 10.0, 0.08, 0.13, 0.18),
            ("H2", "H3", "rail", 400.0, 40.0, 10.0, 0.03, 0.055, 0.08),
            ("H3", "H2", "rail", 400.0, 40.0, 10.0, 0.03, 0.055, 0.08),
            ("H1", "H3", "maritime", 1000.0, 25.0, 40.0, 0.01, 0.02, 0.03),
            ("H3", "H1", "maritime", 1000.0, 25.0, 40.0, 0.01, 0.02, 0.03),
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
    gen = generate_synthetic_shipments(hubs, corridors, cfg, seed=20261201, num_shipments=80)
    return cfg, gen.hubs_df, gen.corridors_df, gen.shipments_df


def test_t1_zero_disruption_gives_zero_delta() -> None:
    """T1: Zero disruption leads to zero change in ETA vs. baseline."""
    cfg, hubs, corridors, shipments = _toy_study_region()
    base = run_cascade_simulation(hubs, corridors, shipments, cfg, disruptions=[])
    zero = run_cascade_simulation(hubs, corridors, shipments, cfg, disruptions=[], baseline_result=base)

    assert zero.metrics["eta_changed_count"] == 0
    assert zero.metrics["total_delay_hours"] == pytest.approx(0.0)
    assert zero.metrics["conservation_ok"] is True


def test_t2_monotonicity_under_p0() -> None:
    """T2: A longer or more severe disruption never reduces total delay under P0."""
    cfg, hubs, corridors, shipments = _toy_study_region()
    base = run_cascade_simulation(hubs, corridors, shipments, cfg, disruptions=[])

    # Duration monotonicity: 24h vs 72h node closure on H2
    d_short = [Disruption("D_SHORT", "node", "H2", start_time_h=24.0, duration_h=24.0, capacity_multiplier=0.0)]
    d_long = [Disruption("D_LONG", "node", "H2", start_time_h=24.0, duration_h=72.0, capacity_multiplier=0.0)]

    res_short = run_cascade_simulation(hubs, corridors, shipments, cfg, disruptions=d_short, baseline_result=base)
    res_long = run_cascade_simulation(hubs, corridors, shipments, cfg, disruptions=d_long, baseline_result=base)
    assert res_short.metrics["total_delay_hours"] > 0.0
    assert res_long.metrics["total_delay_hours"] >= res_short.metrics["total_delay_hours"]

    # Severity monotonicity: 50% capacity cut vs 0% full closure on road H1|H2|road
    ekey = make_edge_key("H1", "H2", "road")
    d_mild = [Disruption("D_MILD", "edge", ekey, start_time_h=24.0, duration_h=48.0, capacity_multiplier=0.50)]
    d_severe = [Disruption("D_SEV", "edge", ekey, start_time_h=24.0, duration_h=48.0, capacity_multiplier=0.0)]

    res_mild = run_cascade_simulation(hubs, corridors, shipments, cfg, disruptions=d_mild, baseline_result=base)
    res_sev = run_cascade_simulation(hubs, corridors, shipments, cfg, disruptions=d_severe, baseline_result=base)
    assert res_sev.metrics["total_delay_hours"] >= res_mild.metrics["total_delay_hours"]


def test_t3_conservation_delivered_held_infeasible() -> None:
    """T3: Every shipment ends strictly delivered, held, or flagged infeasible."""
    cfg, hubs, corridors, shipments = _toy_study_region()
    base = run_cascade_simulation(hubs, corridors, shipments, cfg, disruptions=[])

    # Massive closure + explicitly flagged infeasible shipments
    infeasible_set = set(shipments["shipment_id"].iloc[:5])
    huge_closure = [Disruption("D_HUGE", "node", "H2", start_time_h=0.0, duration_h=600.0, capacity_multiplier=0.0)]
    res = run_cascade_simulation(
        hubs,
        corridors,
        shipments,
        cfg,
        disruptions=huge_closure,
        infeasible_ids=infeasible_set,
        baseline_result=base,
    )
    m = res.metrics
    assert m["conservation_ok"] is True
    assert m["infeasible_count"] == 5
    assert m["held_count"] > 0
    assert m["delivered_count"] + m["held_count"] + m["infeasible_count"] == len(shipments)
    assert set(res.shipment_outcomes_df["status"]).issubset({"delivered", "held", "infeasible"})


def test_t5_determinism_cascade_and_ml1() -> None:
    """T5: Identical seeds produce identical sampled disruptions and cascade outcomes."""
    cfg, hubs, corridors, shipments = _toy_study_region()
    r1 = sample_random_disruptions(hubs, corridors, shipments, cfg, n_scenarios=10, seed=20261201)
    r2 = sample_random_disruptions(hubs, corridors, shipments, cfg, n_scenarios=10, seed=20261201)
    assert [d.to_dict() for d in r1] == [d.to_dict() for d in r2]

    base = run_cascade_simulation(hubs, corridors, shipments, cfg, disruptions=[])
    c1 = run_cascade_simulation(hubs, corridors, shipments, cfg, disruptions=[r1[0]], baseline_result=base)
    c2 = run_cascade_simulation(hubs, corridors, shipments, cfg, disruptions=[r2[0]], baseline_result=base)
    pd.testing.assert_frame_equal(c1.shipment_outcomes_df, c2.shipment_outcomes_df)
    assert c1.metrics == c2.metrics


def test_ml1_fit_and_held_out_validation() -> None:
    rng = np.random.default_rng(20261201)
    train_h = rng.lognormal(mean=np.log(5.0), sigma=0.7, size=500)
    test_h = rng.lognormal(mean=np.log(5.0), sigma=0.7, size=200)

    model = DelaySeverityModel.fit_from_durations(train_h)
    assert model.fitted_on_real_data is True
    val = model.validate_held_out(test_h)
    assert val["n_test"] == 200
    assert 0.0 <= val["ks_statistic"] <= 1.0
    assert val["ks_pvalue"] > 0.01  # Good fit on matching distribution
    assert all(v >= 0.0 for v in val["pinball_loss_hours"].values())


def test_phase2_integration_on_saved_study_region() -> None:
    root = find_project_root()
    sdir = root / "data" / "processed" / "study_region"
    if not (sdir / "shipments.csv").is_file():
        pytest.skip("Phase 1b study_region artifacts not built yet.")

    cfg = load_config()
    hubs = pd.read_csv(sdir / "hubs.csv")
    corridors = pd.read_csv(sdir / "corridors.csv")
    shipments = pd.read_csv(sdir / "shipments.csv")

    scenarios = build_scripted_scenarios(hubs, corridors, shipments)
    assert len(scenarios) >= 2

    base = run_cascade_simulation(hubs, corridors, shipments, cfg, disruptions=[])
    res = run_cascade_simulation(hubs, corridors, shipments, cfg, disruptions=[scenarios[0]], baseline_result=base)
    assert res.metrics["conservation_ok"] is True
    assert res.metrics["n_shipments"] == 1000
    assert res.metrics["total_delay_hours"] > 0.0
