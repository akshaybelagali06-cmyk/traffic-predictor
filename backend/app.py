"""Flask application for the traffic prediction system."""

from pathlib import Path

from flask import Flask, jsonify, send_from_directory


FRONTEND_DIR = Path(__file__).resolve().parent.parent / "frontend"

app = Flask(
    __name__,
    static_folder=str(FRONTEND_DIR),
    static_url_path="",
)


@app.get("/")
def serve_frontend():
    """Serve the frontend entry point."""
    return send_from_directory(FRONTEND_DIR, "index.html")


@app.get("/api/health")
def health():
    """Return a simple status response to confirm the API is available."""
    return jsonify({"status": "ok"})


if __name__ == "__main__":
    app.run(debug=True)