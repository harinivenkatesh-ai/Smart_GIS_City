"""Serializers: turn engine output into JSON-safe response dictionaries.

Two rules govern this module:

1. NO internal Python object ever leaves the API.  A POI becomes a plain dict of
   strings/numbers; a `QueryResult` becomes a plain dict; a `QueryTrace` becomes
   counts plus capped lists of string ids.
2. Nothing here invents data.  Fields are copied from the engine, never guessed.
"""

from __future__ import annotations

from typing import Any, Optional

from giscore.data.poi_model import POI, category_color, category_label
from giscore.queries.spatial_query_engine import QueryResult

# A trace can list thousands of node ids; cap them so responses stay small.
MAX_TRACE_IDS = 500
MAX_TRACE_STEPS = 200


def poi_json(source: Any) -> dict:
    """Serialise one POI (accepts a POI object or an engine result dict)."""
    if isinstance(source, POI):
        record = source.to_dict(include_xy=True)
    else:
        record = dict(source)

    category = record.get("category", "")
    data = {
        "id": record.get("id"),
        "name": record.get("name"),
        "category": category,
        "category_label": record.get("category_label") or category_label(category),
        "color": record.get("color") or category_color(category),
        "latitude": record.get("latitude"),
        "longitude": record.get("longitude"),
        "locality": record.get("locality", ""),
        "address": record.get("address", ""),
        "source": record.get("source", ""),
        "source_type": record.get("source_type", "generated"),
        "user_added": bool(record.get("user_added", False)),
        # Planar kilometres in the local Chennai projection used by the trees.
        # Handy for a canvas view that does not use a tile server.
        "x_km": record.get("x"),
        "y_km": record.get("y"),
    }
    # `distance_km` / `rank` only exist on query results, never on a bare POI.
    if "distance_km" in record:
        data["distance_km"] = record["distance_km"]
    if "rank" in record:
        data["rank"] = record["rank"]
    return data


def _pruning_ratio(visited: Optional[int], pruned: Optional[int]) -> Optional[float]:
    if visited is None or pruned is None:
        return None
    total = visited + pruned
    if total == 0:
        return None
    return round(pruned / total, 4)


def trace_json(trace: Optional[dict]) -> Optional[dict]:
    """A safe, size-capped view of a QueryTrace dictionary.

    Keeps the numbers the frontend needs for the "why is this fast?" panel and
    drops anything unbounded.
    """
    if not trace:
        return None
    visited = list(trace.get("visited_nodes", []))[:MAX_TRACE_IDS]
    pruned = list(trace.get("pruned_nodes", []))[:MAX_TRACE_IDS]
    results = list(trace.get("result_ids", []))[:MAX_TRACE_IDS]
    steps = list(trace.get("steps", []))[:MAX_TRACE_STEPS]
    raw_visited = int(trace.get("nodes_visited", 0))
    raw_pruned = int(trace.get("nodes_pruned", 0))
    raw_results = len(trace.get("result_ids", []))
    return {
        "algorithm": trace.get("algorithm", ""),
        "query": trace.get("query", ""),
        "nodes_visited": raw_visited,
        "nodes_pruned": raw_pruned,
        "points_examined": int(trace.get("points_examined", 0)),
        "result_count": raw_results,
        "pruning_ratio": _pruning_ratio(raw_visited, raw_pruned),
        "visited_nodes": visited,
        "pruned_nodes": pruned,
        "result_ids": results,
        "steps": steps,
        "truncated": (raw_visited > MAX_TRACE_IDS or raw_pruned > MAX_TRACE_IDS
                      or raw_results > MAX_TRACE_IDS),
    }


def query_json(result: QueryResult, query: dict, *,
               include_trace: bool = False) -> dict:
    """Serialise a QueryResult into the standard search response."""
    payload = {
        "query": query,
        "query_type": result.query_type,
        "index": result.index,
        "index_label": result.index_label,
        "count": result.count,
        "total_points": result.total_points,
        "elapsed_ms": round(result.elapsed_ms, 4),
        "nodes_visited": result.nodes_visited,
        "nodes_pruned": result.nodes_pruned,
        "points_examined": result.points_examined,
        "candidates_examined": result.candidates_examined,
        "pruning_ratio": _pruning_ratio(result.nodes_visited, result.nodes_pruned),
        "results": [poi_json(item) for item in result.items],
        "explanation": list(result.explanation),
    }
    if include_trace:
        payload["trace"] = trace_json(result.trace)
    if result.extra:
        payload["extra"] = result.extra
    return payload
