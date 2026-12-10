"""Generate a reproducible synthetic traffic dataset for multiple Indian cities."""

import csv
import sys
from pathlib import Path

import numpy as np


BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from config import CITIES, HIGHWAY_DISTANCE_KM, HOTSPOT_RADIUS_KM
from geo_utils import nearest_city


ROW_COUNT = 50_000
RANDOM_SEED = 42
OUTPUT_PATH = Path(__file__).resolve().parent / "traffic.csv"
MAX_CITY_DISTANCE_KM = 40.0


def _coordinates_around_cities(
    rng: np.random.Generator,
    city_indices: np.ndarray,
    distances_km: np.ndarray,
) -> tuple[np.ndarray, np.ndarray]:
    """Create points at random bearings and distances from selected cities."""
    city_latitudes = np.array([CITIES[index]["lat"] for index in city_indices])
    city_longitudes = np.array([CITIES[index]["lon"] for index in city_indices])
    bearings = rng.uniform(0.0, 2 * np.pi, len(city_indices))

    latitudes = city_latitudes + (
        distances_km * np.cos(bearings) / 111.32
    )
    longitudes = city_longitudes + (
        distances_km
        * np.sin(bearings)
        / (111.32 * np.cos(np.radians(city_latitudes)))
    )
    return latitudes, longitudes


def _sample_urban_locations(
    rng: np.random.Generator,
    count: int,
) -> tuple[np.ndarray, np.ndarray]:
    """Sample points within 40 km, including extra points near city centres."""
    city_indices = rng.integers(0, len(CITIES), count)
    hotspot_samples = rng.random(count) < 0.12
    distances_km = np.empty(count)
    distances_km[hotspot_samples] = (
        HOTSPOT_RADIUS_KM * np.sqrt(rng.random(hotspot_samples.sum()))
    )
    outer_samples = ~hotspot_samples
    distances_km[outer_samples] = np.sqrt(
        HOTSPOT_RADIUS_KM**2
        + rng.random(outer_samples.sum())
        * (MAX_CITY_DISTANCE_KM**2 - HOTSPOT_RADIUS_KM**2)
    )
    return _coordinates_around_cities(rng, city_indices, distances_km)


def _sample_rural_locations(
    rng: np.random.Generator,
    count: int,
) -> tuple[np.ndarray, np.ndarray]:
    """Sample highway points at least 40 km from every configured city."""
    accepted_latitudes: list[float] = []
    accepted_longitudes: list[float] = []
    attempts = 0

    while len(accepted_latitudes) < count:
        remaining = count - len(accepted_latitudes)
        batch_size = max(remaining * 2, 1024)
        city_indices = rng.integers(0, len(CITIES), batch_size)
        distances_km = rng.uniform(45.0, 180.0, batch_size)
        latitudes, longitudes = _coordinates_around_cities(
            rng,
            city_indices,
            distances_km,
        )

        for latitude, longitude in zip(latitudes, longitudes):
            _, nearest_distance = nearest_city(float(latitude), float(longitude))
            if nearest_distance >= MAX_CITY_DISTANCE_KM:
                accepted_latitudes.append(float(latitude))
                accepted_longitudes.append(float(longitude))
                if len(accepted_latitudes) == count:
                    break

        attempts += 1
        if attempts >= 20 and len(accepted_latitudes) < count:
            raise RuntimeError("Could not sample enough locations far from cities.")

    return (
        np.array(accepted_latitudes),
        np.array(accepted_longitudes),
    )


def _nearest_city_features(
    latitudes: np.ndarray,
    longitudes: np.ndarray,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Find each point's nearest city, tier, and distance."""
    nearest_tiers = np.empty(len(latitudes), dtype=int)
    nearest_radii = np.empty(len(latitudes))
    distances_km = np.empty(len(latitudes))

    for index, (latitude, longitude) in enumerate(zip(latitudes, longitudes)):
        city, distance = nearest_city(float(latitude), float(longitude))
        nearest_tiers[index] = city["tier"]
        nearest_radii[index] = city["radius_km"]
        distances_km[index] = distance

    return nearest_tiers, nearest_radii, distances_km


def generate_dataset() -> Path:
    """Generate the traffic rows and save them to ``traffic.csv``."""
    rng = np.random.default_rng(RANDOM_SEED)
    urban_count = int(ROW_COUNT * 0.7)
    rural_count = ROW_COUNT - urban_count

    urban_latitudes, urban_longitudes = _sample_urban_locations(rng, urban_count)
    rural_latitudes, rural_longitudes = _sample_rural_locations(rng, rural_count)
    latitudes = np.concatenate((urban_latitudes, rural_latitudes))
    longitudes = np.concatenate((urban_longitudes, rural_longitudes))

    nearest_city_tier, nearest_city_radius, distance_to_city = (
        _nearest_city_features(latitudes, longitudes)
    )
    road_type = np.where(
        distance_to_city > HIGHWAY_DISTANCE_KM,
        "highway",
        "arterial",
    )
    # Treat a synthetic zone around each city centre as its repeatable hotspot.
    near_hotspot = (distance_to_city <= HOTSPOT_RADIUS_KM).astype(int)

    hours = rng.integers(0, 24, ROW_COUNT)
    days_of_week = rng.integers(0, 7, ROW_COUNT)
    is_weekend = (days_of_week >= 5).astype(int)
    is_holiday = rng.binomial(1, 0.035, ROW_COUNT)
    weather = rng.choice(
        ("clear", "rain", "fog"),
        ROW_COUNT,
        p=(0.72, 0.20, 0.08),
    )

    morning_peak = (hours >= 8) & (hours <= 10)
    evening_peak = (hours >= 17) & (hours <= 20)
    rush_hour = morning_peak | evening_peak
    commute_scale = np.where(is_weekend == 1, 0.3, 1.0)
    commute_scale = np.where(is_holiday == 1, commute_scale * 0.45, commute_scale)
    weather_effect = np.where(weather == "rain", 0.05, 0.0) + np.where(
        weather == "fog",
        0.03,
        0.0,
    )

    tier_factor = np.select(
        [nearest_city_tier == 1, nearest_city_tier == 2],
        [1.0, 0.72],
        default=0.48,
    )
    decay_distance = np.maximum(nearest_city_radius * 0.65, 5.0)
    city_activity = tier_factor * np.exp(-distance_to_city / decay_distance)
    rush_effect = np.where(rush_hour, 1.0, 0.10) * commute_scale

    urban_congestion = (
        0.08
        + 0.20 * city_activity
        + 0.40 * city_activity * rush_effect
        + 0.12 * near_hotspot
        + 0.025
        + weather_effect
        + rng.normal(0.0, 0.025, ROW_COUNT)
    )
    entrance_bump = 0.045 * np.exp(
        -((distance_to_city - HIGHWAY_DISTANCE_KM) / 7.0) ** 2
    )
    highway_congestion = (
        0.07
        + entrance_bump
        + np.where(rush_hour, 0.02 * commute_scale, 0.0)
        + weather_effect
        + rng.normal(0.0, 0.02, ROW_COUNT)
    )
    rural_highway = distance_to_city >= MAX_CITY_DISTANCE_KM
    highway_congestion = np.where(
        rural_highway,
        np.clip(highway_congestion, 0.05, 0.20),
        highway_congestion,
    )
    congestion = np.clip(
        np.where(road_type == "highway", highway_congestion, urban_congestion),
        0.0,
        1.0,
    )

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with OUTPUT_PATH.open("w", newline="", encoding="utf-8") as csv_file:
        writer = csv.writer(csv_file)
        writer.writerow(
            [
                "hour",
                "day_of_week",
                "is_weekend",
                "is_holiday",
                "weather",
                "road_type",
                "nearest_city_tier",
                "dist_to_nearest_city_km",
                "near_hotspot",
                "congestion",
            ]
        )
        writer.writerows(
            zip(
                hours,
                days_of_week,
                is_weekend,
                is_holiday,
                weather,
                road_type,
                nearest_city_tier,
                np.round(distance_to_city, 3),
                near_hotspot,
                np.round(congestion, 4),
            )
        )

    return OUTPUT_PATH


if __name__ == "__main__":
    generated_path = generate_dataset()
    print(f"Generated {ROW_COUNT:,} traffic rows at {generated_path}")
