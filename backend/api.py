"""Free-tier API for live air quality and deterministic source attribution.

Run from the repository root with: uvicorn backend.api:app --reload
"""

from __future__ import annotations

import os
import time
import logging
from contextlib import asynccontextmanager
from typing import Any
from datetime import datetime, timezone, timedelta

import pandas as pd
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.util import get_remote_address
from slowapi.errors import RateLimitExceeded

from backend import map_layers, map_points, stations
from backend.env import load_env
from backend.recorded import SnapshotStore
from backend.research import research_summary
from backend.schemas import AirQualityResponse, HistoryResponse
from backend.storage import ObservationStore
from src.ingestion.air_quality_provider import OpenMeteoAirQualityProvider
from src.ingestion.firms_client import FirmsClient
from src.ingestion.nominatim_geocoder import NominatimGeocoder
from src.models.source_attribution import attribute_sources

# Read API keys (OPENAQ_API_KEY, WAQI_TOKEN, DATA_GOV_IN_KEY, NASA_FIRMS_MAP_KEY) from .env
load_env()

# Configure standard logging
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger(__name__)

limiter = Limiter(key_func=get_remote_address)
@asynccontextmanager
async def lifespan(_app: FastAPI):
    stations.warm_up()  # start the CPCB download so the first visitor gets official data
    yield


app = FastAPI(
    lifespan=lifespan,
    title="Causal Air Pollution Apportionment API",
    version="1.1.0",
    description=(
        "Live modeled air quality with deterministic source screening, recorded-data fallback "
        "for offline use, and the research results behind the causal (DML) method."
    ),
)
app.state.limiter = limiter

app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

# CORS Middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=[origin.strip() for origin in os.getenv("CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000,http://localhost:8501").split(",") if origin.strip()],
    allow_credentials=False,
    allow_methods=["GET"],
    allow_headers=["Accept", "Content-Type"],
)

_cache: dict[str, tuple[float, Any]] = {}
CACHE_TTL_SECONDS = 300
CONCENTRATION_UNIT = "µg/m³"
# Few, short retries so an offline machine falls back to recorded data quickly.
air_quality_provider = OpenMeteoAirQualityProvider(retries=2, backoff_factor=0.3)
observation_store = ObservationStore(os.getenv("OBSERVATION_DB_PATH", "data/processed/observations.sqlite3"))
snapshot_store = SnapshotStore(os.getenv("SNAPSHOT_PATH", "data/demo/snapshots.json"))


def _offline() -> bool:
    """CAA_DATA_MODE=offline serves recorded data only (useful for presentations without internet)."""
    return os.getenv("CAA_DATA_MODE", "live").strip().lower() == "offline"


def _cached(key: str, loader):
    now = time.monotonic()
    cached = _cache.get(key)
    if cached and now - cached[0] < CACHE_TTL_SECONDS:
        return cached[1]
    value = loader()
    _cache[key] = (now, value)
    return value


def build_air_quality_response(
    latitude: float,
    longitude: float,
    observation: dict[str, Any],
    satellite: dict[str, Any],
    source: str,
) -> dict[str, Any]:
    """Shape one observation into the public response, including proxy screening."""
    result = attribute_sources(observation, satellite)
    return {
        "location": {"latitude": latitude, "longitude": longitude},
        "observed_at": observation.get("timestamp"),
        "source": source,
        "air_quality": {
            "us_aqi": observation.get("us_aqi"),
            "units": {"us_aqi": "US AQI", **{k: CONCENTRATION_UNIT for k in OpenMeteoAirQualityProvider.CURRENT_FIELDS if k != "us_aqi"}},
            "concentrations": {k: observation.get(k) for k in OpenMeteoAirQualityProvider.CURRENT_FIELDS},
        },
        "attribution": {
            "percentages": result.percentages,
            "dominant_source": result.dominant_source,
            "raw_scores": result.raw_scores,
            "evidence": result.evidence,
            "justification": result.justification,
            "data_quality": result.data_quality,
            "confidence": result.confidence,
            "method": "deterministic atmospheric proxy screening",
        },
        "satellite_proof": satellite,
        "attribution_mode": "proxy_screening",
        "causal_validity": "not_established",
        "proxy_formula_version": "proxy-v1",
    }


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


@app.get("/api/v1/meta")
def meta() -> dict[str, Any]:
    """Data mode and the locations that have recorded snapshots available offline."""
    return {
        "data_mode": "offline" if _offline() else "live",
        "attribution_mode": "proxy_screening",
        "causal_validity": "not_established",
        "proxy_formula_version": "proxy-v1",
        "recorded_locations": [
            {
                "label": snap.get("label"),
                "latitude": snap["latitude"],
                "longitude": snap["longitude"],
                "observed_at": snap["response"].get("observed_at"),
            }
            for snap in snapshot_store.all()
        ],
    }


@app.get(
    "/api/v1/map",
    responses={422: {"description": "Invalid bounding box"}, 503: {"description": "No data for this view"}},
)
@limiter.limit("30/minute")
def air_quality_map(
    request: Request,
    south: float = Query(..., ge=-90, le=90),
    west: float = Query(..., ge=-540, le=540),
    north: float = Query(..., ge=-90, le=90),
    east: float = Query(..., ge=-540, le=540),
    scale: str = Query("us", pattern="^(us|in)$"),
) -> dict[str, Any]:
    """Air quality inside a map view: CPCB stations (Indian AQI) or WAQI stations (US AQI), else model points."""
    if north <= south:
        raise HTTPException(422, "north must be greater than south")
    # Normalise longitudes from a wrapped web map into -180..180.
    if east - west >= 360:
        west, east = -180.0, 180.0
    else:
        west = ((west + 180) % 360) - 180
        east = ((east + 180) % 360) - 180
    box = map_points.snap_box(south, west, north, east)

    def recorded(reason: str) -> dict[str, Any]:
        points = []
        for snap in snapshot_store.all():
            if map_points._in_box(snap["latitude"], snap["longitude"], *box):
                aq = snap["response"].get("air_quality", {})
                conc = aq.get("concentrations", {})
                points.append({
                    "name": (snap.get("label") or "").split(",")[0] or None,
                    "latitude": snap["latitude"],
                    "longitude": snap["longitude"],
                    "kind": "city",
                    "us_aqi": aq.get("us_aqi"),
                    "pm2_5": conc.get("pm2_5"),
                    "pm10": conc.get("pm10"),
                    "observed_at": snap["response"].get("observed_at"),
                })
        return {"points": points, "data_status": {"mode": "recorded", "reason": reason}}

    if _offline():
        return recorded("Offline mode is on.")

    if scale == "in":
        cpcb_points = [
            {"name": st["station"].split(" - ")[0], "latitude": st["latitude"], "longitude": st["longitude"], "kind": "station",
             "india_aqi": st["india_aqi"], "us_aqi": None, "pm2_5": st.get("pm2_5"), "pm10": st.get("pm10"),
             "observed_at": st.get("observed_at"), "network": "CPCB",
             "city": st.get("city"), "state": st.get("state"), "subindex": st.get("subindex"),
             "range": st.get("range"), "dominant": st.get("dominant")}
            for st in stations.Cpcb.cached_stations()
            if st["india_aqi"] is not None and map_points._in_box(st["latitude"], st["longitude"], *box)
        ]
        if cpcb_points:
            return {"points": cpcb_points, "data_status": {"mode": "live"}, "source": "stations", "scale": "in"}

    waqi = stations.configured().get("waqi")
    if waqi is not None:
        def load_stations() -> dict[str, Any]:
            south_, west_, north_, east_ = box
            points = [
                {**p, "kind": "station", "pm2_5": None, "pm10": None}
                for p in waqi.bounds(south_, west_, north_, east_)
            ]
            return {"points": points[:400], "data_status": {"mode": "live"}, "source": "stations"}

        try:
            return _cached("mapst:" + ":".join(f"{v:g}" for v in box), load_stations)
        except Exception as error:
            logger.warning("WAQI map failed, using model points: %s", error)

    def load() -> dict[str, Any]:
        planned = map_points.plan_points(*box)
        if not planned:
            return {"points": [], "data_status": {"mode": "live"}}
        try:
            points = map_points.fetch_current(planned)
        except Exception as error:
            logger.warning("Map fetch failed, using recorded data: %s", error)
            return recorded("The live provider could not be reached.")
        return {"points": points, "data_status": {"mode": "live"}}

    result = _cached("map:" + ":".join(f"{v:g}" for v in box), load)
    if result["data_status"]["mode"] == "recorded":
        _cache.pop("map:" + ":".join(f"{v:g}" for v in box), None)  # retry live next time
    return result


def _layer_box(south: float, west: float, north: float, east: float) -> tuple[float, float, float, float]:
    if north <= south:
        raise HTTPException(422, "north must be greater than south")
    if east - west >= 360:
        west, east = -180.0, 180.0
    else:
        west = ((west + 180) % 360) - 180
        east = ((east + 180) % 360) - 180
    return map_points.snap_box(south, west, north, east)


@app.get("/api/v1/map/wind")
@limiter.limit("30/minute")
def map_wind(
    request: Request,
    south: float = Query(..., ge=-90, le=90),
    west: float = Query(..., ge=-540, le=540),
    north: float = Query(..., ge=-90, le=90),
    east: float = Query(..., ge=-540, le=540),
) -> dict[str, Any]:
    """Current 10 m wind on a grid over the view (Open-Meteo)."""
    box = _layer_box(south, west, north, east)
    if _offline():
        return {"available": False, "reason": "Offline mode is on.", "points": []}
    try:
        return _cached("wind:" + ":".join(f"{v:g}" for v in box), lambda: map_layers.wind_grid(*box))
    except Exception as error:
        logger.warning("Wind layer failed: %s", error)
        return {"available": False, "reason": "Open-Meteo could not be reached.", "points": []}


@app.get("/api/v1/map/fires")
@limiter.limit("30/minute")
def map_fires(
    request: Request,
    south: float = Query(..., ge=-90, le=90),
    west: float = Query(..., ge=-540, le=540),
    north: float = Query(..., ge=-90, le=90),
    east: float = Query(..., ge=-540, le=540),
) -> dict[str, Any]:
    """Active fires seen by satellite in the last 24 hours (NASA FIRMS, VIIRS)."""
    box = _layer_box(south, west, north, east)
    key = os.getenv("NASA_FIRMS_MAP_KEY")
    if not key:
        return {"available": False, "reason": "Add NASA_FIRMS_MAP_KEY to .env to show fires.", "points": []}
    if _offline():
        return {"available": False, "reason": "Offline mode is on.", "points": []}
    try:
        return _cached("fires:" + ":".join(f"{v:g}" for v in box), lambda: map_layers.fires(key, *box))
    except Exception as error:
        logger.warning("Fire layer failed: %s", error)
        return {"available": False, "reason": "NASA FIRMS could not be reached.", "points": []}


@app.get("/api/v1/sources")
def data_sources() -> dict[str, Any]:
    """Which real-time providers are configured (keys present), without revealing keys."""
    return {
        "openaq": bool(os.getenv("OPENAQ_API_KEY")),
        "waqi": bool(os.getenv("WAQI_TOKEN")),
        "cpcb": bool(os.getenv("DATA_GOV_IN_KEY")),
        "firms": bool(os.getenv("NASA_FIRMS_MAP_KEY")),
        "model": "open-meteo",
        "cpcb_feed": {**stations.Cpcb.status, "refreshing": stations.Cpcb._refreshing},
    }


@app.get("/api/v1/station/{uid}", responses={404: {"description": "Station not found"}})
@limiter.limit("60/minute")
def station_detail(request: Request, uid: int) -> dict[str, Any]:
    """Details of one map station (WAQI id): AQI, PM2.5, PM10, time."""
    waqi = stations.configured().get("waqi")
    if waqi is None:
        raise HTTPException(404, "Station details need a WAQI token in .env")

    def load() -> dict[str, Any]:
        r = waqi.station(uid)
        if r is None:
            raise HTTPException(404, "Station not found")
        conc = r["concentrations"]
        india, _, _ = stations.aqi_scales.india_aqi(conc)
        return {
            "name": r["station"], "latitude": r["latitude"], "longitude": r["longitude"], "kind": "station", "uid": uid,
            "us_aqi": r["us_aqi_reported"], "india_aqi": india,
            "pm2_5": conc.get("pm2_5"), "pm10": conc.get("pm10"), "observed_at": r["observed_at"], "network": r["network"],
        }

    return _cached(f"station:{uid}", load)


@app.get("/api/v1/live-check")
def live_check_endpoint(start: bool = Query(False)) -> dict[str, Any]:
    """Accuracy check across 34 Indian cities: site value vs CPCB and aqicn.org. ?start=true runs it."""
    from backend import live_check

    status = live_check.start() if start else live_check.status()
    return {"status": status, "results": live_check.results()}


@app.get("/api/v1/station-debug")
@limiter.limit("10/minute")
def station_debug(request: Request, latitude: float = Query(..., ge=-90, le=90), longitude: float = Query(..., ge=-180, le=180)) -> dict[str, Any]:
    """Raw fused station result for a coordinate, uncached, for checking providers."""
    return stations.nearest_reading(latitude, longitude)


@app.get("/api/v1/study/probe")
def study_probe() -> dict[str, Any]:
    """Data availability check for the measurement study (reference vs low-cost sensors)."""
    from backend import study

    return study.probe()


@app.get("/api/v1/study/download")
def study_download(start: bool = Query(False)) -> dict[str, Any]:
    """30-day hourly PM download for the paper. ?start=true begins it; without, returns progress."""
    from backend import study

    return study.start() if start else study.status()


@app.get("/api/v1/epa/download")
def epa_download(start: bool = Query(False)) -> dict[str, Any]:
    """Phase 1 data: EPA bulk speciation + hourly files for the validation sites. ?start=true begins it."""
    from backend import epa_bulk

    return epa_bulk.start() if start else epa_bulk.status()


@app.get("/api/v1/site-inputs")
def site_inputs(start: bool = Query(False)) -> dict[str, Any]:
    """ERA5 weather and FIRMS fire power for the validation sites and Delhi. ?start=true begins it."""
    from backend import site_inputs as si

    return si.start() if start else si.status()


@app.get("/api/v1/research")
def research() -> dict[str, Any]:
    """Synthetic recovery study and Fresno real-data validation results."""
    return research_summary()


@app.get("/api/v1/places")
@limiter.limit("240/minute")
def place_search(
    request: Request,
    q: str = Query(..., min_length=1, max_length=100),
    limit: int = Query(8, ge=1, le=20),
    latitude: float | None = Query(None, ge=-90, le=90),
    longitude: float | None = Query(None, ge=-180, le=180),
) -> dict[str, Any]:
    """Instant search over Indian cities and towns, world cities and CPCB stations (no network call)."""
    from backend import places

    near = (latitude, longitude) if latitude is not None and longitude is not None else None
    results = places.search(q, limit=limit, near=near, stations=stations.Cpcb.cached_stations())
    # Tell the app when to also ask OpenStreetMap (small localities aren't in the directory).
    strong = bool(results) and (
        results[0]["match"] >= 100
        or (results[0]["match"] >= 75 and ("India" in results[0]["context"] or results[0]["kind"] == "station"))
    )
    return {"query": q, "results": results, "complete": strong}


@app.get("/api/v1/geocode", responses={502: {"description": "Geocoding provider unavailable"}})
@limiter.limit("60/minute")
def geocode(
    request: Request,
    q: str = Query(min_length=2, max_length=200),
    latitude: float | None = Query(None, ge=-90, le=90),
    longitude: float | None = Query(None, ge=-180, le=180),
) -> list[dict]:
    """Localities and areas from OpenStreetMap: Photon first (fast), Nominatim as a backup."""
    from src.ingestion import photon_geocoder

    near = (latitude, longitude) if latitude is not None and longitude is not None else None
    key = f"geocode:{q.lower().strip()}:{near and (round(near[0], 1), round(near[1], 1))}"

    def load() -> list[dict]:
        try:
            return photon_geocoder.search(q, limit=6, near=near)
        except Exception as error:
            logger.warning("Photon failed, trying Nominatim: %s", error)
        geocoder = NominatimGeocoder(timeout=6.0)
        return geocoder.tidy(geocoder.search(q, limit=6))

    try:
        return _cached(key, load)
    except Exception as error:
        logger.warning("Geocoding failed: %s", error)
        raise HTTPException(502, "Place search could not reach OpenStreetMap. Check the internet connection.") from error


@app.get("/api/v1/reverse-geocode", responses={502: {"description": "Geocoding provider unavailable"}})
@limiter.limit("30/minute")
def reverse_geocode(
    request: Request,
    latitude: float = Query(..., ge=-90, le=90),
    longitude: float = Query(..., ge=-180, le=180),
) -> dict[str, Any]:
    """Name the place at a coordinate, e.g. for the browser's current location."""
    key = f"reverse:{latitude:.3f}:{longitude:.3f}"
    if _offline():
        return {"label": None}
    try:
        return _cached(key, lambda: {"label": NominatimGeocoder().reverse(latitude, longitude)})
    except Exception as error:
        logger.warning("Reverse geocoding failed: %s", error)
        return {"label": None}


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
    label: str | None = Query(None, max_length=120, description="Place name, stored with recorded snapshots"),
) -> dict[str, Any]:
    latitude = _coordinate(latitude, "latitude", -90.0, 90.0)
    longitude = _coordinate(longitude, "longitude", -180.0, 180.0)
    key = f"air:{latitude:.5f}:{longitude:.5f}:{include_firms}"

    def recorded(reason: str) -> dict[str, Any]:
        found = snapshot_store.nearest(latitude, longitude)
        if found is None:
            raise HTTPException(
                503,
                f"{reason} No recorded snapshot exists within 150 km of this location. "
                "Choose a recorded location, or connect to the internet and load this location once.",
            )
        snap, distance = found
        response = dict(snap["response"])
        response["data_status"] = {
            "mode": "recorded",
            "reason": reason,
            "recorded_label": snap.get("label"),
            "distance_km": round(distance, 1),
        }
        return response

    if _offline():
        return recorded("Offline mode is on.")

    def load() -> dict[str, Any]:
        from concurrent.futures import ThreadPoolExecutor

        logger.info(f"Fetching live air quality for {latitude}, {longitude}")
        with ThreadPoolExecutor(max_workers=2) as pool:
            model_job = pool.submit(air_quality_provider.fetch_live_air_quality, latitude, longitude)
            station_job = pool.submit(stations.nearest_reading, latitude, longitude)
            try:
                model = model_job.result()
            except Exception as error:
                logger.warning("Model air-quality fetch failed: %s", error)
                model = None
            try:
                station = station_job.result()
            except Exception as error:
                logger.warning("Station lookup failed: %s", error)
                station = {"available": False, "reason": "Station lookup failed.", "checked": {}}

        if model is None and not station.get("available"):
            return recorded("The live providers could not be reached.")

        observation = dict(model or {"latitude": latitude, "longitude": longitude})
        source = "Open-Meteo Air Quality API (CAMS/ECMWF), satellite-based model"
        if station.get("available"):
            # Station measurements replace the model wherever the station reports a value.
            for key, value in station["concentrations"].items():
                if value is not None:
                    observation[key] = value
            observation["us_aqi"] = station["us_aqi"]
            observation["timestamp"] = station["observed_at"] or observation.get("timestamp")
            source = (
                f"CPCB: {station['station_count']} stations in {station['city']}"
                if station.get("area") == "city" else f"{station['station']} ({station['network']})"
            )

        satellite = FirmsClient(os.getenv("NASA_FIRMS_MAP_KEY")).fetch_nearby(latitude, longitude) if include_firms else {"available": False, "reason": "disabled"}
        if model is not None:
            observation_store.save(model)
        response = build_air_quality_response(latitude, longitude, observation, satellite, source)
        response["station"] = station
        response["air_quality"]["india_aqi"] = station.get("india_aqi") if station.get("available") else None
        response["model"] = (
            {"us_aqi": model.get("us_aqi"), "pm2_5": model.get("pm2_5"), "pm10": model.get("pm10"), "observed_at": model.get("timestamp")}
            if model
            else None
        )
        try:
            snapshot_store.save(label, response)
        except OSError:
            logger.warning("Could not save recorded snapshot")
        return {**response, "data_status": {"mode": "live"}}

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
        def recorded_window(reason: str) -> dict[str, Any]:
            window = observation_store.latest_window(latitude, longitude, days)
            if not window:
                raise HTTPException(
                    503,
                    f"{reason} No recorded history exists near this location. "
                    "Choose a recorded location, or connect to the internet.",
                )
            return {
                "location": {"latitude": latitude, "longitude": longitude},
                "days_returned": days,
                "source": "recorded observation store",
                "history": window,
                "data_status": {"mode": "recorded", "reason": reason},
            }

        if _offline():
            return recorded_window("Offline mode is on.")

        stored = observation_store.recent(latitude, longitude, days)
        if len(stored) >= days * 12:
            return {"location": {"latitude": latitude, "longitude": longitude}, "days_returned": days, "source": "local observation store", "history": stored, "data_status": {"mode": "live"}}
        # Fetch directly from Open-Meteo historical API
        try:
            import openmeteo_requests
            import requests_cache
            from retry_requests import retry
            
            cache_session = requests_cache.CachedSession('.cache/openmeteo_history', expire_after=3600)
            retry_session = retry(cache_session, retries=2, backoff_factor=0.2)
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
                "data_status": {"mode": "live"},
            }
            observation_store.save_many(
                [{"latitude": latitude, "longitude": longitude, **record} for record in history_data]
            )
            return history
        except HTTPException:
            raise
        except Exception as error:
            logger.warning("History fetch failed, trying recorded data: %s", error)
            return recorded_window("The live provider could not be reached.")
            
    return _cached(key, load_history)