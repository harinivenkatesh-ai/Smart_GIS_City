"""App configuration.

`ready()` warms up the engine ONCE, at process start: the indexes are built a
single time and then reused by every request (see api/services.py).
"""

from __future__ import annotations

from django.apps import AppConfig


class ApiConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "api"
    label = "api"
    verbose_name = "Smart City GIS API"

    def ready(self) -> None:
        # Import here (not at module level) so the Django app registry is ready.
        from . import services

        services.warm_up()
