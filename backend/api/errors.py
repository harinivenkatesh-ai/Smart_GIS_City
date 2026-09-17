"""Uniform API errors.

Every failure leaves the API in exactly this shape, so the frontend can rely on
one error format:

    HTTP 400
    {
        "error": {
            "code": "invalid_coordinate",
            "message": "latitude must be between 12.75 and 13.35 (Chennai bounds)",
            "details": ["latitude"]
        }
    }

This module is pure Python: no Django import, so it can be unit-tested without
starting a web server.
"""

from __future__ import annotations

from typing import Any, Iterable, Optional


class ApiError(Exception):
    """An error that must be reported to the client as a clean HTTP status."""

    def __init__(self,
                 status: int,
                 code: str,
                 message: str,
                 details: Optional[Iterable[Any]] = None) -> None:
        super().__init__(message)
        self.status = int(status)
        self.code = str(code)
        self.message = str(message)
        self.details = list(details) if details is not None else []

    def to_dict(self) -> dict:
        payload = {"code": self.code, "message": self.message}
        if self.details:
            payload["details"] = self.details
        return payload

    def envelope(self) -> dict:
        """The full response body."""
        return {"error": self.to_dict()}

    def __str__(self) -> str:  # pragma: no cover - debugging aid
        return f"[{self.status} {self.code}] {self.message}"


# -- common shortcuts --------------------------------------------------------

def bad_request(code: str, message: str, details: Optional[Iterable[Any]] = None) -> ApiError:
    return ApiError(400, code, message, details)


def not_found(code: str, message: str, details: Optional[Iterable[Any]] = None) -> ApiError:
    return ApiError(404, code, message, details)


def conflict(code: str, message: str, details: Optional[Iterable[Any]] = None) -> ApiError:
    return ApiError(409, code, message, details)


def unavailable(code: str, message: str, details: Optional[Iterable[Any]] = None) -> ApiError:
    return ApiError(503, code, message, details)
