"""City air quality from CPCB stations, computed the official way.

Every number comes from the same set of CPCB monitoring stations:

* Indian AQI  CPCB's National AQI for each station (24-hour averages, published
              hourly via data.gov.in). The city value is the average of the
              station AQIs, which is how CPCB's daily AQI bulletin reports a city.
* PM2.5/PM10  The same stations' 24-hour average concentrations.
* US AQI      The US EPA's real-time method: NowCast PM2.5 (a weighted average of
              the last 12 hourly readings) converted with EPA's 2024 breakpoints.
              The hourly readings are the same CPCB stations, as republished by
              OpenAQ. The city value is the average of the station US AQIs.

US EPA does not publish any live data for India (the US Embassy monitors
stopped reporting in March 2025), so applying EPA's method to CPCB's
measurements is the honest way to give a US AQI.
"""

from __future__ import annotations

import logging
import math
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from statistics import median
from typing import Any, Callable, Optional

from backend import aqi_scales

log = logging.getLogger(__name__)

CITY_RADIUS_KM = 30.0       # the nearest CPCB station must be this close to use its city
MAX_NOWCAST_STATIONS = 20   # hourly series fetched per city (spread across the city)
SERIES_TTL_S = 30 * 60
LOCATIONS_TTL_S = 12 * 3600
MATCH_KM = 1.5              # an OpenAQ location this close to a CPCB station is the same monitor


# ---------------------------------------------------------------------------
# US EPA NowCast
# ---------------------------------------------------------------------------
def nowcast(hourly: list[tuple[datetime, float]], now: Optional[datetime] = None) -> Optional[float]:
    """EPA NowCast for PM2.5 or PM10 from (hour, µg/m³) readings.

    Uses the 12 hours up to the newest reading. Needs at least two of the three
    most recent hours, as EPA requires. Weight factor w = 1 - (max - min) / max,
    never below 0.5; NowCast = sum(w^i * c_i) / sum(w^i), i = hours ago.
    """
    if not hourly:
        return None
    by_hour: dict[datetime, float] = {}
    for when, value in hourly:
        if value is None or not math.isfinite(value) or value < 0:
            continue
        by_hour[when.replace(minute=0, second=0, microsecond=0)] = value
    if not by_hour:
        return None
    newest = max(by_hour)
    now = now or datetime.now(timezone.utc)
    if (now - newest).total_seconds() > 3 * 3600:
        return None  # stale: not a "current" reading any more
    window = {h: v for h, v in by_hour.items() if 0 <= (newest - h).total_seconds() / 3600 < 12}
    recent = sum(1 for h in window if (newest - h).total_seconds() / 3600 < 3)
    if recent < 2:
        return None
    values = list(window.values())
    hi, lo = max(values), min(values)
    w = 0.5 if hi <= 0 else max(1 - (hi - lo) / hi, 0.5)
    num = den = 0.0
    for h, v in window.items():
        i = round((newest - h).total_seconds() / 3600)
        num += (w ** i) * v
        den += w ** i
    return num / den if den else None


def us_aqi_pm25(conc: Optional[float]) -> Optional[int]:
    if conc is None:
        return None
    return aqi_scales._index(math.floor(conc * 10) / 10, aqi_scales.US_BREAKS["pm2_5"])  # EPA truncates to 0.1


# ---------------------------------------------------------------------------
# Hourly PM2.5 for CPCB stations (via OpenAQ, which republishes CPCB's hourly data)
# ---------------------------------------------------------------------------
class _Bucket:
    """Simple rate limiter so we stay well inside OpenAQ's 60 requests per minute."""

    def __init__(self, per_minute: int = 45):
        self.per_minute, self.calls, self.lock = per_minute, [], threading.Lock()

    def take(self) -> bool:
        with self.lock:
            now = time.monotonic()
            self.calls = [t for t in self.calls if now - t < 60]
            if len(self.calls) >= self.per_minute:
                return False
            self.calls.append(now)
            return True


class HourlyPm:
    _locations: tuple[float, list[dict]] = (0.0, [])
    _series: dict[int, tuple[float, list[tuple[datetime, float]]]] = {}
    _bucket = _Bucket()
    _lock = threading.Lock()

    def __init__(self, openaq: Any):
        self.oaq = openaq

    def india_monitors(self) -> list[dict]:
        """Reference monitors in India that report PM2.5, with their PM2.5 sensor id."""
        from backend.stations import _parse_time

        fetched, cached = HourlyPm._locations
        if cached and time.monotonic() - fetched < LOCATIONS_TTL_S:
            return cached
        out: list[dict] = []
        for page in range(1, 6):
            if not HourlyPm._bucket.take():
                break
            try:
                body = self.oaq._get("/locations", iso="IN", parameters_id=2, monitor="true", limit=1000, page=page)
            except Exception:
                body = self.oaq._get("/locations", bbox="68,6,98,37.5", parameters_id=2, monitor="true", limit=1000, page=page)
            results = body.get("results", [])
            for loc in results:
                c = loc.get("coordinates") or {}
                # OpenAQ keeps retired copies of many stations; only use ones reporting in the last 6 hours.
                last = _parse_time((loc.get("datetimeLast") or {}).get("utc"))
                if last is None or (datetime.now(timezone.utc) - last).total_seconds() > 6 * 3600:
                    continue
                sensor = next((s["id"] for s in loc.get("sensors", []) if (s.get("parameter") or {}).get("name") == "pm25"), None)
                if sensor is not None and c.get("latitude") is not None:
                    out.append({"id": loc["id"], "name": loc.get("name"), "latitude": c["latitude"], "longitude": c["longitude"],
                                "pm25_sensor": sensor, "last": last.timestamp()})
            if len(results) < 1000:
                break
        if out:
            HourlyPm._locations = (time.monotonic(), out)
        return out or cached

    def match(self, lat: float, lon: float, monitors: list[dict]) -> Optional[dict]:
        """The OpenAQ copy of a CPCB station: within MATCH_KM, preferring the one that reported most recently.

        The result carries every candidate sensor, best first, so a silent copy can be skipped.
        """
        from backend.stations import haversine_km

        near = [m for m in monitors if haversine_km(lat, lon, m["latitude"], m["longitude"]) <= MATCH_KM]
        if not near:
            return None
        near.sort(key=lambda m: (-m.get("last", 0), -m["id"]))
        return {**near[0], "pm25_sensors": [m["pm25_sensor"] for m in near[:3]]}

    def series_any(self, sensors: list[int]) -> list[tuple[datetime, float]]:
        """Hourly series from the first candidate sensor that has data."""
        for sid in sensors:
            points = self.series(sid)
            if points:
                return points
        return []

    def series(self, sensor_id: int) -> list[tuple[datetime, float]]:
        """Last ~14 hourly PM2.5 values for one sensor (cached for 30 minutes)."""
        hit = HourlyPm._series.get(sensor_id)
        if hit and time.monotonic() - hit[0] < SERIES_TTL_S:
            return hit[1]
        if not HourlyPm._bucket.take():
            return hit[1] if hit else []
        now = datetime.now(timezone.utc)
        # Raw readings (CPCB reports every 15 minutes) are fresher than OpenAQ's hourly
        # aggregates, which lag by an extra hour; we average them into hours ourselves.
        body = self.oaq._get(
            f"/sensors/{sensor_id}/measurements",
            datetime_from=(now - timedelta(hours=14)).strftime("%Y-%m-%dT%H:%M:%SZ"),
            datetime_to=now.strftime("%Y-%m-%dT%H:%M:%SZ"),
            limit=200,
        )
        points = to_hourly(parse_hours(body.get("results", [])))
        if not points and HourlyPm._bucket.take():
            # Some stations only appear in OpenAQ's hourly aggregates.
            body = self.oaq._get(
                f"/sensors/{sensor_id}/hours",
                datetime_from=(now - timedelta(hours=14)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                datetime_to=now.strftime("%Y-%m-%dT%H:%M:%SZ"),
                limit=48,
            )
            points = parse_hours(body.get("results", []))
        if not points:
            # Don't hold on to an empty answer for long: the station may just be late.
            HourlyPm._series[sensor_id] = (time.monotonic() - SERIES_TTL_S + 300, points)
            return points
        HourlyPm._series[sensor_id] = (time.monotonic(), points)
        return points


def to_hourly(readings: list[tuple[datetime, float]]) -> list[tuple[datetime, float]]:
    """Average sub-hourly readings into hours, each labelled by the hour it ends (EPA/CPCB style)."""
    buckets: dict[datetime, list[float]] = {}
    for when, value in readings:
        top = when.replace(minute=0, second=0, microsecond=0)
        end = top if when == top else top + timedelta(hours=1)
        buckets.setdefault(end, []).append(value)
    return sorted((h, sum(v) / len(v)) for h, v in buckets.items())


def parse_hours(results: list[dict]) -> list[tuple[datetime, float]]:
    from backend.stations import _num, _parse_time

    points = []
    for r in results:
        period = r.get("period") or {}
        # An hourly average is labelled by the hour it ends, as EPA and CPCB do.
        when = _parse_time(((period.get("datetimeTo") or {}).get("utc")) or ((r.get("datetime") or {}).get("utc")))
        value = _num(r.get("value"))
        if when is not None and value is not None:
            points.append((when, value))
    return points


# ---------------------------------------------------------------------------
# City reading
# ---------------------------------------------------------------------------
def _spread(stations: list[dict], k: int) -> list[dict]:
    """Up to k stations spread around the city (by bearing from its centre), not just the nearest ones."""
    if len(stations) <= k:
        return stations
    clat = sum(s["latitude"] for s in stations) / len(stations)
    clon = sum(s["longitude"] for s in stations) / len(stations)
    ordered = sorted(stations, key=lambda s: math.atan2(s["latitude"] - clat, s["longitude"] - clon))
    step = len(ordered) / k
    return [ordered[int(i * step)] for i in range(k)]


def _drop_outliers(values: dict[str, float]) -> tuple[dict[str, float], dict[str, float]]:
    """Ignore a station reading under a third or over three times the city median (a stuck or faulty sensor)."""
    if len(values) < 4:
        return values, {}
    m = median(values.values())
    keep = {k: v for k, v in values.items() if m / 3 <= v <= m * 3}
    return keep, {k: v for k, v in values.items() if k not in keep}


def city_reading(lat: float, lon: float, cpcb_stations: list[dict], hourly: Optional[HourlyPm] = None,
                 pool_size: int = 8, fetch: Optional[Callable[[int], list]] = None,
                 now: Optional[datetime] = None) -> Optional[dict]:
    """The city's air quality from all its CPCB stations; None when no CPCB station is near.

    cpcb_stations: valid, fresh CPCB stations (see Cpcb.valid_stations), each with
    distance_km from (lat, lon).
    """
    if not cpcb_stations:
        return None
    nearest = min(cpcb_stations, key=lambda s: s["distance_km"])
    if nearest["distance_km"] > CITY_RADIUS_KM:
        return None
    city, state = nearest.get("city"), nearest.get("state")
    members = [s for s in cpcb_stations if s.get("city") == city and s.get("state") == state] or [nearest]
    members.sort(key=lambda s: s["distance_km"])

    # --- Indian AQI: average of station AQIs (CPCB bulletin method) ---------
    india_values = [s["india_aqi_reported"] for s in members]
    india = round(sum(india_values) / len(india_values))
    doms: dict[str, int] = {}
    for s in members:
        doms[s["dominant"]] = doms.get(s["dominant"], 0) + 1
    india_dom = max(doms, key=doms.get)

    def mean(key: str) -> Optional[float]:
        vals = [s["concentrations"].get(key) for s in members if s["concentrations"].get(key) is not None]
        return round(sum(vals) / len(vals), 1) if vals else None

    pm24 = {"pm2_5": mean("pm2_5"), "pm10": mean("pm10")}

    # --- US AQI: EPA NowCast on the same stations' hourly PM2.5 -------------
    nowcasts: dict[str, float] = {}
    latest_hour: dict[str, float] = {}
    hour_time: Optional[datetime] = None
    diag: dict[str, Any] = {"picked": 0, "matched": 0, "with_data": 0, "fresh": 0, "newest_hour_age_h": []}
    if hourly is not None or fetch is not None:
        try:
            monitors = hourly.india_monitors() if hourly is not None else []
            candidates = []
            for s in members:
                m = hourly.match(s["latitude"], s["longitude"], monitors) if hourly is not None else {"pm25_sensor": s.get("pm25_sensor")}
                if m and m.get("pm25_sensor") is not None:
                    candidates.append({**s, "_sensor": m.get("pm25_sensors") or [m["pm25_sensor"]]})
            spread = _spread(candidates, MAX_NOWCAST_STATIONS)
            diag["picked"] = len(members)
            picks = [(s, s["_sensor"]) for s in spread]
            diag["matched"] = len(picks)
            get = (lambda ids: fetch(ids[0])) if fetch else hourly.series_any
            with ThreadPoolExecutor(max_workers=pool_size) as pool:
                results = list(pool.map(lambda p: (p[0], _safe(get, p[1])), picks))
            for s, series in results:
                diag.setdefault("series", []).append([s["station"][:30], s["_sensor"] if "_sensor" in s else None, len(series)])
                if series:
                    diag["with_data"] += 1
                    age = ((now or datetime.now(timezone.utc)) - max(t for t, _ in series)).total_seconds() / 3600
                    diag["newest_hour_age_h"].append(round(age, 1))
                nc = nowcast(series, now)
                if nc is not None:
                    diag["fresh"] += 1
                    nowcasts[s["station"]] = nc
                    when, value = max(series, key=lambda x: x[0])
                    latest_hour[s["station"]] = value
                    hour_time = max(hour_time, when) if hour_time else when
        except Exception as error:  # hourly data is a bonus; never break the official index
            log.warning("Hourly PM2.5 for NowCast failed: %s", error)

    nowcasts, outliers = _drop_outliers(nowcasts)
    # A city value from one or two stations out of many can be badly unrepresentative.
    if nowcasts and len(nowcasts) < min(3, len(members)) and len(nowcasts) < 0.5 * len(members):
        diag["too_few"] = len(nowcasts)
        nowcasts, latest_hour, hour_time = {}, {}, None
    station_us = {name: us_aqi_pm25(v) for name, v in nowcasts.items()}
    if station_us:
        us = round(sum(station_us.values()) / len(station_us))
        nowcast_pm = round(sum(nowcasts.values()) / len(nowcasts), 1)
        hour_vals = [v for k, v in latest_hour.items() if k in nowcasts]
        hour_pm = round(sum(hour_vals) / len(hour_vals), 1) if hour_vals else None
        us_basis = f"US EPA NowCast (last 12 hours of PM2.5), average of {len(station_us)} CPCB station{'s' if len(station_us) > 1 else ''}"
    else:
        us = aqi_scales.us_aqi(pm24)[0]
        nowcast_pm, hour_pm = None, None
        us_basis = "US EPA breakpoints applied to CPCB's 24-hour averages (hourly data unavailable)"

    india_time = max(s["observed_at"] for s in members)
    used = [
        {
            "station": s["station"], "provider": "cpcb", "distance_km": s["distance_km"], "observed_at": s["observed_at"],
            "india_aqi": s["india_aqi_reported"], "pm2_5": s["concentrations"].get("pm2_5"), "pm10": s["concentrations"].get("pm10"),
            "us_aqi": station_us.get(s["station"]),
            "pm2_5_nowcast": round(nowcasts[s["station"]], 1) if s["station"] in nowcasts else None,
            "excluded": s["station"] in outliers,
        }
        for s in members
    ]
    n = len(members)
    return {
        "available": True,
        "area": "city",
        "city": city,
        "state": state,
        "station_count": n,
        "station": nearest["station"],
        "network": "CPCB (Central Pollution Control Board)",
        "provider": "cpcb",
        "latitude": nearest["latitude"],
        "longitude": nearest["longitude"],
        "distance_km": nearest["distance_km"],
        "observed_at": india_time,
        "india_observed_at": india_time,
        "pm_observed_at": hour_time.isoformat() if hour_time else india_time,
        "stations_used": used,
        "concentrations": {"pm2_5": pm24["pm2_5"], "pm10": pm24["pm10"]},
        "pm_views": {
            "in": {"pm2_5": pm24["pm2_5"], "pm10": pm24["pm10"], "label": "24-hour average"},
            "us": {"pm2_5": nowcast_pm if nowcast_pm is not None else pm24["pm2_5"], "pm10": pm24["pm10"],
                   "label": "NowCast (last 12 h)" if nowcast_pm is not None else "24-hour average"},
            "hour": {"pm2_5": hour_pm, "observed_at": hour_time.isoformat() if hour_time else None},
        },
        "basis": {"pm2_5": "CPCB, 24-hour average of the city's stations", "pm10": "CPCB, 24-hour average of the city's stations"},
        "us_aqi": us,
        "us_category": aqi_scales.category(us, "us"),
        "us_dominant": "pm2_5" if station_us else aqi_scales.us_aqi(pm24)[1],
        "us_basis": us_basis,
        "india_aqi": india,
        "india_category": aqi_scales.category(india, "in"),
        "india_dominant": india_dom,
        "india_basis": f"official CPCB National AQI, average of {n} station{'s' if n > 1 else ''} in {city} (CPCB bulletin method)",
        "india_range": [min(india_values), max(india_values)],
        "weather": None,
        "forecast": [],
        "nowcast_diag": diag,
        "rejected": [{"station": k, "pm2_5": round(v, 1), "reason": "far from the city median"} for k, v in outliers.items()],
    }


def _safe(fn: Callable, arg: Any) -> list:
    try:
        return fn(arg) or []
    except Exception as error:
        log.info("Hourly series %s failed: %s", arg, error)
        return []
