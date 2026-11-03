"""OpenAQ v3 ingestion utilities.

The public API requires an ``X-API-Key`` header. The key is read from the
``OPENAQ_API_KEY`` environment variable or the project's untracked ``.env``
file; it is never stored in application code.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Optional

import pandas as pd
import requests


PROJECT_ROOT = Path(__file__).resolve().parents[2]


def _read_local_api_key() -> Optional[str]:
    """Read the one credential needed by the local dashboard, if present."""
    env_path = PROJECT_ROOT / ".env"
    if not env_path.exists():
        return None
    for line in env_path.read_text(encoding="utf-8").splitlines():
        key, separator, value = line.partition("=")
        if separator and key.strip() == "OPENAQ_API_KEY":
            return value.strip().strip('"').strip("'") or None
    return None


class OpenAQFetcher:
    """Fetch current PM2.5 observations from the OpenAQ v3 API."""

    BASE_URL = "https://api.openaq.org/v3"
    PM25_PARAMETER_ID = 2

    def __init__(self, api_key: Optional[str] = None, timeout: int = 20):
        self.api_key = api_key or os.getenv("OPENAQ_API_KEY") or _read_local_api_key()
        self.timeout = timeout

    @property
    def is_configured(self) -> bool:
        return bool(self.api_key)

    def _headers(self) -> dict[str, str]:
        if not self.api_key:
            raise RuntimeError(
                "OpenAQ is not configured. Add OPENAQ_API_KEY to the local .env file."
            )
        return {"X-API-Key": self.api_key}

    def _get(self, path: str, params: Optional[dict] = None) -> dict:
        response = requests.get(
            f"{self.BASE_URL}{path}",
            headers=self._headers(),
            params=params,
            timeout=self.timeout,
        )
        response.raise_for_status()
        return response.json()

    def fetch_latest_pm25(self, limit: int = 1_000) -> pd.DataFrame:
        """Return recent global PM2.5 readings suitable for the live map."""
        if not 1 <= limit <= 1_000:
            raise ValueError("limit must be between 1 and 1000")

        payload = self._get(
            f"/parameters/{self.PM25_PARAMETER_ID}/latest", {"limit": limit}
        )
        records = []
        for item in payload.get("results", []):
            coords = item.get("coordinates") or {}
            value = item.get("value")
            latitude, longitude = coords.get("latitude"), coords.get("longitude")
            if value is None or value < 0 or latitude is None or longitude is None:
                continue
            location_id = item.get("locationsId")
            records.append(
                {
                    "lat": float(latitude),
                    "lon": float(longitude),
                    "station": f"OpenAQ location {location_id or 'unknown'}",
                    "PM2.5": float(value),
                    "observed_at": (item.get("datetime") or {}).get("utc"),
                    "location_id": location_id,
                    "sensor_id": item.get("sensorsId"),
                }
            )

        return pd.DataFrame(
            records,
            columns=[
                "lat", "lon", "station", "PM2.5", "observed_at", "location_id", "sensor_id"
            ],
        )

    def fetch_location_latest_pm25(self, location_id: int) -> pd.DataFrame:
        """Fetch the latest PM2.5 observation for one OpenAQ location."""
        payload = self._get(f"/locations/{location_id}/latest")
        rows = []
        for item in payload.get("results", []):
            coords = item.get("coordinates") or {}
            value = item.get("value")
            if value is None or value < 0:
                continue
            rows.append(
                {
                    "locationId": item.get("locationsId", location_id),
                    "sensorId": item.get("sensorsId"),
                    "PM2.5": float(value),
                    "lat": coords.get("latitude"),
                    "lon": coords.get("longitude"),
                    "date_utc": (item.get("datetime") or {}).get("utc"),
                }
            )
        return pd.DataFrame(rows)
