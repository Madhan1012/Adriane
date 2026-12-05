"""Phase 2a: Disruption Injector and ML-1 Delay-Severity Model.

Supports:
- Node outages, edge outages, and partial capacity reductions (`0.0 <= capacity_multiplier < 1.0`).
- ML-1 delay-severity model: fits log-normal / Weibull distributions on real US DOT BTS
  airline delay records (with held-out KS test & pinball loss validation), falling back
  to a frozen parametric log-normal distribution when BTS CSV data is not present locally.
- Declared limitation: BTS data is air-only; non-air modes use the assumed scaling
  multipliers frozen in `config/parameters.yaml`.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Literal

import numpy as np
import pandas as pd
from scipy import stats


@dataclass(frozen=True)
class Disruption:
    """Represents a single node or edge disruption over [start_time_h, start_time_h + duration_h)."""

    disruption_id: str
    target_type: Literal["node", "edge"]
    target_id: str  # hub_id for node; "from_hub|to_hub|mode" for edge
    start_time_h: float
    duration_h: float
    capacity_multiplier: float  # 0.0 = full closure; (0, 1) = capacity cut
    mode: str = "hub"
    cause: str = "scripted"
    bidirectional: bool = True  # For edge disruptions, also affects reverse (to_hub|from_hub|mode)

    @property
    def end_time_h(self) -> float:
        return self.start_time_h + self.duration_h

    @property
    def is_closure(self) -> bool:
        return self.capacity_multiplier <= 0.0

    def is_active(self, time_h: float) -> bool:
        return self.start_time_h <= time_h < self.end_time_h

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["end_time_h"] = self.end_time_h
        return payload


def make_edge_key(from_hub: str, to_hub: str, mode: str) -> str:
    return f"{from_hub}|{to_hub}|{mode}"


def parse_edge_key(edge_key: str) -> tuple[str, str, str]:
    parts = edge_key.split("|")
    if len(parts) != 3:
        raise ValueError(f"Expected edge key 'from_hub|to_hub|mode', got: {edge_key!r}")
    return parts[0], parts[1], parts[2]


class DelaySeverityModel:
    """ML-1 delay-severity model (parametric log-normal/Weibull fit on BTS or fallback)."""

    def __init__(
        self,
        distribution: Literal["lognorm", "weibull"] = "lognorm",
        params: tuple[float, ...] | None = None,
        mode_multipliers: dict[str, float] | None = None,
        min_hours: float = 2.0,
        max_hours: float = 168.0,
        fitted_on_real_data: bool = False,
    ) -> None:
        self.distribution = distribution
        # Default parametric fallback: log-normal air disruption duration (median ~6 h, right tail)
        self.params: tuple[float, ...] = params if params is not None else (0.75, 0.0, 6.0)
        self.mode_multipliers: dict[str, float] = mode_multipliers or {
            "air": 1.0,
            "road": 1.5,
            "rail": 2.0,
            "iww": 2.5,
            "maritime": 3.0,
            "hub": 2.0,
        }
        self.min_hours = float(min_hours)
        self.max_hours = float(max_hours)
        self.fitted_on_real_data = fitted_on_real_data

    @classmethod
    def from_config(cls, config: dict[str, Any]) -> "DelaySeverityModel":
        mults = dict(config["simulation"]["disruption_non_air_duration_multipliers"])
        mults.pop("source", None)
        mults.setdefault("hub", 2.0)
        return cls(mode_multipliers={k: float(v) for k, v in mults.items()})

    @classmethod
    def fit_from_durations(
        cls,
        train_hours: np.ndarray,
        mode_multipliers: dict[str, float] | None = None,
    ) -> "DelaySeverityModel":
        """Fit log-normal and Weibull candidates via MLE on positive delay hours and select by KS."""
        arr = np.asarray(train_hours, dtype=np.float64)
        arr = arr[np.isfinite(arr) & (arr > 0)]
        if len(arr) < 10:
            raise ValueError("Need at least 10 positive delay observations to fit ML-1.")

        ln_params = stats.lognorm.fit(arr, floc=0.0)
        wb_params = stats.weibull_min.fit(arr, floc=0.0)
        ks_ln = stats.kstest(arr, "lognorm", args=ln_params).statistic
        ks_wb = stats.kstest(arr, "weibull_min", args=wb_params).statistic

        if ks_ln <= ks_wb:
            return cls(
                distribution="lognorm",
                params=tuple(float(x) for x in ln_params),
                mode_multipliers=mode_multipliers,
                fitted_on_real_data=True,
            )
        return cls(
            distribution="weibull",
            params=tuple(float(x) for x in wb_params),
            mode_multipliers=mode_multipliers,
            fitted_on_real_data=True,
        )

    @classmethod
    def fit_from_bts_csv(
        cls,
        csv_path: Path | str,
        delay_column: str = "ARR_DELAY",
        min_delay_minutes: float = 15.0,
        mode_multipliers: dict[str, float] | None = None,
    ) -> "DelaySeverityModel":
        """Fit ML-1 directly on a US DOT BTS Airline On-Time Performance CSV."""
        df = pd.read_csv(csv_path, usecols=[delay_column])
        mins = pd.to_numeric(df[delay_column], errors="coerce").dropna().to_numpy(dtype=np.float64)
        hours = mins[mins >= min_delay_minutes] / 60.0
        return cls.fit_from_durations(hours, mode_multipliers=mode_multipliers)

    def _scipy_dist(self):
        return stats.lognorm if self.distribution == "lognorm" else stats.weibull_min

    def validate_held_out(
        self,
        test_hours: np.ndarray,
        quantiles: tuple[float, ...] = (0.5, 0.8, 0.9),
    ) -> dict[str, Any]:
        """Evaluate fitted distribution on held-out positive delay hours (KS test + pinball loss)."""
        arr = np.asarray(test_hours, dtype=np.float64)
        arr = arr[np.isfinite(arr) & (arr > 0)]
        if len(arr) == 0:
            raise ValueError("Held-out test array contains no positive observations.")

        dist = self._scipy_dist()
        ks_res = stats.kstest(arr, dist.cdf, args=self.params)
        pinball: dict[str, float] = {}
        for q in quantiles:
            q_hat = float(dist.ppf(q, *self.params))
            diff = arr - q_hat
            loss = float(np.mean(np.maximum(q * diff, (q - 1.0) * diff)))
            pinball[f"q{int(q * 100)}"] = round(loss, 4)

        return {
            "distribution": self.distribution,
            "n_test": int(len(arr)),
            "ks_statistic": round(float(ks_res.statistic), 4),
            "ks_pvalue": round(float(ks_res.pvalue), 4),
            "pinball_loss_hours": pinball,
        }

    def sample_duration_and_severity(
        self,
        mode: str,
        rng: np.random.Generator,
        allow_partial_cut: bool = True,
    ) -> tuple[float, float]:
        """Sample (duration_h, capacity_multiplier) for the given transport mode."""
        dist = self._scipy_dist()
        u = float(rng.uniform(0.05, 0.98))
        base_h = float(dist.ppf(u, *self.params))
        mult = float(self.mode_multipliers.get(mode, self.mode_multipliers.get("hub", 2.0)))
        duration_h = float(np.clip(round(base_h * mult), self.min_hours, self.max_hours))

        if not allow_partial_cut:
            return duration_h, 0.0

        # Upper-tail events (>= 70th percentile) become full closures; moderate events become capacity cuts
        if u >= 0.70:
            cap_mult = 0.0
        elif u >= 0.40:
            cap_mult = 0.25
        else:
            cap_mult = 0.50
        return duration_h, cap_mult


def build_scripted_scenarios(
    hubs_df: pd.DataFrame,
    corridors_df: pd.DataFrame,
    shipments_df: pd.DataFrame,
) -> list[Disruption]:
    """Create reproducible high-impact scripted scenarios grounded in the study region's busiest elements."""
    import json

    hub_hits: dict[str, int] = {}
    edge_hits: dict[tuple[str, str, str], int] = {}
    for row in shipments_df.itertuples(index=False):
        h_seq = json.loads(row.planned_path_hubs)
        m_seq = json.loads(row.planned_path_modes)
        for h in h_seq:
            hub_hits[h] = hub_hits.get(h, 0) + 1
        for i, m in enumerate(m_seq):
            key = (h_seq[i], h_seq[i + 1], m)
            edge_hits[key] = edge_hits.get(key, 0) + 1

    hub_type = hubs_df.set_index("hub_id")["hub_type"].to_dict()
    scenarios: list[Disruption] = []

    # 1. Busiest seaport 48h full closure
    seaport_ranked = sorted(
        [(cnt, h) for h, cnt in hub_hits.items() if hub_type.get(h) == "seaport"],
        reverse=True,
    )
    if seaport_ranked:
        top_port = seaport_ranked[0][1]
        scenarios.append(
            Disruption(
                disruption_id="SCRIPT_SEAPORT_CLOSURE_48H",
                target_type="node",
                target_id=top_port,
                start_time_h=48.0,
                duration_h=48.0,
                capacity_multiplier=0.0,
                mode="maritime",
                cause="port_storm_closure",
            )
        )

    # 2. Busiest road corridor 36h capacity cut (25% remaining)
    road_ranked = sorted(
        [(cnt, k) for k, cnt in edge_hits.items() if k[2] == "road"],
        reverse=True,
    )
    if road_ranked:
        u, v, m = road_ranked[0][1]
        scenarios.append(
            Disruption(
                disruption_id="SCRIPT_ROAD_CAPACITY_CUT_36H",
                target_type="edge",
                target_id=make_edge_key(u, v, m),
                start_time_h=72.0,
                duration_h=36.0,
                capacity_multiplier=0.25,
                mode="road",
                cause="highway_flooding",
            )
        )

    # 3. Busiest maritime corridor 72h full closure
    mar_ranked = sorted(
        [(cnt, k) for k, cnt in edge_hits.items() if k[2] == "maritime"],
        reverse=True,
    )
    if mar_ranked:
        u, v, m = mar_ranked[0][1]
        scenarios.append(
            Disruption(
                disruption_id="SCRIPT_MARITIME_CORRIDOR_72H",
                target_type="edge",
                target_id=make_edge_key(u, v, m),
                start_time_h=60.0,
                duration_h=72.0,
                capacity_multiplier=0.0,
                mode="maritime",
                cause="channel_blockage",
            )
        )

    # 4. Busiest rail corridor 48h full closure (if rail has baseline traffic)
    rail_ranked = sorted(
        [(cnt, k) for k, cnt in edge_hits.items() if k[2] == "rail"],
        reverse=True,
    )
    if rail_ranked:
        u, v, m = rail_ranked[0][1]
        scenarios.append(
            Disruption(
                disruption_id="SCRIPT_RAIL_OUTAGE_48H",
                target_type="edge",
                target_id=make_edge_key(u, v, m),
                start_time_h=96.0,
                duration_h=48.0,
                capacity_multiplier=0.0,
                mode="rail",
                cause="rail_track_fault",
            )
        )

    return scenarios


def sample_random_disruptions(
    hubs_df: pd.DataFrame,
    corridors_df: pd.DataFrame,
    shipments_df: pd.DataFrame,
    config: dict[str, Any],
    n_scenarios: int | None = None,
    seed: int | None = None,
    model: DelaySeverityModel | None = None,
) -> list[Disruption]:
    """Sample seeded-random disruptions targeting active hubs and corridors."""
    import json

    seed_val = int(seed if seed is not None else config["meta"]["seed"])
    rng = np.random.default_rng(seed_val)
    count = int(n_scenarios if n_scenarios is not None else config["simulation"]["disruption_scenarios_random_count"])
    sev_model = model or DelaySeverityModel.from_config(config)

    # Restrict random targets to hubs/corridors actually carrying baseline shipments
    active_hubs: set[str] = set()
    active_edges: list[tuple[str, str, str]] = []
    seen_edges: set[tuple[str, str, str]] = set()
    for row in shipments_df.itertuples(index=False):
        h_seq = json.loads(row.planned_path_hubs)
        m_seq = json.loads(row.planned_path_modes)
        active_hubs.update(h_seq)
        for i, m in enumerate(m_seq):
            k = (h_seq[i], h_seq[i + 1], m)
            if k not in seen_edges:
                seen_edges.add(k)
                active_edges.append(k)

    hub_list = sorted(active_hubs)
    active_edges.sort()
    hub_type = hubs_df.set_index("hub_id")["hub_type"].to_dict()
    horizon_h = float(config["simulation"]["horizon_days"]) * 24.0
    max_start_h = horizon_h * 0.50

    disruptions: list[Disruption] = []
    for i in range(count):
        choose_node = (len(active_edges) == 0) or (len(hub_list) > 0 and float(rng.random()) < 0.45)
        start_h = float(rng.integers(12, max(13, int(max_start_h))))

        if choose_node:
            hid = hub_list[int(rng.integers(0, len(hub_list)))]
            htype = hub_type.get(hid, "hub")
            mode = "maritime" if htype == "seaport" else ("air" if htype == "airport" else "iww")
            dur_h, cap_mult = sev_model.sample_duration_and_severity(mode=mode, rng=rng)
            disruptions.append(
                Disruption(
                    disruption_id=f"RAND_{i + 1:03d}_NODE",
                    target_type="node",
                    target_id=hid,
                    start_time_h=start_h,
                    duration_h=dur_h,
                    capacity_multiplier=cap_mult,
                    mode=mode,
                    cause="ml1_sampled",
                )
            )
        else:
            u, v, m = active_edges[int(rng.integers(0, len(active_edges)))]
            dur_h, cap_mult = sev_model.sample_duration_and_severity(mode=m, rng=rng)
            disruptions.append(
                Disruption(
                    disruption_id=f"RAND_{i + 1:03d}_EDGE",
                    target_type="edge",
                    target_id=make_edge_key(u, v, m),
                    start_time_h=start_h,
                    duration_h=dur_h,
                    capacity_multiplier=cap_mult,
                    mode=m,
                    cause="ml1_sampled",
                )
            )

    return disruptions
