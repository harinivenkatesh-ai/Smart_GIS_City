"""Settings for the Smart City GIS backend (Phase 3A).

Deliberately minimal, because this service is stateless:

    * NO database     -- the indexes live in memory, built from a JSON file.
    * NO auth         -- not part of this phase.
    * NO third-party apps -- hand-written serializers instead of DRF.

Nothing here is a secret.  `SECRET_KEY` comes from the environment; when it is
absent a random per-process key is generated (safe here because the service
keeps no sessions and stores nothing).
"""

from __future__ import annotations

import os
import secrets
import sys
from pathlib import Path

# backend/                <- BASE_DIR
# smartcity_gis/          <- REPO_ROOT (contains the `giscore` package)
BASE_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = BASE_DIR.parent

# The DSA core is imported as a normal top-level package; it is NOT a Django app.
for candidate in (str(REPO_ROOT), str(BASE_DIR)):
    if candidate not in sys.path:
        sys.path.insert(0, candidate)


def _env_flag(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() not in {"0", "false", "no", ""}


def _env_list(name: str, default: str) -> list[str]:
    return [item.strip() for item in os.environ.get(name, default).split(",") if item.strip()]


SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY") or secrets.token_urlsafe(50)

# Debug is ON for local development (this is a course project, not a
# deployment).  Set GISCORE_DEBUG=0 to turn it off.
DEBUG = _env_flag("GISCORE_DEBUG", True)

# Hosts that may talk to the API.  ".e2b.app" is the sandbox preview domain.
ALLOWED_HOSTS = _env_list("DJANGO_ALLOWED_HOSTS",
                          "localhost,127.0.0.1,0.0.0.0,[::1],.e2b.app")

INSTALLED_APPS = [
    "django.contrib.staticfiles",      # for Phase 4 (serving the frontend)
    "api",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "api.middleware.CorsMiddleware",   # dependency-free CORS (no django-cors-headers)
    "django.middleware.common.CommonMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = []          # this backend renders no HTML; the frontend is separate

WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

# No database: every read is answered from the in-memory spatial indexes.
DATABASES: dict = {}

LANGUAGE_CODE = "en-us"
TIME_ZONE = "Asia/Kolkata"
USE_I18N = False
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# ---------------------------------------------------------------------------
# CORS -- preparation for the separate frontend application (Phase 4).
# ---------------------------------------------------------------------------
# Exact origins allowed to call the API from a browser.
CORS_ALLOWED_ORIGINS = _env_list(
    "CORS_ALLOWED_ORIGINS",
    "http://localhost:3000,http://127.0.0.1:3000,"
    "http://localhost:5173,http://127.0.0.1:5173,"
    "http://localhost:8000,http://127.0.0.1:8000",
)
# Origin suffixes allowed (sandbox preview domains), matched with endswith().
CORS_ALLOWED_ORIGIN_SUFFIXES = _env_list("CORS_ALLOWED_ORIGIN_SUFFIXES", ".e2b.app")
CORS_ALLOWED_METHODS = "GET, POST, OPTIONS"
CORS_ALLOWED_HEADERS = "Content-Type, Accept"
CORS_MAX_AGE = 86400

# ---------------------------------------------------------------------------
# Application settings
# ---------------------------------------------------------------------------
# Which validated dataset the engine is built from: "demo" (curated + generated)
# or "curated" (real places only).
GISCORE_DATASET = os.environ.get("GISCORE_DATASET", "demo")

# Safety limits enforced by api/validation.py.
API_MAX_K = 100
API_DEFAULT_K = 5
API_MAX_ROUTE_POINTS = 50
API_MAX_SPAN_DEG = 1.0          # ~111 km: keeps a range query city-sized
API_MAX_BUFFER_KM = 25.0
API_MAX_RADIUS_KM = 25.0

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["console"], "level": "INFO"},
}
