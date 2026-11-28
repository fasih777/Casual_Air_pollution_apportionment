"""Station providers (OpenAQ, WAQI, CPCB), AQI scales and fusion, with fake HTTP."""

from datetime import datetime, timedelta, timezone

import pytest

from backend import aqi_scales, stations

NOW = datetime.now(timezone.utc)
ISO = (NOW - timedelta(minutes=40)).isoformat()
IST = (NOW + timedelta(hours=5, minutes=30) - timedelta(minutes=50)).strftime("%d-%m-%Y %H:%M:%S")


class Resp:
    def __init__(self, body):
        self.body = body

    def raise_for_status(self):
        pass

    def json(self):
        return self.body


class Router:
    def __init__(self, routes):
        self.routes, self.calls = routes, []

    def get(self, url, params=None, headers=None, timeout=None):
        self.calls.append((url, params, headers))
        for frag, body in self.routes.items():
            if frag in url:
                return Resp(body(params) if callable(body) else body)
        raise AssertionError(f"unexpected {url}")


def test_openaq_nearest_converts_units_and_picks_fresh_station():
    loc = {
        "id": 99, "name": "Zoo Park, Hyderabad - TSPCB", "coordinates": {"latitude": 17.35, "longitude": 78.45},
        "provider": {"name": "CPCB"}, "datetimeLast": {"utc": ISO},
        "sensors": [
            {"id": 1, "parameter": {"name": "pm25", "units": "µg/m³"}},
            {"id": 2, "parameter": {"name": "pm10", "units": "µg/m³"}},
            {"id": 3, "parameter": {"name": "no2", "units": "ppb"}},
        ],
    }
    http = Router({
        "/locations/99/latest": {"results": [
            {"sensorsId": 1, "value": 42.0, "datetime": {"utc": ISO}},
            {"sensorsId": 2, "value": 88.0, "datetime": {"utc": ISO}},
            {"sensorsId": 3, "value": 20.0, "datetime": {"utc": ISO}},
        ]},
        "/locations": {"results": [loc]},
    })
    r = stations.OpenAQ("k", session=http).nearest(17.385, 78.4867)
    assert r["station"].startswith("Zoo Park") and r["measured"]
    assert r["concentrations"] == {"pm2_5": 42.0, "pm10": 88.0, "nitrogen_dioxide": 37.6}
    assert http.calls[0][2]["X-API-Key"] == "k"
    assert 0 < r["distance_km"] < 10


def test_openaq_skips_stale_station():
    old = (NOW - timedelta(hours=9)).isoformat()
    http = Router({"/locations": {"results": [{"id": 1, "coordinates": {"latitude": 17.4, "longitude": 78.5}, "datetimeLast": {"utc": old}, "sensors": []}]}})
    assert stations.OpenAQ("k", session=http).nearest(17.385, 78.4867) is None


WAQI_FEED = {"status": "ok", "data": {
    "aqi": 152, "idx": 11284, "dominentpol": "pm25",
    "attributions": [{"name": "CPCB - India Central Pollution Control Board"}],
    "city": {"geo": [17.4, 78.46], "name": "ICRISAT Patancheru, Hyderabad"},
    "iaqi": {"pm25": {"v": 152}, "pm10": {"v": 61}, "t": {"v": 27}, "h": {"v": 60}, "w": {"v": 1.2}},
    "time": {"iso": ISO},
    "forecast": {"daily": {"pm25": [{"day": "2000-01-01", "avg": 1, "max": 1, "min": 1}, {"day": "2999-01-01", "avg": 140, "max": 160, "min": 90}]}},
}}


def test_waqi_feed_converts_subindex_to_concentration():
    r = stations.Waqi("t", session=Router({"/feed/geo:": WAQI_FEED})).nearest(17.385, 78.4867)
    assert r["us_aqi_reported"] == 152 and r["dominant"] == "pm2_5"
    assert r["concentrations"]["pm2_5"] == pytest.approx(57.4, abs=0.2)
    assert r["concentrations"]["pm10"] == pytest.approx(75.2, abs=0.2)
    assert r["forecast"][0]["pm25_aqi_avg"] == 140


def test_waqi_error_status_raises():
    with pytest.raises(RuntimeError):
        stations.Waqi("bad", session=Router({"/feed/": {"status": "error", "data": "Invalid key"}})).nearest(17, 78)


def test_cpcb_groups_records_and_returns_official_index():
    stations.Cpcb._refreshing = False
    stations.Cpcb._cache = (0.0, [])
    rec = lambda pid, avg: {"country": "India", "state": "Telangana", "city": "Hyderabad", "station": "Sanathnagar, Hyderabad - TSPCB",
                            "last_update": IST, "latitude": "17.4559", "longitude": "78.4332", "pollutant_id": pid,
                            "min_value": "10", "max_value": "200", "avg_value": avg}
    http = Router({"api.data.gov.in": {"total": 4, "records": [rec("PM2.5", "128"), rec("PM10", "95"), rec("NO2", "30"), rec("OZONE", "20")]}})
    cpcb = stations.Cpcb("key", session=http)
    cpcb.refresh_in_background = lambda: None  # keep the test deterministic
    with pytest.raises(RuntimeError):  # first request only starts the background download
        cpcb.nearest(17.385, 78.4867)
    cpcb.refresh()
    r = cpcb.nearest(17.385, 78.4867)
    assert r["india_aqi_reported"] == 128 and r["dominant"] == "pm2_5"
    assert r["concentrations"]["pm2_5"] == pytest.approx(69, abs=1.5)  # sub-index 128 -> ~69 µg/m³


def _st(provider, name, dist, conc, india=None, measured=True):
    return {"provider": provider, "network": provider.upper(), "station": name, "latitude": 17.4, "longitude": 78.4,
            "distance_km": dist, "observed_at": ISO, "concentrations": conc, "measured": measured,
            "india_aqi_reported": india, "dominant": "pm2_5"}


def test_compose_uses_official_cpcb_average_and_measured_pm():
    cpcb = [_st("cpcb", "A", 2.0, {"pm2_5": 60.0}, india=120, measured=False),
            _st("cpcb", "B", 4.0, {"pm2_5": 40.0}, india=80, measured=False),
            _st("cpcb", "Far", 18.0, {"pm2_5": 90.0}, india=250, measured=False)]
    openaq = [_st("openaq", "A", 2.0, {"pm2_5": 50.0, "pm10": 90.0}), _st("openaq", "C", 6.0, {"pm2_5": 30.0, "pm10": 70.0})]
    f = stations.compose(cpcb, openaq, None)
    # IDW over A (2 km) and B (4 km) only; the 18 km station is outside the area
    assert f["india_aqi"] == round((120 / 4 + 80 / 16) / (1 / 4 + 1 / 16))
    assert 46 < f["concentrations"]["pm2_5"] < 50 and f["basis"]["pm2_5"].startswith("measured")
    assert f["station"] == "A" and f["distance_km"] == 2.0
    assert {u["station"] for u in f["stations_used"]} == {"A", "B", "C"}


def test_compose_far_only_station_uses_nearest():
    f = stations.compose([_st("cpcb", "Far", 18.0, {"pm2_5": 90.0}, india=250, measured=False)], [], None)
    assert f["india_aqi"] == 250 and f["basis"]["pm2_5"].startswith("24-hour")


def test_compose_waqi_only_keeps_reported_us_aqi():
    w = {**_st("waqi", "W", 3.0, {"pm2_5": 57.4}, measured=False), "us_aqi_reported": 152, "dominant": "pm2_5"}
    f = stations.compose([], [], w)
    assert f["us_aqi"] == 152 and f["india_basis"].startswith("calculated")


def test_nearest_reading_without_keys(monkeypatch):
    for k in ("OPENAQ_API_KEY", "WAQI_TOKEN", "DATA_GOV_IN_KEY"):
        monkeypatch.delenv(k, raising=False)
    assert stations.nearest_reading(17.3, 78.4)["available"] is False


@pytest.mark.parametrize("conc,aqi,cat", [
    ({"pm2_5": 35.0}, 58, "Satisfactory"),
    ({"pm2_5": 95.0, "pm10": 120.0}, 215, "Poor"),
    ({"pm10": 450.0}, 425, "Severe"),
])
def test_india_aqi(conc, aqi, cat):
    value, _, _ = aqi_scales.india_aqi(conc)
    assert abs(value - aqi) <= 1 and aqi_scales.category(value, "in") == cat


def test_env_loader(tmp_path, monkeypatch):
    from backend.env import load_env

    monkeypatch.delenv("WAQI_TOKEN", raising=False)
    (tmp_path / ".env").write_text("# c\nWAQI_TOKEN='abc'\nEMPTY=\n")
    assert load_env(tmp_path / ".env") == ["WAQI_TOKEN"]
    import os
    assert os.environ["WAQI_TOKEN"] == "abc"
    monkeypatch.delenv("WAQI_TOKEN")


def test_openaq_converts_mg_per_m3():
    loc = {"id": 5, "name": "S", "coordinates": {"latitude": 17.37, "longitude": 78.5}, "datetimeLast": {"utc": ISO},
           "sensors": [{"id": 1, "parameter": {"name": "pm25", "units": "µg/m³"}}, {"id": 2, "parameter": {"name": "co", "units": "mg/m³"}}]}
    http = Router({"/locations/5/latest": {"results": [{"sensorsId": 1, "value": 30, "datetime": {"utc": ISO}},
                                                        {"sensorsId": 2, "value": 0.7, "datetime": {"utc": ISO}}]},
                   "/locations": {"results": [loc]}})
    r = stations.OpenAQ("k", session=http).nearest(17.385, 78.4867)
    assert r["concentrations"]["carbon_monoxide"] == 700.0


def test_outlier_sensor_is_dropped():
    openaq = [_st("openaq", "Nehru Nagar", 2.4, {"pm2_5": 64.0}), _st("openaq", "FTI Kidwai Nagar", 2.5, {"pm2_5": 11.2})]
    f = stations.compose([], openaq, None)
    assert f["concentrations"]["pm2_5"] == 64.0
    assert f["rejected"][0]["station"] == "FTI Kidwai Nagar"


def test_no_outlier_drop_with_single_value():
    kept, dropped = stations.clean_outliers([_st("openaq", "A", 1.0, {"pm2_5": 5.0})], [])
    assert len(kept) == 1 and not dropped
