"""Phase 6 Tests: P3 OR-Tools MILP (T4), ML-2 Cascade Surrogate, and Multi-OD Cascade Lab."""

from __future__ import annotations

import pandas as pd
import pytest

from ariadne.cascade_lab import run_multi_od_cascade_lab
from ariadne.config import find_project_root, load_config
from ariadne.disruption import Disruption, make_edge_key
from ariadne.optimizer_p3 import run_policy_p3_ortools
from ariadne.rerouter import compare_policies_on_scenario
from ariadne.surrogate_ml2 import train_and_evaluate_surrogate
from tests.test_phase3 import _toy_herding_network


def test_p3_ortools_zero_capacity_violations_t4() -> None:
    """T4 (P3): OR-Tools MILP produces strictly zero capacity violations and conserves all shipments."""
    cfg, hubs, corridors, shipments = _toy_herding_network()
    tight_corridors = corridors.copy()
    mask_alt = (tight_corridors["from_hub"].isin(["A", "C"])) & (tight_corridors["to_hub"].isin(["C", "D"]))
    tight_corridors.loc[mask_alt, "capacity_tonnes_per_step"] = 45.0

    disruption = [
        Disruption("D_AB_OUT", "edge", make_edge_key("A", "B", "road"), start_time_h=24.0, duration_h=72.0, capacity_multiplier=0.0)
    ]
    pol_map = compare_policies_on_scenario(hubs, tight_corridors, shipments, disruption, cfg)
    p0_totals = pol_map["P0"].cost_summary["totals_by_tier"]

    p3_res, solver_meta = run_policy_p3_ortools(
        hubs, tight_corridors, shipments, disruption, cfg, p0_totals_by_tier=p0_totals
    )

    assert solver_meta["status"] in {"OPTIMAL", "FEASIBLE", "TRIVIAL_NO_AFFECTED"}
    assert p3_res.capacity_violations_p2_check == 0
    assert p3_res.cascade_result.metrics["conservation_ok"] is True
    for verif in p3_res.verifications.values():
        assert verif.checks["V1"] is True
        assert verif.checks["V2"] is True
        assert verif.checks["V3"] is True
        assert verif.checks["V4"] is True


def test_ml2_surrogate_trains_and_evaluates_on_held_out() -> None:
    cfg, hubs, corridors, shipments = _toy_herding_network()
    res = train_and_evaluate_surrogate(
        hubs, corridors, shipments, cfg, n_samples=24, test_fraction=0.25, seed=20261201
    )
    assert res.metrics["n_train"] == 18
    assert res.metrics["n_test"] == 6
    assert res.metrics["held_out_mae_hours"] >= 0.0
    assert res.metrics["mean_surrogate_ms"] < res.metrics["mean_simulator_ms"]
    assert len(res.predictions_df) == 6
    assert abs(sum(res.feature_importances.values()) - 1.0) <= 0.05


def test_multi_od_cascade_lab_on_study_region() -> None:
    root = find_project_root()
    sdir = root / "data" / "processed" / "study_region"
    if not (sdir / "shipments.csv").is_file():
        pytest.skip("Study region data not built yet.")

    cfg = load_config()
    hubs = pd.read_csv(sdir / "hubs.csv")
    corridors = pd.read_csv(sdir / "corridors.csv")
    shipments = pd.read_csv(sdir / "shipments.csv")

    lab = run_multi_od_cascade_lab(hubs, corridors, shipments, cfg, n_primary=16, n_secondary=24)
    assert set(lab.comparison_df["policy"]) == {"P0", "P1", "P2", "P3"}
    assert lab.anatomy_summary["distinct_primary_origins"] >= 2
    assert lab.anatomy_summary["distinct_primary_destinations"] >= 2
    # Verify T4 for both P2 and P3
    p2_v = int(lab.comparison_df.loc[lab.comparison_df["policy"] == "P2", "cap_violations"].iloc[0])
    p3_v = int(lab.comparison_df.loc[lab.comparison_df["policy"] == "P3", "cap_violations"].iloc[0])
    assert p2_v == 0
    assert p3_v == 0
