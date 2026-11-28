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
            # Remove repeated provider observations, then enforce uniqueness.
            connection.execute(
                """DELETE FROM observations WHERE id NOT IN (
                    SELECT MIN(id) FROM observations
                    GROUP BY ROUND(latitude, 4), ROUND(longitude, 4), observed_at
                )"""
            )
            connection.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS idx_observations_unique "
                "ON observations(ROUND(latitude, 4), ROUND(longitude, 4), observed_at)"
            )

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.path)

    _INSERT = """INSERT OR IGNORE INTO observations
                (latitude, longitude, observed_at, pm2_5, pm10, us_aqi)
                VALUES (?, ?, ?, ?, ?, ?)"""

    @staticmethod
    def _row(observation: dict[str, Any]) -> tuple:
        return (
            observation["latitude"], observation["longitude"],
            observation["timestamp"], observation.get("pm2_5"),
            observation.get("pm10"), observation.get("us_aqi"),
        )

    def save(self, observation: dict[str, Any]) -> None:
        with self._connect() as connection:
            connection.execute(self._INSERT, self._row(observation))

    def save_many(self, observations: list[dict[str, Any]]) -> None:
        with self._connect() as connection:
            connection.executemany(self._INSERT, [self._row(o) for o in observations])

    def latest_window(
        self, latitude: float, longitude: float, days: int, tolerance_deg: float = 0.1
    ) -> list[dict[str, Any]]:
        """Most recent ``days`` of recorded history near a location, whenever it was recorded."""
        with self._connect() as connection:
            nearest = connection.execute(
                """SELECT latitude, longitude, MAX(observed_at), COUNT(*) AS n
                FROM observations
                WHERE ABS(latitude - ?) <= ? AND ABS(longitude - ?) <= ?
                GROUP BY ROUND(latitude, 4), ROUND(longitude, 4)
                ORDER BY n DESC LIMIT 1""",
                (latitude, tolerance_deg, longitude, tolerance_deg),
            ).fetchone()
            if nearest is None:
                return []
            lat, lon, last = nearest[0], nearest[1], nearest[2]
            since = (datetime.fromisoformat(last) - timedelta(days=days)).isoformat()
            rows = connection.execute(
                """SELECT observed_at, pm2_5, pm10, us_aqi FROM observations
                WHERE ABS(latitude - ?) < 0.00001 AND ABS(longitude - ?) < 0.00001
                  AND observed_at > ?
                ORDER BY observed_at""",
                (lat, lon, since),
            ).fetchall()
        return [{"timestamp": r[0], "pm2_5": r[1], "pm10": r[2], "us_aqi": r[3]} for r in rows]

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