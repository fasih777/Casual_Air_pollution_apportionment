"""Map endpoint: point planning, batched provider parsing and fallback."""

import importlib

from fastapi.testclient import TestClient

from backend import map_points


class FakeResponse:
    def __init__(self, body):
        self._body = body

    def raise_for_status(self):
        pass

    def json(self):
        return self._body


class FakeSession:
    def __init__(self):
        self.calls = []

    def get(self, url, params, timeout):
        self.calls.append(params)
        n = len(params["latitude"].split(","))
        return FakeResponse([
            {"latitude": 0, "longitude": 0, "current": {"time": "2026-11-05T16:00", "us_aqi": 100 + i, "pm2_5": 30.04 + i, "pm10": 50}}
            for i in range(n)
        ])


def test_plan_points_regional_view_adds_grid():
    points = map_points.plan_points(15, 76, 20, 82)  # around Hyderabad
    names = {p["name"] for p in points if p["kind"] == "city"}
    assert "Hyderabad" in names
    assert any(p["kind"] == "grid" for p in points)
    assert len(points) <= map_points.MAX_POINTS


def test_plan_points_continent_view_is_cities_only():
    points = map_points.plan_points(5, 65, 37, 98)  # India
    assert points and all(p["kind"] == "city" for p in points)


def test_fetch_current_batches_and_parses():
    session = FakeSession()
    planned = [{"name": f"c{i}", "latitude": i * 0.1, "longitude": 70.0, "kind": "city"} for i in range(60)]
    out = map_points.fetch_current(planned, session=session)
    assert len(session.calls) == 2  # 50 + 10
    assert out[0]["us_aqi"] == 100 and out[0]["pm2_5"] == 30.0
    assert out[0]["observed_at"] == "2026-11-05T16:00Z"


def test_map_endpoint_falls_back_to_recorded(tmp_path, monkeypatch):
    monkeypatch.setenv("SNAPSHOT_PATH", str(tmp_path / "s.json"))
    monkeypatch.setenv("OBSERVATION_DB_PATH", str(tmp_path / "o.sqlite3"))
    import backend.api as api

    api = importlib.reload(api)
    api.snapshot_store.save("Hyderabad, India", api.build_air_quality_response(
        17.385, 78.4867, {"timestamp": "t", "us_aqi": 90, "pm2_5": 25.0, "pm10": 40.0}, {"available": False}, "test"))

    def boom(points):
        raise RuntimeError("no network")

    monkeypatch.setattr(api.map_points, "fetch_current", boom)
    body = TestClient(api.app).get("/api/v1/map?south=15&west=76&north=20&east=82").json()
    assert body["data_status"]["mode"] == "recorded"
    assert body["points"][0]["name"] == "Hyderabad" and body["points"][0]["us_aqi"] == 90


def test_map_endpoint_rejects_bad_box():
    import backend.api as api

    assert TestClient(api.app).get("/api/v1/map?south=20&west=76&north=15&east=82").status_code == 422


def test_reverse_geocode_never_errors_when_provider_fails(monkeypatch):
    import backend.api as api

    class Broken:
        def reverse(self, *a):
            raise RuntimeError("offline")

    monkeypatch.setattr(api, "NominatimGeocoder", lambda: Broken())
    body = TestClient(api.app).get("/api/v1/reverse-geocode?latitude=17.39&longitude=78.44").json()
    assert body == {"label": None}
