import numpy as np

# NumPy 2.0+ compatibility shim for legacy scientific packages
if not hasattr(np, "unicode_"):
    np.unicode_ = np.str_

import os
import sys
from pathlib import Path

# Add project root to sys.path so 'src' can be imported from anywhere
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import requests
import streamlit as st
import plotly.express as px
import pandas as pd

from src.models.counterfactual import BetaWeights, PolicySimulator

st.set_page_config(page_title="Causal Air Apportionment", layout="wide")
st.title("Micro-Locality Causal Source Apportionment")

# ---------------------------------------------------------------------------
# Backend configuration
# ---------------------------------------------------------------------------

# Override with an env var (e.g. in docker-compose / prod) without touching code.
API_BASE_URL = os.environ.get("DASHBOARD_API_BASE_URL", "http://127.0.0.1:8000")

# Maps the human-readable source names returned by the attribution API to the
# proxy column names that PolicySimulator/BetaWeights expect.
SOURCE_MAPPING = {
    "Vehicular Traffic": "traffic_ratio",
    "Industrial Boilers/Factories": "industry_ratio",
    "Construction/Road Dust": "dust_ratio",
    "Biomass/Open Burning": "biomass_ratio",
}
PROXY_DISPLAY_NAMES = {
    "traffic_ratio": "Traffic",
    "industry_ratio": "Industry",
    "dust_ratio": "Construction Dust",
    "biomass_ratio": "Biomass Burning",
}
TARGET_COLUMN = "PM2.5"

# ---------------------------------------------------------------------------
# API helpers
# ---------------------------------------------------------------------------


@st.cache_data(ttl=600, show_spinner=False)
def geocode_place(query: str):
    """Free-text place search (works for any location on Earth), via Open-Meteo's
    public geocoding API — the same provider the backend uses for air quality."""
    resp = requests.get(
        "https://geocoding-api.open-meteo.com/v1/search",
        params={"name": query, "count": 6, "language": "en", "format": "json"},
        timeout=10,
    )
    resp.raise_for_status()
    return resp.json().get("results") or []


@st.cache_data(ttl=600, show_spinner=False)
def fetch_air_quality(lat: float, lon: float, include_firms: bool):
    resp = requests.get(
        f"{API_BASE_URL}/api/v1/air-quality",
        params={"latitude": lat, "longitude": lon, "include_firms": include_firms},
        timeout=15,
    )
    resp.raise_for_status()
    return resp.json()


@st.cache_data(ttl=600, show_spinner=False)
def fetch_history(lat: float, lon: float, days: int):
    resp = requests.get(
        f"{API_BASE_URL}/api/v1/history",
        params={"latitude": lat, "longitude": lon, "days": days},
        timeout=20,
    )
    resp.raise_for_status()
    return resp.json()


# ---------------------------------------------------------------------------
# Sidebar: Location selector (any location worldwide)
# ---------------------------------------------------------------------------

if "latitude" not in st.session_state:
    st.session_state.latitude = 28.6139
    st.session_state.longitude = 77.2090
    st.session_state.location_label = "New Delhi, India"

st.sidebar.header("📍 Location")
location_mode = st.sidebar.radio(
    "Choose a location by", ["Search by name", "Enter coordinates"], horizontal=False
)

if location_mode == "Search by name":
    search_query = st.sidebar.text_input("City, town, or place name", placeholder="e.g. Beijing, Lagos, São Paulo…")
    if st.sidebar.button("Search", use_container_width=True) and search_query.strip():
        try:
            results = geocode_place(search_query.strip())
            if not results:
                st.sidebar.error(f"No places found matching '{search_query}'.")
                st.session_state.pop("geo_results", None)
            else:
                st.session_state.geo_results = results
        except requests.RequestException as exc:
            st.sidebar.error(f"Geocoding lookup failed: {exc}")

    if st.session_state.get("geo_results"):
        def _fmt(r):
            parts = [r["name"], r.get("admin1", ""), r.get("country", "")]
            label = ", ".join(p for p in parts if p)
            return f"{label} ({r['latitude']:.3f}, {r['longitude']:.3f})"

        options = {_fmt(r): r for r in st.session_state.geo_results}
        choice_label = st.sidebar.selectbox("Matching places", list(options.keys()))
        if st.sidebar.button("Use this location", use_container_width=True):
            chosen = options[choice_label]
            st.session_state.latitude = chosen["latitude"]
            st.session_state.longitude = chosen["longitude"]
            st.session_state.location_label = _fmt(chosen)
            st.session_state.pop("geo_results", None)
            st.rerun()
else:
    with st.sidebar.form("coords_form"):
        lat_in = st.number_input(
            "Latitude", min_value=-90.0, max_value=90.0,
            value=float(st.session_state.latitude), format="%.6f",
        )
        lon_in = st.number_input(
            "Longitude", min_value=-180.0, max_value=180.0,
            value=float(st.session_state.longitude), format="%.6f",
        )
        if st.form_submit_button("Update location", use_container_width=True):
            st.session_state.latitude = lat_in
            st.session_state.longitude = lon_in
            st.session_state.location_label = f"({lat_in:.4f}, {lon_in:.4f})"
            st.rerun()

st.sidebar.caption(f"Current location: **{st.session_state.location_label}**")
st.sidebar.divider()
include_firms = st.sidebar.checkbox("Include satellite fire data (FIRMS)", value=True)
history_days = st.sidebar.slider("History window (days)", min_value=7, max_value=90, value=30)

LAT, LON = st.session_state.latitude, st.session_state.longitude

# ---------------------------------------------------------------------------
# Fetch live data for the selected location
# ---------------------------------------------------------------------------

api_data, api_error = None, None
try:
    api_data = fetch_air_quality(LAT, LON, include_firms)
except requests.RequestException as exc:
    api_error = str(exc)

if api_data is not None:
    concentrations = api_data["air_quality"]["concentrations"]
    pm25_total = concentrations["pm2_5"]
    percentages = api_data["attribution"]["percentages"]

    # The API returns final attribution percentages, not the raw beta
    # coefficients PolicySimulator expects. We reconstruct an equivalent
    # BetaWeights on the fly: each proxy's "ratio" baseline is 1.0, and its
    # coefficient is set to the absolute PM2.5 mass (µg/m³) it accounts for,
    # so coefficient * ratio(=1.0) reproduces the observed split exactly.
    # A policy slider (e.g. "cut traffic 30%") then moves that ratio to 0.70,
    # scaling that source's contribution down proportionally.
    coefficients = {
        proxy_name: pm25_total * (percentages.get(source_name, 0) / 100.0)
        for source_name, proxy_name in SOURCE_MAPPING.items()
    }
    weights = BetaWeights(intercept=0.0, coefficients=coefficients, target=TARGET_COLUMN)
    current_data = pd.DataFrame({
        TARGET_COLUMN: [pm25_total],
        'traffic_ratio': [1.0],
        'industry_ratio': [1.0],
        'dust_ratio': [1.0],
        'biomass_ratio': [1.0],
    })
    sim = PolicySimulator(weights)
else:
    st.error(
        f"Could not reach the air quality API at `{API_BASE_URL}` ({api_error}). "
        "Live attribution and policy simulation are unavailable until the backend recovers."
    )
    current_data = pd.DataFrame({
        TARGET_COLUMN: [0.0],
        'traffic_ratio': [0.0],
        'industry_ratio': [0.0],
        'dust_ratio': [0.0],
        'biomass_ratio': [0.0]
    })
    weights = BetaWeights(
        intercept=15.0,
        coefficients={
            'traffic_ratio': 25.0,
            'industry_ratio': 30.0,
            'dust_ratio': 20.0,
            'biomass_ratio': 15.0
        },
        target=TARGET_COLUMN
    )
    sim = PolicySimulator(weights)

# ---------------------------------------------------------------------------
# Layout
# ---------------------------------------------------------------------------

tab_attribution, tab_map, tab_history, tab_shap = st.tabs([
    "📊 Attribution & Policy",
    "🗺️ Live Sensor Map",
    "📈 Historical Trends",
    "🕵️ Model Explainability"
])

# ---------------------------------------------------------------------------
# Tab 1: Attribution & Policy
# ---------------------------------------------------------------------------

with tab_attribution:
    if api_data is not None:
        st.caption(
            f"Live reading for **{st.session_state.location_label}** "
            f"as of {api_data.get('observed_at', 'now')} — source: {api_data.get('source', 'API')}"
        )

    col1, col2 = st.columns([1, 1])

    with col1:
        st.subheader("Current Causal Attribution")

        if api_data is not None:
            attribution = api_data["attribution"]
            st.metric("US AQI", api_data["air_quality"].get("us_aqi") or "Unavailable")
            st.metric(TARGET_COLUMN, f"{pm25_total:.1f} µg/m³" if pm25_total is not None else "Unavailable")
            st.caption(
                f"Data quality: {attribution.get('data_quality', 'Unknown')} | "
                f"Proxy confidence: {float(attribution.get('confidence', 0)):.0%} | "
                f"Method: {attribution.get('method', 'proxy screening')}"
            )
        else:
            st.info("No live observation is available. The chart is intentionally not populated with demo data.")

        contributions = {
            PROXY_DISPLAY_NAMES[proxy_name]: weights.coefficients.get(proxy_name, 0) * current_data[proxy_name].iloc[0]
            for proxy_name in SOURCE_MAPPING.values()
        }

        fig = px.pie(
            values=list(contributions.values()),
            names=list(contributions.keys()),
            hole=0.4,
            color_discrete_sequence=px.colors.qualitative.Pastel
        )
        st.plotly_chart(fig, use_container_width=True)

        # AI Policy Advisor Text Box
        from src.utils.ai_advisor import generate_policy_recommendation

        if api_data is not None:
            st.info(api_data["attribution"]["justification"])

    with col2:
        st.subheader("Counterfactual Policy Simulator")
        st.write("Adjust the sliders to simulate the impact of emission reduction policies.")

        traffic_cut = st.slider("Traffic Reduction (%)", 0, 100, 30) / 100.0
        industry_cut = st.slider("Industrial Reduction (%)", 0, 100, 0) / 100.0
        dust_cut = st.slider("Construction Suppression (%)", 0, 100, 20) / 100.0

        interventions = {}
        if traffic_cut > 0: interventions['traffic_ratio'] = -traffic_cut
        if industry_cut > 0: interventions['industry_ratio'] = -industry_cut
        if dust_cut > 0: interventions['dust_ratio'] = -dust_cut

        summary = sim.scenario_summary(current_data, interventions) if api_data is not None else None
        if summary is None:
            st.info("Policy simulation requires a live air-quality response.")
            st.stop()
        simulated_pm25 = summary['mean_PM2.5_counterfactual']
        pm25_drop = summary['mean_pm25_delta']

        st.metric(
            label="Simulated PM2.5 Level",
            value=f"{simulated_pm25:.1f} µg/m³",
            delta=f"{pm25_drop:.1f} µg/m³",
            delta_color="normal"
        )

        with st.expander("View Raw Simulation Data"):
            result_df = sim.what_if(current_data, interventions)
            st.dataframe(result_df)

# ---------------------------------------------------------------------------
# Tab 2: Live Sensor Map
# ---------------------------------------------------------------------------

with tab_map:
    st.subheader(f"Live Global {TARGET_COLUMN} Map")
    st.info("Current modeled PM2.5 estimate for the selected location.")

    from app.components.map_view import create_sensor_map
    from streamlit_folium import st_folium

    stations = pd.DataFrame()
    if api_data is not None:
        stations = pd.DataFrame([{
            "lat": LAT, "lon": LON, "station": st.session_state.location_label,
            "PM2.5": concentrations.get("pm2_5"), "observed_at": api_data.get("observed_at")
        }])
        st.caption("This is a modeled Open-Meteo estimate, not a physical sensor station.")
    else:
        st.warning("The map is unavailable because no live API response was received.")

    sensor_map = create_sensor_map(stations, global_view=True)
    st_folium(sensor_map, width=1200, height=500, returned_objects=[])

    with st.expander("View Station Data"):
        st.dataframe(stations)

# ---------------------------------------------------------------------------
# Tab 3: Historical Trends
# ---------------------------------------------------------------------------
from app.components.charts import create_historical_trend_chart, create_shap_feature_importance_chart

with tab_history:
    st.subheader(f"{history_days}-Day Air Quality Trends")
    st.write(f"Monitor how {TARGET_COLUMN} levels fluctuate against our safe target limit over time.")

    try:
        history_payload = fetch_history(LAT, LON, history_days)
        history_records = history_payload.get("history", [])
        if not history_records:
            raise RuntimeError("API returned an empty history list.")
        hist_df = pd.DataFrame(history_records)
        hist_df["Date"] = pd.to_datetime(hist_df["timestamp"])
        hist_df[TARGET_COLUMN] = hist_df["pm2_5"]
        hist_df["Target Limit"] = 50.0
        hist_df = hist_df.sort_values("Date")
        st.caption(
            f"Showing {history_payload.get('days_returned', len(hist_df))} days "
            f"for **{st.session_state.location_label}**."
        )
    except (requests.RequestException, RuntimeError, KeyError, ValueError) as exc:
        hist_df = pd.DataFrame()
        st.warning(f"Historical data is unavailable right now ({exc}).")

    hist_fig = create_historical_trend_chart(hist_df)
    st.plotly_chart(hist_fig, use_container_width=True)

# ---------------------------------------------------------------------------
# Tab 4: Model Explainability (SHAP)
# ---------------------------------------------------------------------------
with tab_shap:
    st.subheader("Meteorological Drivers (SHAP Values)")
    st.write("Understand exactly how weather conditions (Temperature, Wind, Boundary Layer) are impacting pollution levels today. Green bars indicate weather that clears pollution; Red bars indicate weather that traps it.")

    shap_fig = create_shap_feature_importance_chart(None, None)
    st.plotly_chart(shap_fig, use_container_width=True)
