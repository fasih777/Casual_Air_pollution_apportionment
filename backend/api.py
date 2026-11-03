"""Free-tier API for live air quality and deterministic source attribution.

Run from the repository root with: uvicorn backend.api:app --reload
"""

from __future__ import annotations

import os
import time
import logging
from typing import Any
from datetime import datetime, timezone, timedelta

import pandas as pd
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.util import get_remote_address
from slowapi.errors import RateLimitExceeded

from backend.schemas import AirQualityResponse, HistoryResponse
from backend.storage import ObservationStore
from src.ingestion.air_quality_provider import OpenMeteoAirQualityProvider
from src.ingestion.firms_client import FirmsClient
from src.ingestion.nominatim_geocoder import NominatimGeocoder
from src.models.source_attribution import attribute_sources

# Configure standard logging
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger(__name__)

limiter = Limiter(key_func=get_remote_address)
app = FastAPI(title="Causal Air Pollution Apportionment API", version="1.0.0")
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

# CORS Middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=[origin.strip() for origin in os.getenv("CORS_ORIGINS", "http://localhost:8501").split(",") if origin.strip()],
    allow_credentials=False,
    allow_methods=["GET"],
    allow_headers=["Accept", "Content-Type"],
)

_cache: dict[str, tuple[float, Any]] = {}
CACHE_TTL_SECONDS = 300
CONCENTRATION_UNIT = "µg/m³"
air_quality_provider = OpenMeteoAirQualityProvider()
observation_store = ObservationStore(os.getenv("OBSERVATION_DB_PATH", "data/processed/observations.sqlite3"))


def _cached(key: str, loader):
    now = time.monotonic()
    cached = _cache.get(key)
    if cached and now - cached[0] < CACHE_TTL_SECONDS:
        return cached[1]
    value = loader()
    _cache[key] = (now, value)
    return value


def _coordinate(value: float, name: str, minimum: float, maximum: float) -> float:
    if not minimum <= value <= maximum:
        raise HTTPException(422, f"{name} must be between {minimum} and {maximum}")
    return value


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/ready")
def ready() -> dict[str, str]:
    return {"status": "ready"}


@app.get("/api/v1/geocode", responses={502: {"description": "Geocoding provider unavailable"}})
@limiter.limit("30/minute")
def geocode(request: Request, q: str = Query(min_length=2, max_length=200)) -> list[dict]:
    try:
        logger.info(f"Geocoding request for '{q}'")
        return _cached(f"geocode:{q.lower()}", lambda: NominatimGeocoder().search(q))
    except Exception as error:
        logger.exception("Geocoding failed")
        raise HTTPException(502, f"Geocoding service unavailable: {error}") from error


@app.get(
    "/api/v1/air-quality",
    response_model=AirQualityResponse,
    responses={422: {"description": "Invalid coordinates"}, 502: {"description": "Air-quality provider unavailable"}},
)
@limiter.limit("20/minute")
def air_quality(
    request: Request,
    latitude: float = Query(...),
    longitude: float = Query(...),
    include_firms: bool = Query(True),
) -> dict[str, Any]:
    latitude = _coordinate(latitude, "latitude", -90.0, 90.0)
    longitude = _coordinate(longitude, "longitude", -180.0, 180.0)
    key = f"air:{latitude:.5f}:{longitude:.5f}:{include_firms}"

    def load() -> dict[str, Any]:
        try:
            logger.info(f"Fetching live air quality for {latitude}, {longitude}")
            observation = air_quality_provider.fetch_live_air_quality(latitude, longitude)
        except Exception as error:
            logger.exception("Air quality fetch failed")
            raise HTTPException(502, f"Open-Meteo air-quality service unavailable: {error}") from error

        satellite = FirmsClient(os.getenv("NASA_FIRMS_MAP_KEY")).fetch_nearby(latitude, longitude) if include_firms else {"available": False, "reason": "disabled"}
        result = attribute_sources(observation, satellite)
        observation_store.save(observation)
        return {
            "location": {"latitude": latitude, "longitude": longitude},
            "observed_at": observation["timestamp"],
            "source": "Open-Meteo Air Quality API (CAMS/ECMWF)",
            "air_quality": {
                "us_aqi": observation.get("us_aqi"),
                "units": {
                    "us_aqi": "US AQI",
                    "pm2_5": CONCENTRATION_UNIT,
                    "pm10": CONCENTRATION_UNIT,
                    "nitrogen_dioxide": CONCENTRATION_UNIT,
                    "sulphur_dioxide": CONCENTRATION_UNIT,
                    "carbon_monoxide": CONCENTRATION_UNIT,
                    "dust": CONCENTRATION_UNIT,
                },
                "concentrations": {k: observation.get(k) for k in air_quality_provider.CURRENT_FIELDS},
            },
            "attribution": {
                "percentages": result.percentages, 
                "dominant_source": result.dominant_source, 
                "raw_scores": result.raw_scores, 
                "evidence": result.evidence, 
                "justification": result.justification,
                "data_quality": result.data_quality,
                "confidence": result.confidence
                ,"method": "deterministic atmospheric proxy screening"
            },
            "satellite_proof": satellite,
        }

    return _cached(key, load)

@app.get("/api/v1/history", response_model=HistoryResponse, responses={422: {"description": "Invalid coordinates"}, 502: {"description": "History provider unavailable"}})
@limiter.limit("20/minute")
def get_history(
    request: Request,
    latitude: float = Query(...),
    longitude: float = Query(...),
    days: int = Query(30, ge=1, le=90)
) -> dict[str, Any]:
    latitude = _coordinate(latitude, "latitude", -90.0, 90.0)
    longitude = _coordinate(longitude, "longitude", -180.0, 180.0)
    
    key = f"history:{latitude:.5f}:{longitude:.5f}:{days}"
    
    def load_history():
        logger.info("Reading %s-day history for %s, %s", days, latitude, longitude)
        stored = observation_store.recent(latitude, longitude, days)
        if stored:
            return {"location": {"latitude": latitude, "longitude": longitude}, "days_returned": days, "source": "local observation store", "history": stored}
        # Fetch directly from Open-Meteo historical API
        try:
            import openmeteo_requests
            import requests_cache
            from retry_requests import retry
            
            cache_session = requests_cache.CachedSession('.cache/openmeteo_history', expire_after=3600)
            retry_session = retry(cache_session, retries=5, backoff_factor=0.2)
            openmeteo = openmeteo_requests.Client(session=retry_session)
            
            url = "https://air-quality-api.open-meteo.com/v1/air-quality"
            params = {
                "latitude": latitude,
                "longitude": longitude,
                "hourly": ["pm10", "pm2_5", "us_aqi"],
                "past_days": days,
                "timezone": "UTC"
            }
            responses = openmeteo.weather_api(url, params=params)
            response = responses[0]
            hourly = response.Hourly()
            
            timestamps = pd.date_range(
                start = pd.to_datetime(hourly.Time(), unit = "s", utc = True),
                end = pd.to_datetime(hourly.TimeEnd(), unit = "s", utc = True),
                freq = pd.Timedelta(seconds = hourly.Interval()),
                inclusive = "left"
            )
            
            pm10 = hourly.Variables(0).ValuesAsNumpy()
            pm2_5 = hourly.Variables(1).ValuesAsNumpy()
            us_aqi = hourly.Variables(2).ValuesAsNumpy()
            
            history_data = []
            for i in range(len(timestamps)):
                # Skip NaNs
                if pd.isna(pm2_5[i]):
                    continue
                history_data.append({
                    "timestamp": timestamps[i].isoformat(),
                    "pm10": float(pm10[i]),
                    "pm2_5": float(pm2_5[i]),
                    "us_aqi": float(us_aqi[i]) if not pd.isna(us_aqi[i]) else None
                })
                
            history = {
                "location": {"latitude": latitude, "longitude": longitude},
                "days_returned": days,
                "source": "Open-Meteo historical modeled data",
                "history": history_data,
            }
            for record in history_data:
                observation_store.save({"latitude": latitude, "longitude": longitude, "timestamp": record["timestamp"], **record})
            return history
        except Exception as error:
            logger.exception("Failed to fetch history")
            raise HTTPException(502, f"History fetch failed: {error}") from error
            
    return _cached(key, load_history)