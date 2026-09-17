#!/usr/bin/env python3
"""Django management entry point for the Smart City GIS backend.

The backend lives in `backend/`, the DSA core lives in the repository root as
the `giscore` package.  This file puts the repository root on `sys.path` so that
`import giscore` works from inside the Django project -- that is the ONLY link
between the two halves, and it points in the safe direction:

    Django/API  ->  giscore        (allowed)
    giscore     ->  Django         (forbidden, never happens)

Usage:
    python manage.py runserver 0.0.0.0:8000 --noreload
    python manage.py test api -v 2
    python manage.py check
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent      # .../smartcity_gis
BACKEND_DIR = Path(__file__).resolve().parent           # .../smartcity_gis/backend

for candidate in (str(REPO_ROOT), str(BACKEND_DIR)):
    if candidate not in sys.path:
        sys.path.insert(0, candidate)


def main() -> None:
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
    from django.core.management import execute_from_command_line
    execute_from_command_line(sys.argv)


if __name__ == "__main__":
    main()
