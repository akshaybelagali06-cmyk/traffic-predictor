# Smart Traffic Congestion Prediction System

A Flask application that predicts traffic congestion for routes and visible map
areas in Indian cities. The model is trained on a reproducible synthetic
dataset; its scores are demonstrations and should not be treated as live
traffic measurements.

## Features

- Compare OSRM route alternatives by predicted congestion and adjusted travel
  time.
- Display colored congestion segments, the three highest-scoring segments, and
  plain-language explanations of traffic factors.
- Pick locations from the map, use the browser's current location, or search
  for Indian place names.
- View predicted congestion across the visible map with the city heatmap
  toggle. This feature uses the local model and does not call routing or
  geocoding services.
- Compare predicted congestion by departure hour with a 24-hour forecast.
- Use a small, compressed scikit-learn regression model.

## Architecture

```text
                         +----------------------+
                         | Browser              |
                         | HTML / CSS / JS      |
                         | Leaflet / Chart.js   |
                         +----------+-----------+
                                    |
                                    | JSON API requests
                                    v
                         +----------------------+
                         | Flask backend        |
                         | Serves frontend and  |
                         | prediction endpoints |
                         +---+--------------+---+
                             |              |
             place lookup    |              | route lookup
              +--------------v--+        +--v----------------+
              | Nominatim       |        | OSRM public API   |
              | search/reverse  |        | route alternatives|
              +-----------------+        +-------------------+
                             Flask prediction requests
                                    |
                                    v
                         +----------------------+
                         | predict.py           |
                         | feature preparation  |
                         +----------+-----------+
                                    |
                                    v
                         +----------------------+
                         | joblib model         |
                         | Random Forest or     |
                         | Gradient Boosting    |
                         +----------+-----------+
                                    ^
                                    | train and save
                         +----------+-----------+
                         | train_model.py       |
                         +----------+-----------+
                                    ^
                                    | synthetic CSV
                         +----------+-----------+
                         | generate_data.py     |
                         +----------------------+
```

## Setup

Run these commands from the project root. The first example is for Windows
PowerShell:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r backend\requirements.txt
python backend\data\generate_data.py
python backend\ml\train_model.py
python backend\app.py
```

Open <http://127.0.0.1:5000> in a browser. Flask serves the frontend and API
from the same local server.

On macOS or Linux, activate the environment with
`source .venv/bin/activate`; the remaining commands use the same paths with
forward slashes.

### Tests

After generating the model, run:

```powershell
python -m pytest tests
```

Pytest is a test-only tool and is not included in the backend runtime
requirements. If it is not already installed in the active environment, install
it with `python -m pip install pytest`.

## Dataset and model

`backend/data/generate_data.py` creates 50,000 synthetic samples covering
weekday/weekend timing, weather, road type, distance from a configured city,
and city-centre hotspots. `backend/ml/train_model.py` uses a fixed random
80/20 train/test split, evaluates both regressors, saves the model with
compression, and writes `backend/ml/feature_importance.png`.

The following metrics were printed by the training script for the current
synthetic dataset and split:

| Model | MAE | RMSE | R² |
| --- | ---: | ---: | ---: |
| Random Forest | 0.0172 | 0.0221 | 0.9639 |
| Gradient Boosting | 0.0174 | 0.0225 | 0.9628 |

Random Forest is selected because it has the lower RMSE. These test-set results
measure fit to the generated synthetic labels, not accuracy against observed
traffic.

## API endpoints

All endpoints return JSON.

| Method | Endpoint | Purpose |
| --- | --- | --- |
| `GET` | `/api/health` | Check that the Flask server is running. |
| `GET` | `/api/reverse?lat=12.97&lon=77.59` | Reverse-geocode coordinates through Nominatim. |
| `POST` | `/api/predict-route` | Geocode or accept coordinate endpoints, fetch routes, and return congestion scores and route details. |
| `POST` | `/api/hourly-forecast` | Return average predicted congestion for hours 0–23 along supplied route points. |
| `POST` | `/api/area-heatmap` | Predict congestion on a 25×25 grid inside the supplied map bounds. |

Example route request:

```json
{
  "source": "Majestic, Bengaluru",
  "destination": "Mysuru",
  "hour": 9,
  "day_of_week": 1,
  "weather": "rain"
}
```

`source` and `destination` may instead be coordinate objects such as
`{"lat": 12.97, "lon": 77.59}`. `hour` is 0–23, `day_of_week` is 0–6
(Monday–Sunday), and `weather` is `clear`, `rain`, or `fog`.

Route `coordinates`, heat-point coordinates, and each segment's `path` use
`[latitude, longitude]` rounded to five decimal places. Segment paths follow
the full OSRM road geometry; adjacent segments with the same congestion level
are merged after smoothing scores across three sampled points.

Example area-heatmap request:

```json
{
  "bounds": {
    "south": 12.90,
    "west": 77.50,
    "north": 13.05,
    "east": 77.70
  },
  "hour": 9,
  "weather": "clear"
}
```

The area-heatmap response contains 625 `[latitude, longitude, score]` entries.
The backend uses the current weekday for those predictions. Invalid inputs and
external-service failures return JSON error messages with an appropriate HTTP
status.

## Limitations

- Training and evaluation data are synthetic. Real traffic depends on factors
  not represented by this demonstration, and model metrics do not establish
  real-world accuracy.
- Nominatim and OSRM are public services with usage policies, rate limits, and
  no availability guarantee. Use their endpoints sparingly; production
  deployments should use appropriately provisioned services.
- Route search and text/reverse geocoding require an internet connection. Model
  predictions and the city heatmap use the locally saved model.