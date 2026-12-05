"""Unit and acceptance tests for Phase 4 Backtest-Style Study & Bottleneck Ranking."""

from __future__ import annotations

import json

import pandas as pd

from ariadne.evaluation import (
    export_phase4_study,
    rank_network_bottlenecks,
    run_backtest_suite,
)
from tests.test_phase3 import _toy_herding_network


def test_backtest_suite_and_bottleneck_ranking(tmp_path) -> None:
    cfg, hubs, corridors, shipments = _toy_herding_network()

    scenario_df, summary = run_backtest_suite(hubs, corridors, shipments, cfg, n_random=4, seed=20261201)
    assert not scenario_df.empty
    assert set(scenario_df["policy"]) == {"P0", "P1", "P2"}
    assert summary["per_policy"]["P2"]["total_p2_cap_violations"] == 0

    bn_df = rank_network_bottlenecks(hubs, corridors, shipments, cfg, top_n_hubs=3, top_n_edges=3)
    assert len(bn_df) >= 3
    assert set(bn_df["element_type"]).issubset({"node", "edge"})
    # Sorted descending by p0_delay_hours
    assert list(bn_df["p0_delay_hours"]) == sorted(bn_df["p0_delay_hours"], reverse=True)

    # Full export smoke test
    out = export_phase4_study(
        hubs, corridors, shipments, cfg, output_dir=tmp_path, n_random=3, top_n_bottlenecks=2
    )
    assert out["paths"]["scenarios"].is_file()
    assert out["paths"]["bottlenecks"].is_file()
    assert out["paths"]["sensitivity"].is_file()
    assert out["paths"]["summary"].is_file()
    assert out["paths"]["report_md"].is_file()

    loaded_summary = json.loads(out["paths"]["summary"].read_text(encoding="utf-8"))
    assert loaded_summary["total_scenarios"] >= 3
    assert pd.read_csv(out["paths"]["scenarios"]).shape[0] >= 9
