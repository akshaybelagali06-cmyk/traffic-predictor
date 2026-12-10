"""Flask application for the traffic prediction system."""

import sys
from datetime import datetime
from math import isfinite
from pathlib import Path

from flask import Flask, Response, jsonify, request, send_from_directory


FRONTEND_DIR = Path(__file__).resolve().parent.parent / "frontend"
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.config import HOTSPOT_RADIUS_KM
from backend.geo_utils import nearest_city
from backend.ml.predict import congestion_level, predict_congestion
from backend.services.routing import (
    GeocodeResult,
    PlaceNotFoundError,
    RoutingServiceError,
    geocode,
    get_routes,
    reverse_geocode,
    sample_indices,
)


AREA_HEATMAP_GRID_SIZE = 25


def _route_reasons(
    points: list[tuple[float, float]],
    hour: int,
    day_of_week: int,
    weather: str,
) -> list[str]:
    """Describe the main conditions that can affect congestion on a route."""
    reasons = []
    is_weekend = day_of_week >= 5
    is_rush_hour = 8 <= hour <= 10 or 17 <= hour <= 20

    if is_weekend:
        reasons.append(
            "Weekend traffic is generally lighter than weekday commute traffic."
        )
    elif is_rush_hour:
        reasons.append(
            "This is weekday rush hour, when commuter traffic is usually heavier."
        )

    if weather == "rain":
        reasons.append("Rain can slow traffic and increase congestion.")
    elif weather == "fog":
        reasons.append("Fog can reduce visibility and slow traffic.")

    nearby_cities = []
    for latitude, longitude in points:
        city, distance_km = nearest_city(latitude, longitude)
        if distance_km <= city["radius_km"]:
            nearby_cities.append((city, distance_km))
    if nearby_cities:
        city, distance_km = min(nearby_cities, key=lambda entry: entry[1])
        if distance_km <= HOTSPOT_RADIUS_KM:
            reasons.append(
                f"The route passes near {city['name']}'s centre or a traffic hotspot."
            )
        else:
            reasons.append(
                f"The route passes through {city['name']}'s urban area, "
                "where traffic is often heavier."
            )

    if not reasons:
        reasons.append(
            "No major traffic factors stand out; the estimate reflects "
            "typical conditions along this route."
        )
    return reasons


def _parse_finite_number(value: object, field_name: str) -> float:
    """Convert a JSON number to a finite float or report a clear input error."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{field_name} must be a valid number.")
    try:
        number = float(value)
    except (OverflowError, TypeError, ValueError) as error:
        raise ValueError(f"{field_name} must be a finite number.") from error
    if not isfinite(number):
        raise ValueError(f"{field_name} must be a finite number.")
    return number


def _parse_coordinates(
    value: object,
    field_name: str,
) -> tuple[float, float]:
    """Validate a coordinate object and return its latitude and longitude."""
    if not isinstance(value, dict):
        raise ValueError(f"{field_name} must contain latitude and longitude.")

    latitude = _parse_finite_number(value.get("lat"), f"{field_name} latitude")
    longitude = _parse_finite_number(value.get("lon"), f"{field_name} longitude")
    if not -90 <= latitude <= 90 or not -180 <= longitude <= 180:
        raise ValueError(f"{field_name} has invalid coordinates.")
    return latitude, longitude


def _parse_location_input(
    value: object,
    field_name: str,
) -> tuple[str | None, tuple[float, float] | None]:
    """Accept either a place name or an explicit coordinate object."""
    if isinstance(value, str) and value.strip():
        return value.strip(), None
    if isinstance(value, dict):
        return None, _parse_coordinates(value, field_name)
    raise ValueError(
        f"{field_name} must be a non-empty place name or a coordinate object."
    )


def _parse_selected_match(
    value: object,
    field_name: str,
) -> GeocodeResult | None:
    """Validate a place match selected from the geocoder's alternatives."""
    if value is None:
        return None
    latitude, longitude = _parse_coordinates(value, field_name)
    if not isinstance(value, dict):
        raise ValueError(f"{field_name} must be a selected place match.")
    display_name = value.get("display_name")
    if (
        not isinstance(display_name, str)
        or not display_name.strip()
    ):
        raise ValueError(f"{field_name} must be a valid selected place match.")

    return {
        "lat": latitude,
        "lon": longitude,
        "display_name": display_name,
        "alternatives": [],
    }


app = Flask(
    __name__,
    static_folder=str(FRONTEND_DIR),
    static_url_path="",
)


@app.get("/")
def serve_frontend() -> Response:
    """Serve the frontend entry point."""
    return send_from_directory(FRONTEND_DIR, "index.html")


@app.get("/api/health")
def health() -> Response:
    """Return a simple status response to confirm the API is available."""
    return jsonify({"status": "ok"})


@app.get("/api/reverse")
def reverse() -> Response | tuple[Response, int]:
    """Proxy a coordinate lookup to Nominatim's reverse-geocoding endpoint."""
    latitude_text = request.args.get("lat")
    longitude_text = request.args.get("lon")
    if latitude_text is None or longitude_text is None:
        return jsonify({"error": "Both lat and lon query parameters are required."}), 400

    try:
        latitude = _parse_finite_number(latitude_text, "lat")
        longitude = _parse_finite_number(longitude_text, "lon")
    except ValueError:
        return jsonify({"error": "lat and lon must be valid numbers."}), 400
    if not -90 <= latitude <= 90 or not -180 <= longitude <= 180:
        return jsonify({"error": "lat and lon must be valid coordinates."}), 400

    try:
        result = reverse_geocode(latitude, longitude)
    except PlaceNotFoundError as error:
        return jsonify({"error": str(error)}), 404
    except RoutingServiceError as error:
        return jsonify({"error": str(error)}), 502

    return jsonify(result)


@app.post("/api/predict-route")
def predict_route() -> Response | tuple[Response, int]:
    """Compare route alternatives using predicted congestion."""
    if not request.is_json:
        return jsonify({"error": "Request body must be JSON."}), 400

    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({"error": "Request body must be a JSON object."}), 400

    try:
        source_text, source_input_coordinates = _parse_location_input(
            payload.get("source"),
            "source",
        )
        destination_text, destination_input_coordinates = _parse_location_input(
            payload.get("destination"),
            "destination",
        )
    except ValueError as error:
        return jsonify({"error": str(error)}), 400

    current_time = datetime.now().astimezone()
    hour = payload.get("hour", current_time.hour)
    day_of_week = payload.get("day_of_week", current_time.weekday())
    weather = payload.get("weather", "clear")
    if isinstance(hour, bool) or not isinstance(hour, int) or not 0 <= hour <= 23:
        return jsonify({"error": "hour must be an integer from 0 to 23."}), 400
    if (
        isinstance(day_of_week, bool)
        or not isinstance(day_of_week, int)
        or not 0 <= day_of_week <= 6
    ):
        return jsonify({"error": "day_of_week must be an integer from 0 to 6."}), 400
    if not isinstance(weather, str) or weather not in {"clear", "rain", "fog"}:
        return jsonify({"error": "weather must be clear, rain, or fog."}), 400

    try:
        selected_source = _parse_selected_match(
            payload.get("source_match") if source_text is not None else None,
            "source_match",
        )
        selected_destination = _parse_selected_match(
            payload.get("destination_match") if destination_text is not None else None,
            "destination_match",
        )
    except ValueError as error:
        return jsonify({"error": str(error)}), 400

    try:
        if source_input_coordinates is not None:
            source_location: GeocodeResult = {
                "lat": source_input_coordinates[0],
                "lon": source_input_coordinates[1],
                "display_name": (
                    f"{source_input_coordinates[0]:.5f}, "
                    f"{source_input_coordinates[1]:.5f}"
                ),
                "alternatives": [],
            }
        elif source_text is not None:
            source_location = selected_source or geocode(source_text)
        else:
            return jsonify({"error": "source must be a place name or coordinates."}), 400
        if destination_input_coordinates is not None:
            destination_location: GeocodeResult = {
                "lat": destination_input_coordinates[0],
                "lon": destination_input_coordinates[1],
                "display_name": (
                    f"{destination_input_coordinates[0]:.5f}, "
                    f"{destination_input_coordinates[1]:.5f}"
                ),
                "alternatives": [],
            }
        elif destination_text is not None:
            destination_location = selected_destination or geocode(
                destination_text
            )
        else:
            return jsonify(
                {"error": "destination must be a place name or coordinates."}
            ), 400
        source_coordinates = (source_location["lat"], source_location["lon"])
        destination_coordinates = (
            destination_location["lat"],
            destination_location["lon"],
        )
        routes = get_routes(source_coordinates, destination_coordinates)
        if not routes:
            raise RoutingServiceError("OSRM returned no routes.")
        if any(route["distance_km"] > 2000 for route in routes):
            return jsonify(
                {
                    "error": (
                        "Route is too long or a place was matched wrongly. "
                        "Please be more specific."
                    )
                }
            ), 400

        route_results = []
        for route in routes:
            route_coordinates = route["coordinates"]
            sampled_indices = sample_indices(route_coordinates)
            if not sampled_indices:
                raise RoutingServiceError("OSRM returned a route with no coordinates.")

            route_lat_lon = [
                (latitude, longitude)
                for longitude, latitude in route_coordinates
            ]
            sampled_lat_lon = [
                route_lat_lon[index]
                for index in sampled_indices
            ]
            prediction_points = list(sampled_lat_lon)
            scores = predict_congestion(
                prediction_points,
                hour,
                day_of_week,
                weather,
            )
            smoothed_scores = []
            for index in range(len(scores)):
                window = scores[max(0, index - 1):index + 2]
                smoothed_scores.append(sum(window) / len(window))
            merged_segments: list[
                tuple[list[list[float]], float, str, int]
            ] = []
            for index, (start, end) in enumerate(
                zip(sampled_indices, sampled_indices[1:])
            ):
                segment_score = (
                    smoothed_scores[index] + smoothed_scores[index + 1]
                ) / 2
                segment_level = congestion_level(segment_score)
                segment_path = [
                    [round(latitude, 5), round(longitude, 5)]
                    for latitude, longitude in route_lat_lon[start:end + 1]
                ]
                if merged_segments and merged_segments[-1][2] == segment_level:
                    previous_path, previous_score, level, count = merged_segments[-1]
                    previous_path.extend(segment_path[1:])
                    merged_segments[-1] = (
                        previous_path,
                        (previous_score * count + segment_score) / (count + 1),
                        level,
                        count + 1,
                    )
                else:
                    merged_segments.append(
                        (segment_path, segment_score, segment_level, 1)
                    )

            segments = [
                {
                    "path": merged_segment[0],
                    "score": merged_segment[1],
                    "level": merged_segment[2],
                }
                for merged_segment in merged_segments
            ]

            average_congestion = sum(scores) / len(scores)
            base_duration = route["duration_min"]
            route_results.append(
                {
                    "coordinates": [
                        [round(latitude, 5), round(longitude, 5)]
                        for latitude, longitude in route_lat_lon
                    ],
                    "heat_points": [
                        [round(latitude, 5), round(longitude, 5), score]
                        for (latitude, longitude), score in zip(
                            sampled_lat_lon, scores
                        )
                    ],
                    "segments": segments,
                    "avg_congestion": average_congestion,
                    "level": congestion_level(average_congestion),
                    "distance_km": route["distance_km"],
                    "base_duration_min": base_duration,
                    "adjusted_duration_min": base_duration
                    * (1 + average_congestion),
                    "reasons": _route_reasons(
                        prediction_points,
                        hour,
                        day_of_week,
                        weather,
                    ),
                    "recommended": False,
                }
            )
    except PlaceNotFoundError as error:
        return jsonify({"error": str(error)}), 404
    except RoutingServiceError as error:
        return jsonify({"error": str(error)}), 502

    recommended_index = min(
        range(len(route_results)),
        key=lambda index: route_results[index]["avg_congestion"],
    )
    route_results[recommended_index]["recommended"] = True
    return jsonify(
        {
            "routes": route_results,
            "source_resolved": source_location["display_name"],
            "destination_resolved": destination_location["display_name"],
            "source_alternatives": [
                {
                    **match,
                    "lat": round(match["lat"], 5),
                    "lon": round(match["lon"], 5),
                }
                for match in source_location["alternatives"]
            ],
            "destination_alternatives": [
                {
                    **match,
                    "lat": round(match["lat"], 5),
                    "lon": round(match["lon"], 5),
                }
                for match in destination_location["alternatives"]
            ],
        }
    )


@app.post("/api/hourly-forecast")
def hourly_forecast() -> Response | tuple[Response, int]:
    """Predict average congestion on sampled route points for every hour."""
    if not request.is_json:
        return jsonify({"error": "Request body must be JSON."}), 400

    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({"error": "Request body must be a JSON object."}), 400

    raw_points = payload.get("points")
    if not isinstance(raw_points, list) or not raw_points:
        return jsonify({"error": "points must be a non-empty list."}), 400
    if len(raw_points) > 400:
        return jsonify({"error": "points must contain no more than 400 entries."}), 400

    points: list[tuple[float, float]] = []
    for index, point in enumerate(raw_points):
        if not isinstance(point, list) or len(point) != 2:
            return jsonify(
                {"error": f"points[{index}] must contain latitude and longitude."}
            ), 400
        latitude, longitude = point
        try:
            latitude = _parse_finite_number(
                latitude,
                f"points[{index}] latitude",
            )
            longitude = _parse_finite_number(
                longitude,
                f"points[{index}] longitude",
            )
        except ValueError:
            return jsonify({"error": f"points[{index}] has invalid coordinates."}), 400
        if not -90 <= latitude <= 90 or not -180 <= longitude <= 180:
            return jsonify({"error": f"points[{index}] has invalid coordinates."}), 400
        points.append((latitude, longitude))

    current_time = datetime.now().astimezone()
    day_of_week = payload.get("day_of_week", current_time.weekday())
    weather = payload.get("weather", "clear")
    if (
        isinstance(day_of_week, bool)
        or not isinstance(day_of_week, int)
        or not 0 <= day_of_week <= 6
    ):
        return jsonify({"error": "day_of_week must be an integer from 0 to 6."}), 400
    if not isinstance(weather, str) or weather not in {"clear", "rain", "fog"}:
        return jsonify({"error": "weather must be clear, rain, or fog."}), 400

    average_congestion: list[float] = []
    for hour in range(24):
        scores = predict_congestion(points, hour, day_of_week, weather)
        average_congestion.append(sum(scores) / len(scores))

    return jsonify(
        {
            "hours": list(range(24)),
            "average_congestion": average_congestion,
        }
    )


@app.post("/api/area-heatmap")
def area_heatmap() -> Response | tuple[Response, int]:
    """Predict congestion over a 25-by-25 grid within the supplied map bounds."""
    if not request.is_json:
        return jsonify({"error": "Request body must be JSON."}), 400

    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({"error": "Request body must be a JSON object."}), 400

    bounds = payload.get("bounds")
    if not isinstance(bounds, dict):
        return jsonify({"error": "bounds must contain south, west, north, and east."}), 400

    south = bounds.get("south")
    west = bounds.get("west")
    north = bounds.get("north")
    east = bounds.get("east")
    try:
        south = _parse_finite_number(south, "south bound")
        west = _parse_finite_number(west, "west bound")
        north = _parse_finite_number(north, "north bound")
        east = _parse_finite_number(east, "east bound")
    except ValueError as error:
        return jsonify({"error": str(error)}), 400
    if (
        not -90 <= south < north <= 90
        or not -180 <= west < east <= 180
    ):
        return jsonify({"error": "Map bounds must describe a valid visible area."}), 400

    hour = payload.get("hour")
    weather = payload.get("weather", "clear")
    if isinstance(hour, bool) or not isinstance(hour, int) or not 0 <= hour <= 23:
        return jsonify({"error": "hour must be an integer from 0 to 23."}), 400
    if not isinstance(weather, str) or weather not in {"clear", "rain", "fog"}:
        return jsonify({"error": "weather must be clear, rain, or fog."}), 400

    points = [
        (
            south + (north - south) * latitude_index
            / (AREA_HEATMAP_GRID_SIZE - 1),
            west + (east - west) * longitude_index
            / (AREA_HEATMAP_GRID_SIZE - 1),
        )
        for latitude_index in range(AREA_HEATMAP_GRID_SIZE)
        for longitude_index in range(AREA_HEATMAP_GRID_SIZE)
    ]
    current_day_of_week = datetime.now().astimezone().weekday()
    scores = predict_congestion(points, hour, current_day_of_week, weather)

    return jsonify(
        {
            "heat_points": [
                [latitude, longitude, score]
                for (latitude, longitude), score in zip(points, scores)
            ]
        }
    )


if __name__ == "__main__":
    app.run(debug=True)