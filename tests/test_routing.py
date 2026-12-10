"""Tests for route point sampling and external-service error handling."""

import math

import pytest
import requests

from backend.services import routing


def test_sample_points_keeps_route_endpoints_and_even_spacing() -> None:
    """Short routes are sampled at the requested interval in lon/lat order."""
    coordinates = [(0.0, 0.0), (0.01, 0.0)]

    points = routing.sample_points(coordinates, every_meters=200)

    assert points[0] == coordinates[0]
    assert points[-1] == coordinates[-1]
    assert len(points) > 2
    distances = [
        routing._distance_meters(first, second)
        for first, second in zip(points, points[1:])
    ]
    assert all(distance <= 200.01 for distance in distances)


def test_sample_points_caps_long_route_to_about_400_samples() -> None:
    """Long routes increase the interval to keep the sample count bounded."""
    coordinates = [(0.0, 0.0), (5.0, 0.0)]

    points = routing.sample_points(coordinates)

    assert points[0] == coordinates[0]
    assert points[-1] == coordinates[-1]
    assert 2 <= len(points) <= 400


def test_sample_points_handles_empty_and_single_point_routes() -> None:
    """Empty and single-point routes do not need interpolation."""
    assert routing.sample_points([]) == []
    assert routing.sample_points([(77.59, 12.97)]) == [(77.59, 12.97)]


@pytest.mark.parametrize("interval", [0, -1, math.inf, math.nan, True])
def test_sample_points_rejects_invalid_intervals(interval: object) -> None:
    """Sampling intervals must be finite positive numbers."""
    with pytest.raises(ValueError, match="every_meters"):
        routing.sample_points([(0.0, 0.0)], interval)  # type: ignore[arg-type]


@pytest.mark.parametrize("coordinates", [[(181.0, 0.0)], [(0.0, 91.0)], [(1.0,)]])
def test_sample_points_rejects_invalid_route_coordinates(coordinates: object) -> None:
    """Malformed or out-of-range route coordinates are rejected."""
    with pytest.raises(ValueError):
        routing.sample_points(coordinates)  # type: ignore[arg-type]


def test_geocode_reports_network_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    """Nominatim transport failures are raised as clear routing errors."""
    def fail_request(*_args: object, **_kwargs: object) -> None:
        raise requests.Timeout("request timed out")

    monkeypatch.setattr(routing.requests, "get", fail_request)

    with pytest.raises(routing.RoutingServiceError, match="Nominatim request failed"):
        routing.geocode("Bengaluru")


@pytest.mark.parametrize(
    "place_name",
    [None, "", "   ", 123],
)
def test_geocode_rejects_invalid_place_names(place_name: object) -> None:
    """Nominatim is not called with empty or non-text search values."""
    with pytest.raises(ValueError, match="place_name"):
        routing.geocode(place_name)  # type: ignore[arg-type]


def test_get_routes_rejects_invalid_coordinates() -> None:
    """Invalid route endpoints are rejected before an OSRM request."""
    with pytest.raises(ValueError, match="src"):
        routing.get_routes((91.0, 0.0), (12.0, 77.0))
