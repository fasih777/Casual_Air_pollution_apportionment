import csv
from datetime import datetime, timedelta, timezone

from backend import study


class FakeOaq:
    def _get(self, path, **params):
        now = datetime.now(timezone.utc)
        if path == "/locations":
            low = params["monitor"] == "false"
            return {"results": [{
                "id": 7 if low else 1, "name": "Sensor X" if low else "ITO, Delhi - CPCB",
                "provider": {"name": "AirGradient" if low else "CPCB"},
                "coordinates": {"latitude": 28.62, "longitude": 77.21},
                "datetimeLast": {"utc": now.isoformat()},
                "sensors": [{"id": 70 if low else 10, "parameter": {"name": "pm25"}}, {"id": 11, "parameter": {"name": "pm10"}}],
            }, {
                "id": 2, "name": "Old copy", "provider": {"name": "CPCB"}, "coordinates": {"latitude": 28.6, "longitude": 77.2},
                "datetimeLast": {"utc": (now - timedelta(days=30)).isoformat()}, "sensors": [{"id": 20, "parameter": {"name": "pm25"}}],
            }]}
        return {"results": [{"value": 55.0, "period": {"datetimeTo": {"utc": "2026-11-26T10:00:00Z"}}, "coverage": {"percentComplete": 100}}]}


def test_plan_keeps_active_cpcb_and_delhi_low_cost(monkeypatch):
    monkeypatch.setattr(study, "CITIES", {"Delhi": (28.61, 77.21)})
    jobs = study.plan(FakeOaq())
    kinds = {(j["kind"], j["parameter"], j["sensor_id"]) for j in jobs}
    assert kinds == {("reference", "pm25", 10), ("reference", "pm10", 11), ("low_cost", "pm25", 70)}


def test_run_writes_csv(monkeypatch, tmp_path):
    monkeypatch.setattr(study, "CITIES", {"Delhi": (28.61, 77.21)})
    monkeypatch.setattr(study, "OUT_DIR", tmp_path)
    monkeypatch.setattr(study.stations, "configured", lambda: {"openaq": FakeOaq()})
    study._run()
    rows = list(csv.DictReader((tmp_path / "hourly_pm.csv").open()))
    assert study._state["phase"] == "done" and len(rows) == 3
    assert rows[0]["value"] == "55.0" and rows[0]["hour_end_utc"] == "2026-11-26T10:00:00Z"
