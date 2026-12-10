"""Train and compare traffic congestion regression models."""

import struct
import sys
import zlib
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import GradientBoostingRegressor, RandomForestRegressor
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.model_selection import train_test_split


BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from config import MODEL_PATH


DATA_PATH = BACKEND_DIR / "data" / "traffic.csv"
FEATURE_IMPORTANCE_PATH = Path(__file__).resolve().parent / "feature_importance.png"
RANDOM_SEED = 42

_FONT_3X5 = {
    " ": ("000", "000", "000", "000", "000"),
    "-": ("000", "000", "111", "000", "000"),
    ".": ("000", "000", "000", "000", "010"),
    "_": ("000", "000", "000", "000", "111"),
    "0": ("111", "101", "101", "101", "111"),
    "1": ("010", "110", "010", "010", "111"),
    "2": ("110", "001", "010", "100", "111"),
    "3": ("110", "001", "010", "001", "110"),
    "4": ("101", "101", "111", "001", "001"),
    "5": ("111", "100", "110", "001", "110"),
    "6": ("011", "100", "111", "101", "111"),
    "7": ("111", "001", "010", "010", "010"),
    "8": ("111", "101", "111", "101", "111"),
    "9": ("111", "101", "111", "001", "110"),
    "A": ("010", "101", "111", "101", "101"),
    "B": ("110", "101", "110", "101", "110"),
    "C": ("011", "100", "100", "100", "011"),
    "D": ("110", "101", "101", "101", "110"),
    "E": ("111", "100", "110", "100", "111"),
    "F": ("111", "100", "110", "100", "100"),
    "G": ("011", "100", "101", "101", "011"),
    "H": ("101", "101", "111", "101", "101"),
    "I": ("111", "010", "010", "010", "111"),
    "J": ("001", "001", "001", "101", "010"),
    "K": ("101", "101", "110", "101", "101"),
    "L": ("100", "100", "100", "100", "111"),
    "M": ("101", "111", "111", "101", "101"),
    "N": ("101", "111", "111", "111", "101"),
    "O": ("010", "101", "101", "101", "010"),
    "P": ("110", "101", "110", "100", "100"),
    "Q": ("010", "101", "101", "111", "011"),
    "R": ("110", "101", "110", "101", "101"),
    "S": ("011", "100", "010", "001", "110"),
    "T": ("111", "010", "010", "010", "010"),
    "U": ("101", "101", "101", "101", "111"),
    "V": ("101", "101", "101", "101", "010"),
    "W": ("101", "101", "111", "111", "101"),
    "X": ("101", "101", "010", "101", "101"),
    "Y": ("101", "101", "010", "010", "010"),
    "Z": ("111", "001", "010", "100", "111"),
}


def _draw_rectangle(
    pixels: bytearray,
    canvas_width: int,
    canvas_height: int,
    x: int,
    y: int,
    width: int,
    height: int,
    color: tuple[int, int, int],
) -> None:
    """Draw a solid rectangle into an RGB pixel buffer."""
    for row in range(max(y, 0), min(y + height, canvas_height)):
        left = max(x, 0)
        right = min(x + width, canvas_width)
        if left < right:
            start = (row * canvas_width + left) * 3
            pixels[start : start + (right - left) * 3] = bytes(color) * (right - left)


def _draw_text(
    pixels: bytearray,
    canvas_width: int,
    canvas_height: int,
    x: int,
    y: int,
    text: str,
    color: tuple[int, int, int],
) -> None:
    """Draw uppercase text using a compact built-in 3-by-5 pixel font."""
    scale = 2
    cursor_x = x
    for character in text.upper():
        glyph = _FONT_3X5.get(character, _FONT_3X5[" "])
        for glyph_y, glyph_row in enumerate(glyph):
            for glyph_x, pixel in enumerate(glyph_row):
                if pixel == "1":
                    _draw_rectangle(
                        pixels,
                        canvas_width,
                        canvas_height,
                        cursor_x + glyph_x * scale,
                        y + glyph_y * scale,
                        scale,
                        scale,
                        color,
                    )
        cursor_x += 8


def _png_chunk(chunk_type: bytes, data: bytes) -> bytes:
    """Encode one length-prefixed PNG chunk with its CRC."""
    content = chunk_type + data
    return (
        struct.pack(">I", len(data))
        + content
        + struct.pack(">I", zlib.crc32(content) & 0xFFFFFFFF)
    )


def save_feature_importance_chart(
    feature_columns: list[str],
    importances: np.ndarray,
    model_name: str,
    output_path: Path,
) -> None:
    """Write a labeled horizontal feature-importance bar chart as a PNG."""
    ranked_features = sorted(
        zip(feature_columns, importances),
        key=lambda item: item[1],
        reverse=True,
    )
    max_importance = float(max(importances))
    if max_importance <= 0:
        raise ValueError("The selected model has no feature importances to plot.")

    canvas_width = 1100
    row_height = 30
    chart_top = 54
    chart_left = 250
    chart_right = 1040
    chart_width = chart_right - chart_left
    axis_y = chart_top + len(ranked_features) * row_height
    canvas_height = axis_y + 44
    pixels = bytearray(b"\xff" * (canvas_width * canvas_height * 3))

    _draw_text(
        pixels,
        canvas_width,
        canvas_height,
        20,
        18,
        f"FEATURE IMPORTANCE - {model_name}",
        (25, 45, 70),
    )

    for tick in range(5):
        fraction = tick / 4
        x = chart_left + int(chart_width * fraction)
        _draw_rectangle(
            pixels, canvas_width, canvas_height, x, chart_top, 1, axis_y - chart_top, (220, 225, 230)
        )
        tick_label = f"{max_importance * fraction:.2f}"
        _draw_text(
            pixels,
            canvas_width,
            canvas_height,
            x - 12,
            axis_y + 10,
            tick_label,
            (60, 65, 70),
        )

    for index, (feature, importance) in enumerate(ranked_features):
        y = chart_top + index * row_height
        _draw_text(
            pixels,
            canvas_width,
            canvas_height,
            16,
            y + 9,
            feature,
            (35, 40, 45),
        )
        bar_width = int(chart_width * float(importance) / max_importance)
        _draw_rectangle(
            pixels,
            canvas_width,
            canvas_height,
            chart_left,
            y + 5,
            bar_width,
            18,
            (45, 125, 190),
        )

    raw_image = b"".join(
        b"\x00" + pixels[row * canvas_width * 3 : (row + 1) * canvas_width * 3]
        for row in range(canvas_height)
    )
    png_data = (
        b"\x89PNG\r\n\x1a\n"
        + _png_chunk(
            b"IHDR",
            struct.pack(">2I5B", canvas_width, canvas_height, 8, 2, 0, 0, 0),
        )
        + _png_chunk(b"IDAT", zlib.compress(raw_image))
        + _png_chunk(b"IEND", b"")
    )
    output_path.write_bytes(png_data)


def main() -> None:
    """Train both regressors, report metrics, and save the best model."""
    traffic_data = pd.read_csv(DATA_PATH)
    features = traffic_data.drop(columns=["congestion"])
    hour_radians = 2 * np.pi * features["hour"] / 24
    features["hour_sin"] = np.sin(hour_radians)
    features["hour_cos"] = np.cos(hour_radians)
    features = pd.get_dummies(
        features,
        columns=["weather", "road_type"],
        dtype=int,
    )
    feature_columns = list(features.columns)
    target = traffic_data["congestion"]

    x_train, x_test, y_train, y_test = train_test_split(
        features,
        target,
        test_size=0.2,
        random_state=RANDOM_SEED,
    )
    models = {
        "Random Forest": RandomForestRegressor(
            n_estimators=100,
            max_depth=12,
            min_samples_leaf=5,
            random_state=RANDOM_SEED,
            n_jobs=-1,
        ),
        "Gradient Boosting": GradientBoostingRegressor(
            n_estimators=150,
            max_depth=4,
            random_state=RANDOM_SEED,
        ),
    }

    results: dict[str, dict[str, float]] = {}
    for model_name, model in models.items():
        model.fit(x_train, y_train)
        predictions = model.predict(x_test)
        results[model_name] = {
            "MAE": float(mean_absolute_error(y_test, predictions)),
            "RMSE": float(np.sqrt(mean_squared_error(y_test, predictions))),
            "R2": float(r2_score(y_test, predictions)),
        }
        metrics = results[model_name]
        print(
            f"{model_name}: MAE={metrics['MAE']:.4f}, "
            f"RMSE={metrics['RMSE']:.4f}, R2={metrics['R2']:.4f}"
        )

    best_model_name = min(results, key=lambda name: results[name]["RMSE"])
    best_model = models[best_model_name]
    MODEL_PATH.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(best_model, MODEL_PATH, compress=3)
    save_feature_importance_chart(
        feature_columns,
        best_model.feature_importances_,
        best_model_name,
        FEATURE_IMPORTANCE_PATH,
    )
    print(f"Selected {best_model_name} by lowest RMSE.")
    model_size_mb = MODEL_PATH.stat().st_size / (1024 * 1024)
    print(f"Saved model and feature names to {MODEL_PATH}")
    print(f"Model file size: {model_size_mb:.2f} MB")
    print(f"Saved feature importance chart to {FEATURE_IMPORTANCE_PATH}")


if __name__ == "__main__":
    main()