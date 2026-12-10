"""Shared configuration constants for the backend."""

from pathlib import Path


DEFAULT_MAP_CENTER = (12.9716, 77.5946)
MODEL_PATH = Path(__file__).resolve().parent / "ml" / "traffic_model.joblib"
NOMINATIM_URL = "https://nominatim.openstreetmap.org"
OSRM_URL = "https://router.project-osrm.org"