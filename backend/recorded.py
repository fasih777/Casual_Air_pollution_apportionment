"""Recorded snapshots so the application keeps working without internet access.

Every successful live response is saved to ``data/demo/snapshots.json``. When
the live provider is unreachable (or ``CAA_DATA_MODE=offline``), the API serves
the nearest recorded snapshot and labels it clearly as recorded data, with the
time it was captured. Nothing is invented: a snapshot is always a response the
system produced earlier from real provider data.
"""

from __future__ import annotations

import json
import math
import threading
from pathlib import Path
from typing import Any, Optional

DEFAULT_PATH = Path("data/demo/snapshots.json")
MAX_SNAPSHOT_DISTANCE_KM = 150.0
_lock = threading.Lock()


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


class SnapshotStore:
    def __init__(self, path: Path | str = DEFAULT_PATH) -> None:
        self.path = Path(path)

    def _read(self) -> list[dict[str, Any]]:
        if not self.path.exists():
            return []
        try:
            return json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return []

    def all(self) -> list[dict[str, Any]]:
        return self._read()

    def save(self, label: Optional[str], response: dict[str, Any]) -> None:
        """Keep the latest response per location (rounded to ~1 km)."""
        lat = round(response["location"]["latitude"], 2)
        lon = round(response["location"]["longitude"], 2)
        with _lock:
            items = [s for s in self._read() if (round(s["latitude"], 2), round(s["longitude"], 2)) != (lat, lon)]
            items.append({"label": label, "latitude": lat, "longitude": lon, "response": response})
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(items, indent=2), encoding="utf-8")

    def nearest(self, latitude: float, longitude: float) -> Optional[tuple[dict[str, Any], float]]:
        best: Optional[tuple[dict[str, Any], float]] = None
        for snap in self._read():
            d = _haversine_km(latitude, longitude, snap["latitude"], snap["longitude"])
            if d <= MAX_SNAPSHOT_DISTANCE_KM and (best is None or d < best[1]):
                best = (snap, d)
        return best


def pm25_to_us_aqi(pm25: Optional[float]) -> Optional[float]:
    """US EPA AQI for 24-h PM2.5 (2024 breakpoints)."""
    if pm25 is None or pm25 < 0:
        return None
    c = math.floor(pm25 * 10) / 10
    table = [
        (0.0, 9.0, 0, 50), (9.1, 35.4, 51, 100), (35.5, 55.4, 101, 150),
        (55.5, 125.4, 151, 200), (125.5, 225.4, 201, 300), (225.5, 325.4, 301, 500),
    ]
    for lo, hi, ilo, ihi in table:
        if c <= hi:
            return round((ihi - ilo) / (hi - lo) * (max(c, lo) - lo) + ilo)
    return 500.0
