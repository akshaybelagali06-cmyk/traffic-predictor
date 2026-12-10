"""Geocoding, route lookup, and route sampling helpers."""

import math
import sys
from bisect import bisect_right
from numbers import Real
from pathlib import Path
from typing import Any, Sequence, TypedDict

import requests

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from config import DEFAULT_MAP_CENTER, NOMINATIM_URL, OSRM_URL


REQUEST_TIMEOUT_SECONDS = 10
USER_AGENT = "SmartTrafficCongestionPredictor/1.0"


class RoutingServiceError(RuntimeError):
    """Raised when a geocoding or routing service request fails."""


class PlaceNotFoundError(LookupError):
    """Raised when Nominatim cannot find a requested place."""


class PlaceMatch(TypedDict):
    """A geocoded place and its coordinates."""

    lat: float
    lon: float
    display_name: str


class GeocodeResult(PlaceMatch):
    """The best geocoded place and other possible matches."""

    alternatives: list[PlaceMatch]


class ReverseGeocodeResult(TypedDict):
    """A reverse-geocoded coordinate and its readable place labels."""

    lat: float
    lon: float
    display_name: str
    short_name: str


class RouteResult(TypedDict):
    """A route returned by OSRM, using GeoJSON longitude-latitude pairs."""

    coordinates: list[tuple[float, float]]
    distance_km: float
    duration_min: float


def _request_json(
    url: str,
    params: dict[str, str],
    service_name: str,
    headers: dict[str, str] | None = None,
) -> Any:
    """Request JSON from an external service and report network errors clearly."""
    try:
        response = requests.get(
            url,
            params=params,
            headers=headers,
            timeout=REQUEST_TIMEOUT_SECONDS,
        )
        response.raise_for_status()
        return response.json()
    except (requests.RequestException, ValueError) as error:
        raise RoutingServiceError(
            f"{service_name} request failed: {error}"
        ) from error


def _validate_lat_lon(
    coordinates: object,
    field_name: str,
) -> tuple[float, float]:
    """Validate a latitude/longitude pair and normalize it to floats."""
    if not isinstance(coordinates, (tuple, list)) or len(coordinates) != 2:
        raise ValueError(f"{field_name} must contain latitude and longitude.")

    latitude, longitude = coordinates
    if (
        isinstance(latitude, bool)
        or not isinstance(latitude, Real)
        or isinstance(longitude, bool)
        or not isinstance(longitude, Real)
    ):
        raise ValueError(f"{field_name} must contain valid coordinates.")
    try:
        latitude = float(latitude)
        longitude = float(longitude)
    except (OverflowError, TypeError, ValueError) as error:
        raise ValueError(f"{field_name} must contain valid coordinates.") from error
    if (
        not math.isfinite(latitude)
        or not -90 <= latitude <= 90
        or not math.isfinite(longitude)
        or not -180 <= longitude <= 180
    ):
        raise ValueError(f"{field_name} must contain valid coordinates.")
    return latitude, longitude


def _parse_place_match(result: object, place_name: str) -> PlaceMatch:
    """Convert one Nominatim result into the routing service's place shape."""
    if not isinstance(result, dict):
        raise RoutingServiceError(
            f"Nominatim returned an invalid result for '{place_name}'."
        )

    try:
        latitude = float(result["lat"])
        longitude = float(result["lon"])
        display_name = result["display_name"]
    except (KeyError, TypeError, ValueError, OverflowError) as error:
        raise RoutingServiceError(
            f"Nominatim returned an invalid result for '{place_name}'."
        ) from error

    if (
        not math.isfinite(latitude)
        or not math.isfinite(longitude)
        or not -90 <= latitude <= 90
        or not -180 <= longitude <= 180
        or not isinstance(display_name, str)
        or not display_name.strip()
    ):
        raise RoutingServiceError(
            f"Nominatim returned an invalid result for '{place_name}'."
        )

    return {
        "lat": latitude,
        "lon": longitude,
        "display_name": display_name,
    }


def geocode(place_name: str) -> GeocodeResult:
    """Return the best Indian place match and any alternative results."""
    if not isinstance(place_name, str) or not place_name.strip():
        raise ValueError("place_name must not be empty.")
    place_name = place_name.strip()

    center_latitude, center_longitude = DEFAULT_MAP_CENTER
    results = _request_json(
        f"{NOMINATIM_URL.rstrip('/')}/search",
        {
            "q": place_name,
            "format": "jsonv2",
            "countrycodes": "in",
            "limit": "5",
            "addressdetails": "1",
            "viewbox": (
                f"{center_longitude - 3},{center_latitude + 3},"
                f"{center_longitude + 3},{center_latitude - 3}"
            ),
            "bounded": "0",
        },
        "Nominatim",
        headers={"User-Agent": USER_AGENT},
    )
    if not isinstance(results, list):
        raise RoutingServiceError("Nominatim returned an invalid response.")
    if not results:
        raise PlaceNotFoundError(f"No location found for '{place_name}'.")

    best_match = _parse_place_match(results[0], place_name)
    alternatives = [
        _parse_place_match(result, place_name)
        for result in results[1:6]
    ]
    return {**best_match, "alternatives": alternatives}


def reverse_geocode(latitude: float, longitude: float) -> ReverseGeocodeResult:
    """Return a readable Indian place name for a latitude/longitude pair."""
    latitude, longitude = _validate_lat_lon(
        (latitude, longitude),
        "coordinates",
    )

    result = _request_json(
        f"{NOMINATIM_URL.rstrip('/')}/reverse",
        {
            "lat": f"{latitude:.7f}",
            "lon": f"{longitude:.7f}",
            "format": "jsonv2",
            "addressdetails": "1",
            "countrycodes": "in",
        },
        "Nominatim",
        headers={"User-Agent": USER_AGENT},
    )
    if not isinstance(result, dict):
        raise RoutingServiceError("Nominatim returned an invalid reverse response.")

    display_name = result.get("display_name")
    if not isinstance(display_name, str) or not display_name.strip():
        raise PlaceNotFoundError("No Indian place name found for these coordinates.")

    address = result.get("address")
    if not isinstance(address, dict):
        address = {}
    locality = next(
        (
            address[key]
            for key in ("suburb", "city_district", "town", "city", "village")
            if isinstance(address.get(key), str) and address[key].strip()
        ),
        "",
    )
    name = result.get("name")
    if isinstance(name, str) and name.strip():
        short_name = name.strip()
        if locality and locality.casefold() not in short_name.casefold():
            short_name = f"{short_name}, {locality}"
    else:
        primary_name = next(
            (
                address[key]
                for key in (
                    "road",
                    "pedestrian",
                    "neighbourhood",
                    "suburb",
                    "city_district",
                    "town",
                    "city",
                    "village",
                )
                if isinstance(address.get(key), str) and address[key].strip()
            ),
            "",
        )
        short_parts = [primary_name]
        if locality and locality.casefold() not in primary_name.casefold():
            short_parts.append(locality)
        short_name = ", ".join(part for part in short_parts if part)
        if not short_name:
            short_name = ", ".join(
                part.strip()
                for part in display_name.split(",")[:2]
                if part.strip()
            )

    return {
        "lat": latitude,
        "lon": longitude,
        "display_name": display_name,
        "short_name": short_name,
    }


def get_routes(
    src: tuple[float, float],
    dst: tuple[float, float],
) -> list[RouteResult]:
    """Return OSRM route alternatives between ``(lat, lon)`` endpoints."""
    src_latitude, src_longitude = _validate_lat_lon(src, "src")
    dst_latitude, dst_longitude = _validate_lat_lon(dst, "dst")
    url = (
        f"{OSRM_URL.rstrip('/')}/route/v1/driving/"
        f"{src_longitude},{src_latitude};{dst_longitude},{dst_latitude}"
    )
    payload = _request_json(
        url,
        {
            "alternatives": "true",
            "geometries": "geojson",
            "overview": "full",
        },
        "OSRM",
    )
    if not isinstance(payload, dict):
        raise RoutingServiceError("OSRM returned an invalid response.")
    if payload.get("code") != "Ok":
        message = payload.get("message") or payload.get("code") or "Unknown error"
        raise RoutingServiceError(f"OSRM could not find a route: {message}.")

    routes = payload.get("routes")
    if not isinstance(routes, list) or not routes:
        raise RoutingServiceError("OSRM returned no routes.")

    results: list[RouteResult] = []
    try:
        for route in routes:
            if not isinstance(route, dict):
                raise TypeError("Route entries must be objects.")
            geometry = route["geometry"]
            if not isinstance(geometry, dict):
                raise TypeError("Route geometry must be an object.")
            raw_coordinates = geometry["coordinates"]
            if not isinstance(raw_coordinates, list) or not raw_coordinates:
                raise ValueError("Route geometry must contain coordinates.")
            coordinates = []
            for point in raw_coordinates:
                if (
                    not isinstance(point, (tuple, list))
                    or len(point) < 2
                ):
                    raise ValueError("Route coordinates must contain longitude and latitude.")
                latitude, longitude = _validate_lat_lon(
                    (point[1], point[0]),
                    "route coordinate",
                )
                coordinates.append((longitude, latitude))

            distance_km = float(route["distance"]) / 1000
            duration_min = float(route["duration"]) / 60
            if (
                not math.isfinite(distance_km)
                or distance_km < 0
                or not math.isfinite(duration_min)
                or duration_min < 0
            ):
                raise ValueError("Route distance and duration must be finite and non-negative.")
            results.append(
                {
                    "coordinates": coordinates,
                    "distance_km": distance_km,
                    "duration_min": duration_min,
                }
            )
    except (KeyError, TypeError, ValueError, OverflowError, IndexError) as error:
        raise RoutingServiceError("OSRM returned an invalid route.") from error

    return results


def _distance_meters(
    first: tuple[float, float],
    second: tuple[float, float],
) -> float:
    """Calculate distance between GeoJSON ``(lon, lat)`` coordinate pairs."""
    earth_radius_meters = 6_371_000
    lon1, lat1 = map(math.radians, first)
    lon2, lat2 = map(math.radians, second)
    delta_latitude = lat2 - lat1
    delta_longitude = lon2 - lon1
    haversine = (
        math.sin(delta_latitude / 2) ** 2
        + math.cos(lat1)
        * math.cos(lat2)
        * math.sin(delta_longitude / 2) ** 2
    )
    return 2 * earth_radius_meters * math.asin(math.sqrt(haversine))


def sample_points(
    coords: Sequence[Sequence[float]],
    every_meters: float = 200,
) -> list[tuple[float, float]]:
    """Sample a route at even intervals, preserving GeoJSON ``(lon, lat)`` order."""
    if (
        isinstance(every_meters, bool)
        or not isinstance(every_meters, Real)
    ):
        raise ValueError("every_meters must be a positive finite number.")
    try:
        every_meters = float(every_meters)
    except (OverflowError, TypeError, ValueError) as error:
        raise ValueError("every_meters must be a positive finite number.") from error
    if not math.isfinite(every_meters) or every_meters <= 0:
        raise ValueError("every_meters must be a positive finite number.")
    if not isinstance(coords, Sequence):
        raise ValueError("coords must be a sequence of longitude/latitude pairs.")
    if len(coords) == 0:
        return []

    points = []
    for point in coords:
        if (
            not isinstance(point, Sequence)
            or isinstance(point, (str, bytes))
            or len(point) < 2
        ):
            raise ValueError("Each coordinate must contain longitude and latitude.")
        longitude, latitude = point[0], point[1]
        _validate_lat_lon((latitude, longitude), "route coordinate")
        points.append((float(longitude), float(latitude)))

    points = [
        point
        for index, point in enumerate(points)
        if index == 0 or point != points[index - 1]
    ]
    if len(points) == 1:
        return points

    cumulative_distances = [0.0]
    for first, second in zip(points, points[1:]):
        cumulative_distances.append(
            cumulative_distances[-1] + _distance_meters(first, second)
        )

    total_distance = cumulative_distances[-1]
    if total_distance == 0:
        return [points[0]]

    sample_interval = every_meters
    if total_distance >= 30_000:
        sample_interval = max(sample_interval, total_distance / 399)

    interval_count = int(total_distance // sample_interval)
    sample_distances = [
        index * sample_interval for index in range(interval_count + 1)
    ]
    if not math.isclose(sample_distances[-1], total_distance, abs_tol=1e-8):
        sample_distances.append(total_distance)
    else:
        sample_distances[-1] = total_distance

    sampled_points: list[tuple[float, float]] = []
    for distance in sample_distances:
        segment_index = min(
            bisect_right(cumulative_distances, distance) - 1,
            len(points) - 2,
        )
        segment_start = cumulative_distances[segment_index]
        segment_length = (
            cumulative_distances[segment_index + 1] - segment_start
        )
        fraction = (distance - segment_start) / segment_length
        first = points[segment_index]
        second = points[segment_index + 1]
        sampled_points.append(
            (
                first[0] + (second[0] - first[0]) * fraction,
                first[1] + (second[1] - first[1]) * fraction,
            )
        )

    return sampled_points