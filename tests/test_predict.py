"""Tests for the trained traffic congestion predictor."""

import pytest

from backend.config import DEFAULT_MAP_CENTER
from backend.ml.predict import predict_congestion


RURAL_HIGHWAY_POINT = (15.0, 78.0)
WEEKDAY = 1


def test_predictions_stay_between_zero_and_one() -> None:
    """Predictions are clipped to the documented congestion score range."""
    scores = predict_congestion(
        [DEFAULT_MAP_CENTER, RURAL_HIGHWAY_POINT],
        9,
        WEEKDAY,
    )

    assert len(scores) == 2
    assert all(0.0 <= score <= 1.0 for score in scores)


def test_weekday_morning_rush_is_higher_than_overnight_in_city_centre() -> None:
    """A weekday morning peak should exceed the overnight city-centre score."""
    morning_score = predict_congestion([DEFAULT_MAP_CENTER], 9, WEEKDAY)[0]
    overnight_score = predict_congestion([DEFAULT_MAP_CENTER], 2, WEEKDAY)[0]

    assert morning_score > overnight_score


def test_city_centre_is_busier_than_rural_highway_at_rush_hour() -> None:
    """The city-centre rush-hour estimate should exceed the rural estimate."""
    city_score, rural_score = predict_congestion(
        [DEFAULT_MAP_CENTER, RURAL_HIGHWAY_POINT],
        9,
        WEEKDAY,
    )

    assert city_score > rural_score


@pytest.mark.parametrize("hour", [-1, 24, 9.5, True])
def test_predict_congestion_rejects_invalid_hours(hour: object) -> None:
    """Invalid hours are rejected before model feature generation."""
    with pytest.raises(ValueError, match="hour"):
        predict_congestion([DEFAULT_MAP_CENTER], hour, WEEKDAY)  # type: ignore[arg-type]


def test_predict_congestion_rejects_invalid_coordinates() -> None:
    """Coordinates outside the geographic range are rejected."""
    with pytest.raises(ValueError, match="invalid coordinates"):
        predict_congestion([(91.0, 0.0)], 9, WEEKDAY)
