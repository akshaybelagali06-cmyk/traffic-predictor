"""Tests for the route-prediction API response geometry."""

import pytest

import backend.app as app_module


def test_predict_route_returns_rounded_road_paths_and_merged_segments(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Segments and route outlines retain the full OSRM road geometry."""
    coordinates = [
        (77.59 + index * 0.002, 12.97)
        for index in range(6)
    ]

    def return_route(
        source: tuple[float, float],
        destination: tuple[float, float],
    ) -> list[dict[str, object]]:
        assert source == (12.97, 77.59)
        assert destination == (12.97, 77.60)
        return [
            {
                "coordinates": coordinates,
                "distance_km": 1.1,
                "duration_min": 3.0,
            }
        ]

    def return_scores(
        points: list[tuple[float, float]],
        hour: int,
        day_of_week: int,
        weather: str,
    ) -> list[float]:
        assert len(points) == 6
        assert hour == 9
        assert day_of_week == 1
        assert weather == "clear"
        return [0.1, 0.1, 0.5, 0.8, 0.8, 0.8]

    monkeypatch.setattr(
        app_module,
        "get_routes",
        return_route,
    )
    monkeypatch.setattr(app_module, "predict_congestion", return_scores)

    client = app_module.app.test_client()
    response = client.post(
        "/api/predict-route",
        json={
            "source": {"lat": 12.97, "lon": 77.59},
            "destination": {"lat": 12.97, "lon": 77.60},
            "hour": 9,
            "day_of_week": 1,
        },
    )

    assert response.status_code == 200
    route = response.get_json()["routes"][0]
    expected_coordinates = [
        [round(latitude, 5), round(longitude, 5)]
        for longitude, latitude in coordinates
    ]
    assert route["coordinates"] == expected_coordinates
    assert route["heat_points"] == [
        [latitude, longitude, score]
        for (latitude, longitude), score in zip(
            expected_coordinates,
            [0.1, 0.1, 0.5, 0.8, 0.8, 0.8],
        )
    ]
    assert [segment["level"] for segment in route["segments"]] == [
        "Low",
        "Medium",
        "High",
    ]
    assert all(
        "from" not in segment and "to" not in segment
        for segment in route["segments"]
    )

    combined_path = []
    for segment in route["segments"]:
        assert all(
            len(point) == 2
            and all(round(value, 5) == value for value in point)
            for point in segment["path"]
        )
        if combined_path:
            assert combined_path[-1] == segment["path"][0]
            combined_path.extend(segment["path"][1:])
        else:
            combined_path.extend(segment["path"])
    assert combined_path == expected_coordinates
