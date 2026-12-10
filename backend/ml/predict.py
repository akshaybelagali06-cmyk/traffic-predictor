"""Load the trained model and predict congestion at geographic points."""

import math
import sys
from numbers import Integral, Real
from pathlib import Path

import joblib
import numpy as np
import pandas as pd


BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from config import (
    DEFAULT_MAP_CENTER,
    HIGHWAY_DISTANCE_KM,
    HOTSPOT_RADIUS_KM,
    MODEL_PATH,
)
from geo_utils import nearest_city


MODEL = joblib.load(MODEL_PATH)
FEATURE_COLUMNS = list(MODEL.feature_names_in_)
WEATHER_OPTIONS = {"clear", "rain", "fog"}


def predict_congestion(
    points: list[tuple[float, float]],
    hour: int,
    day_of_week: int,
    weather: str = "clear",
) -> list[float]:
    """Predict clipped congestion scores for ``(lat, lon)`` points."""
    if isinstance(hour, bool) or not isinstance(hour, Integral) or not 0 <= hour <= 23:
        raise ValueError("hour must be an integer from 0 to 23.")
    if (
        isinstance(day_of_week, bool)
        or not isinstance(day_of_week, Integral)
        or not 0 <= day_of_week <= 6
    ):
        raise ValueError("day_of_week must be an integer from 0 to 6.")
    if not isinstance(weather, str) or weather not in WEATHER_OPTIONS:
        raise ValueError(f"weather must be one of {sorted(WEATHER_OPTIONS)}")
    if not isinstance(points, list):
        raise ValueError("points must be a list of latitude/longitude pairs.")
    hour = int(hour)
    day_of_week = int(day_of_week)
    if not points:
        return []

    feature_rows = []
    for index, point in enumerate(points):
        if (
            not isinstance(point, (tuple, list))
            or len(point) != 2
        ):
            raise ValueError(
                f"points[{index}] must contain latitude and longitude."
            )
        latitude, longitude = point
        if (
            isinstance(latitude, bool)
            or not isinstance(latitude, Real)
            or isinstance(longitude, bool)
            or not isinstance(longitude, Real)
        ):
            raise ValueError(f"points[{index}] contains invalid coordinates.")
        try:
            latitude = float(latitude)
            longitude = float(longitude)
        except (OverflowError, TypeError, ValueError) as error:
            raise ValueError(
                f"points[{index}] contains invalid coordinates."
            ) from error
        if (
            not math.isfinite(latitude)
            or not -90 <= latitude <= 90
            or not math.isfinite(longitude)
            or not -180 <= longitude <= 180
        ):
            raise ValueError(f"points[{index}] contains invalid coordinates.")
        city, distance_km = nearest_city(latitude, longitude)
        feature_rows.append(
            {
                "hour": hour,
                "day_of_week": day_of_week,
                "is_weekend": int(day_of_week >= 5),
                "is_holiday": 0,
                "weather": weather,
                "road_type": (
                    "highway"
                    if distance_km > HIGHWAY_DISTANCE_KM
                    else "arterial"
                ),
                "nearest_city_tier": city["tier"],
                "dist_to_nearest_city_km": round(distance_km, 3),
                "near_hotspot": int(distance_km <= HOTSPOT_RADIUS_KM),
            }
        )

    features = pd.DataFrame(feature_rows)
    hour_radians = 2 * np.pi * features["hour"] / 24
    features["hour_sin"] = np.sin(hour_radians)
    features["hour_cos"] = np.cos(hour_radians)
    features = pd.get_dummies(
        features,
        columns=["weather", "road_type"],
        dtype=int,
    )
    features = features.reindex(columns=FEATURE_COLUMNS, fill_value=0)

    predictions = MODEL.predict(features)
    return [float(score) for score in np.clip(predictions, 0.0, 1.0)]


def congestion_level(score: float) -> str:
    """Convert a congestion score into its Low, Medium, or High label."""
    if score < 0.35:
        return "Low"
    if score <= 0.65:
        return "Medium"
    return "High"


if __name__ == "__main__":
    rural_highway_point = (15.0, 78.0)
    weekday = 1
    examples = [
        (
            "Bengaluru centre, 9 AM weekday",
            predict_congestion([DEFAULT_MAP_CENTER], 9, weekday)[0],
        ),
        (
            "Rural highway, 9 AM weekday",
            predict_congestion([rural_highway_point], 9, weekday)[0],
        ),
        (
            "Rural highway, 2 AM weekday",
            predict_congestion([rural_highway_point], 2, weekday)[0],
        ),
    ]

    for label, score in examples:
        print(f"{label}: {score:.3f} ({congestion_level(score)})")
