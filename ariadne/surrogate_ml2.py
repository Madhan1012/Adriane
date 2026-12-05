"""Phase 6b: ML-2 Gradient-Boosted Cascade Surrogate Model.

Trains a fast tabular gradient-boosted regressor (scikit-learn) on simulator outputs
to predict total P0 cascade delay-hours in <1 ms from disruption features (without
leaking simulation outputs), evaluated on a strict held-out test split (R², MAE, RMSE,
Spearman rank correlation).
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd
from scipy.stats import spearmanr
from sklearn.ensemble import GradientBoostingRegressor
from sklearn.metrics import mean_absolute_error, r2_score, root_mean_squared_error

from ariadne.cascade import run_cascade_simulation
from ariadne.disruption import Disruption, parse_edge_key, sample_random_disruptions
from ariadne.rerouter import identify_affected_shipments
from ariadne.verifier import build_network_lookup

FEATURE_COLUMNS = [
    "is_node",
    "start_time_h",
    "duration_h",
    "capacity_multiplier",
    "severity_cut",
    "mode_maritime",
    "mode_road",
    "mode_rail",
    "mode_air",
    "mode_iww",
    "baseline_shipments_touching",
    "baseline_shipments_in_window",
    "baseline_tonnes_in_window",
    "target_degree",
]


def _precompute_baseline_traffic_stats(
    hubs_df: pd.DataFrame,
    corridors_df: pd.DataFrame,
    shipments_df: pd.DataFrame,
) -> dict[str, Any]:
    hub_hits: dict[str, int] = {}
    edge_hits: dict[str, int] = {}
    for row in shipments_df.itertuples(index=False):
        h_seq = json.loads(row.planned_path_hubs)
        m_seq = json.loads(row.planned_path_modes)
        for h in h_seq:
            hub_hits[h] = hub_hits.get(h, 0) + 1
        for i, m in enumerate(m_seq):
            k1 = f"{h_seq[i]}|{h_seq[i + 1]}|{m}"
            k2 = f"{h_seq[i + 1]}|{h_seq[i]}|{m}"
            edge_hits[k1] = edge_hits.get(k1, 0) + 1
            edge_hits[k2] = edge_hits.get(k2, 0) + 1

    deg: dict[str, int] = {}
    for row in corridors_df.itertuples(index=False):
        u, v = str(row.from_hub), str(row.to_hub)
        deg[u] = deg.get(u, 0) + 1
        deg[v] = deg.get(v, 0) + 1

    return {"hub_hits": hub_hits, "edge_hits": edge_hits, "deg": deg}


def extract_disruption_features(
    disruption: Disruption,
    shipments_df: pd.DataFrame,
    lookup: dict[str, Any],
    stats_cache: dict[str, Any],
    config: dict[str, Any],
) -> dict[str, float]:
    """Extract leakage-free disruption features strictly from network + baseline planned schedule."""
    affected_ids = identify_affected_shipments(shipments_df, lookup, [disruption], config)
    affected_set = set(affected_ids)
    tonnes_in_win = float(
        shipments_df.loc[shipments_df["shipment_id"].isin(affected_set), "volume_tonnes"].sum()
    )

    is_node = 1.0 if disruption.target_type == "node" else 0.0
    if disruption.target_type == "node":
        touching = float(stats_cache["hub_hits"].get(disruption.target_id, 0))
        degree = float(stats_cache["deg"].get(disruption.target_id, 0))
    else:
        touching = float(stats_cache["edge_hits"].get(disruption.target_id, 0))
        u, v, _ = parse_edge_key(disruption.target_id)
        degree = float(min(stats_cache["deg"].get(u, 0), stats_cache["deg"].get(v, 0)))

    mode = str(disruption.mode).lower()
    return {
        "is_node": is_node,
        "start_time_h": float(disruption.start_time_h),
        "duration_h": float(disruption.duration_h),
        "capacity_multiplier": float(disruption.capacity_multiplier),
        "severity_cut": float(1.0 - disruption.capacity_multiplier),
        "mode_maritime": 1.0 if mode == "maritime" else 0.0,
        "mode_road": 1.0 if mode == "road" else 0.0,
        "mode_rail": 1.0 if mode == "rail" else 0.0,
        "mode_air": 1.0 if mode == "air" else 0.0,
        "mode_iww": 1.0 if mode == "iww" else 0.0,
        "baseline_shipments_touching": touching,
        "baseline_shipments_in_window": float(len(affected_ids)),
        "baseline_tonnes_in_window": tonnes_in_win,
        "target_degree": degree,
    }


@dataclass
class SurrogateEvaluationResult:
    model: GradientBoostingRegressor
    dataset_df: pd.DataFrame
    predictions_df: pd.DataFrame
    metrics: dict[str, Any]
    feature_importances: dict[str, float]


def train_and_evaluate_surrogate(
    hubs_df: pd.DataFrame,
    corridors_df: pd.DataFrame,
    shipments_df: pd.DataFrame,
    config: dict[str, Any],
    n_samples: int = 120,
    test_fraction: float = 0.25,
    seed: int | None = None,
) -> SurrogateEvaluationResult:
    """Generate simulated scenarios, train ML-2 on log1p(delay), and evaluate on held-out split."""
    seed_val = int(seed if seed is not None else config["meta"]["seed"])
    baseline = run_cascade_simulation(hubs_df, corridors_df, shipments_df, config, disruptions=[])
    lookup = build_network_lookup(hubs_df, corridors_df)
    stats_cache = _precompute_baseline_traffic_stats(hubs_df, corridors_df, shipments_df)

    disruptions = sample_random_disruptions(
        hubs_df, corridors_df, shipments_df, config, n_scenarios=n_samples, seed=seed_val + 17
    )

    sim_times_ms: list[float] = []
    rows: list[dict[str, Any]] = []
    for d in disruptions:
        feats = extract_disruption_features(d, shipments_df, lookup, stats_cache, config)
        t_s = time.perf_counter()
        res = run_cascade_simulation(hubs_df, corridors_df, shipments_df, config, disruptions=[d], baseline_result=baseline)
        sim_times_ms.append((time.perf_counter() - t_s) * 1000.0)
        rows.append(
            {
                "scenario_id": d.disruption_id,
                "target_id": d.target_id,
                **feats,
                "true_delay_hours": float(res.metrics["total_delay_hours"]),
                "true_late_shipments": int(res.metrics["late_shipments"]),
            }
        )

    dataset_df = pd.DataFrame(rows)
    n_total = len(dataset_df)
    n_test = max(5, int(round(n_total * test_fraction)))
    n_train = n_total - n_test

    X_all = dataset_df[FEATURE_COLUMNS].to_numpy(dtype=np.float64)
    y_all = dataset_df["true_delay_hours"].to_numpy(dtype=np.float64)

    X_train, X_test = X_all[:n_train], X_all[n_train:]
    y_train, y_test = y_all[:n_train], y_all[n_train:]

    model = GradientBoostingRegressor(
        n_estimators=180,
        max_depth=3,
        learning_rate=0.06,
        subsample=0.85,
        random_state=seed_val,
    )
    model.fit(X_train, np.log1p(np.maximum(0.0, y_train)))

    t_inf0 = time.perf_counter()
    y_pred_log = model.predict(X_test)
    inf_ms_per_scenario = ((time.perf_counter() - t_inf0) * 1000.0) / max(1, len(X_test))
    y_pred = np.maximum(0.0, np.expm1(y_pred_log))

    mae = float(mean_absolute_error(y_test, y_pred))
    rmse = float(root_mean_squared_error(y_test, y_pred))
    r2 = float(r2_score(y_test, y_pred)) if np.std(y_test) > 1e-9 else 0.0
    sp_corr = spearmanr(y_test, y_pred).statistic
    spearman_val = float(sp_corr) if np.isfinite(sp_corr) else 0.0

    pred_df = dataset_df.iloc[n_train:].copy().reset_index(drop=True)
    pred_df["pred_delay_hours"] = np.round(y_pred, 2)
    pred_df["abs_error_hours"] = np.round(np.abs(y_test - y_pred), 2)

    importances = {
        col: round(float(val), 4)
        for col, val in sorted(
            zip(FEATURE_COLUMNS, model.feature_importances_), key=lambda kv: -kv[1]
        )
    }

    mean_sim_ms = float(np.mean(sim_times_ms))
    metrics = {
        "model": "GradientBoostingRegressor (log1p target)",
        "n_train": int(n_train),
        "n_test": int(n_test),
        "held_out_r2": round(r2, 4),
        "held_out_mae_hours": round(mae, 2),
        "held_out_rmse_hours": round(rmse, 2),
        "held_out_spearman_rank": round(spearman_val, 4),
        "mean_simulator_ms": round(mean_sim_ms, 2),
        "mean_surrogate_ms": round(inf_ms_per_scenario, 4),
        "speedup_factor": round(mean_sim_ms / max(inf_ms_per_scenario, 1e-4), 1),
    }

    return SurrogateEvaluationResult(
        model=model,
        dataset_df=dataset_df,
        predictions_df=pred_df,
        metrics=metrics,
        feature_importances=importances,
    )
