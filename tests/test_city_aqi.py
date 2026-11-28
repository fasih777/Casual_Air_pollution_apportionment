from datetime import datetime, timedelta, timezone

from backend import city_aqi

NOW = datetime(2026, 11, 26, 13, 5, tzinfo=timezone.utc)


def hours(values):
    """values[0] is the newest hour."""
    top = NOW.replace(minute=0)
    return [(top - timedelta(hours=i), v) for i, v in enumerate(values) if v is not None]


def test_nowcast_constant_series():
    assert city_aqi.nowcast(hours([40.0] * 12), NOW) == 40.0


def test_nowcast_matches_epa_formula():
    vals = [60, 50, 40, 30, 20, 20, 20, 20, 20, 20, 20, 20]
    w = max(1 - (60 - 20) / 60, 0.5)  # 0.5 after the floor
    expected = sum(w ** i * v for i, v in enumerate(vals)) / sum(w ** i for i in range(12))
    assert abs(city_aqi.nowcast(hours(vals), NOW) - expected) < 1e-9


def test_nowcast_needs_two_of_three_recent_hours():
    assert city_aqi.nowcast(hours([40, None, None, 40, 40]), NOW) is None
    assert city_aqi.nowcast(hours([40, None, 40, 40]), NOW) is not None


def test_nowcast_rejects_stale_data():
    old = [(t - timedelta(hours=5), v) for t, v in hours([40] * 12)]
    assert city_aqi.nowcast(old, NOW) is None


def test_us_aqi_pm25_uses_2024_breakpoints():
    assert city_aqi.us_aqi_pm25(9.0) == 50
    assert city_aqi.us_aqi_pm25(35.4) == 100
    assert city_aqi.us_aqi_pm25(55.49) == 150  # truncated to 55.4


def _station(name, city, dist, aqi, pm25, sensor):
    return {"station": name, "city": city, "state": "S", "latitude": 17 + dist / 100, "longitude": 78.0,
            "distance_km": dist, "observed_at": "2026-11-26T12:30:00+00:00", "india_aqi_reported": aqi,
            "dominant": "pm2_5", "concentrations": {"pm2_5": pm25, "pm10": 100.0}, "pm25_sensor": sensor}


def test_city_reading_averages_city_stations_only():
    st = [_station("A", "Hyd", 2, 100, 60.0, 1), _station("B", "Hyd", 5, 200, 90.0, 2),
          _station("C", "Other", 4, 400, 300.0, 3)]
    series = {1: hours([30.0] * 12), 2: hours([50.0] * 12)}
    r = city_aqi.city_reading(17, 78, st, fetch=lambda sid: series.get(sid, []), now=NOW)
    assert r["city"] == "Hyd" and r["station_count"] == 2
    assert r["india_aqi"] == 150                      # mean of 100 and 200
    assert r["concentrations"]["pm2_5"] == 75.0       # 24-h mean
    us = round((city_aqi.us_aqi_pm25(30.0) + city_aqi.us_aqi_pm25(50.0)) / 2)
    assert r["us_aqi"] == us
    assert r["pm_views"]["us"]["pm2_5"] == 40.0
    assert "NowCast" in r["us_basis"]


def test_city_reading_falls_back_without_hourly():
    st = [_station("A", "Hyd", 2, 100, 60.0, 1)]
    r = city_aqi.city_reading(17, 78, st)
    assert r["us_aqi"] is not None and "24-hour" in r["us_basis"]


def test_city_reading_none_when_far():
    assert city_aqi.city_reading(17, 78, [_station("A", "Hyd", 45, 100, 60.0, 1)]) is None


def test_outlier_station_is_excluded_from_us_aqi():
    st = [_station(n, "Hyd", i + 1, 150, 70.0, i) for i, n in enumerate("ABCDE")]
    series = {0: hours([40.0] * 12), 1: hours([42.0] * 12), 2: hours([45.0] * 12), 3: hours([44.0] * 12), 4: hours([400.0] * 12)}
    r = city_aqi.city_reading(17, 78, st, fetch=lambda sid: series[sid], now=NOW)
    assert [x["station"] for x in r["rejected"]] == ["E"]
    assert r["us_aqi"] < 150


def test_parse_hours_uses_period_end():
    rows = [{"value": 33.0, "period": {"datetimeFrom": {"utc": "2026-11-26T11:00:00Z"}, "datetimeTo": {"utc": "2026-11-26T12:00:00Z"}}}]
    (when, v), = city_aqi.parse_hours(rows)
    assert when.hour == 12 and v == 33.0


def test_to_hourly_averages_quarter_hours_into_ending_hour():
    base = datetime(2026, 11, 26, 11, 0, tzinfo=timezone.utc)
    rows = [(base + timedelta(minutes=m), v) for m, v in [(15, 10.0), (30, 20.0), (45, 30.0), (60, 40.0), (75, 50.0)]]
    out = city_aqi.to_hourly(rows)
    assert out == [(base + timedelta(hours=1), 25.0), (base + timedelta(hours=2), 50.0)]


def test_too_few_hourly_stations_fall_back_to_24h():
    st = [_station(n, "Lko", i + 1, 160, 76.0, i) for i, n in enumerate("ABCDEF")]
    series = {0: hours([25.0] * 12), 1: hours([25.0] * 12)}
    r = city_aqi.city_reading(26, 80, st, fetch=lambda sid: series.get(sid, []), now=NOW)
    assert "24-hour" in r["us_basis"]
