"""Prepare recorded data so the app works fully offline (for example, in a viva room).

Usage, from the project root:
    python scripts/record_demo_data.py            # seed from data already in the repository
    python scripts/record_demo_data.py --live     # also record fresh live snapshots (needs internet)

Seeded snapshots come from real data only:
  * Fresno, CA: one hour of EPA AQS station measurements (data/fresno/fresno_hourly.csv),
    converted from ppb/ppm to µg/m³ at 25 °C.
  * New Delhi and Lagos: the latest Open-Meteo readings already saved in the local
    observation store (PM2.5, PM10 and AQI only).
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd  # noqa: E402

from backend.recorded import SnapshotStore, pm25_to_us_aqi  # noqa: E402

# Cities shown as quick picks in the frontend.
DEMO_CITIES = [
    ("Hyderabad, India", 17.385, 78.4867),
    ("New Delhi, India", 28.6139, 77.209),
    ("Mumbai, India", 19.076, 72.8777),
    ("Kolkata, India", 22.5726, 88.3639),
    ("Lagos, Nigeria", 6.4541, 3.3947),
    ("Fresno, California", 36.7853, -119.7742),
]

PPB_NO2, PPB_SO2, PPM_CO = 1.88, 2.62, 1145.0
NO_FIRE = {"available": False, "reason": "not captured in this recorded snapshot"}


def _num(value):
    return None if pd.isna(value) else float(value)


def seed(store: SnapshotStore) -> None:
    from backend.api import build_air_quality_response

    hourly = pd.read_csv("data/fresno/fresno_hourly.csv", parse_dates=["datetime"])
    row = hourly.loc[hourly["datetime"] == "2022-12-15 19:00:00"].iloc[0]
    pm25 = _num(row.pm25)
    obs = {
        "timestamp": "2022-12-15T19:00:00-08:00",
        "us_aqi": pm25_to_us_aqi(pm25),
        "pm2_5": pm25,
        "pm10": _num(row.pm10),
        "nitrogen_dioxide": round(row.no2 * PPB_NO2, 1) if _num(row.no2) is not None else None,
        "sulphur_dioxide": round(row.so2 * PPB_SO2, 1) if _num(row.so2) is not None else None,
        "carbon_monoxide": round(row.co * PPM_CO, 1) if _num(row.co) is not None else None,
        "dust": None,
    }
    lat, lon = 36.7853, -119.7742
    store.save("Fresno, California", build_air_quality_response(lat, lon, obs, NO_FIRE, "EPA AQS station 06-019-0011 (measured)"))
    print("Seeded Fresno, California from EPA AQS data")

    with sqlite3.connect("data/processed/observations.sqlite3") as db:
        for label, lat, lon in (("New Delhi, India", 28.6139, 77.209), ("Lagos, Nigeria", 6.4541, 3.3947)):
            found = db.execute(
                """SELECT observed_at, pm2_5, pm10, us_aqi FROM observations
                WHERE ABS(latitude - ?) < 0.02 AND ABS(longitude - ?) < 0.02 AND pm2_5 IS NOT NULL
                ORDER BY observed_at DESC LIMIT 1""",
                (lat, lon),
            ).fetchone()
            if not found:
                continue
            obs = {"timestamp": found[0], "pm2_5": found[1], "pm10": found[2], "us_aqi": found[3],
                   "nitrogen_dioxide": None, "sulphur_dioxide": None, "carbon_monoxide": None, "dust": None}
            store.save(label, build_air_quality_response(lat, lon, obs, NO_FIRE, "Open-Meteo Air Quality API (CAMS/ECMWF)"))
            print(f"Seeded {label} from the local observation store")


def record_live() -> None:
    from fastapi.testclient import TestClient

    from backend.api import app

    client = TestClient(app)
    for label, lat, lon in DEMO_CITIES:
        r = client.get("/api/v1/air-quality", params={"latitude": lat, "longitude": lon, "label": label})
        h = client.get("/api/v1/history", params={"latitude": lat, "longitude": lon, "days": 30})
        mode = r.json().get("data_status", {}).get("mode") if r.ok else f"HTTP {r.status_code}"
        print(f"{label:22s} current: {mode:9s} history: {'ok' if h.ok else h.status_code}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--live", action="store_true", help="record fresh live snapshots for the demo cities")
    args = parser.parse_args()
    seed(SnapshotStore())
    if args.live:
        record_live()
