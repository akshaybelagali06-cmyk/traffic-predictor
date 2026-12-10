# Project: Smart Traffic Congestion Prediction System
Mini project. Keep code simple, well-commented, beginner-readable.

- Backend: Python Flask in /backend. Flask also serves /frontend as static files.
- Frontend: plain HTML/CSS/JS only (no frameworks, no npm). Leaflet, leaflet.heat and Chart.js via CDN.
- ML: scikit-learn model trained on a synthetic traffic dataset. Saved with joblib.
- External APIs (no keys): Nominatim for geocoding, OSRM for routing.
- Congestion is a score from 0.0 (free flow) to 1.0 (jam). Levels: Low <0.35, Medium 0.35-0.65, High >0.65.
- Use type hints, docstrings, and error handling. Return JSON from all API endpoints.
- Do not add new dependencies without asking.