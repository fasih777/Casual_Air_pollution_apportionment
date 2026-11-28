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
            params={"q": query, "format": "jsonv2", "limit": limit, "addressdetails": 1, "accept-language": "en"},
            headers={"User-Agent": "causal-air-pollution-apportionment/1.0"},
            timeout=self.timeout,
        )
        response.raise_for_status()
        return response.json()

    @staticmethod
    def tidy(results: list[dict]) -> list[dict]:
        """Turn raw Nominatim results into short labels: 'Gachibowli' + 'Hyderabad, Telangana, India'."""
        out = []
        for r in results:
            addr = r.get("address") or {}
            label = r.get("name") or (r.get("display_name") or "").split(",")[0]
            city = addr.get("city") or addr.get("town") or addr.get("village") or addr.get("county") or addr.get("state_district")
            parts = [p for p in (city if city != label else None, addr.get("state"), addr.get("country")) if p]
            try:
                lat, lon = float(r["lat"]), float(r["lon"])
            except (KeyError, TypeError, ValueError):
                continue
            out.append({"label": label, "context": ", ".join(parts), "latitude": round(lat, 4), "longitude": round(lon, 4),
                        "kind": "locality", "match": 0})
        return out

    def reverse(self, latitude: float, longitude: float) -> str | None:
        """Short place name (area, city) for a coordinate, or None if unknown."""
        response = requests.get(
            "https://nominatim.openstreetmap.org/reverse",
            params={"lat": latitude, "lon": longitude, "format": "jsonv2", "zoom": 14, "accept-language": "en"},
            headers={"User-Agent": "causal-air-pollution-apportionment/1.0"},
            timeout=self.timeout,
        )
        response.raise_for_status()
        address = response.json().get("address") or {}
        area = address.get("suburb") or address.get("neighbourhood") or address.get("town") or address.get("village")
        city = address.get("city") or address.get("town") or address.get("county") or address.get("state_district")
        parts = [p for p in (area, city) if p]
        if len(parts) == 2 and parts[0] == parts[1]:
            parts = parts[:1]
        if not parts and address.get("state"):
            parts = [address["state"]]
        return ", ".join(parts) or None