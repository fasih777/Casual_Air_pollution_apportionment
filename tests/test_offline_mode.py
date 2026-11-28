"""Recorded-data fallback, research endpoint and storage behaviour."""

import importlib

import pytest
from fastapi.testclient import TestClient

from backend.recorded import SnapshotStore, pm25_to_us_aqi
from backend.storage import ObservationStore


@pytest.fixture()
def offline_client(tmp_path, monkeypatch):
    monkeypatch.setenv("CAA_DATA_MODE", "offline")
    monkeypatch.setenv("SNAPSHOT_PATH", str(tmp_path / "snapshots.json"))
    monkeypatch.setenv("OBSERVATION_DB_PATH", str(tmp_path / "obs.sqlite3"))
    import backend.api as api

    api = importlib.reload(api)
    response = api.build_air_quality_response(
        17.385, 78.4867,
        {"timestamp": "2026-11-01T10:00:00+00:00", "us_aqi": 142, "pm2_5": 54.2, "pm10": 90.0,
         "nitrogen_dioxide": 40.0, "sulphur_dioxide": 8.0, "carbon_monoxide": 600.0, "dust": 5.0},
        {"available": False, "reason": "test"}, "test",
    )
    api.snapshot_store.save("Hyderabad, India", response)
    api.observation_store.save_many([
        {"latitude": 17.385, "longitude": 78.4867, "timestamp": f"2026-09-0{d}T00:00:00+00:00", "pm2_5": 30.0 + d}
        for d in range(1, 8)
    ])
    yield TestClient(api.app)
    monkeypatch.delenv("CAA_DATA_MODE")
    importlib.reload(api)


def test_offline_serves_recorded_snapshot(offline_client):
    body = offline_client.get("/api/v1/air-quality?latitude=17.39&longitude=78.49").json()
    assert body["data_status"]["mode"] == "recorded"
    assert body["data_status"]["recorded_label"] == "Hyderabad, India"
    assert body["attribution_mode"] == "proxy_screening"
    assert body["causal_validity"] == "not_established"
    assert abs(sum(body["attribution"]["percentages"].values()) - 100) < 1e-6


def test_offline_far_location_returns_clear_error(offline_client):
    response = offline_client.get("/api/v1/air-quality?latitude=51.5&longitude=-0.12")
    assert response.status_code == 503
    assert "recorded" in response.json()["detail"]


def test_offline_history_uses_latest_recorded_window(offline_client):
    body = offline_client.get("/api/v1/history?latitude=17.385&longitude=78.4867&days=3").json()
    assert body["data_status"]["mode"] == "recorded"
    assert [p["pm2_5"] for p in body["history"]] == [35.0, 36.0, 37.0]


def test_meta_lists_recorded_locations(offline_client):
    body = offline_client.get("/api/v1/meta").json()
    assert body["data_mode"] == "offline"
    assert body["recorded_locations"][0]["label"] == "Hyderabad, India"


def test_research_endpoint_shape(offline_client):
    body = offline_client.get("/api/v1/research").json()
    assert len(body["tracers"]) == 4
    assert body["synthetic"]["true_beta"]["industry"] == 1.5


def test_store_deduplicates(tmp_path):
    store = ObservationStore(str(tmp_path / "o.sqlite3"))
    row = {"latitude": 1.0, "longitude": 2.0, "timestamp": "2026-01-01T00:00:00+00:00", "pm2_5": 5.0}
    store.save(row)
    store.save(row)
    assert len(store.latest_window(1.0, 2.0, 30)) == 1


def test_snapshot_store_keeps_latest_per_location(tmp_path):
    store = SnapshotStore(tmp_path / "s.json")
    base = {"location": {"latitude": 10.0, "longitude": 20.0}, "observed_at": "a"}
    store.save("X", base)
    store.save("X", {**base, "observed_at": "b"})
    assert [s["response"]["observed_at"] for s in store.all()] == ["b"]


@pytest.mark.parametrize("pm25,aqi", [(0, 0), (9.0, 50), (35.4, 100), (55.4, 150), (125.4, 200), (400, 500)])
def test_pm25_aqi_breakpoints(pm25, aqi):
    assert pm25_to_us_aqi(pm25) == aqi
