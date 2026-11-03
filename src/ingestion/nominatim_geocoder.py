"""OpenStreetMap Nominatim geocoding client."""

from __future__ import annotations

import requests


class NominatimGeocoder:
    BASE_URL = "https://nominatim.openstreetmap.org/search"

    def __init__(self, timeout: float = 10.0):
        self.timeout = timeout

    def search(self, query: str, limit: int = 5) -> list[dict]:
        response = requests.get(
            self.BASE_URL,
            params={"q": query, "format": "jsonv2", "limit": limit},
            headers={"User-Agent": "causal-air-pollution-apportionment/1.0"},
            timeout=self.timeout,
        )
        response.raise_for_status()
        return response.json()