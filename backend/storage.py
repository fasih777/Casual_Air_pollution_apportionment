"""Small SQLite persistence layer for observed air-quality snapshots."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any


class ObservationStore:
    def __init__(self, path: str = "data/processed/observations.sqlite3") -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as connection:
            connection.execute(
                """CREATE TABLE IF NOT EXISTS observations (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    latitude REAL NOT NULL,
                    longitude REAL NOT NULL,
                    observed_at TEXT NOT NULL,
                    pm2_5 REAL,
                    pm10 REAL,
                    us_aqi REAL
                )"""
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_observations_location_time "
                "ON observations(latitude, longitude, observed_at)"
            )

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.path)

    def save(self, observation: dict[str, Any]) -> None:
        with self._connect() as connection:
            connection.execute(
                """INSERT INTO observations
                (latitude, longitude, observed_at, pm2_5, pm10, us_aqi)
                VALUES (?, ?, ?, ?, ?, ?)""",
                (
                    observation["latitude"], observation["longitude"],
                    observation["timestamp"], observation.get("pm2_5"),
                    observation.get("pm10"), observation.get("us_aqi"),
                ),
            )

    def recent(self, latitude: float, longitude: float, days: int) -> list[dict[str, Any]]:
        since = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
        with self._connect() as connection:
            rows = connection.execute(
                """SELECT observed_at, pm2_5, pm10, us_aqi
                FROM observations
                WHERE ABS(latitude - ?) < 0.00001
                  AND ABS(longitude - ?) < 0.00001
                  AND observed_at >= ?
                ORDER BY observed_at""",
                (latitude, longitude, since),
            ).fetchall()
        return [{"timestamp": row[0], "pm2_5": row[1], "pm10": row[2], "us_aqi": row[3]} for row in rows]