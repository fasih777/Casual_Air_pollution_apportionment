"""Optional NASA FIRMS active-fire enrichment."""

from __future__ import annotations

import csv
import io
from typing import Any, Optional

import requests


class FirmsClient:
    BASE_URL = "https://firms.modaps.eosdis.nasa.gov/api/area/csv"

    def __init__(self, map_key: Optional[str] = None, timeout: float = 15.0):
        self.map_key = map_key
        self.timeout = timeout

    def fetch_nearby(self, latitude: float, longitude: float, radius_km: int = 50) -> dict[str, Any]:
        if not self.map_key:
            return {"available": False, "reason": "NASA_FIRMS_MAP_KEY is not configured"}
        offset = radius_km / 111.0
        bbox = f"{longitude - offset},{latitude - offset},{longitude + offset},{latitude + offset}"
        url = f"{self.BASE_URL}/{self.map_key}/VIIRS_SNPP_NRT/{bbox}/1"
        try:
            response = requests.get(url, timeout=self.timeout)
            response.raise_for_status()
            rows = list(csv.DictReader(io.StringIO(response.text)))
            frp_values = [float(row["frp"]) for row in rows if row.get("frp")]
            return {
                "available": True,
                "source": "NASA FIRMS VIIRS_SNPP_NRT",
                "radius_km": radius_km,
                "hotspot_count": len(rows),
                "frp_sum_mw": round(sum(frp_values), 2),
            }
        except (requests.RequestException, ValueError, KeyError) as error:
            return {"available": False, "reason": f"NASA FIRMS unavailable: {error}"}