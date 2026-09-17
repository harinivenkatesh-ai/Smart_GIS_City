"""HTTP views -- thin adapters, nothing else.

Each view does exactly three things:

    1. read and validate the request (api/validation.py),
    2. call one service function (api/services.py),
    3. wrap the result in a JSON response.

There is no query logic and no `giscore` import in this file on purpose: the
service layer is the only place that knows about the spatial engine, so the API
can be tested, reused or swapped without touching the DSA core.
"""

from __future__ import annotations

import logging
from functools import wraps
from typing import Any, Callable

from django.conf import settings
from django.http import HttpRequest, JsonResponse
from django.views.decorators.http import require_GET, require_POST

from . import API_VERSION, services
from .errors import ApiError
from .validation import (bounding_box, coerce_numbers, index_name, k_value,
                         latlon, optional_category, poi_record,
                         positive_km, query_int, query_source_type,
                         read_json_body, route_points, trace_flag)

logger = logging.getLogger(__name__)

DEFAULT_K = int(getattr(settings, "API_DEFAULT_K", 5))
MAX_K = int(getattr(settings, "API_MAX_K", 100))
MAX_ROUTE_POINTS = int(getattr(settings, "API_MAX_ROUTE_POINTS", 50))
MAX_SPAN_DEG = float(getattr(settings, "API_MAX_SPAN_DEG", 1.0))
MAX_BUFFER_KM = float(getattr(settings, "API_MAX_BUFFER_KM", 25.0))
MAX_RADIUS_KM = float(getattr(settings, "API_MAX_RADIUS_KM", 25.0))


# ======================================================================
# helpers
# ======================================================================

def _json(payload: dict, status: int = 200) -> JsonResponse:
    pretty = {"indent": 2} if getattr(settings, "DEBUG", False) else None
    return JsonResponse(payload, status=status, json_dumps_params=pretty)


def api_view(func: Callable) -> Callable:
    """Convert ApiError into a clean HTTP error, and never leak a traceback."""

    @wraps(func)
    def wrapper(request: HttpRequest, *args, **kwargs) -> JsonResponse:
        try:
            return func(request, *args, **kwargs)
        except ApiError as exc:
            return _json(exc.envelope(), status=exc.status)
        except ValueError as exc:
            # Engine-level complaints (e.g. a route with too few points).
            return _json({"error": {"code": "invalid_request",
                                    "message": str(exc)}}, status=400)
        except Exception:  # pragma: no cover - defensive
            logger.exception("Unhandled error in %s", func.__name__)
            return _json({"error": {"code": "internal_error",
                                    "message": "Unexpected server error."}},
                         status=500)

    return wrapper


# ======================================================================
# meta endpoints
# ======================================================================

@require_GET
@api_view
def service_index(request: HttpRequest) -> JsonResponse:
    """A machine-readable index so the API is easy to explore."""
    return _json({
        "service": "smart-city-gis-api",
        "version": API_VERSION,
        "docs": "docs/BACKEND_API.md",
        "endpoints": {
            "GET  /api/health": "service + engine status",
            "GET  /api/dataset": "loaded dataset summary (counts, bounds, validation)",
            "GET  /api/categories": "category taxonomy with live counts",
            "POST /api/search/nearest": "k nearest POIs (lat, lon, k, category, index)",
            "POST /api/search/range": "POIs in a bounding box (min/max lat-lon)",
            "POST /api/search/route": "POIs near a route (route, buffer_km)",
            "POST /api/search/point": "POIs at/near a point (radius_km)",
            "GET  /api/poi/<id>": "one POI by id",
            "POST /api/poi": "insert a POI into the live engine",
            "GET  /api/benchmark/summary": "precomputed Phase-1 benchmark tables",
            "GET  /api/query/trace": "one traced query (knn or range)",
        },
    })


@require_GET
@api_view
def health(request: HttpRequest) -> JsonResponse:
    return _json(services.health())


@require_GET
@api_view
def dataset_summary(request: HttpRequest) -> JsonResponse:
    return _json(services.dataset_summary())


@require_GET
@api_view
def categories(request: HttpRequest) -> JsonResponse:
    return _json(services.categories())


# ======================================================================
# search endpoints
# ======================================================================

@require_POST
@api_view
def search_nearest(request: HttpRequest) -> JsonResponse:
    payload = read_json_body(request)
    latitude, longitude = latlon(payload)
    k = k_value(payload, default=DEFAULT_K, maximum=MAX_K)
    category = optional_category(payload)
    index = index_name(payload)
    with_trace = trace_flag(payload)
    return _json(services.search_nearest(latitude=latitude, longitude=longitude,
                                         k=k, category=category, index=index,
                                         with_trace=with_trace))


@require_POST
@api_view
def search_range(request: HttpRequest) -> JsonResponse:
    payload = read_json_body(request)
    box = bounding_box(payload, max_span_deg=MAX_SPAN_DEG)
    category = optional_category(payload)
    index = index_name(payload)
    with_trace = trace_flag(payload)
    return _json(services.search_range(box=box, category=category, index=index,
                                       with_trace=with_trace))


@require_POST
@api_view
def search_route(request: HttpRequest) -> JsonResponse:
    payload = read_json_body(request)
    route = route_points(payload, max_points=MAX_ROUTE_POINTS)
    buffer_km = positive_km(payload, "buffer_km", default=1.0,
                            maximum=MAX_BUFFER_KM)
    category = optional_category(payload)
    index = index_name(payload)
    return _json(services.search_route(route=route, buffer_km=buffer_km,
                                       category=category, index=index))


@require_POST
@api_view
def search_point(request: HttpRequest) -> JsonResponse:
    payload = read_json_body(request)
    latitude, longitude = latlon(payload)
    radius_km = positive_km(payload, "radius_km", default=0.3,
                            maximum=MAX_RADIUS_KM)
    category = optional_category(payload)
    index = index_name(payload)
    return _json(services.search_point(latitude=latitude, longitude=longitude,
                                       radius_km=radius_km, category=category,
                                       index=index))


# ======================================================================
# POI endpoints
# ======================================================================

@require_POST
@api_view
def create_poi(request: HttpRequest) -> JsonResponse:
    payload = read_json_body(request)
    # The id is generated inside the service (it depends on the live count), so
    # validation is told to accept a missing id.
    record = poi_record(payload)
    return _json(services.create_poi(record), status=201)


@require_GET
@api_view
def poi_detail(request: HttpRequest, poi_id: str) -> JsonResponse:
    return _json(services.get_poi(poi_id))


# ======================================================================
# optional endpoints
# ======================================================================

# ======================================================================
# structure geometry + POI layer (read-only, for DSA visualisation)
# ======================================================================

@require_GET
@api_view
def structure_quadtree(request: HttpRequest) -> JsonResponse:
    """GET /api/structure/quadtree?max_depth=6

    The REAL Quad Tree: every node's rectangle, depth, fill and parent, in the
    same x_km/y_km plane as the POIs.  Node ids match the ids reported by
    QueryTrace, so a query's visited/pruned cells can be highlighted exactly.
    """
    max_depth = query_int(request.GET, "max_depth", minimum=0, maximum=20)
    return _json(services.quadtree_structure(max_depth=max_depth))


@require_GET
@api_view
def structure_rtree(request: HttpRequest) -> JsonResponse:
    """GET /api/structure/rtree?max_level=2

    The REAL R-Tree: every node's MBR, level, entry count and (for leaves) the
    POI ids it holds.  Same id space as QueryTrace.
    """
    max_level = query_int(request.GET, "max_level", minimum=0, maximum=20)
    return _json(services.rtree_structure(max_level=max_level))


@require_GET
@api_view
def poi_list(request: HttpRequest) -> JsonResponse:
    """GET /api/pois?category=hospital&source_type=curated&limit=500

    A compact listing of the LIVE POI collection for the map layer.  Colours
    and labels come from GET /api/categories; nothing is invented here.
    """
    params = request.GET
    category = optional_category(params)
    source_type = query_source_type(params)
    limit = query_int(params, "limit", minimum=1, maximum=5000)
    return _json(services.list_pois(category=category, source_type=source_type,
                                    limit=limit))


@require_GET
@api_view
def benchmark_summary(request: HttpRequest) -> JsonResponse:
    """Precomputed benchmark tables -- the suite is NEVER run per request."""
    return _json(services.benchmark_summary())


@require_GET
@api_view
def query_trace(request: HttpRequest) -> JsonResponse:
    """One traced query, e.g. /api/query/trace?lat=13.08&lon=80.27&k=5&index=rtree

    Query parameters: lat, lon, k, category, index, radius_km, type=knn|range.
    Returns counts + capped id lists -- never Python objects.
    """
    params = request.GET.dict()
    normalised = coerce_numbers(
        {
            "latitude": params.get("lat", params.get("latitude")),
            "longitude": params.get("lon", params.get("longitude")),
            "k": params.get("k"),
            "category": params.get("category"),
            "index": params.get("index", "quadtree"),
            "radius_km": params.get("radius_km"),
        },
        "latitude", "longitude", "k", "radius_km")
    query_type = (params.get("type") or "knn").strip().lower()

    if query_type == "range":
        radius_km = positive_km(normalised, "radius_km", default=2.0,
                                maximum=MAX_RADIUS_KM)
        latitude, longitude = latlon(normalised)
        # A traced range query centred on the point, expressed in degrees.
        span = radius_km / 111.0
        box = {
            "min_lat": latitude - span, "max_lat": latitude + span,
            "min_lon": longitude - span, "max_lon": longitude + span,
        }
        # clamp to the service bounds (validation is applied after clamping)
        from giscore.data.poi_model import CHENNAI_BOUNDS
        box["min_lat"] = max(box["min_lat"], CHENNAI_BOUNDS["min_latitude"])
        box["max_lat"] = min(box["max_lat"], CHENNAI_BOUNDS["max_latitude"])
        box["min_lon"] = max(box["min_lon"], CHENNAI_BOUNDS["min_longitude"])
        box["max_lon"] = min(box["max_lon"], CHENNAI_BOUNDS["max_longitude"])
        payload = services.search_range(
            box=box,
            category=optional_category(normalised),
            index=index_name(normalised),
            with_trace=True)
        return _json(payload)

    if query_type != "knn":
        raise ApiError(400, "unknown_trace_type",
                       f"Unknown trace type '{query_type}'. Use 'knn' or 'range'.")

    latitude, longitude = latlon(normalised)
    payload = services.search_nearest(
        latitude=latitude,
        longitude=longitude,
        k=k_value(normalised, default=DEFAULT_K, maximum=MAX_K),
        category=optional_category(normalised),
        index=index_name(normalised),
        with_trace=True)
    return _json(payload)
