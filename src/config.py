"""Settings, all overridable with environment variables."""

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WEB_DIR = Path(__file__).resolve().parent / "web"
MEDIA_DIR = Path(os.environ.get("F1_MEDIA_PATH", ROOT / "media"))
DB_PATH = Path(os.environ.get("F1_DB_PATH", ROOT / "data" / "app.db"))

API_BASE = os.environ.get("F1_API_BASE", "https://api.jolpi.ca/ergast/f1")
FIRST_SEASON = int(os.environ.get("F1_FIRST_SEASON", "2021"))

# Set to 0 to skip practice, lap and telemetry data from OpenF1.
LAP_DATA = os.environ.get("F1_LAP_DATA", "1") == "1"

HOST = os.environ.get("F1_HOST", "127.0.0.1")
PORT = int(os.environ.get("F1_PORT", "8000"))

# Set to 1 when the app is served over HTTPS (required for a public deployment).
SECURE_COOKIES = os.environ.get("F1_SECURE_COOKIES", "0") == "1"
SESSION_DAYS = 30
