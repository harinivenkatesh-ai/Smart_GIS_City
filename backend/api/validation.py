"""Request validation.

Rule of thumb for this phase: NOTHING reaches the spatial engine until it has
been checked here.  Every rejected request produces an `ApiError` with a stable
machine-readable `code`, and the view layer turns that into an HTTP status.

All functions are pure (plain dicts in, plain values out) so they can be tested
without Django.

Validated here:
    * latitude / longitude          -- numeric, finite, inside CHENNAI_BOUNDS
    * k                             -- whole number, 1 .. API_MAX_K
    * category                      -- one of the central taxonomy keys (or null)
    * index                         -- one of INDEX_CHOICES
    * bounding box                  -- four numbers, min <= max, sane span
    * route                         -- 2..N points, each {lat, lon}
    * buffer_km / radius_km         -- positive, below the configured maximum
    * malformed / empty / non-object JSON
    * missing required fields
    * POI payload for POST /api/poi (reuses the Phase-2 record validator)
"""

from __future__ import annotations

import json
import math
from typing import Any, Optional

from giscore.data.poi_model import (CATEGORIES, CATEGORY_KEYS, CHENNAI_BOUNDS,
                                    SOURCE_TYPES)
from giscore.data.validation import validate_record, ERROR
from giscore.queries.spatial_query_engine import INDEX_CHOICES

from .errors import ApiError, bad_request

MAX_NAME_LENGTH = 200
MAX_LOCALITY_LENGTH = 120
MAX_ADDRESS_LENGTH = 400
DEFAULT_SOURCE = "user_api_v1"
DEFAULT_SOURCE_TYPE = "generated"      # never claim a user POI is curated data


# ======================================================================
# JSON body
# ======================================================================

def read_json_body(request: Any) -> dict:
    """Decode the request body.  `request` only needs a `.body` attribute."""
    body = getattr(request, "body", b"") or b""
    if not body.strip():
        raise bad_request("empty_body",
                          "Request body is empty; a JSON object is required.")
    try:
        payload = json.loads(body.decode("utf-8"))
    except UnicodeDecodeError:
        raise bad_request("invalid_json", "Request body is not valid UTF-8 text.")
    except json.JSONDecodeError as exc:
        raise bad_request("invalid_json", f"Request body is not valid JSON: {exc}")
    if not isinstance(payload, dict):
        raise bad_request("invalid_json",
                          "Expected a JSON object at the top level of the request body.")
    return payload


# ======================================================================
# generic helpers
# ======================================================================

def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def get(payload: dict, name: str, *, required: bool = True,
        default: Any = None) -> Any:
    """Fetch a field, rejecting missing/None values when required."""
    if name not in payload or payload[name] is None:
        if required:
            raise bad_request("missing_field",
                              f"Required field '{name}' is missing.", [name])
        return default
    return payload[name]


def number(payload: dict, name: str, *, required: bool = True,
           default: Optional[float] = None) -> Optional[float]:
    value = get(payload, name, required=required, default=default)
    if value is None:
        return None
    if not _is_number(value):
        raise bad_request("invalid_type",
                          f"Field '{name}' must be a number, got "
                          f"{type(value).__name__}.", [name])
    value = float(value)
    if not math.isfinite(value):
        raise bad_request("invalid_value",
                          f"Field '{name}' must be a finite number (not NaN or "
                          f"infinity).", [name])
    return value


def integer(payload: dict, name: str, *, required: bool = True,
            default: Optional[int] = None, minimum: Optional[int] = None,
            maximum: Optional[int] = None) -> Optional[int]:
    value = number(payload, name, required=required, default=default)
    if value is None:
        return None
    if not float(value).is_integer():
        raise bad_request("invalid_type",
                          f"Field '{name}' must be a whole number, got {value}.",
                          [name])
    value = int(value)
    if minimum is not None and value < minimum:
        raise bad_request("out_of_range",
                          f"Field '{name}' must be >= {minimum} (got {value}).",
                          [name])
    if maximum is not None and value > maximum:
        raise bad_request("out_of_range",
                          f"Field '{name}' must be <= {maximum} (got {value}).",
                          [name])
    return value


def text(payload: dict, name: str, *, required: bool = False,
         default: str = "", max_length: int = MAX_NAME_LENGTH) -> str:
    value = get(payload, name, required=required, default=default)
    if value is None:
        return ""
    if not isinstance(value, str):
        raise bad_request("invalid_type",
                          f"Field '{name}' must be a string, got "
                          f"{type(value).__name__}.", [name])
    value = value.strip()
    if max_length and len(value) > max_length:
        raise bad_request("out_of_range",
                          f"Field '{name}' must be at most {max_length} "
                          f"characters (got {len(value)}).", [name])
    return value


# ======================================================================
# spatial values
# ======================================================================

def latitude(value: Any, field: str = "latitude") -> float:
    if not _is_number(value):
        raise bad_request("invalid_type",
                          f"Field '{field}' must be a number, got "
                          f"{type(value).__name__}.", [field])
    value = float(value)
    if not math.isfinite(value):
        raise bad_request("invalid_value", f"Field '{field}' must be finite.", [field])
    if not -90.0 <= value <= 90.0:
        raise bad_request("invalid_coordinate",
                          f"{field} must be between -90 and 90 (got {value}).",
                          [field])
    low, high = CHENNAI_BOUNDS["min_latitude"], CHENNAI_BOUNDS["max_latitude"]
    if not low <= value <= high:
        raise bad_request("outside_service_area",
                          f"{field} must be between {low} and {high} "
                          f"(the documented Chennai bounds); got {value}.",
                          [field])
    return value


def longitude(value: Any, field: str = "longitude") -> float:
    if not _is_number(value):
        raise bad_request("invalid_type",
                          f"Field '{field}' must be a number, got "
                          f"{type(value).__name__}.", [field])
    value = float(value)
    if not math.isfinite(value):
        raise bad_request("invalid_value", f"Field '{field}' must be finite.", [field])
    if not -180.0 <= value <= 180.0:
        raise bad_request("invalid_coordinate",
                          f"{field} must be between -180 and 180 (got {value}).",
                          [field])
    low, high = CHENNAI_BOUNDS["min_longitude"], CHENNAI_BOUNDS["max_longitude"]
    if not low <= value <= high:
        raise bad_request("outside_service_area",
                          f"{field} must be between {low} and {high} "
                          f"(the documented Chennai bounds); got {value}.",
                          [field])
    return value


def latlon(payload: dict, lat_name: str = "latitude",
           lon_name: str = "longitude") -> tuple[float, float]:
    """Read and validate a (latitude, longitude) pair."""
    return (latitude(get(payload, lat_name), lat_name),
            longitude(get(payload, lon_name), lon_name))


def optional_category(payload: dict, name: str = "category") -> Optional[str]:
    """None / "" / "all"  ->  no filter.  Anything else must be a real key."""
    value = payload.get(name)
    if value is None or (isinstance(value, str) and value.strip().lower() in {"", "all"}):
        return None
    if not isinstance(value, str):
        raise bad_request("invalid_type",
                          f"Field '{name}' must be a string, got "
                          f"{type(value).__name__}.", [name])
    key = value.strip().lower()
    if key not in CATEGORIES:
        raise bad_request("unknown_category",
                          f"Unknown category '{value}'. Valid categories: "
                          f"{', '.join(CATEGORY_KEYS)}.", [name])
    return key


def index_name(payload: dict, name: str = "index", default: str = "quadtree") -> str:
    value = payload.get(name, default)
    if value is None:
        return default
    key = str(value).strip().lower()
    if key not in INDEX_CHOICES:
        raise bad_request("unknown_index",
                          f"Unknown index '{value}'. Valid indexes: "
                          f"{', '.join(INDEX_CHOICES)}.", [name])
    return key


def k_value(payload: dict, name: str = "k", *, default: int, maximum: int) -> int:
    if name not in payload or payload[name] is None:
        return default
    return int(integer(payload, name, minimum=1, maximum=maximum))


def positive_km(payload: dict, name: str, *, default: float,
                maximum: float) -> float:
    if name not in payload or payload[name] is None:
        return default
    value = number(payload, name)
    if value <= 0:
        raise bad_request("out_of_range",
                          f"Field '{name}' must be greater than 0 (got {value}).",
                          [name])
    if value > maximum:
        raise bad_request("out_of_range",
                          f"Field '{name}' must be at most {maximum} km "
                          f"(got {value}).", [name])
    return float(value)


def bounding_box(payload: dict, *, max_span_deg: float) -> dict:
    """Validate a lat/lon rectangle.  Accepts min_*/max_* naming."""
    box = {}
    for key in ("min_lat", "min_lon", "max_lat", "max_lon"):
        if key not in payload or payload[key] is None:
            raise bad_request("missing_field",
                              f"Required field '{key}' is missing.", [key])
    box["min_lat"] = latitude(payload["min_lat"], "min_lat")
    box["min_lon"] = longitude(payload["min_lon"], "min_lon")
    box["max_lat"] = latitude(payload["max_lat"], "max_lat")
    box["max_lon"] = longitude(payload["max_lon"], "max_lon")

    if box["min_lat"] > box["max_lat"]:
        raise bad_request("invalid_bbox",
                          "min_lat must be less than or equal to max_lat.",
                          ["min_lat", "max_lat"])
    if box["min_lon"] > box["max_lon"]:
        raise bad_request("invalid_bbox",
                          "min_lon must be less than or equal to max_lon.",
                          ["min_lon", "max_lon"])

    span_lat = box["max_lat"] - box["min_lat"]
    span_lon = box["max_lon"] - box["min_lon"]
    if span_lat > max_span_deg or span_lon > max_span_deg:
        raise bad_request("bbox_too_large",
                          f"Bounding box is too large: each side must be at most "
                          f"{max_span_deg} degrees "
                          f"(got {span_lat:.4f} lat x {span_lon:.4f} lon).",
                          ["min_lat", "min_lon", "max_lat", "max_lon"])
    return box


def route_points(payload: dict, *, max_points: int) -> list[dict]:
    """Validate a route: a list of at least two {lat, lon} points."""
    if "route" not in payload or payload["route"] is None:
        raise bad_request("missing_field", "Required field 'route' is missing.",
                          ["route"])
    raw = payload["route"]
    if not isinstance(raw, list):
        raise bad_request("invalid_type",
                          f"Field 'route' must be a list of points, got "
                          f"{type(raw).__name__}.", ["route"])
    if len(raw) < 2:
        raise bad_request("invalid_route",
                          f"A route needs at least 2 points (got {len(raw)}).",
                          ["route"])
    if len(raw) > max_points:
        raise bad_request("invalid_route",
                          f"A route may contain at most {max_points} points "
                          f"(got {len(raw)}).", ["route"])

    points: list[dict] = []
    for position, item in enumerate(raw):
        if not isinstance(item, dict):
            raise bad_request("invalid_route",
                              f"Route point #{position} must be an object with "
                              f"'lat' and 'lon' (got {type(item).__name__}).",
                              ["route"])
        # Accept the short (lat/lon) and long (latitude/longitude) spellings.
        lat_raw = item.get("lat", item.get("latitude"))
        lon_raw = item.get("lon", item.get("longitude"))
        if lat_raw is None or lon_raw is None:
            raise bad_request("invalid_route",
                              f"Route point #{position} needs both 'lat' and 'lon'.",
                              ["route"])
        points.append({
            "lat": latitude(lat_raw, f"route[{position}].lat"),
            "lon": longitude(lon_raw, f"route[{position}].lon"),
        })
    return points


# ======================================================================
# POI payload (POST /api/poi)
# ======================================================================

def poi_record(payload: dict, generated_id: Optional[str] = None) -> dict:
    """Validate a user-submitted POI and return a clean record dict.

    Provenance is preserved and never upgraded: the default `source_type` is
    "generated", so a POI typed into a web form can never masquerade as curated
    real-world data.
    """
    name = text(payload, "name", required=True, max_length=MAX_NAME_LENGTH)
    if not name:
        raise bad_request("missing_field", "Field 'name' must not be empty.", ["name"])

    category = optional_category(payload)
    if category is None:
        raise bad_request("missing_field",
                          "Required field 'category' is missing.", ["category"])

    lat, lon = latlon(payload)

    source_type = text(payload, "source_type", default=DEFAULT_SOURCE_TYPE) \
        or DEFAULT_SOURCE_TYPE
    if source_type not in SOURCE_TYPES:
        raise bad_request("unknown_source_type",
                          f"Unknown source_type '{source_type}'. Valid values: "
                          f"{', '.join(sorted(SOURCE_TYPES))}.", ["source_type"])

    poi_id = text(payload, "id", default="") or (generated_id or "")

    record = {
        "id": poi_id,
        "name": name,
        "category": category,
        "latitude": lat,
        "longitude": lon,
        "locality": text(payload, "locality", default="",
                         max_length=MAX_LOCALITY_LENGTH),
        "address": text(payload, "address", default=""),
        "source": text(payload, "source", default=DEFAULT_SOURCE) or DEFAULT_SOURCE,
        "source_type": source_type,
    }

    # Reuse the Phase-2 dataset validator so the API and the dataset cannot
    # drift apart: identical rules for coordinates, category and provenance.
    # The id is optional here (the service generates one), so it is replaced by
    # a placeholder for the check and restored afterwards.
    problems = validate_record({**record, "id": record["id"] or "pending"}, index=0)
    errors = [message for level, message in problems if level == ERROR]
    if errors:
        raise bad_request("invalid_poi", errors[0], errors)
    return record


def query_int(payload: dict, name: str, *, default: Optional[int] = None,
              minimum: Optional[int] = None,
              maximum: Optional[int] = None) -> Optional[int]:
    """Read an integer from a GET query string (values arrive as strings)."""
    if name not in payload or payload[name] in (None, ""):
        return default
    value = payload[name]
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        raise bad_request("invalid_type",
                          f"Query parameter '{name}' must be a whole number.",
                          [name])
    if isinstance(value, str):
        try:
            value = int(value.strip())
        except ValueError:
            raise bad_request("invalid_type",
                              f"Query parameter '{name}' must be a whole "
                              f"number, got '{value}'.", [name])
    if not float(value).is_integer():
        raise bad_request("invalid_type",
                          f"Query parameter '{name}' must be a whole number, "
                          f"got {value}.", [name])
    value = int(value)
    if minimum is not None and value < minimum:
        raise bad_request("out_of_range",
                          f"Query parameter '{name}' must be >= {minimum} "
                          f"(got {value}).", [name])
    if maximum is not None and value > maximum:
        raise bad_request("out_of_range",
                          f"Query parameter '{name}' must be <= {maximum} "
                          f"(got {value}).", [name])
    return value


def query_source_type(payload: dict, name: str = "source_type") -> Optional[str]:
    """Optional provenance filter: null/"" means "no filter"."""
    value = payload.get(name)
    if value is None or (isinstance(value, str) and value.strip() == ""):
        return None
    key = str(value).strip().lower()
    if key not in SOURCE_TYPES:
        raise bad_request("unknown_source_type",
                          f"Unknown source_type '{value}'. Valid values: "
                          f"{', '.join(sorted(SOURCE_TYPES))}.", [name])
    return key


def coerce_numbers(payload: dict, *names: str) -> dict:
    """Turn numeric-looking strings into floats (for GET query parameters).

    Everything arriving in `request.GET` is a string; the validators below
    insist on real numbers, so parameters are converted here first.  Values that
    are not numeric are left untouched so that the normal validators can produce
    a proper "must be a number" error instead of a confusing one.
    """
    result = dict(payload)
    for name in names:
        value = result.get(name)
        if isinstance(value, str):
            try:
                result[name] = float(value.strip())
            except ValueError:
                pass                     # leave it: the validator will complain
    return result


def trace_flag(payload: dict, name: str = "trace") -> bool:
    value = payload.get(name, False)
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "on"}
    return bool(value)
