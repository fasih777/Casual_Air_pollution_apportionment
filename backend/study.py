"""Data collection for the paper "Same air, different numbers".

Pulls 30 days of hourly PM2.5 for CPCB reference monitors and co-located
low-cost sensors in Indian cities from OpenAQ, so we can measure how much the
averaging method, the index scale and the sensor type change the AQI people see.
"""

from __future__ import annotations

import csv
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from backend import stations

OUT_DIR = Path("data/study")
DAYS = 30
MAX_REFERENCE_PER_CITY = 15
PER_MINUTE = 50  # OpenAQ free tier allows 60

CITIES = {
    "Delhi": (28.6139, 77.2090), "Mumbai": (19.0760, 72.8777), "Kolkata": (22.5726, 88.3639),
    "Chennai": (13.0827, 80.2707), "Bengaluru": (12.9716, 77.5946), "Hyderabad": (17.3850, 78.4867),
    "Lucknow": (26.8467, 80.9462), "Patna": (25.5941, 85.1376), "Pune": (18.5204, 73.8567),
    "Ahmedabad": (23.0225, 72.5714), "Jaipur": (26.9124, 75.7873), "Kanpur": (26.4499, 80.3319),
}


def probe() -> dict[str, Any]:
    """How many reference monitors and low-cost sensors with PM2.5 each city has, and how much history one sensor gives."""
    oaq = stations.configured().get("openaq")
    if oaq is None:
        return {"error": "OPENAQ_API_KEY missing"}
    out: dict[str, Any] = {}
    for city, (lat, lon) in list(CITIES.items())[:6]:
        row: dict[str, Any] = {}
        for monitor in ("true", "false"):
            body = oaq._get("/locations", coordinates=f"{lat},{lon}", radius=25000, parameters_id=2, monitor=monitor, limit=100)
            locs = body.get("results", [])
            recent = []
            for loc in locs:
                last = stations._parse_time((loc.get("datetimeLast") or {}).get("utc"))
                if last and (datetime.now(timezone.utc) - last).days < 2:
                    recent.append(loc)
            row["reference" if monitor == "true" else "low_cost"] = {
                "total": len(locs), "active": len(recent),
                "providers": sorted({(l.get("provider") or {}).get("name", "?") for l in recent})[:6],
            }
            if monitor == "false" and recent:
                loc = recent[0]
                sid = next((s["id"] for s in loc.get("sensors", []) if (s.get("parameter") or {}).get("name") == "pm25"), None)
                if sid:
                    now = datetime.now(timezone.utc)
                    h = oaq._get(f"/sensors/{sid}/hours", datetime_from=(now - timedelta(days=30)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                                 datetime_to=now.strftime("%Y-%m-%dT%H:%M:%SZ"), limit=1000)
                    row["low_cost_sample_hours_30d"] = len(h.get("results", []))
        out[city] = row
    return out


# ---------------------------------------------------------------------------
# 30-day download (runs in the background; ?start=true on /api/v1/study/download)
# ---------------------------------------------------------------------------
_state: dict[str, Any] = {"running": False, "phase": "idle", "done": 0, "total": 0, "rows": 0,
                          "errors": [], "started": None, "finished": None}
_lock = threading.Lock()
_calls: list[float] = []


def _paced_get(oaq: Any, path: str, **params: Any) -> dict:
    """OpenAQ GET that stays under PER_MINUTE requests and retries rate-limit errors."""
    for attempt in range(4):
        now = time.monotonic()
        _calls[:] = [t for t in _calls if now - t < 60]
        if len(_calls) >= PER_MINUTE:
            time.sleep(60 - (now - _calls[0]) + 0.2)
        _calls.append(time.monotonic())
        try:
            return oaq._get(path, **params)
        except Exception as error:
            if "429" in str(error) and attempt < 3:
                time.sleep(30)
                continue
            raise
    return {}


def _sensor(loc: dict, name: str) -> Any:
    return next((s["id"] for s in loc.get("sensors", []) if (s.get("parameter") or {}).get("name") == name), None)


def plan(oaq: Any) -> list[dict]:
    """Which sensors to download: active CPCB reference monitors per city, plus Delhi's low-cost sensors."""
    jobs: list[dict] = []
    now = datetime.now(timezone.utc)
    for city, (lat, lon) in CITIES.items():
        for monitor in ("true", "false"):
            if monitor == "false" and city not in ("Delhi", "Bengaluru"):
                continue
            body = _paced_get(oaq, "/locations", coordinates=f"{lat},{lon}", radius=25000, parameters_id=2, monitor=monitor, limit=100)
            active = []
            for loc in body.get("results", []):
                last = stations._parse_time((loc.get("datetimeLast") or {}).get("utc"))
                provider = (loc.get("provider") or {}).get("name") or ""
                if not last or (now - last).days >= 2:
                    continue
                if monitor == "true" and provider != "CPCB":
                    continue  # keep the study to India's official network
                c = loc.get("coordinates") or {}
                d = stations.haversine_km(lat, lon, c.get("latitude", lat), c.get("longitude", lon))
                active.append((d, loc, provider))
            active.sort(key=lambda x: x[0])
            if monitor == "true":
                active = active[:MAX_REFERENCE_PER_CITY]
            for d, loc, provider in active:
                c = loc.get("coordinates") or {}
                for param in ("pm25", "pm10") if monitor == "true" else ("pm25",):
                    sid = _sensor(loc, param)
                    if sid is not None:
                        jobs.append({"city": city, "kind": "reference" if monitor == "true" else "low_cost",
                                     "location_id": loc["id"], "location": loc.get("name"), "provider": provider,
                                     "latitude": c.get("latitude"), "longitude": c.get("longitude"),
                                     "distance_km": round(d, 2), "sensor_id": sid, "parameter": param})
    return jobs


def _hours(oaq: Any, sensor_id: int, days: int = DAYS) -> list[dict]:
    now = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
    out: list[dict] = []
    for page in (1, 2):
        body = _paced_get(oaq, f"/sensors/{sensor_id}/hours",
                          datetime_from=(now - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                          datetime_to=now.strftime("%Y-%m-%dT%H:%M:%SZ"), limit=1000, page=page)
        rows = body.get("results", [])
        out += rows
        if len(rows) < 1000:
            break
    return out


def _run() -> None:
    oaq = stations.configured().get("openaq")
    try:
        if oaq is None:
            raise RuntimeError("OPENAQ_API_KEY missing")
        OUT_DIR.mkdir(parents=True, exist_ok=True)
        _state.update(phase="planning")
        jobs = plan(oaq)
        _state.update(phase="downloading", total=len(jobs), done=0)
        path = OUT_DIR / "hourly_pm.csv"
        fields = ["city", "kind", "provider", "location_id", "location", "latitude", "longitude", "distance_km",
                  "sensor_id", "parameter", "hour_end_utc", "value", "coverage_pct"]
        with path.open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=fields)
            w.writeheader()
            for job in jobs:
                try:
                    for r in _hours(oaq, job["sensor_id"]):
                        period = r.get("period") or {}
                        end = (period.get("datetimeTo") or {}).get("utc")
                        value = stations._num(r.get("value"))
                        if end is None or value is None:
                            continue
                        cov = (r.get("coverage") or {}).get("percentComplete")
                        w.writerow({**{k: job[k] for k in fields if k in job}, "hour_end_utc": end, "value": value,
                                    "coverage_pct": cov})
                        _state["rows"] += 1
                except Exception as error:
                    _state["errors"].append(f"{job['city']} {job['location']} {job['parameter']}: {str(error)[:100]}")
                _state["done"] += 1
        _state.update(phase="done", file=str(path))
    except Exception as error:
        _state.update(phase="failed", error=str(error)[:300])
    finally:
        _state.update(running=False, finished=datetime.now(timezone.utc).isoformat())


def start() -> dict[str, Any]:
    with _lock:
        if not _state["running"]:
            _state.update(running=True, phase="starting", done=0, total=0, rows=0, errors=[],
                          started=datetime.now(timezone.utc).isoformat(), finished=None)
            threading.Thread(target=_run, name="study-download", daemon=True).start()
    return status()


def status() -> dict[str, Any]:
    return {**_state, "errors": _state["errors"][-10:], "error_count": len(_state["errors"])}
