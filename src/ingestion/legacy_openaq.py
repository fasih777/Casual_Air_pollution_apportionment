"""Quarantined compatibility client for the deprecated OpenAQ API."""

from __future__ import annotations

import logging
import warnings
from typing import Any, Optional

import requests

logger = logging.getLogger(__name__)


class LegacyOpenAQClient:
    """Deprecated OpenAQ fallback; never used by the primary provider."""

    ENDPOINT = "https://api.openaq.org/v3/locations"

    def __init__(self, api_key: Optional[str] = None) -> None:
        warnings.warn(
            "LegacyOpenAQClient is deprecated and will be removed. "
            "Use OpenMeteoAirQualityProvider.",
            category=DeprecationWarning,
            stacklevel=2,
        )
        self.api_key = api_key

    def fetch_nearest_station(
        self,
        latitude: float,
        longitude: float,
        timeout_seconds: float = 5.0,
    ) -> Optional[dict[str, Any]]:
        """Return one nearby station or ``None`` on any fallback failure."""
        if not -90 <= latitude <= 90 or not -180 <= longitude <= 180:
            raise ValueError("latitude or longitude is outside valid bounds")
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")

        headers = {"X-API-Key": self.api_key} if self.api_key else {}
        try:
            response = requests.get(
                self.ENDPOINT,
                headers=headers,
                params={
                    "coordinates": f"{latitude},{longitude}",
                    "radius": 25_000,
                    "limit": 1,
                },
                timeout=timeout_seconds,
            )
            response.raise_for_status()
            payload = response.json()
            if not isinstance(payload, dict):
                raise ValueError("OpenAQ returned a non-object JSON payload")
            return payload
        except (requests.RequestException, TimeoutError, ValueError, TypeError) as error:
            logger.warning("Legacy OpenAQ fallback failed safely: %s", error)
            return None