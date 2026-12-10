"""Shared configuration constants for the backend."""

from pathlib import Path
from typing import TypedDict


DEFAULT_MAP_CENTER = (12.9716, 77.5946)
MODEL_PATH = Path(__file__).resolve().parent / "ml" / "traffic_model.joblib"
NOMINATIM_URL = "https://nominatim.openstreetmap.org"
OSRM_URL = "https://router.project-osrm.org"
HOTSPOT_RADIUS_KM = 2.0
HIGHWAY_DISTANCE_KM = 15.0


class City(TypedDict):
    """Reference data for a city used by the synthetic traffic model."""

    name: str
    lat: float
    lon: float
    tier: int
    radius_km: float


# Approximate city-centre coordinates and effective urban radii in kilometres.
CITIES: list[City] = [
    {"name": "Bengaluru", "lat": 12.9716, "lon": 77.5946, "tier": 1, "radius_km": 32},
    {"name": "Mysuru", "lat": 12.2958, "lon": 76.6394, "tier": 2, "radius_km": 14},
    {"name": "Tumakuru", "lat": 13.3409, "lon": 77.1010, "tier": 3, "radius_km": 8},
    {"name": "Chitradurga", "lat": 14.2251, "lon": 76.3980, "tier": 3, "radius_km": 7},
    {"name": "Davanagere", "lat": 14.4644, "lon": 75.9218, "tier": 2, "radius_km": 10},
    {"name": "Haveri", "lat": 14.7951, "lon": 75.3991, "tier": 3, "radius_km": 5},
    {"name": "Hubballi-Dharwad", "lat": 15.4110, "lon": 75.0647, "tier": 2, "radius_km": 15},
    {"name": "Belagavi", "lat": 15.8497, "lon": 74.4977, "tier": 2, "radius_km": 12},
    {"name": "Ballari", "lat": 15.1394, "lon": 76.9214, "tier": 2, "radius_km": 10},
    {"name": "Hosapete", "lat": 15.2689, "lon": 76.3909, "tier": 3, "radius_km": 6},
    {"name": "Vijayapura", "lat": 16.8302, "lon": 75.7100, "tier": 2, "radius_km": 10},
    {"name": "Bagalkot", "lat": 16.1725, "lon": 75.6557, "tier": 3, "radius_km": 6},
    {"name": "Kalaburagi", "lat": 17.3297, "lon": 76.8343, "tier": 2, "radius_km": 10},
    {"name": "Mangaluru", "lat": 12.9141, "lon": 74.8560, "tier": 2, "radius_km": 14},
    {"name": "Shivamogga", "lat": 13.9299, "lon": 75.5681, "tier": 2, "radius_km": 10},
    {"name": "Mumbai", "lat": 19.0760, "lon": 72.8777, "tier": 1, "radius_km": 35},
    {"name": "Pune", "lat": 18.5204, "lon": 73.8567, "tier": 1, "radius_km": 25},
    {"name": "Delhi", "lat": 28.6139, "lon": 77.2090, "tier": 1, "radius_km": 40},
    {"name": "Chennai", "lat": 13.0827, "lon": 80.2707, "tier": 1, "radius_km": 30},
    {"name": "Hyderabad", "lat": 17.3850, "lon": 78.4867, "tier": 1, "radius_km": 30},
    {"name": "Kolkata", "lat": 22.5726, "lon": 88.3639, "tier": 1, "radius_km": 28},
    {"name": "Ahmedabad", "lat": 23.0225, "lon": 72.5714, "tier": 1, "radius_km": 25},
    {"name": "Jaipur", "lat": 26.9124, "lon": 75.7873, "tier": 1, "radius_km": 20},
    {"name": "Kochi", "lat": 9.9312, "lon": 76.2673, "tier": 2, "radius_km": 18},
    {"name": "Nagpur", "lat": 21.1458, "lon": 79.0882, "tier": 2, "radius_km": 20},
]