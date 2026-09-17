"""Root URL configuration.

Everything is mounted under /api/ by the `api` app; the root URL returns a
small machine-readable index so the backend is easy to explore by hand.
"""

from __future__ import annotations

from django.urls import include, path

urlpatterns = [
    path("", include("api.urls")),
]
