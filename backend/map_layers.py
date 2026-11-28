"""Extra map layers: wind (Open-Meteo) and active fires (NASA FIRMS)."""

from __future__ import annotations

import csv
import io
import math
from typing import Any

import requests

OPEN_METEO_URL = "https://api.open-meteo.com/v1/forecast"
FIRMS_URL = "https://firms.modaps.eosdis.nasa.gov/api/area/csv"
TIMEOUT = (6, 20)
MAX_FIRES = 1500


def grid(south: float, west: float, north: float, east: float, cols: int = 8, rows: int = 6) -> list[tuple[float, float]]:
    """Evenly spaced cell centres over the box (handles a box that crosses the antimeridian)."""
    width = (east - west) % 360 or 360
    out = []
    for r in range(rows):
        lat = south + (r + 0.5) * (north - south) / rows
        for c in range(cols):
            lon = west + (c + 0.5) * width / cols
            out.append((round(lat, 3), round(((lon + 180) % 360) - 180, 3)))
    return out


def wind_grid(south: float, west: float, north: float, east: float, session: Any = requests) -> dict[str, Any]:
    cells = grid(south, west, north, east)
    res = session.get(
        OPEN_METEO_URL,
        params={
            "latitude": ",".join(str(la) for la, _ in cells),
            "longitude": ",".join(str(lo) for _, lo in cells),
            "current": "wind_speed_10m,wind_direction_10m",
            "wind_speed_unit": "ms",
            "timezone": "UTC",
        },
        timeout=TIMEOUT,
    )
    res.raise_for_status()
    body = res.json()
    rows = body if isinstance(body, list) else [body]
    points = []
    for (lat, lon), row in zip(cells, rows):
        cur = row.get("current") or {}
        speed, direction = cur.get("wind_speed_10m"), cur.get("wind_direction_10m")
        if speed is None or direction is None:
            continue
        points.append({"latitude": lat, "longitude": lon, "speed_ms": round(float(speed), 1),
                       "from_deg": round(float(direction))})
    observed = (rows[0].get("current") or {}).get("time") if rows else None
    return {"available": bool(points), "points": points, "observed_at": observed and observed + "Z",
            "source": "Open-Meteo (10 m wind)"}


def parse_firms(text: str) -> list[dict[str, Any]]:
    out = []
    for row in csv.DictReader(io.StringIO(text)):
        try:
            lat, lon = float(row["latitude"]), float(row["longitude"])
            frp = float(row.get("frp") or 0)
        except (KeyError, ValueError):
            continue
        if not (math.isfinite(lat) and math.isfinite(lon)):
            continue
        t = (row.get("acq_time") or "").zfill(4)
        out.append({
            "latitude": lat, "longitude": lon, "frp_mw": round(frp, 1),
            "confidence": row.get("confidence"),
            "observed_at": f"{row.get('acq_date')}T{t[:2]}:{t[2:]}:00Z" if row.get("acq_date") else None,
        })
    out.sort(key=lambda f: -f["frp_mw"])
    return out


def fires(key: str, south: float, west: float, north: float, east: float, session: Any = requests) -> dict[str, Any]:
    bbox = f"{west:g},{south:g},{east:g},{north:g}" if west <= east else "-180,{0:g},180,{1:g}".format(south, north)
    res = session.get(f"{FIRMS_URL}/{key}/VIIRS_SNPP_NRT/{bbox}/1", timeout=TIMEOUT)
    res.raise_for_status()
    if res.text.lstrip().lower().startswith(("invalid", "error")):
        raise ValueError(res.text[:120])
    found = parse_firms(res.text)
    return {"available": True, "count": len(found), "points": found[:MAX_FIRES],
            "source": "NASA FIRMS, VIIRS S-NPP, last 24 hours"}
