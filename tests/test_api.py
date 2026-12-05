"""Smoke and integration tests for Phase 5 FastAPI dashboard backend."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from ariadne.config import find_project_root
from app.server import app


def _study_region_ready() -> bool:
    root = find_project_root()
    return (root / "data" / "processed" / "study_region" / "hubs.csv").is_file()


@pytest.mark.skipif(not _study_region_ready(), reason="Study region data not built yet.")
def test_dashboard_api_endpoints() -> None:
    client = TestClient(app)

    r_index = client.get("/")
    assert r_index.status_code == 200
    assert "Ariadne" in r_index.text

    r_net = client.get("/api/network")
    assert r_net.status_code == 200
    net = r_net.json()
    assert len(net["hubs"]) == 111
    assert len(net["corridors"]) > 0

    r_shp = client.get("/api/shipments")
    assert r_shp.status_code == 200
    shps = r_shp.json()["shipments"]
    assert len(shps) > 0

    first_hub = net["hubs"][0]["id"]
    r_sim = client.post(
        "/api/simulate",
        json={
            "targetType": "hub",
            "targetId": first_hub,
            "startTimeH": 48,
            "durationH": 48,
            "capacityRemainingPct": 0,
            "policy": "P2",
        },
    )
    assert r_sim.status_code == 200
    sim = r_sim.json()
    assert len(sim["kpi"]) == 3
    assert len(sim["costs"]) == 7
    assert len(sim["comparisonBars"]) == 4
    assert len(sim["shipments"]) > 0
    assert "plannedPath" in sim["shipments"][0]

    r_bt = client.get("/api/phase4/backtest")
    assert r_bt.status_code == 200
    assert len(r_bt.json()["scenarios"]) == 15

    r_bn = client.get("/api/phase4/bottlenecks")
    assert r_bn.status_code == 200
    assert len(r_bn.json()["bottlenecks"]) <= 10

    for ep in ("/api/phase4/sensitivity", "/api/config"):
        res = client.get(ep)
        assert res.status_code == 200
