"""Hardened Open-Meteo current air-quality provider.

The provider deliberately owns the Open-Meteo dependency boundary. Legacy
OpenAQ support is available only through ``LegacyOpenAQFallback`` and is never
selected automatically.
"""

from __future__ import annotations

import logging
import math
from datetime import datetime, timezone
from typing import Any, Optional

import openmeteo_requests
import requests
import requests_cache
from retry_requests import retry

logger = logging.getLogger(__name__)


class AirQualityProviderError(Exception):
    """Base exception for Open-Meteo provider failures."""


class RateLimitExceededError(AirQualityProviderError):
    """Raised when Open-Meteo returns 429 after retries are exhausted."""


class DataStalenessError(AirQualityProviderError):
    """Raised when the current observation is older than the allowed window."""


class OpenMeteoAirQualityProvider:
    """Fetch current global air quality with cache, retries, and validation."""

    AIR_QUALITY_ENDPOINT = "https://air-quality-api.open-meteo.com/v1/air-quality"
    CURRENT_FIELDS = (
        "us_aqi",
        "pm2_5",
        "pm10",
        "nitrogen_dioxide",
        "sulphur_dioxide",
        "carbon_monoxide",
        "dust",
    )
    DEFAULT_CACHE_TTL_SECONDS = 300
    MAX_ALLOWED_STALENESS_SECONDS = 7200

    def __init__(
        self,
        cache_name: str = ".cache/openmeteo_aqi",
        cache_expire_after: int = DEFAULT_CACHE_TTL_SECONDS,
        retries: int = 5,
        backoff_factor: float = 0.5,
        max_allowed_staleness_seconds: int = MAX_ALLOWED_STALENESS_SECONDS,
    ) -> None:
        if cache_expire_after < 0:
            raise ValueError("cache_expire_after must be non-negative")
        if max_allowed_staleness_seconds <= 0:
            raise ValueError("max_allowed_staleness_seconds must be positive")

        self._max_allowed_staleness_seconds = max_allowed_staleness_seconds
        self.cache_session = requests_cache.CachedSession(
            cache_name=cache_name,
            backend="sqlite",
            expire_after=cache_expire_after,
            allowable_methods=("GET",),
            stale_if_error=True,
        )
        self.retry_session = retry(
            self.cache_session,
            retries=retries,
            backoff_factor=backoff_factor,
            status_to_retry=(429, 500, 502, 503, 504),
        )
        self.client = openmeteo_requests.Client(session=self.retry_session)

    def fetch_live_air_quality(
        self,
        latitude: float,
        longitude: float,
        timeout_seconds: float = 10.0,
    ) -> dict[str, Any]:
        """Return validated current measurements for one coordinate."""
        self._validate_coordinates(latitude, longitude)
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")

        self.cache_session.request_defaults = {"timeout": timeout_seconds}
        params = {
            "latitude": latitude,
            "longitude": longitude,
            "current": list(self.CURRENT_FIELDS),
            "timezone": "UTC",
        }

        try:
            responses = self.client.weather_api(self.AIR_QUALITY_ENDPOINT, params=params)
            if not responses:
                raise AirQualityProviderError("Open-Meteo returned no locations")
            return self._parse_response(responses[0])
        except AirQualityProviderError:
            raise
        except requests.exceptions.Timeout as error:
            logger.warning("Open-Meteo request timed out: %s", error)
            raise AirQualityProviderError("Open-Meteo request timed out") from error
        except requests.exceptions.HTTPError as error:
            status_code = getattr(error.response, "status_code", None)
            if status_code == 429:
                raise RateLimitExceededError("Open-Meteo rate limit exhausted") from error
            raise AirQualityProviderError(
                f"Open-Meteo returned HTTP status {status_code}"
            ) from error
        except (requests.exceptions.RequestException, ValueError, TypeError, IndexError) as error:
            logger.warning("Open-Meteo response could not be processed: %s", error)
            raise AirQualityProviderError("Malformed Open-Meteo response") from error

    def _parse_response(self, response: Any) -> dict[str, Any]:
        current = response.Current()
        if current is None:
            raise AirQualityProviderError("Open-Meteo response has no current block")

        timestamp = current.Time()
        if timestamp is None:
            raise AirQualityProviderError("Open-Meteo response has no observation timestamp")
        now = datetime.now(timezone.utc).timestamp()
        age_seconds = now - float(timestamp)
        if age_seconds < -300:
            raise AirQualityProviderError("Open-Meteo observation timestamp is in the future")
        if age_seconds > self._max_allowed_staleness_seconds:
            raise DataStalenessError(
                f"Open-Meteo observation is {age_seconds:.0f}s old; "
                f"maximum is {self._max_allowed_staleness_seconds}s"
            )

        values = [self._sanitize_metric(current.Variables(index).Value()) for index in range(len(self.CURRENT_FIELDS))]
        return {
            "latitude": float(response.Latitude()),
            "longitude": float(response.Longitude()),
            "timestamp": datetime.fromtimestamp(timestamp, tz=timezone.utc).isoformat(),
            "us_aqi": values[0],
            "pm2_5": values[1],
            "pm10": values[2],
            "nitrogen_dioxide": values[3],
            "sulphur_dioxide": values[4],
            "carbon_monoxide": values[5],
            "dust": values[6],
        }

    @staticmethod
    def _validate_coordinates(latitude: float, longitude: float) -> None:
        if not math.isfinite(latitude) or not -90 <= latitude <= 90:
            raise ValueError("latitude must be between -90 and 90")
        if not math.isfinite(longitude) or not -180 <= longitude <= 180:
            raise ValueError("longitude must be between -180 and 180")

    @staticmethod
    def _sanitize_metric(value: Optional[float]) -> Optional[float]:
        """Keep missing measurements missing; reject invalid and negative values."""
        if value is None:
            return None
        try:
            numeric = float(value)
        except (TypeError, ValueError):
            return None
        if not math.isfinite(numeric) or numeric < 0:
            return None
        return round(numeric, 2)


class LegacyOpenAQFallback:
    """Opt-in compatibility boundary for the deprecated OpenAQ client."""

    def __init__(self, api_key: Optional[str] = None) -> None:
        from src.ingestion.legacy_openaq import LegacyOpenAQClient

        self._client = LegacyOpenAQClient(api_key=api_key)

    def fetch_nearest_station(
        self,
        latitude: float,
        longitude: float,
        timeout_seconds: float = 5.0,
    ) -> Optional[dict[str, Any]]:
        """Delegate to the isolated legacy client; never used automatically."""
        return self._client.fetch_nearest_station(latitude, longitude, timeout_seconds)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    provider = OpenMeteoAirQualityProvider()
    try:
        data = provider.fetch_live_air_quality(latitude=17.3850, longitude=78.4867)
        print("Successfully fetched live hardened data:")
        print(data)
    except AirQualityProviderError as error:
        print(f"Provider failed safely: {error}")