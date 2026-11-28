"""Photon (komoot) geocoder: OpenStreetMap search designed for search-as-you-type."""

from __future__ import annotations

from typing import Optional

import requests

PHOTON_URL = "https://photon.komoot.io/api/"


def search(query: str, limit: int = 6, near: Optional[tuple[float, float]] = None, timeout: float = 4.0) -> list[dict]:
    params: list[tuple[str, str]] = [("q", query), ("limit", str(limit)), ("lang", "en")]
    # Places and areas only (no bus stops or shops).
    for layer in ("city", "district", "locality", "county", "state"):
        params.append(("layer", layer))
    if near:
        params += [("lat", f"{near[0]:.4f}"), ("lon", f"{near[1]:.4f}")]
    r = requests.get(PHOTON_URL, params=params, headers={"User-Agent": "causal-air-pollution-apportionment/1.0"}, timeout=timeout)
    r.raise_for_status()
    out, seen = [], set()
    for f in r.json().get("features", []):
        p = f.get("properties") or {}
        lon, lat = (f.get("geometry") or {}).get("coordinates", [None, None])[:2]
        name = p.get("name")
        if not name or lat is None:
            continue
        city = p.get("city") if p.get("city") != name else None
        context = ", ".join(x for x in (city, p.get("state"), p.get("country")) if x)
        key = (name, round(lat, 2), round(lon, 2))
        if key in seen:
            continue
        seen.add(key)
        out.append({"label": name, "context": context, "latitude": round(lat, 4), "longitude": round(lon, 4), "kind": "locality", "match": 0})
    return out
