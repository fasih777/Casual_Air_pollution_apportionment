"""Weather (ERA5 via Open-Meteo archive) and satellite fire power (NASA FIRMS) for validation sites.

    GET /api/v1/site-inputs?start=true   fetch for every site in data/epa/selection.json plus Delhi
    GET /api/v1/site-inputs              progress

Writes data/site_inputs/<name>_weather.csv (hourly, local standard time) and <name>_frp.csv
(daily sum of fire radiative power within FRP_RADIUS_KM, MW). FIRMS needs NASA_FIRMS_MAP_KEY in .env;
without it only weather is fetched and the report says so.
"""

from __future__ import annotations

import io
import json
import logging
import os
import threading
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import requests

log = logging.getLogger(__name__)
OUT = Path("data/site_inputs")
SELECTION = Path("data/epa/selection.json")
ARCHIVE = "https://archive-api.open-meteo.com/v1/archive"
FIRMS = "https://firms.modaps.eosdis.nasa.gov/api/area/csv"
FRP_RADIUS_KM = 100
WEATHER_VARS = {"temperature_2m": "temp", "relative_humidity_2m": "rh", "precipitation": "precip",
                "shortwave_radiation": "ssrd", "wind_speed_10m": "ws", "wind_direction_10m": "wd",
                "boundary_layer_height": "pblh"}
EXTRA_SITES = {"delhi": {"latitude": 28.6139, "longitude": 77.2090, "start": "2018-01-01", "end": "2020-06-30",
                         "tz": "Asia/Kolkata"}}
US_PERIOD = ("2016-01-01", "2019-12-31")

_state: dict[str, Any] = {"running": False, "phase": "idle", "done": [], "error": None, "notes": []}
_lock = threading.Lock()


def weather(lat: float, lon: float, start: str, end: str, tz: str) -> pd.DataFrame:
    frames = []
    s = date.fromisoformat(start)
    e = date.fromisoformat(end)
    while s <= e:                                    # one year per request keeps responses small
        chunk_end = min(date(s.year, 12, 31), e)
        for attempt in range(4):
            r = requests.get(ARCHIVE, params=dict(latitude=lat, longitude=lon, start_date=s.isoformat(),
                                                  end_date=chunk_end.isoformat(), hourly=",".join(WEATHER_VARS),
                                                  timezone=tz, wind_speed_unit="ms"), timeout=(15, 180))
            if r.status_code == 429:
                time.sleep(30 * (attempt + 1))
                continue
            r.raise_for_status()
            break
        h = pd.DataFrame(r.json()["hourly"]).rename(columns={"time": "datetime", **WEATHER_VARS})
        frames.append(h)
        s = chunk_end + timedelta(days=1)
        time.sleep(1)
    df = pd.concat(frames)
    df["datetime"] = pd.to_datetime(df["datetime"])
    return df


def frp_daily(key: str, lat: float, lon: float, start: str, end: str, name: str = "site") -> pd.DataFrame:
    """Daily FRP sum within FRP_RADIUS_KM, from the VIIRS S-NPP standard archive (MODIS archive as fallback).

    Every 5-day response is cached under data/site_inputs/firms_raw/<name>/ so an interrupted run resumes.
    """
    dlat = FRP_RADIUS_KM / 111.0
    dlon = FRP_RADIUS_KM / (111.0 * np.cos(np.radians(lat)))
    bbox = f"{lon - dlon:.3f},{lat - dlat:.3f},{lon + dlon:.3f},{lat + dlat:.3f}"
    cache = OUT / "firms_raw" / name
    cache.mkdir(parents=True, exist_ok=True)
    d = date.fromisoformat(start)
    e = date.fromisoformat(end)
    while d <= e:
        path = cache / f"{d.isoformat()}.csv"
        if not path.exists():
            text = None
            for source in ("VIIRS_SNPP_SP", "MODIS_SP"):
                for attempt in range(30):
                    try:
                        r = requests.get(f"{FIRMS}/{key}/{source}/{bbox}/5/{d.isoformat()}", timeout=(15, 120))
                    except requests.RequestException:         # dropped connection: wait and retry
                        time.sleep(30)
                        continue
                    # FIRMS answers "Invalid MAP_KEY" (or 429) while the 10-minute transaction quota is used up.
                    if r.status_code == 429 or "invalid map_key" in r.text.lower() or "exceeding" in r.text.lower():
                        _state["phase"] = f"fires: waiting for FIRMS quota ({name} {d})"
                        time.sleep(60)
                        continue
                    break
                if r.ok and r.text.strip().lower().startswith("latitude"):
                    text = r.text
                    break
                if len(_state["notes"]) < 6:
                    _state["notes"].append(f"{name} {source} {d}: HTTP {r.status_code} {r.text[:160].replace(key, '***')}")
            if text is None:
                raise RuntimeError(f"FIRMS gave no data for {name} {d}; stopping rather than leaving a gap")
            path.write_text(text)
            time.sleep(0.5)
        d += timedelta(days=5)                       # the area API accepts at most 5 days
    frames = [pd.read_csv(p) for p in sorted(cache.glob("*.csv"))]
    f = pd.concat([x for x in frames if len(x)], ignore_index=True) if any(len(x) for x in frames) else pd.DataFrame()
    if f.empty:
        return pd.DataFrame(columns=["date", "frp"])
    for c in ("latitude", "longitude", "frp"):
        f[c] = pd.to_numeric(f[c], errors="coerce")
    f = f.dropna(subset=["latitude", "longitude", "frp"])
    la, lo = np.radians(f.latitude.to_numpy(float)), np.radians(f.longitude.to_numpy(float))
    dist = 6371 * 2 * np.arcsin(np.sqrt(np.sin((la - np.radians(lat)) / 2) ** 2
                                         + np.cos(np.radians(lat)) * np.cos(la) * np.sin((lo - np.radians(lon)) / 2) ** 2))
    f = f[dist <= FRP_RADIUS_KM]
    f = f[(f.acq_date >= start) & (f.acq_date <= end)]
    return f.groupby("acq_date").frp.sum().rename_axis("date").reset_index()


def _tz_for(lon: float) -> str:
    # Local *standard* time, matching EPA's "Date Local / Time Local" convention.
    hours = int(round(-lon / 15))
    return f"Etc/GMT+{hours}" if hours >= 0 else f"Etc/GMT{hours}"


def _run() -> None:
    try:
        OUT.mkdir(parents=True, exist_ok=True)
        targets = dict(EXTRA_SITES)
        if SELECTION.exists():
            sel = json.loads(SELECTION.read_text())
            meta = {c["site"]: c for c in sel["candidates"]}
            for s in sel["chosen"]:
                m = meta[s]
                targets[s] = {"latitude": m["latitude"], "longitude": m["longitude"], "start": US_PERIOD[0],
                              "end": US_PERIOD[1], "tz": _tz_for(m["longitude"])}
        key = os.getenv("NASA_FIRMS_MAP_KEY")
        if not key:
            _state["notes"].append("NASA_FIRMS_MAP_KEY not set: fire power skipped")
        for name, t in targets.items():
            if not (OUT / f"{name}_weather.csv").exists():      # weather is already complete: do not refetch
                _state["phase"] = f"weather {name}"
                weather(t["latitude"], t["longitude"], t["start"], t["end"], t["tz"]).to_csv(OUT / f"{name}_weather.csv", index=False)
            _state["done"].append(name)
        if key:                                          # fire power: one thread per site, well under FIRMS limits
            from concurrent.futures import ThreadPoolExecutor

            def one(item):
                name, t = item
                if not (OUT / f"{name}_frp.csv").exists():
                    frp_daily(key, t["latitude"], t["longitude"], t["start"], t["end"], name).to_csv(OUT / f"{name}_frp.csv", index=False)
                _state["done"].append(f"fires {name}")

            _state["phase"] = "fires (all sites in parallel)"
            with ThreadPoolExecutor(max_workers=2) as ex:
                list(ex.map(one, targets.items()))
        _state["phase"] = "done"
    except Exception as error:
        log.exception("site inputs failed")
        _state.update(phase="failed", error=str(error)[:300])
    finally:
        _state["running"] = False
        _state["finished"] = datetime.now(timezone.utc).isoformat()


def start() -> dict[str, Any]:
    with _lock:
        if not _state["running"]:
            _state.update(running=True, phase="starting", done=[], error=None, notes=[])
            threading.Thread(target=_run, name="site-inputs", daemon=True).start()
    return status()


def status() -> dict[str, Any]:
    return dict(_state)
