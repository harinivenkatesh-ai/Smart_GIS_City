"""Dependency-free CORS support.

Phase 4 will run the frontend on a different origin (a Vite dev server on
:5173, for example).  Rather than adding `django-cors-headers` we implement the
~30 lines we actually need:

    * echo the origin back when it is on the allow-list,
    * answer the browser's OPTIONS pre-flight with 204.

No credentials, no wildcards by default, no secrets.
"""

from __future__ import annotations

from typing import Callable

from django.conf import settings
from django.http import HttpRequest, HttpResponse


class CorsMiddleware:
    """Add CORS headers to responses and answer pre-flight requests."""

    def __init__(self, get_response: Callable) -> None:
        self.get_response = get_response

    # -- helpers --------------------------------------------------------

    @staticmethod
    def _allowed(origin: str) -> bool:
        if not origin:
            return False
        allowed = getattr(settings, "CORS_ALLOWED_ORIGINS", [])
        if origin in allowed:
            return True
        suffixes = getattr(settings, "CORS_ALLOWED_ORIGIN_SUFFIXES", [])
        return any(origin.endswith(suffix) for suffix in suffixes)

    @staticmethod
    def _add_headers(response: HttpResponse, origin: str) -> HttpResponse:
        response["Access-Control-Allow-Origin"] = origin
        response["Vary"] = "Origin"
        response["Access-Control-Allow-Methods"] = getattr(
            settings, "CORS_ALLOWED_METHODS", "GET, POST, OPTIONS")
        response["Access-Control-Allow-Headers"] = getattr(
            settings, "CORS_ALLOWED_HEADERS", "Content-Type")
        response["Access-Control-Max-Age"] = str(getattr(settings, "CORS_MAX_AGE", 86400))
        return response

    # -- entry point ----------------------------------------------------

    def __call__(self, request: HttpRequest) -> HttpResponse:
        origin = request.META.get("HTTP_ORIGIN", "")

        if request.method == "OPTIONS" and self._allowed(origin):
            response = HttpResponse(status=204)
            return self._add_headers(response, origin)

        response = self.get_response(request)
        if self._allowed(origin):
            return self._add_headers(response, origin)
        return response
