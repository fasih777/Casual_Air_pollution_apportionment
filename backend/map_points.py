"""Air-quality readings for many points inside a map view.

The map asks for a bounding box. We return the named cities inside it and,
when the view is zoomed in and has few cities, a regular grid of extra
points, all fetched in one batched Open-Meteo request (the API accepts
comma-separated coordinate lists and returns one result per location).
"""

from __future__ import annotations

import math
from typing import Any, Iterable

import requests

OPEN_METEO_AQ_URL = "https://air-quality-api.open-meteo.com/v1/air-quality"
MAX_POINTS = 160
REQUEST_TIMEOUT_S = 12

# (name, latitude, longitude). India in depth, plus major world cities.
CITIES: list[tuple[str, float, float]] = [
    # India: metros, state capitals and large cities
    ("New Delhi", 28.6139, 77.2090), ("Mumbai", 19.0760, 72.8777), ("Kolkata", 22.5726, 88.3639),
    ("Chennai", 13.0827, 80.2707), ("Bengaluru", 12.9716, 77.5946), ("Hyderabad", 17.3850, 78.4867),
    ("Ahmedabad", 23.0225, 72.5714), ("Pune", 18.5204, 73.8567), ("Jaipur", 26.9124, 75.7873),
    ("Lucknow", 26.8467, 80.9462), ("Kanpur", 26.4499, 80.3319), ("Nagpur", 21.1458, 79.0882),
    ("Indore", 22.7196, 75.8577), ("Bhopal", 23.2599, 77.4126), ("Patna", 25.5941, 85.1376),
    ("Vadodara", 22.3072, 73.1812), ("Surat", 21.1702, 72.8311), ("Ludhiana", 30.9010, 75.8573),
    ("Agra", 27.1767, 78.0081), ("Varanasi", 25.3176, 82.9739), ("Prayagraj", 25.4358, 81.8463),
    ("Chandigarh", 30.7333, 76.7794), ("Amritsar", 31.6340, 74.8723), ("Dehradun", 30.3165, 78.0322),
    ("Shimla", 31.1048, 77.1734), ("Srinagar", 34.0837, 74.7973), ("Jammu", 32.7266, 74.8570),
    ("Gurugram", 28.4595, 77.0266), ("Noida", 28.5355, 77.3910), ("Faridabad", 28.4089, 77.3178),
    ("Ghaziabad", 28.6692, 77.4538), ("Meerut", 28.9845, 77.7064), ("Jodhpur", 26.2389, 73.0243),
    ("Udaipur", 24.5854, 73.7125), ("Kota", 25.2138, 75.8648), ("Gwalior", 26.2183, 78.1828),
    ("Raipur", 21.2514, 81.6296), ("Ranchi", 23.3441, 85.3096), ("Jamshedpur", 22.8046, 86.2029),
    ("Dhanbad", 23.7957, 86.4304), ("Bhubaneswar", 20.2961, 85.8245), ("Cuttack", 20.4625, 85.8830),
    ("Guwahati", 26.1445, 91.7362), ("Shillong", 25.5788, 91.8933), ("Imphal", 24.8170, 93.9368),
    ("Agartala", 23.8315, 91.2868), ("Siliguri", 26.7271, 88.3953), ("Gangtok", 27.3389, 88.6065),
    ("Visakhapatnam", 17.6868, 83.2185), ("Vijayawada", 16.5062, 80.6480), ("Amaravati", 16.5131, 80.5165),
    ("Warangal", 17.9689, 79.5941), ("Tirupati", 13.6288, 79.4192), ("Nellore", 14.4426, 79.9865),
    ("Kurnool", 15.8281, 78.0373), ("Nizamabad", 18.6725, 78.0941), ("Karimnagar", 18.4386, 79.1288),
    ("Mysuru", 12.2958, 76.6394), ("Mangaluru", 12.9141, 74.8560), ("Hubballi", 15.3647, 75.1240),
    ("Belagavi", 15.8497, 74.4977), ("Kochi", 9.9312, 76.2673), ("Thiruvananthapuram", 8.5241, 76.9366),
    ("Kozhikode", 11.2588, 75.7804), ("Coimbatore", 11.0168, 76.9558), ("Madurai", 9.9252, 78.1198),
    ("Tiruchirappalli", 10.7905, 78.7047), ("Salem", 11.6643, 78.1460), ("Puducherry", 11.9416, 79.8083),
    ("Panaji", 15.4909, 73.8278), ("Nashik", 19.9975, 73.7898), ("Aurangabad", 19.8762, 75.3433),
    ("Solapur", 17.6599, 75.9064), ("Kolhapur", 16.7050, 74.2433), ("Rajkot", 22.3039, 70.8022),
    ("Bhavnagar", 21.7645, 72.1519), ("Jabalpur", 23.1815, 79.9864), ("Bareilly", 28.3670, 79.4304),
    ("Gorakhpur", 26.7606, 83.3732), ("Muzaffarpur", 26.1209, 85.3647), ("Gaya", 24.7914, 85.0002),
    ("Bikaner", 28.0229, 73.3119), ("Ajmer", 26.4499, 74.6399), ("Bilaspur", 22.0797, 82.1409),
    ("Port Blair", 11.6234, 92.7265), ("Leh", 34.1526, 77.5771), ("Itanagar", 27.0844, 93.6053),
    ("Kohima", 25.6751, 94.1086), ("Aizawl", 23.7271, 92.7176),
    # South Asia
    ("Lahore", 31.5204, 74.3587), ("Karachi", 24.8607, 67.0011), ("Islamabad", 33.6844, 73.0479),
    ("Kathmandu", 27.7172, 85.3240), ("Dhaka", 23.8103, 90.4125), ("Chittagong", 22.3569, 91.7832),
    ("Colombo", 6.9271, 79.8612), ("Thimphu", 27.4728, 89.6390), ("Kabul", 34.5553, 69.2075),
    # Rest of Asia and Middle East
    ("Beijing", 39.9042, 116.4074), ("Shanghai", 31.2304, 121.4737), ("Chengdu", 30.5728, 104.0668),
    ("Wuhan", 30.5928, 114.3055), ("Guangzhou", 23.1291, 113.2644), ("Hong Kong", 22.3193, 114.1694),
    ("Taipei", 25.0330, 121.5654), ("Seoul", 37.5665, 126.9780), ("Tokyo", 35.6762, 139.6503),
    ("Osaka", 34.6937, 135.5023), ("Bangkok", 13.7563, 100.5018), ("Hanoi", 21.0278, 105.8342),
    ("Ho Chi Minh City", 10.8231, 106.6297), ("Yangon", 16.8409, 96.1735), ("Kuala Lumpur", 3.1390, 101.6869),
    ("Singapore", 1.3521, 103.8198), ("Jakarta", -6.2088, 106.8456), ("Manila", 14.5995, 120.9842),
    ("Dubai", 25.2048, 55.2708), ("Riyadh", 24.7136, 46.6753), ("Tehran", 35.6892, 51.3890),
    ("Baghdad", 33.3152, 44.3661), ("Istanbul", 41.0082, 28.9784), ("Tashkent", 41.2995, 69.2401),
    # Africa
    ("Cairo", 30.0444, 31.2357), ("Lagos", 6.4541, 3.3947), ("Accra", 5.6037, -0.1870),
    ("Nairobi", -1.2921, 36.8219), ("Addis Ababa", 8.9806, 38.7578), ("Kinshasa", -4.4419, 15.2663),
    ("Johannesburg", -26.2041, 28.0473), ("Cape Town", -33.9249, 18.4241), ("Casablanca", 33.5731, -7.5898),
    ("Dakar", 14.7167, -17.4677),
    # Europe
    ("London", 51.5074, -0.1278), ("Paris", 48.8566, 2.3522), ("Berlin", 52.5200, 13.4050),
    ("Madrid", 40.4168, -3.7038), ("Rome", 41.9028, 12.4964), ("Warsaw", 52.2297, 21.0122),
    ("Moscow", 55.7558, 37.6173), ("Stockholm", 59.3293, 18.0686), ("Athens", 37.9838, 23.7275),
    # Americas
    ("New York", 40.7128, -74.0060), ("Los Angeles", 34.0522, -118.2437), ("Fresno", 36.7378, -119.7871),
    ("Chicago", 41.8781, -87.6298), ("Houston", 29.7604, -95.3698), ("Toronto", 43.6532, -79.3832),
    ("Mexico City", 19.4326, -99.1332), ("Bogotá", 4.7110, -74.0721), ("Lima", -12.0464, -77.0428),
    ("São Paulo", -23.5505, -46.6333), ("Buenos Aires", -34.6037, -58.3816), ("Santiago", -33.4489, -70.6693),
    # Oceania
    ("Sydney", -33.8688, 151.2093), ("Melbourne", -37.8136, 144.9631), ("Auckland", -36.8485, 174.7633),
]


def _in_box(lat: float, lon: float, south: float, west: float, north: float, east: float) -> bool:
    if not south <= lat <= north:
        return False
    if west <= east:
        return west <= lon <= east
    return lon >= west or lon <= east  # box crosses the antimeridian


def plan_points(south: float, west: float, north: float, east: float) -> list[dict[str, Any]]:
    """Named cities in the box, topped up with grid points when the view is sparse."""
    cities = [
        {"name": n, "latitude": la, "longitude": lo, "kind": "city"}
        for n, la, lo in CITIES
        if _in_box(la, lo, south, west, north, east)
    ][:MAX_POINTS]

    span_lat = north - south
    span_lon = (east - west) % 360 or 360
    # Only fill with a grid on regional views; on continent views cities are enough.
    if len(cities) < 30 and span_lat <= 25 and span_lon <= 35:
        rows, cols = 5, 7
        grid = []
        for i in range(rows):
            for j in range(cols):
                lat = south + span_lat * (i + 0.5) / rows
                lon = west + span_lon * (j + 0.5) / cols
                lon = ((lon + 180) % 360) - 180
                # Skip grid points that sit on top of a city marker.
                too_close = any(
                    abs(c["latitude"] - lat) < span_lat / rows / 2 and abs(c["longitude"] - lon) < span_lon / cols / 2
                    for c in cities
                )
                if not too_close:
                    grid.append({"name": None, "latitude": round(lat, 3), "longitude": round(lon, 3), "kind": "grid"})
        cities += grid[: MAX_POINTS - len(cities)]
    return cities


def _batched(items: list[Any], size: int) -> Iterable[list[Any]]:
    for i in range(0, len(items), size):
        yield items[i : i + size]


def fetch_current(points: list[dict[str, Any]], session: Any = requests) -> list[dict[str, Any]]:
    """Fetch current US AQI, PM2.5 and PM10 for all points (batched requests)."""
    results: list[dict[str, Any]] = []
    for chunk in _batched(points, 50):
        response = session.get(
            OPEN_METEO_AQ_URL,
            params={
                "latitude": ",".join(f"{p['latitude']:.4f}" for p in chunk),
                "longitude": ",".join(f"{p['longitude']:.4f}" for p in chunk),
                "current": "us_aqi,pm2_5,pm10",
                "timezone": "UTC",
            },
            timeout=REQUEST_TIMEOUT_S,
        )
        response.raise_for_status()
        body = response.json()
        rows = body if isinstance(body, list) else [body]
        for point, row in zip(chunk, rows):
            current = row.get("current") or {}
            aqi = current.get("us_aqi")
            if aqi is None and current.get("pm2_5") is None:
                continue
            results.append({
                **point,
                "us_aqi": _num(aqi),
                "pm2_5": _num(current.get("pm2_5")),
                "pm10": _num(current.get("pm10")),
                "observed_at": _iso(current.get("time")),
            })
    return results


def _num(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return round(number, 1) if math.isfinite(number) else None


def _iso(time: Any) -> str | None:
    if not time:
        return None
    text = str(time)
    return text if text.endswith("Z") or "+" in text[10:] else text + "Z"


def snap_box(south: float, west: float, north: float, east: float) -> tuple[float, float, float, float]:
    """Round the view outward to whole degrees so nearby pans share a cache entry."""
    return (
        max(math.floor(south), -85.0),
        math.floor(west),
        min(math.ceil(north), 85.0),
        math.ceil(east),
    )
