"""Live accuracy check: what the website shows vs. the official / published numbers.

For each city it records
  * site_*      what /api/v1/air-quality would show (the same station pipeline)
  * cpcb_*      the official CPCB station index for the nearest CPCB station
                (India AQI = highest pollutant sub-index, 24-hour average)
  * waqi_*      the US AQI aqicn.org publishes for its nearest station

and writes validation_out/live_check.json. OpenAQ allows about 60 requests a
minute on a free key, so the run is paced and takes a couple of minutes.
"""

from __future__ import annotations

import json
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from backend import stations

OUT = Path("validation_out/live_check.json")

CITIES: list[tuple[str, float, float]] = [
    ("New Delhi", 28.6139, 77.2090), ("Mumbai", 19.0760, 72.8777), ("Kolkata", 22.5726, 88.3639),
    ("Chennai", 13.0827, 80.2707), ("Bengaluru", 12.9716, 77.5946), ("Hyderabad", 17.3850, 78.4867),
    ("Ahmedabad", 23.0225, 72.5714), ("Pune", 18.5204, 73.8567), ("Jaipur", 26.9124, 75.7873),
    ("Lucknow", 26.8467, 80.9462), ("Kanpur", 26.4499, 80.3319), ("Patna", 25.5941, 85.1376),
    ("Chandigarh", 30.7333, 76.7794), ("Bhopal", 23.2599, 77.4126), ("Indore", 22.7196, 75.8577),
    ("Nagpur", 21.1458, 79.0882), ("Visakhapatnam", 17.6868, 83.2185), ("Guwahati", 26.1445, 91.7362),
    ("Bhubaneswar", 20.2961, 85.8245), ("Thiruvananthapuram", 8.5241, 76.9366), ("Kochi", 9.9312, 76.2673),
    ("Coimbatore", 11.0168, 76.9558), ("Amritsar", 31.6340, 74.8723), ("Ludhiana", 30.9010, 75.8573),
    ("Varanasi", 25.3176, 82.9739), ("Agra", 27.1767, 78.0081), ("Gurugram", 28.4595, 77.0266),
    ("Noida", 28.5355, 77.3910), ("Ghaziabad", 28.6692, 77.4538), ("Faridabad", 28.4089, 77.3178),
    ("Dehradun", 30.3165, 78.0322), ("Raipur", 21.2514, 81.6296), ("Ranchi", 23.3441, 85.3096),
    ("Jodhpur", 26.2389, 73.0243),
]

_state: dict[str, Any] = {"running": False, "done": 0, "total": len(CITIES), "started": None}
_lock = threading.Lock()


def _cpcb_reference(cpcb: stations.Cpcb, lat: float, lon: float) -> dict[str, Any]:
    try:
        r = cpcb.nearest(lat, lon)
    except Exception as error:
        return {"error": str(error)[:120]}
    if not r:
        return {"error": "no fresh CPCB station within 25 km"}
    return {"station": r["station"], "distance_km": r["distance_km"], "india_aqi": r["india_aqi_reported"],
            "dominant": r["dominant"], "observed_at": r["observed_at"], "subindex": r["india_subindex"]}


def _waqi_reference(waqi: stations.Waqi, lat: float, lon: float) -> dict[str, Any]:
    try:
        d = waqi._get(f"/feed/geo:{lat:.4f};{lon:.4f}/")
        r = waqi.parse_feed(d, lat, lon)
    except Exception as error:
        return {"error": str(error)[:120]}
    if not r:
        return {"error": "no station"}
    return {"station": r["station"], "distance_km": r["distance_km"], "us_aqi": r["us_aqi_reported"],
            "observed_at": r["observed_at"], "pm2_5": r["concentrations"].get("pm2_5"), "pm10": r["concentrations"].get("pm10")}


def run() -> None:
    providers = stations.configured()
    cpcb, waqi = providers.get("cpcb"), providers.get("waqi")
    rows = []
    for name, lat, lon in CITIES:
        started = time.monotonic()
        site = stations.nearest_reading(lat, lon)
        row: dict[str, Any] = {"city": name, "latitude": lat, "longitude": lon}
        if site.get("available"):
            row["site"] = {
                "station": site["station"], "provider": site["provider"], "distance_km": site["distance_km"],
                "observed_at": site["observed_at"], "india_aqi": site["india_aqi"], "india_basis": site["india_basis"],
                "us_aqi": site["us_aqi"], "pm2_5": site["concentrations"].get("pm2_5"), "pm10": site["concentrations"].get("pm10"),
                "pm_basis": site["basis"].get("pm2_5"), "stations_used": site.get("stations_used"),
            }
        else:
            row["site"] = {"error": site.get("reason"), "checked": site.get("checked")}
        row["cpcb"] = _cpcb_reference(cpcb, lat, lon) if cpcb else {"error": "no key"}
        row["waqi"] = _waqi_reference(waqi, lat, lon) if waqi else {"error": "no key"}
        rows.append(row)
        _state["done"] += 1
        # Stay under OpenAQ's free limit (each city costs up to four OpenAQ calls).
        time.sleep(max(0.0, 5.0 - (time.monotonic() - started)))
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({"generated_at": datetime.now(timezone.utc).isoformat(), "rows": rows}, indent=2), encoding="utf-8")


def start() -> dict[str, Any]:
    with _lock:
        if _state["running"]:
            return status()
        _state.update(running=True, done=0, started=datetime.now(timezone.utc).isoformat())

    def job() -> None:
        try:
            run()
        finally:
            _state["running"] = False

    threading.Thread(target=job, name="live-check", daemon=True).start()
    return status()


def status() -> dict[str, Any]:
    return dict(_state)


def results() -> dict[str, Any] | None:
    return json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else None
