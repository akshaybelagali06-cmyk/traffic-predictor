"""Geographic helpers shared by dataset generation and prediction."""

import math

if __package__:
    from .config import CITIES, City
else:
    from config import CITIES, City


def distance_km(
    latitude_a: float,
    longitude_a: float,
    latitude_b: float,
    longitude_b: float,
) -> float:
    """Return the great-circle distance between two points in kilometres."""
    earth_radius_km = 6371.0
    lat_a = math.radians(latitude_a)
    lon_a = math.radians(longitude_a)
    lat_b = math.radians(latitude_b)
    lon_b = math.radians(longitude_b)

    delta_lat = lat_b - lat_a
    delta_lon = lon_b - lon_a
    haversine = (
        math.sin(delta_lat / 2) ** 2
        + math.cos(lat_a)
        * math.cos(lat_b)
        * math.sin(delta_lon / 2) ** 2
    )
    return 2 * earth_radius_km * math.asin(math.sqrt(min(1.0, haversine)))


def nearest_city(latitude: float, longitude: float) -> tuple[City, float]:
    """Return the closest configured city and its distance in kilometres."""
    city_distances = [
        (
            city,
            distance_km(latitude, longitude, city["lat"], city["lon"]),
        )
        for city in CITIES
    ]
    return min(city_distances, key=lambda city_distance: city_distance[1])
