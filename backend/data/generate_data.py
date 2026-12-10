"""Generate a reproducible synthetic traffic dataset for model training."""

import csv
from pathlib import Path

import numpy as np


ROW_COUNT = 50_000
RANDOM_SEED = 42
CITY_CENTER = (12.9716, 77.5946)
OUTPUT_PATH = Path(__file__).resolve().parent / "traffic.csv"

# Approximate coordinates of four busy Bengaluru junctions.
HOTSPOTS = np.array(
    [
        (12.9766, 77.5713),
        (12.9633, 77.5780),
        (12.9721, 77.6014),
        (12.9177, 77.6233),
    ]
)


def _distance_km(
    latitudes: np.ndarray,
    longitudes: np.ndarray,
    location: tuple[float, float],
) -> np.ndarray:
    """Return great-circle distances from coordinates to one location."""
    earth_radius_km = 6371.0
    lat1 = np.radians(latitudes)
    lon1 = np.radians(longitudes)
    lat2 = np.radians(location[0])
    lon2 = np.radians(location[1])

    delta_lat = lat2 - lat1
    delta_lon = lon2 - lon1
    haversine = (
        np.sin(delta_lat / 2) ** 2
        + np.cos(lat1) * np.cos(lat2) * np.sin(delta_lon / 2) ** 2
    )
    return 2 * earth_radius_km * np.arcsin(np.sqrt(haversine))


def generate_dataset() -> Path:
    """Generate the traffic rows and save them to ``traffic.csv``."""
    rng = np.random.default_rng(RANDOM_SEED)

    # Most samples are near the center, with the rest spread across the city.
    clustered = rng.random(ROW_COUNT) < 0.7
    latitudes = np.where(
        clustered,
        rng.normal(CITY_CENTER[0], 0.045, ROW_COUNT),
        rng.uniform(12.86, 13.08, ROW_COUNT),
    )
    longitudes = np.where(
        clustered,
        rng.normal(CITY_CENTER[1], 0.055, ROW_COUNT),
        rng.uniform(77.46, 77.73, ROW_COUNT),
    )
    latitudes = np.clip(latitudes, 12.86, 13.08)
    longitudes = np.clip(longitudes, 77.46, 77.73)

    hours = rng.integers(0, 24, ROW_COUNT)
    days_of_week = rng.integers(0, 7, ROW_COUNT)
    is_weekend = (days_of_week >= 5).astype(int)
    is_holiday = rng.binomial(1, 0.035, ROW_COUNT)
    weather = rng.choice(
        ("clear", "rain", "fog"),
        ROW_COUNT,
        p=(0.72, 0.20, 0.08),
    )
    road_type = rng.choice(
        ("highway", "arterial", "local"),
        ROW_COUNT,
        p=(0.20, 0.50, 0.30),
    )

    distance_to_center = _distance_km(latitudes, longitudes, CITY_CENTER)
    hotspot_distances = np.column_stack(
        [
            _distance_km(latitudes, longitudes, tuple(hotspot))
            for hotspot in HOTSPOTS
        ]
    )
    nearest_hotspot = hotspot_distances.min(axis=1)

    morning_peak = (hours >= 8) & (hours <= 10)
    evening_peak = (hours >= 17) & (hours <= 20)
    peak_hour = morning_peak | evening_peak
    commute_effect = np.where(
        peak_hour,
        np.where(is_weekend == 1, 0.10, 0.34),
        np.where(is_weekend == 1, 0.025, 0.04),
    )
    commute_effect = np.where(is_holiday == 1, commute_effect * 0.45, commute_effect)

    congestion = (
        0.14
        + commute_effect
        + 0.18 * np.exp(-distance_to_center / 3.0)
        + 0.34 * np.exp(-nearest_hotspot / 0.65)
        + np.where(weather == "rain", 0.16, 0.0)
        + np.where(weather == "fog", 0.07, 0.0)
        + np.select(
            [road_type == "highway", road_type == "arterial"],
            [-0.025, 0.035],
            default=0.0,
        )
        + rng.normal(0.0, 0.05, ROW_COUNT)
    )
    congestion = np.clip(congestion, 0.0, 1.0)

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with OUTPUT_PATH.open("w", newline="", encoding="utf-8") as csv_file:
        writer = csv.writer(csv_file)
        writer.writerow(
            [
                "lat",
                "lon",
                "hour",
                "day_of_week",
                "is_weekend",
                "is_holiday",
                "weather",
                "distance_to_center_km",
                "road_type",
                "congestion",
            ]
        )
        writer.writerows(
            zip(
                np.round(latitudes, 6),
                np.round(longitudes, 6),
                hours,
                days_of_week,
                is_weekend,
                is_holiday,
                weather,
                np.round(distance_to_center, 2),
                road_type,
                np.round(congestion, 4),
            )
        )

    return OUTPUT_PATH


if __name__ == "__main__":
    generated_path = generate_dataset()
    print(f"Generated {ROW_COUNT:,} traffic rows at {generated_path}")