"""Real-time readings from ground monitoring stations.

Three providers, each optional (enabled by its key in .env):

* OpenAQ v3  (OPENAQ_API_KEY)   measured concentrations in µg/m³, worldwide,
                                 including India's CPCB stations.
* WAQI       (WAQI_TOKEN)        station AQI from aqicn.org, worldwide; per-pollutant
                                 values are US AQI sub-indices, converted back to µg/m³.
* CPCB       (DATA_GOV_IN_KEY)   India's official real-time feed via data.gov.in;
                                 values are Indian AQI sub-indices per pollutant.

``nearest_reading`` asks every configured provider, keeps fresh readings from
stations within 25 km, and fuses them: measured concentrations first, the
official Indian AQI from CPCB when available.
"""

from __future__ import annotations

import logging
import math
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from typing import Any, Optional

import requests

from backend import aqi_scales

log = logging.getLogger(__name__)

MAX_DISTANCE_KM = 25.0
MAX_AGE_HOURS = {"openaq": 3.0, "waqi": 4.0, "cpcb": 3.0}
TIMEOUT_S = 10
POLLUTANTS = ("pm2_5", "pm10", "nitrogen_dioxide", "sulphur_dioxide", "carbon_monoxide", "ozone")

# µg/m³ per ppm at 25 °C
PPM_TO_UGM3 = {"nitrogen_dioxide": 1880.0, "sulphur_dioxide": 2620.0, "ozone": 1960.0, "carbon_monoxide": 1145.0}


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * 6371.0 * math.asin(math.sqrt(a))


def _parse_time(value: Any) -> Optional[datetime]:
    if not value:
        return None
    text = str(value).strip()
    for fmt in ("%d-%m-%Y %H:%M:%S", "%Y-%m-%d %H:%M:%S"):
        try:
            # CPCB timestamps are Indian Standard Time without an offset.
            return datetime.strptime(text, fmt).replace(tzinfo=timezone.utc) - _IST
        except ValueError:
            pass
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


from datetime import timedelta  # noqa: E402

_IST = timedelta(hours=5, minutes=30)


def _age_hours(dt: Optional[datetime]) -> Optional[float]:
    return None if dt is None else (datetime.now(timezone.utc) - dt).total_seconds() / 3600


def _num(v: Any) -> Optional[float]:
    try:
        n = float(v)
    except (TypeError, ValueError):
        return None
    return n if math.isfinite(n) and n >= 0 else None


# ---------------------------------------------------------------------------
# OpenAQ
# ---------------------------------------------------------------------------
OPENAQ_NAMES = {"pm25": "pm2_5", "pm10": "pm10", "no2": "nitrogen_dioxide", "so2": "sulphur_dioxide",
                "co": "carbon_monoxide", "o3": "ozone"}


class OpenAQ:
    name = "openaq"
    base = "https://api.openaq.org/v3"

    def __init__(self, key: str, session: Any = requests):
        self.key, self.http = key, session

    def _get(self, path: str, **params: Any) -> dict:
        r = self.http.get(self.base + path, params=params, headers={"X-API-Key": self.key, "Accept": "application/json"}, timeout=TIMEOUT_S)
        r.raise_for_status()
        return r.json()

    def nearby(self, lat: float, lon: float, radius_km: float = MAX_DISTANCE_KM, max_stations: int = 3) -> list[dict]:
        """Fresh readings from the closest reference monitors (government-grade, not low-cost sensors)."""
        found = self._get("/locations", coordinates=f"{lat:.4f},{lon:.4f}", radius=int(min(radius_km, 25) * 1000),
                          limit=50, parameters_id=2, monitor="true")
        candidates = []
        for loc in found.get("results", []):
            age = _age_hours(_parse_time((loc.get("datetimeLast") or {}).get("utc")))
            c = loc.get("coordinates") or {}
            if age is None or age > MAX_AGE_HOURS["openaq"] or c.get("latitude") is None:
                continue
            candidates.append((haversine_km(lat, lon, c["latitude"], c["longitude"]), loc))
        out: list[dict] = []
        for dist, loc in sorted(candidates, key=lambda x: x[0]):
            if len(out) >= max_stations:
                break
            reading = self._latest(loc, dist)
            if reading:
                out.append(reading)
        return out

    def nearest(self, lat: float, lon: float) -> Optional[dict]:
        found = self.nearby(lat, lon, MAX_DISTANCE_KM, 1)
        return found[0] if found else None

    def _latest(self, loc: dict, dist: float) -> Optional[dict]:
        sensors = {
            s["id"]: ((s.get("parameter") or {}).get("name"), (s.get("parameter") or {}).get("units"))
            for s in loc.get("sensors", [])
        }
        latest = self._get(f"/locations/{loc['id']}/latest").get("results", [])
        conc: dict[str, float] = {}
        newest: Optional[datetime] = None
        for item in latest:
            pname, units = sensors.get(item.get("sensorsId"), (None, None))
            key = OPENAQ_NAMES.get(pname or "")
            when = _parse_time((item.get("datetime") or {}).get("utc"))
            age = _age_hours(when)
            value = _num(item.get("value"))
            if key is None or value is None or age is None or age > MAX_AGE_HOURS["openaq"]:
                continue
            u = (units or "").lower().replace("³", "3").replace("µ", "u").replace("μ", "u")
            if u == "ppm":
                value *= PPM_TO_UGM3.get(key, 1.0)
            elif u == "ppb":
                value *= PPM_TO_UGM3.get(key, 1.0) / 1000
            elif u in ("mg/m3", "mg m-3"):
                value *= 1000
            conc[key] = round(value, 1)
            newest = max(newest, when) if newest else when
        if "pm2_5" not in conc and "pm10" not in conc:
            return None
        return {
            "provider": "openaq",
            "network": (loc.get("provider") or {}).get("name") or "OpenAQ",
            "station": loc.get("name") or loc.get("locality") or "Monitoring station",
            "latitude": loc["coordinates"]["latitude"],
            "longitude": loc["coordinates"]["longitude"],
            "distance_km": round(dist, 1),
            "observed_at": newest.isoformat() if newest else None,
            "concentrations": conc,
            "measured": True,
        }


# ---------------------------------------------------------------------------
# WAQI (aqicn.org)
# ---------------------------------------------------------------------------
WAQI_NAMES = {"pm25": "pm2_5", "pm10": "pm10"}


class Waqi:
    name = "waqi"
    base = "https://api.waqi.info"

    def __init__(self, token: str, session: Any = requests):
        self.token, self.http = token, session

    def _get(self, path: str, **params: Any) -> Any:
        r = self.http.get(self.base + path, params={**params, "token": self.token}, timeout=TIMEOUT_S)
        r.raise_for_status()
        body = r.json()
        if body.get("status") != "ok":
            raise RuntimeError(f"WAQI: {body.get('data')}")
        return body["data"]

    @staticmethod
    def parse_feed(d: dict, lat: Optional[float] = None, lon: Optional[float] = None) -> Optional[dict]:
        geo = (d.get("city") or {}).get("geo") or [None, None]
        if geo[0] is None:
            return None
        aqi = _num(d.get("aqi"))
        iaqi = d.get("iaqi") or {}
        conc = {}
        for raw, key in WAQI_NAMES.items():
            sub = _num((iaqi.get(raw) or {}).get("v"))
            if sub is not None:
                conc[key] = aqi_scales.waqi_subindex_to_conc(key, sub)
        when = _parse_time((d.get("time") or {}).get("iso"))
        forecast = []
        today = datetime.now(timezone.utc).date().isoformat()
        for day in [x for x in ((d.get("forecast") or {}).get("daily") or {}).get("pm25", []) if str(x.get("day", "")) >= today][:5]:
            forecast.append({"day": day.get("day"), "pm25_aqi_avg": day.get("avg"), "pm25_aqi_max": day.get("max")})
        return {
            "provider": "waqi",
            "network": ", ".join(a.get("name", "") for a in (d.get("attributions") or [])[:2]) or "WAQI",
            "station": (d.get("city") or {}).get("name") or "Monitoring station",
            "uid": d.get("idx"),
            "latitude": float(geo[0]),
            "longitude": float(geo[1]),
            "distance_km": round(haversine_km(lat, lon, float(geo[0]), float(geo[1])), 1) if lat is not None else None,
            "observed_at": when.isoformat() if when else None,
            "us_aqi_reported": int(aqi) if aqi is not None else None,
            "dominant": WAQI_NAMES.get(d.get("dominentpol") or "", d.get("dominentpol")),
            "concentrations": conc,
            "measured": False,
            "weather": {
                "temperature_c": _num((iaqi.get("t") or {}).get("v")),
                "humidity_pct": _num((iaqi.get("h") or {}).get("v")),
                "wind_ms": _num((iaqi.get("w") or {}).get("v")),
            },
            "forecast": forecast,
        }

    def nearest(self, lat: float, lon: float) -> Optional[dict]:
        d = self._get(f"/feed/geo:{lat:.4f};{lon:.4f}/")
        reading = self.parse_feed(d, lat, lon)
        if not reading or reading["distance_km"] > MAX_DISTANCE_KM:
            return None
        age = _age_hours(_parse_time(reading["observed_at"]))
        if age is None or age > MAX_AGE_HOURS["waqi"]:
            return None
        return reading

    def station(self, uid: int) -> Optional[dict]:
        return self.parse_feed(self._get(f"/feed/@{int(uid)}/"))

    def bounds(self, south: float, west: float, north: float, east: float) -> list[dict]:
        data = self._get("/map/bounds", latlng=f"{south},{west},{north},{east}", networks="all")
        out = []
        for s in data:
            aqi = _num(s.get("aqi"))
            if aqi is None:
                continue
            out.append({
                "name": (s.get("station") or {}).get("name"),
                "latitude": s.get("lat"),
                "longitude": s.get("lon"),
                "uid": s.get("uid"),
                "us_aqi": aqi,
                "observed_at": (s.get("station") or {}).get("time"),
            })
        return out


# ---------------------------------------------------------------------------
# CPCB via data.gov.in
# ---------------------------------------------------------------------------
CPCB_NAMES = {"PM2.5": "pm2_5", "PM10": "pm10", "NO2": "nitrogen_dioxide", "SO2": "sulphur_dioxide",
              "CO": "carbon_monoxide", "OZONE": "ozone", "O3": "ozone", "NH3": "ammonia"}


class Cpcb:
    name = "cpcb"
    url = "https://api.data.gov.in/resource/3b01bcb8-0b14-4abf-b6f2-c1bfd384ba69"
    refresh_every = 15 * 60  # CPCB publishes hourly
    max_cache_age = 90 * 60
    _cache: tuple[float, list[dict]] = (0.0, [])
    _lock = threading.Lock()
    _refreshing = False
    status: dict[str, Any] = {"records": 0, "last_success": None, "last_error": None, "pages": 0, "seconds": None}

    def __init__(self, key: str, session: Any = requests):
        self.key, self.http = key, session

    def download(self) -> list[dict]:
        """Download the whole national feed (a few thousand rows), page by page."""
        records: list[dict] = []
        offset = 0
        while offset < 20000:
            for attempt in range(3):
                try:
                    r = self.http.get(self.url, params={"api-key": self.key, "format": "json", "limit": 500, "offset": offset},
                                      headers={"User-Agent": "causal-air-apportionment/1.0", "Accept": "application/json"}, timeout=(10, 60))
                    r.raise_for_status()
                    break
                except Exception:
                    if attempt == 2:
                        raise
                    time.sleep(2 * (attempt + 1))
            Cpcb.status["pages"] = offset // 500 + 1
            body = r.json()
            batch = body.get("records", [])
            records += batch
            total = int(body.get("total") or 0)
            offset += len(batch)
            if not batch or (total and offset >= total):
                break
        return records

    def refresh(self) -> None:
        started = time.monotonic()
        try:
            records = self.download()
            if records:
                Cpcb._cache = (time.monotonic(), records)
                Cpcb.status.update(records=len(records), last_success=datetime.now(timezone.utc).isoformat(), last_error=None)
                log.info("CPCB feed refreshed: %s records", len(records))
        except Exception as error:
            Cpcb.status["last_error"] = f"{type(error).__name__}: {str(error)[:300]}"
            log.warning("CPCB refresh failed: %s", error)
        finally:
            Cpcb.status["seconds"] = round(time.monotonic() - started, 1)
            Cpcb._refreshing = False

    def refresh_in_background(self) -> None:
        with Cpcb._lock:
            if Cpcb._refreshing:
                return
            Cpcb._refreshing = True
        threading.Thread(target=self.refresh, name="cpcb-refresh", daemon=True).start()

    def _records(self) -> list[dict]:
        age = time.monotonic() - Cpcb._cache[0]
        if not Cpcb._cache[1] or age > self.refresh_every:
            self.refresh_in_background()
        if not Cpcb._cache[1] or age > self.max_cache_age:
            raise RuntimeError("CPCB feed is still downloading; it will be used on the next request")
        return Cpcb._cache[1]

    @staticmethod
    def stations(records: list[dict]) -> list[dict]:
        grouped: dict[str, dict] = {}
        for rec in records:
            low = {k.lower().replace(" ", "_"): v for k, v in rec.items()}
            lat, lon = _num(low.get("latitude")), _num(low.get("longitude"))
            name = low.get("station")
            if lat is None or lon is None or not name:
                continue
            st = grouped.setdefault(name, {"station": name, "city": low.get("city"), "state": low.get("state"),
                                           "latitude": lat, "longitude": lon, "subindex": {}, "range": {}, "observed_at": None})
            key = CPCB_NAMES.get(str(low.get("pollutant_id", "")).upper())
            avg = _num(low.get("avg_value", low.get("pollutant_avg")))
            if key and avg is not None:
                st["subindex"][key] = avg
                lo, hi = _num(low.get("min_value", low.get("pollutant_min"))), _num(low.get("max_value", low.get("pollutant_max")))
                if lo is not None and hi is not None:
                    st["range"][key] = [lo, hi]
            when = _parse_time(low.get("last_update"))
            if when and (st["observed_at"] is None or when > st["observed_at"]):
                st["observed_at"] = when
        return list(grouped.values())

    def valid_stations(self, lat: float, lon: float) -> list[dict]:
        """Every fresh CPCB station with a valid index, with its distance from (lat, lon)."""
        out = []
        for st in self.stations(self._records()):
            age = _age_hours(st["observed_at"])
            subs = st["subindex"]
            if age is None or age > MAX_AGE_HOURS["cpcb"]:
                continue
            # CPCB needs PM2.5 or PM10 and at least three pollutants for a valid index.
            if ("pm2_5" not in subs and "pm10" not in subs) or len(subs) < 3:
                continue
            conc = {k: aqi_scales.india_subindex_to_conc(k, v) for k, v in subs.items() if k in ("pm2_5", "pm10")}
            out.append({
                "provider": "cpcb",
                "network": "CPCB (Central Pollution Control Board)",
                "station": st["station"],
                "city": st["city"],
                "state": st["state"],
                "latitude": st["latitude"],
                "longitude": st["longitude"],
                "distance_km": round(haversine_km(lat, lon, st["latitude"], st["longitude"]), 1),
                "observed_at": st["observed_at"].isoformat(),
                "india_aqi_reported": round(max(subs.values())),
                "india_subindex": {k: round(v) for k, v in subs.items()},
                "dominant": max(subs, key=subs.get),
                "concentrations": {k: v for k, v in conc.items() if v is not None},
                "measured": False,
            })
        return sorted(out, key=lambda r: r["distance_km"])

    def nearby(self, lat: float, lon: float, radius_km: float = MAX_DISTANCE_KM) -> list[dict]:
        """Fresh CPCB stations within radius, closest first, each with its official index."""
        return [s for s in self.valid_stations(lat, lon) if s["distance_km"] <= radius_km]

    @classmethod
    def cached_stations(cls) -> list[dict]:
        """Every station in the last downloaded feed, with its current index (no network call)."""
        out = []
        for st in cls.stations(cls._cache[1]):
            subs = st["subindex"]
            pm = {k: aqi_scales.india_subindex_to_conc(k, subs[k]) for k in ("pm2_5", "pm10") if k in subs}
            fresh = (_age_hours(st["observed_at"]) or 99) <= MAX_AGE_HOURS["cpcb"]
            out.append({"station": st["station"], "city": st["city"], "state": st["state"],
                        "latitude": st["latitude"], "longitude": st["longitude"],
                        "india_aqi": round(max(subs.values())) if subs and fresh else None,
                        "pm2_5": pm.get("pm2_5"), "pm10": pm.get("pm10"),
                        "subindex": {k: round(v) for k, v in subs.items()},
                        "range": st.get("range", {}),
                        "dominant": max(subs, key=subs.get) if subs else None,
                        "observed_at": st["observed_at"].isoformat() if st["observed_at"] else None})
        return out

    def nearest(self, lat: float, lon: float) -> Optional[dict]:
        found = self.nearby(lat, lon)
        return found[0] if found else None


# ---------------------------------------------------------------------------
# Fusion
# ---------------------------------------------------------------------------
def warm_up() -> None:
    """Start the CPCB download at startup so the first visitor gets official data."""
    cpcb = configured().get("cpcb")
    if cpcb is not None:
        cpcb.refresh_in_background()


def configured() -> dict[str, Any]:
    providers: dict[str, Any] = {}
    if os.getenv("OPENAQ_API_KEY"):
        providers["openaq"] = OpenAQ(os.environ["OPENAQ_API_KEY"])
    if os.getenv("WAQI_TOKEN"):
        providers["waqi"] = Waqi(os.environ["WAQI_TOKEN"])
    if os.getenv("DATA_GOV_IN_KEY"):
        providers["cpcb"] = Cpcb(os.environ["DATA_GOV_IN_KEY"])
    return providers


AREA_KM = 10.0  # stations averaged for "your area", like city averages on IQAir


def _idw(items: list[tuple[float, float]]) -> Optional[float]:
    """Inverse-distance weighted mean of (value, distance_km) pairs."""
    pairs = [(v, d) for v, d in items if v is not None]
    if not pairs:
        return None
    weights = [1.0 / (max(d, 0.5) ** 2) for _, d in pairs]
    return sum(v * w for (v, _), w in zip(pairs, weights)) / sum(weights)


def _area(stations_: list[dict]) -> list[dict]:
    """Stations within AREA_KM, or the single nearest if none is that close."""
    near = [s for s in stations_ if s["distance_km"] <= AREA_KM]
    return near or stations_[:1]


def compose(cpcb: list[dict], openaq: list[dict], waqi: Optional[dict]) -> Optional[dict]:
    """Build one consistent reading.

    * Indian AQI: official CPCB index (24-hour average), averaged over CPCB stations near you.
    * PM2.5, PM10 and US AQI: latest hourly measurements from reference monitors near you
      (OpenAQ), else the nearest WAQI station, else derived from the CPCB index.
    """
    cpcb_area, oaq_area = _area(cpcb), _area(openaq)
    if not cpcb_area and not oaq_area and not waqi:
        return None

    conc: dict[str, Optional[float]] = {k: None for k in POLLUTANTS}
    basis: dict[str, str] = {}
    pm_sources: list[dict] = []
    rejected: list[dict] = []
    if oaq_area:
        oaq_area, rejected = clean_outliers(oaq_area, cpcb_area)
    if oaq_area:
        for k in POLLUTANTS:
            v = _idw([(r["concentrations"].get(k), r["distance_km"]) for r in oaq_area])
            if v is not None:
                conc[k] = round(v, 1)
                basis[k] = f"measured, latest hour, {len(oaq_area)} station{'s' if len(oaq_area) > 1 else ''}"
        pm_sources = oaq_area
    elif waqi:
        for k, v in waqi["concentrations"].items():
            conc[k] = v
            basis[k] = "from the station's hourly US AQI (WAQI)"
        pm_sources = [waqi]
    elif cpcb_area:
        for k in ("pm2_5", "pm10"):
            v = _idw([(r["concentrations"].get(k), r["distance_km"]) for r in cpcb_area])
            if v is not None:
                conc[k] = round(v, 1)
                basis[k] = "24-hour average, from the CPCB index"
        pm_sources = cpcb_area

    us, us_dom = aqi_scales.us_aqi(conc)
    if pm_sources == [waqi] and waqi and waqi.get("us_aqi_reported") is not None:
        us, us_dom = waqi["us_aqi_reported"], waqi.get("dominant") or us_dom

    if cpcb_area:
        india = round(_idw([(r["india_aqi_reported"], r["distance_km"]) for r in cpcb_area]))
        nearest_cpcb = cpcb_area[0]
        india_dom = nearest_cpcb["dominant"]
        india_basis = (
            f"official CPCB index (24-hour average), {len(cpcb_area)} stations within {AREA_KM:g} km"
            if len(cpcb_area) > 1 else "official CPCB index (24-hour average), nearest station"
        )
        india_time = max(r["observed_at"] for r in cpcb_area)
    else:
        india, india_dom, _ = aqi_scales.india_aqi(conc)
        india_basis = "calculated from the latest hourly values (no CPCB station nearby)"
        india_time = None

    used = sorted(
        {(r["provider"], r["station"]): r for r in [*cpcb_area, *pm_sources]}.values(),
        key=lambda r: r["distance_km"],
    )
    anchor = used[0]
    pm_time = max((r["observed_at"] for r in pm_sources if r.get("observed_at")), default=None)
    return {
        "available": True,
        "station": anchor["station"],
        "network": anchor["network"],
        "provider": anchor["provider"],
        "latitude": anchor["latitude"],
        "longitude": anchor["longitude"],
        "distance_km": anchor["distance_km"],
        "observed_at": pm_time or india_time,
        "pm_observed_at": pm_time,
        "india_observed_at": india_time,
        "area_km": AREA_KM,
        "stations_used": [
            {"station": r["station"], "provider": r["provider"], "distance_km": r["distance_km"], "observed_at": r.get("observed_at"),
             "india_aqi": r.get("india_aqi_reported"), "pm2_5": r["concentrations"].get("pm2_5"), "pm10": r["concentrations"].get("pm10")}
            for r in used
        ],
        "concentrations": conc,
        "basis": basis,
        "us_aqi": us,
        "us_category": aqi_scales.category(us, "us"),
        "us_dominant": us_dom,
        "india_aqi": india,
        "india_category": aqi_scales.category(india, "in"),
        "india_dominant": india_dom,
        "india_basis": india_basis,
        "weather": (waqi or {}).get("weather"),
        "forecast": (waqi or {}).get("forecast") or [],
        "rejected": [{"station": r["station"], "pm2_5": r["concentrations"].get("pm2_5"), "reason": r.get("reason")} for r in rejected],
    }


def clean_outliers(hourly: list[dict], cpcb_area: list[dict]) -> tuple[list[dict], list[dict]]:
    """Drop hourly PM2.5 readings far out of line with the neighbourhood.

    The reference is the median of all nearby PM2.5 values (hourly readings plus
    CPCB's 24-hour averages). A reading below a third or above three times that
    median is treated as a faulty or stuck sensor. With fewer than two values
    there is nothing to compare, so nothing is dropped.
    """
    values = [r["concentrations"].get("pm2_5") for r in hourly] + [r["concentrations"].get("pm2_5") for r in cpcb_area]
    values = sorted(v for v in values if v is not None)
    if len(values) < 2:
        return hourly, []
    mid = len(values) // 2
    median = values[mid] if len(values) % 2 else (values[mid - 1] + values[mid]) / 2
    kept, dropped = [], []
    for r in hourly:
        v = r["concentrations"].get("pm2_5")
        if v is not None and (v < median / 3 or v > median * 3):
            dropped.append({**r, "reason": f"PM2.5 {v} is far from the nearby median {median:.0f}"})
        else:
            kept.append(r)
    return (kept, dropped) if kept else (hourly, [])


def _ask(name: str, fn, *args) -> tuple[str, Any, Optional[str]]:
    try:
        return name, fn(*args), None
    except Exception as error:  # one provider failing must not break the others
        log.warning("%s failed: %s", name, error)
        return name, None, str(error)[:200]


def nearest_reading(lat: float, lon: float) -> dict:
    """In India: the city reading from CPCB (see city_aqi). Elsewhere: nearby reference monitors."""
    providers = configured()
    if not providers:
        return {"available": False, "reason": "No station data keys are configured.", "checked": {}}

    if "cpcb" in providers:
        from backend import city_aqi

        hourly = city_aqi.HourlyPm(providers["openaq"]) if "openaq" in providers else None
        jobs = [("cpcb", providers["cpcb"].valid_stations, lat, lon)]
        if "waqi" in providers:
            jobs.append(("waqi", providers["waqi"].nearest, lat, lon))  # weather and forecast only
        with ThreadPoolExecutor(max_workers=len(jobs)) as pool:
            results = {name: (value, err) for name, value, err in pool.map(lambda j: _ask(j[0], j[1], *j[2:]), jobs)}
        valid, cpcb_err = results["cpcb"]
        city = city_aqi.city_reading(lat, lon, valid or [], hourly) if valid else None
        if city is not None:
            waqi = (results.get("waqi") or (None, None))[0]
            if waqi:
                city["weather"], city["forecast"] = waqi.get("weather"), waqi.get("forecast") or []
            city["checked"] = {"cpcb": f"ok ({city['station_count']} stations in {city['city']})",
                               "us_nowcast": city["us_basis"]}
            return city

    jobs = []
    if "cpcb" in providers:
        jobs.append(("cpcb", providers["cpcb"].nearby, lat, lon))
    if "openaq" in providers:
        jobs.append(("openaq", providers["openaq"].nearby, lat, lon))
    if "waqi" in providers:
        jobs.append(("waqi", providers["waqi"].nearest, lat, lon))
    with ThreadPoolExecutor(max_workers=len(jobs)) as pool:
        results = list(pool.map(lambda j: _ask(j[0], j[1], *j[2:]), jobs))
    got = {name: value for name, value, _ in results}
    checked = {
        name: (f"ok ({len(value)} stations)" if isinstance(value, list) and value else "ok" if value and not isinstance(value, list)
               else (err or "no fresh station within 25 km"))
        for name, value, err in results
    }
    fused = compose(got.get("cpcb") or [], got.get("openaq") or [], got.get("waqi"))
    if fused is None:
        return {"available": False, "reason": "No monitoring station with a fresh reading within 25 km.", "checked": checked}
    fused["checked"] = checked
    return fused
