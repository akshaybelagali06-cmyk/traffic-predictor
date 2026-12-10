"""Tests for route point sampling and external-service error handling."""

import math

import pytest
import requests

from backend.services import routing


def test_sample_indices_keep_endpoints_and_follow_distance_intervals() -> None:
    """Sampling returns geometry indices near the requested distance intervals."""
    coordinates = [(index * 0.0001, 0.0) for index in range(101)]

    indices = routing.sample_indices(coordinates, every_meters=200)

    assert indices[0] == 0
    assert indices[-1] == len(coordinates) - 1
    assert indices == sorted(set(indices))
    distances = [
        routing._distance_meters(coordinates[first], coordinates[second])
        for first, second in zip(indices, indices[1:])
    ]
    assert all(abs(distance - 200) <= 12 for distance in distances[:-1])


def test_sample_indices_caps_long_route_to_about_400_samples() -> None:
    """Long routes increase the interval to keep the sample count bounded."""
    coordinates = [
        (index * 0.0005, 0.0)
        for index in range(10_001)
    ]

    indices = routing.sample_indices(coordinates)

    assert indices[0] == 0
    assert indices[-1] == len(coordinates) - 1
    assert 2 <= len(indices) <= 400


def test_sample_indices_handles_empty_and_single_point_routes() -> None:
    """Empty and single-point routes do not need sampling."""
    assert routing.sample_indices([]) == []
    assert routing.sample_indices([(77.59, 12.97)]) == [0]
    assert routing.sample_indices([(77.59, 12.97), (77.59, 12.97)]) == [0, 1]


@pytest.mark.parametrize("interval", [0, -1, math.inf, math.nan, True])
def test_sample_indices_rejects_invalid_intervals(interval: object) -> None:
    """Sampling intervals must be finite positive numbers."""
    with pytest.raises(ValueError, match="every_meters"):
        routing.sample_indices([(0.0, 0.0)], interval)  # type: ignore[arg-type]


@pytest.mark.parametrize("coordinates", [[(181.0, 0.0)], [(0.0, 91.0)], [(1.0,)]])
def test_sample_indices_rejects_invalid_route_coordinates(coordinates: object) -> None:
    """Malformed or out-of-range route coordinates are rejected."""
    with pytest.raises(ValueError):
        routing.sample_indices(coordinates)  # type: ignore[arg-type]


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


def test_get_routes_requests_full_geojson_geometry(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """OSRM is asked for the complete road geometry in GeoJSON format."""
    request_options: dict[str, object] = {}
    payload = {
        "code": "Ok",
        "routes": [
            {
                "geometry": {
                    "coordinates": [[77.0, 12.0], [77.1, 12.1]],
                },
                "distance": 15_000,
                "duration": 900,
            }
        ],
    }

    def return_route(
        url: str,
        params: dict[str, str],
        service_name: str,
        headers: dict[str, str] | None = None,
    ) -> object:
        assert "/route/v1/driving/" in url
        assert service_name == "OSRM"
        assert headers is None
        request_options.update(params)
        return payload

    monkeypatch.setattr(routing, "_request_json", return_route)

    routes = routing.get_routes((12.0, 77.0), (12.1, 77.1))

    assert request_options["overview"] == "full"
    assert request_options["geometries"] == "geojson"
    assert routes[0]["coordinates"] == [(77.0, 12.0), (77.1, 12.1)]
