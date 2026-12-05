"""Phase 5: FastAPI Backend for the Ariadne Interactive Digital Twin Dashboard.

Serves the Google Stitch HTML frontend at `/` and exposes live `/api/*` endpoints
backed directly by Ariadne's real study-region network, Natural Earth true-to-scale
African geography, Phase 4 exports, and live cascade + rerouting + cost engine.

Run from project root:
    conda run -n ard uvicorn app.server:app --reload --port 8000
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path
from typing import Any, Literal

import geopandas as gpd
import numpy as np
import pandas as pd
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ariadne.cascade import CascadeResult, run_cascade_simulation
from ariadne.config import load_config
from ariadne.disruption import Disruption, parse_edge_key
from ariadne.regions import load_country_boundaries
from ariadne.rerouter import compare_policies_on_scenario


class SimulateRequest(BaseModel):
    targetType: Literal["hub", "corridor", "node", "edge"] = "hub"
    targetId: str
    startTimeH: float = Field(default=48.0, ge=0.0, le=504.0)
    durationH: float = Field(default=48.0, ge=1.0, le=240.0)
    capacityRemainingPct: float = Field(default=0.0, ge=0.0, le=100.0)
    policy: Literal["P0", "P1", "P2"] = "P2"


def _geom_to_svg_path(geom, project_fn) -> str:
    """Convert a Shapely Polygon or MultiPolygon into an SVG path `d` string."""
    polys = []
    if geom is None or geom.is_empty:
        return ""
    if geom.geom_type == "Polygon":
        polys = [geom]
    elif geom.geom_type == "MultiPolygon":
        polys = list(geom.geoms)
    else:
        return ""

    parts: list[str] = []
    for poly in polys:
        coords = list(poly.exterior.coords)
        if len(coords) < 3:
            continue
        pts = [project_fn(float(lon), float(lat)) for lon, lat in coords]
        seg = " ".join(f"{'M' if i == 0 else 'L'} {x:.1f},{y:.1f}" for i, (x, y) in enumerate(pts))
        parts.append(seg + " Z")
    return " ".join(parts)


class TwinStore:
    """In-memory read-only store loaded once from data/processed/ and config/parameters.yaml."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.config = load_config(root / "config" / "parameters.yaml")
        sdir = root / "data" / "processed" / "study_region"
        p4dir = root / "data" / "processed" / "phase4"

        if not (sdir / "hubs.csv").is_file():
            raise RuntimeError(
                f"Missing study region data in {sdir}. Run scripts/generate_shipments.py first."
            )

        self.hubs_df = pd.read_csv(sdir / "hubs.csv")
        self.corridors_df = pd.read_csv(sdir / "corridors.csv")
        self.shipments_df = pd.read_csv(sdir / "shipments.csv")
        self.expected_total_cost_base = round(float(self.shipments_df["planned_total_cost_usd"].sum()), 2)

        # Precompute undisrupted baseline cascade once (~0.15s)
        self.baseline: CascadeResult = run_cascade_simulation(
            self.hubs_df, self.corridors_df, self.shipments_df, self.config, disruptions=[]
        )

        # Load real offline Natural Earth country polygons for the 7 study-region countries
        reg_cfg = self.config["network_rules"]["region_selection"]
        study_isos = set(reg_cfg["selected_study_region"]["countries"])
        plot_shp = root / reg_cfg.get("plot_shapefile", reg_cfg["boundary_shapefile"])
        if not plot_shp.is_file():
            plot_shp = root / reg_cfg["boundary_shapefile"]

        boundaries = load_country_boundaries(
            plot_shp,
            iso_columns_priority=list(reg_cfg["iso_columns_priority"]),
            iso_overrides=dict(reg_cfg["iso_overrides"]),
        )
        region_gdf = boundaries[boundaries["iso3"].isin(study_isos)].copy()

        # True-aspect proportional equirectangular projection into wide 1100x580 SVG canvas
        minx, miny, maxx, maxy = region_gdf.total_bounds
        lon_min = min(float(minx), float(self.hubs_df["lon"].min())) - 1.5
        lon_max = max(float(maxx), float(self.hubs_df["lon"].max())) + 1.5
        lat_min = min(float(miny), float(self.hubs_df["lat"].min())) - 1.5
        lat_max = max(float(maxy), float(self.hubs_df["lat"].max())) + 1.5

        mean_lat_rad = math.radians(0.5 * (lat_min + lat_max))
        cos_lat = math.cos(mean_lat_rad)

        vb_w, vb_h = 1100.0, 580.0
        pad_x, pad_y = 32.0, 26.0
        geo_w = (lon_max - lon_min) * cos_lat
        geo_h = lat_max - lat_min
        scale = min((vb_w - 2 * pad_x) / max(geo_w, 1e-6), (vb_h - 2 * pad_y) / max(geo_h, 1e-6))
        offset_x = (vb_w - geo_w * scale) * 0.5
        offset_y = (vb_h - geo_h * scale) * 0.5

        def project(lon: float, lat: float) -> tuple[float, float]:
            x = offset_x + (lon - lon_min) * cos_lat * scale
            y = offset_y + (lat_max - lat) * scale
            return round(x, 1), round(y, 1)

        self.project = project
        self.country_paths: list[dict[str, Any]] = []
        for row in region_gdf.itertuples(index=False):
            simp = row.geometry.simplify(0.06, preserve_topology=True)
            d_str = _geom_to_svg_path(simp, project)
            pt = simp.representative_point()
            lx, ly = project(float(pt.x), float(pt.y))
            self.country_paths.append(
                {
                    "iso3": str(row.iso3),
                    "d": d_str,
                    "labelX": lx,
                    "labelY": ly,
                }
            )

        self.hub_records: list[dict[str, Any]] = []
        self.hub_by_id: dict[str, dict[str, Any]] = {}
        for row in self.hubs_df.itertuples(index=False):
            hid = str(row.hub_id)
            short = str(row.name) if str(row.name) != "UNKNOWN" else hid
            iso = str(row.iso3)
            htype = str(row.hub_type)
            x, y = project(float(row.lon), float(row.lat))
            rec = {
                "id": hid,
                "name": f"{short} ({iso}) [{htype}]",
                "short": short,
                "iso3": iso,
                "type": htype,
                "lon": round(float(row.lon), 4),
                "lat": round(float(row.lat), 4),
                "x": x,
                "y": y,
            }
            self.hub_records.append(rec)
            self.hub_by_id[hid] = rec

        # Build corridor records (deduplicate symmetric undirected pairs for clean dropdown/map)
        self.corridor_records: list[dict[str, Any]] = []
        seen_undir: set[tuple[str, str, str]] = set()
        for row in self.corridors_df.itertuples(index=False):
            u, v, m = str(row.from_hub), str(row.to_hub), str(row.mode)
            key_u = (min(u, v), max(u, v), m)
            if key_u in seen_undir:
                continue
            seen_undir.add(key_u)
            u_short = self.hub_by_id.get(u, {}).get("short", u)
            v_short = self.hub_by_id.get(v, {}).get("short", v)
            self.corridor_records.append(
                {
                    "id": f"{u}|{v}|{m}",
                    "name": f"{u_short} -> {v_short} [{m}]",
                    "from": u,
                    "to": v,
                    "mode": m,
                    "length_km": round(float(row.length_km), 1),
                    "free_flow_time_h": round(float(row.free_flow_time_h), 2),
                }
            )

        # Load Phase 4 exports if present
        self.backtest_df = (
            pd.read_csv(p4dir / "backtest_scenarios.csv")
            if (p4dir / "backtest_scenarios.csv").is_file()
            else pd.DataFrame()
        )
        self.bottlenecks_df = (
            pd.read_csv(p4dir / "bottleneck_ranking.csv")
            if (p4dir / "bottleneck_ranking.csv").is_file()
            else pd.DataFrame()
        )
        self.sensitivity_df = (
            pd.read_csv(p4dir / "sensitivity_sweep.csv")
            if (p4dir / "sensitivity_sweep.csv").is_file()
            else pd.DataFrame()
        )
        self.study_summary = (
            json.loads((p4dir / "study_summary.json").read_text(encoding="utf-8"))
            if (p4dir / "study_summary.json").is_file()
            else {}
        )

        self.default_shipments = self._format_baseline_shipments(limit=120)

    def _mode_chain_label(self, modes: list[str]) -> str:
        if not modes:
            return "—"
        dedup = [modes[0]]
        for m in modes[1:]:
            if m != dedup[-1]:
                dedup.append(m)
        return " -> ".join(m.upper() if m == "iww" else m.capitalize() for m in dedup)

    def _format_baseline_shipments(self, limit: int = 120) -> list[dict[str, Any]]:
        ordered = self.shipments_df.sort_values(
            by=["planned_n_transfers", "planned_n_hops", "planned_total_cost_usd"],
            ascending=[False, False, False],
        ).head(limit)
        out: list[dict[str, Any]] = []
        for row in ordered.itertuples(index=False):
            hubs_seq = json.loads(row.planned_path_hubs)
            modes_seq = json.loads(row.planned_path_modes)
            mode_lbl = self._mode_chain_label(modes_seq)
            out.append(
                {
                    "id": str(row.shipment_id),
                    "origin": str(row.origin_hub),
                    "dest": str(row.dest_hub),
                    "status": "Delivered",
                    "plannedMode": mode_lbl,
                    "reroutedMode": mode_lbl,
                    "rerouted": False,
                    "delayH": 0.0,
                    "cost": round(float(row.planned_total_cost_usd), 0),
                    "totalHours": max(1, int(round(float(row.planned_transit_time_h)))),
                    "plannedPath": hubs_seq,
                    "path": hubs_seq,
                    "verifications": {"V1": True, "V2": True, "V3": True, "V4": True, "V5": True, "V6": True},
                }
            )
        return out


app = FastAPI(title="Ariadne Digital Twin API", version="1.1.0")
_store: TwinStore | None = None


def get_store() -> TwinStore:
    global _store
    if _store is None:
        _store = TwinStore(ROOT)
    return _store


static_dir = ROOT / "app" / "static"
if static_dir.is_dir():
    app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")


@app.get("/")
def serve_index() -> FileResponse:
    index_path = ROOT / "app" / "static" / "index.html"
    if not index_path.is_file():
        raise HTTPException(status_code=404, detail="Frontend index.html not found")
    return FileResponse(index_path)


@app.get("/api/network")
def api_network() -> dict[str, Any]:
    store = get_store()
    return {
        "hubs": store.hub_records,
        "corridors": store.corridor_records,
        "country_paths": store.country_paths,
    }


@app.get("/api/shipments")
def api_shipments() -> dict[str, Any]:
    store = get_store()
    return {"shipments": store.default_shipments}


@app.get("/api/shipment/{shipment_id}/track")
def api_shipment_track(shipment_id: str, time_h: float = 48.0) -> dict[str, Any]:
    store = get_store()
    sub = store.shipments_df[store.shipments_df["shipment_id"] == shipment_id]
    if sub.empty:
        raise HTTPException(status_code=404, detail=f"Shipment {shipment_id} not found")
    row = sub.iloc[0]
    hubs_seq = json.loads(row["planned_path_hubs"])
    total_h = max(1.0, float(row["planned_transit_time_h"]))
    frac = max(0.0, min(1.0, float(time_h) / total_h))
    return {
        "shipment_id": shipment_id,
        "origin": str(row["origin_hub"]),
        "dest": str(row["dest_hub"]),
        "path": hubs_seq,
        "time_h": float(time_h),
        "totalHours": int(round(total_h)),
        "progress_frac": round(frac, 4),
    }


@app.post("/api/simulate")
def api_simulate(req: SimulateRequest) -> dict[str, Any]:
    store = get_store()
    t_type = "node" if req.targetType in ("hub", "node") else "edge"
    target_id = req.targetId

    if t_type == "node":
        if target_id not in store.hub_by_id:
            target_id = store.hub_records[0]["id"]
        hrec = store.hub_by_id[target_id]
        mode = "maritime" if hrec["type"] == "seaport" else ("air" if hrec["type"] == "airport" else "iww")
        target_label = hrec["name"]
    else:
        if "|" not in target_id:
            target_id = store.corridor_records[0]["id"]
        u, v, mode = parse_edge_key(target_id)
        u_short = store.hub_by_id.get(u, {}).get("short", u)
        v_short = store.hub_by_id.get(v, {}).get("short", v)
        target_label = f"{u_short} -> {v_short} [{mode}]"

    disruption = Disruption(
        disruption_id="LIVE_SIM",
        target_type=t_type,
        target_id=target_id,
        start_time_h=float(req.startTimeH),
        duration_h=float(req.durationH),
        capacity_multiplier=round(float(req.capacityRemainingPct) / 100.0, 4),
        mode=mode,
        cause="interactive_dashboard",
    )

    pol_map = compare_policies_on_scenario(
        hubs_df=store.hubs_df,
        corridors_df=store.corridors_df,
        shipments_df=store.shipments_df,
        disruptions=[disruption],
        config=store.config,
        baseline_result=store.baseline,
    )

    pol_labels = {
        "P0": "P0 (Do Nothing)",
        "P1": "P1 (Greedy)",
        "P2": "P2 (Capacity-Aware)",
    }
    kpi_rows = []
    comparison_bars = [
        {
            "label": "Expected (Plan)",
            "delayH": 0.0,
            "costUsd": round(store.expected_total_cost_base),
        }
    ]
    for pkey in ("P0", "P1", "P2"):
        m = pol_map[pkey].cascade_result.metrics
        cost_b = round(float(pol_map[pkey].cost_summary["totals_by_tier"]["base"]["total"]))
        delay_h = round(float(m["total_delay_hours"]), 1)
        kpi_rows.append(
            {
                "policy": pol_labels[pkey],
                "late": int(m["late_shipments"]),
                "delay": delay_h,
                "overloads": int(m["overloaded_secondary_edges"]),
                "infeasible": int(m["infeasible_count"]),
                "costBase": cost_b,
            }
        )
        comparison_bars.append(
            {
                "label": f"Actual ({pkey})",
                "delayH": delay_h,
                "costUsd": cost_b,
            }
        )

    sel = pol_map[req.policy]
    tots = sel.cost_summary["totals_by_tier"]
    sav = sel.cost_summary["net_saving_vs_p0"]
    cost_rows = [
        {"label": "Linehaul Freight", "low": round(tots["low"]["linehaul"]), "base": round(tots["base"]["linehaul"]), "high": round(tots["high"]["linehaul"])},
        {"label": "Transfer Handling", "low": round(tots["low"]["transfer_handling"]), "base": round(tots["base"]["transfer_handling"]), "high": round(tots["high"]["transfer_handling"])},
        {"label": "Delay Holding", "low": round(tots["low"]["delay_holding"]), "base": round(tots["base"]["delay_holding"]), "high": round(tots["high"]["delay_holding"])},
        {"label": "Expedite Premium", "low": round(tots["low"]["expedite_premium"]), "base": round(tots["base"]["expedite_premium"]), "high": round(tots["high"]["expedite_premium"])},
        {"label": "SLA Penalty", "low": round(tots["low"]["sla_penalty"]), "base": round(tots["base"]["sla_penalty"]), "high": round(tots["high"]["sla_penalty"])},
        {"label": "Total Scenario Cost", "low": round(tots["low"]["total"]), "base": round(tots["base"]["total"]), "high": round(tots["high"]["total"]), "bold": True},
        {"label": "Net Saving vs. P0", "low": round(sav.get("low", 0.0)), "base": round(sav.get("base", 0.0)), "high": round(sav.get("high", 0.0)), "bold": True},
    ]

    out_by_id = sel.cascade_result.shipment_outcomes_df.set_index("shipment_id").to_dict(orient="index")
    cost_by_id = sel.cost_summary["base_cost_df"].set_index("shipment_id")["total"].to_dict()
    affected_set = set(sel.affected_shipment_ids)

    cand_df = store.shipments_df.copy()
    cand_df["_is_rerouted"] = cand_df["shipment_id"].isin(sel.route_overrides).astype(int)
    cand_df["_has_hub_detour"] = [
        1
        if (
            str(r.shipment_id) in sel.route_overrides
            and sel.route_overrides[str(r.shipment_id)][0] != json.loads(r.planned_path_hubs)
        )
        else 0
        for r in cand_df.itertuples(index=False)
    ]
    cand_df["_is_aff"] = cand_df["shipment_id"].isin(affected_set).astype(int)
    cand_df["_delay"] = cand_df["shipment_id"].map(
        lambda sid: float(out_by_id[sid]["delay_vs_baseline_h"])
        if np.isfinite(out_by_id[sid]["delay_vs_baseline_h"])
        else 999.0
    )
    # Surface shipments with an actual hub detour FIRST so the map immediately shows original vs new route!
    cand_df = cand_df.sort_values(
        by=["_has_hub_detour", "_is_rerouted", "_is_aff", "_delay", "planned_n_hops"],
        ascending=[False, False, False, False, False],
    ).head(80)

    shp_rows: list[dict[str, Any]] = []
    for row in cand_df.itertuples(index=False):
        sid = str(row.shipment_id)
        planned_h = json.loads(row.planned_path_hubs)
        planned_m = json.loads(row.planned_path_modes)
        was_rerouted = sid in sel.route_overrides
        if was_rerouted:
            actual_h, actual_m = sel.route_overrides[sid]
        else:
            actual_h, actual_m = planned_h, planned_m

        out_rec = out_by_id[sid]
        delay_h = float(out_rec["delay_vs_baseline_h"]) if np.isfinite(out_rec["delay_vs_baseline_h"]) else 0.0
        verif = sel.verifications.get(sid)
        checks = verif.checks if verif is not None else {"V1": True, "V2": True, "V3": True, "V4": True, "V5": not bool(out_rec["is_late"]), "V6": True}

        shp_rows.append(
            {
                "id": sid,
                "origin": str(row.origin_hub),
                "dest": str(row.dest_hub),
                "status": str(out_rec["status"]).capitalize(),
                "plannedMode": store._mode_chain_label(planned_m),
                "reroutedMode": store._mode_chain_label(actual_m),
                "rerouted": bool(was_rerouted and (actual_h != planned_h or actual_m != planned_m)),
                "delayH": round(delay_h, 1),
                "cost": round(float(cost_by_id.get(sid, row.planned_total_cost_usd)), 0),
                "totalHours": max(1, int(round(float(row.planned_transit_time_h) + delay_h))),
                "plannedPath": planned_h,
                "path": actual_h,
                "verifications": checks,
            }
        )

    return {
        "targetLabel": target_label,
        "policy": req.policy,
        "affectedCount": len(affected_set),
        "kpi": kpi_rows,
        "costs": cost_rows,
        "comparisonBars": comparison_bars,
        "shipments": shp_rows,
    }


@app.get("/api/phase4/backtest")
def api_phase4_backtest() -> dict[str, Any]:
    """Return strictly 15 backtest rows: top 5 impactful scenarios x 3 policies (5 each for P0, P1, P2)."""
    store = get_store()
    df = store.backtest_df
    if df.empty:
        return {"scenarios": [], "byScenario": [], "summary": store.study_summary}

    # Pick the top 5 scenarios by P0 delay hours (most meaningful scenarios to compare P0 vs P1 vs P2)
    p0_ranked = (
        df[df["policy"] == "P0"]
        .sort_values(by=["total_delay_hours", "affected"], ascending=[False, False])
        .head(5)["scenario_id"]
        .tolist()
    )
    sub = df[df["scenario_id"].isin(p0_ranked)].copy()

    rows_15: list[dict[str, Any]] = []
    by_scenario: list[dict[str, Any]] = []

    for sid in p0_ranked:
        grp = sub[sub["scenario_id"] == sid]
        by_pol = grp.set_index("policy").to_dict(orient="index")
        p0 = by_pol.get("P0", {})
        p1 = by_pol.get("P1", {})
        p2 = by_pol.get("P2", {})

        short_id = str(sid).replace("SCRIPT_", "").replace("_", " ").title()[:22]
        by_scenario.append(
            {
                "id": str(sid),
                "shortLabel": short_id,
                "p0Delay": round(float(p0.get("total_delay_hours", 0.0)), 1),
                "p1Delay": round(float(p1.get("total_delay_hours", 0.0)), 1),
                "p2Delay": round(float(p2.get("total_delay_hours", 0.0)), 1),
                "p0Cost": round(float(p0.get("cost_base_usd", 0.0)), 0),
                "p1Cost": round(float(p1.get("cost_base_usd", 0.0)), 0),
                "p2Cost": round(float(p2.get("cost_base_usd", 0.0)), 0),
                "p1Saving": round(float(p1.get("saving_vs_p0_base_usd", 0.0)), 0),
                "p2Saving": round(float(p2.get("saving_vs_p0_base_usd", 0.0)), 0),
            }
        )

        for pol in ("P0", "P1", "P2"):
            rec = by_pol.get(pol)
            if not rec:
                continue
            suite_lbl = "Scripted" if str(rec.get("suite")) == "scripted" else "Random ML-1"
            mode_raw = str(rec.get("mode", "maritime"))
            mode_lbl = "IWW" if mode_raw.lower() == "iww" else mode_raw.capitalize()
            rows_15.append(
                {
                    "id": str(sid),
                    "suite": suite_lbl,
                    "mode": mode_lbl,
                    "target": str(rec.get("target_id", "")),
                    "dur": int(round(float(rec.get("duration_h", 0)))),
                    "policy": pol,
                    "affected": int(rec.get("affected", 0)),
                    "rerouted": int(rec.get("rerouted", 0)),
                    "infeasible": int(rec.get("infeasible", 0)),
                    "late": int(rec.get("late_shipments", 0)),
                    "delay": round(float(rec.get("total_delay_hours", 0.0)), 1),
                    "overloads": int(rec.get("overloaded_secondary_edges", 0)),
                    "costBase": round(float(rec.get("cost_base_usd", 0.0)), 0),
                    "savingBase": round(float(rec.get("saving_vs_p0_base_usd", 0.0)), 0),
                }
            )

    return {"scenarios": rows_15, "byScenario": by_scenario, "summary": store.study_summary}


@app.get("/api/phase4/bottlenecks")
def api_phase4_bottlenecks() -> dict[str, Any]:
    """Return strictly Top 10 network bottlenecks (48h full closure, P0 vs P2)."""
    store = get_store()
    df = store.bottlenecks_df.head(10)
    if df.empty:
        return {"bottlenecks": []}

    rows = []
    for rank, row in enumerate(df.itertuples(index=False), start=1):
        el_type = "Hub" if str(row.element_type) == "node" else "Corridor"
        rows.append(
            {
                "rank": rank,
                "type": el_type,
                "targetId": str(row.target_id),
                "name": str(row.label),
                "mode": str(row.mode_or_type),
                "shipments": int(row.baseline_shipments_touching),
                "p0Delay": round(float(row.p0_delay_hours), 1),
                "p2Delay": round(float(row.p2_residual_delay_hours), 1),
                "reduction": round(float(row.p2_delay_reduction_pct), 1),
                "infeasible": int(row.p2_infeasible),
            }
        )
    return {"bottlenecks": rows}


@app.get("/api/phase4/sensitivity")
def api_phase4_sensitivity() -> dict[str, Any]:
    store = get_store()
    df = store.sensitivity_df
    if df.empty:
        return {"sensitivity": []}

    rows = []
    for pt, grp in df.groupby("sweep_point", sort=False):
        by_pol = grp.set_index("policy").to_dict(orient="index")
        p1 = by_pol.get("P1", {})
        p2 = by_pol.get("P2", {})
        rows.append(
            {
                "point": str(pt),
                "p1Overloads": int(p1.get("overloaded_secondary_edges", 0)),
                "p2Overloads": int(p2.get("overloaded_secondary_edges", 0)),
                "p1Delay": round(float(p1.get("total_delay_hours", 0.0)), 2),
                "p2Delay": round(float(p2.get("total_delay_hours", 0.0)), 2),
            }
        )
    return {"sensitivity": rows}


@app.get("/api/config")
def api_config() -> dict[str, Any]:
    store = get_store()
    cfg = store.config
    sp = cfg["speeds_kmh"]
    lh = cfg["linehaul_cost_usd_per_tkm"]
    bpr = cfg["congestion_bpr"]
    cap = cfg["capacity"]
    sim = cfg["simulation"]

    rows = [
        {"group": "Free-Flow Speeds", "param": "road_by_highway_class / modes", "value": f"Road 80->25, Rail {sp['rail']['default_kmh']}, Sea {sp['maritime']['default_kmh']}, IWW {sp['iww']['default_kmh']}, Air {sp['air']['default_kmh']} km/h", "provenance": "Cited"},
        {"group": "Linehaul Freight Costs", "param": "USD / tonne-km (low/base/high)", "value": f"Sea {lh['maritime']['base']}, IWW {lh['iww']['base']}, Rail {lh['rail']['base']}, Road {lh['road']['base']}, Air {lh['air']['base']}", "provenance": "Cited Range"},
        {"group": "Seaport Turnaround", "param": "time_container_h + median fill", "value": f"AfTS-Db v3 (~69% populated); fallback {cfg['transfers']['seaport_time_h']['missing_fill_fallback_h']} h", "provenance": "Dataset + Assumed"},
        {"group": "Capacity Calibration", "param": "target_baseline_utilization", "value": f"{cap['target_baseline_utilization_base']*100:.0f}% base; sweep {cap['sensitivity_multipliers']['low']}x / {cap['sensitivity_multipliers']['base']}x / {cap['sensitivity_multipliers']['high']}x", "provenance": "Assumed"},
        {"group": "BPR Congestion", "param": "alpha / beta", "value": f"alpha={bpr['alpha']['base']} ({bpr['alpha']['low']}-{bpr['alpha']['high']}), beta={bpr['beta']['base']} ({bpr['beta']['low']}-{bpr['beta']['high']})", "provenance": "Cited (BPR)"},
        {"group": "Simulation Scale", "param": "seed / step / horizon / shipments", "value": f"seed={cfg['meta']['seed']}, dt={sim['step_hours']}h, {sim['horizon_days']}d, {sim['num_shipments']} shipments", "provenance": "Frozen"},
    ]
    return {"frozen_config": rows, "raw_config": cfg}
