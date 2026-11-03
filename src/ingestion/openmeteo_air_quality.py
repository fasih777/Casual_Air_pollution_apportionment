"""Current global air-quality data from Open-Meteo's free CAMS endpoint."""

from __future__ import annotations

from typing import Any

import requests


class OpenMeteoAirQualityClient:
    BASE_URL = "https://air-quality-api.open-meteo.com/v1/air-quality"
    CURRENT_FIELDS = (
        "us_aqi",
        "pm2_5",
        "pm10",
        "nitrogen_dioxide",
        "sulphur_dioxide",
        "carbon_monoxide",
        "dust",
    )

    def __init__(self, timeout: float = 15.0):
        self.timeout = timeout

    def fetch_current(self, latitude: float, longitude: float) -> dict[str, Any]:
        response = requests.get(
            self.BASE_URL,
            params={
                "latitude": latitude,
                "longitude": longitude,
                "current": ",".join(self.CURRENT_FIELDS),
                "timezone": "UTC",
            },
            timeout=self.timeout,
        )
        response.raise_for_status()
        payload = response.json()
        current = payload.get("current")
        if not isinstance(current, dict):
            raise ValueError("Open-Meteo returned no current air-quality observations")
        return {
            "time": current.get("time"),
            "units": payload.get("current_units", {}),
            "values": {field: current.get(field) for field in self.CURRENT_FIELDS},
        }