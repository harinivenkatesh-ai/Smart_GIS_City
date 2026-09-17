"""Application services -- the ONLY module that talks to `giscore`.

    api.views  ->  api.services  ->  giscore.data.ingestion  ->  SpatialQueryEngine
                                                             ->  QuadTree / RTree
                                                             ->  Linear / 1-D baselines

WHY THIS FILE EXISTS
--------------------
`build_engine()` is O(n log n)-ish work: it builds a Quad Tree, an R-Tree and
two baselines from scratch.  Calling it inside a view would rebuild every index
on every HTTP request -- slow, wasteful, and it would also throw away POIs added
through POST /api/poi (the engine is where they live).

`EngineManager` therefore owns ONE engine for the whole process:

    * it is built once, at startup (`warm_up()` from api/apps.py);
    * every request uses that same object -- no rebuild, ever;
    * POST /api/poi calls `SpatialQueryEngine.dynamic_insert`, which updates all
      four structures in place (the frozen `dynamic_insert` decides whether the
      Quad Tree has to grow its root, which is not a rebuild);
    * a lock makes concurrent requests and inserts safe.

The counters in `info()` (`loads`, `rebuilds`, `inserts`) are the audit trail:
after any number of requests, `loads` must still be 1 and `rebuilds` must be 0.
A test asserts exactly that.

Nothing in this module imports Django, so the service layer can be used from a
script, a notebook or a different web framework.
"""

from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path
from time import perf_counter
from typing import Any, Optional

import giscore
from giscore.data.ingestion import (CURATED_DATASET_PATH, DEMO_DATASET_PATH,
                                    ChennaiDataset, build_engine,
                                    load_chennai_dataset)
from giscore.data.poi_model import (CATEGORIES, CATEGORY_KEYS, POI,
                                    SOURCE_TYPES, category_color,
                                    category_label)
from giscore.queries.spatial_query_engine import INDEX_LABELS, SpatialQueryEngine

from . import API_VERSION
from .errors import ApiError, conflict, not_found, unavailable

# --------------------------------------------------------------------------
# configuration
# --------------------------------------------------------------------------

DATASETS: dict[str, Path] = {
    "demo": DEMO_DATASET_PATH,          # curated + generated (default)
    "curated": CURATED_DATASET_PATH,    # real places only
}
DEFAULT_DATASET = "demo"

BENCHMARK_RESULTS_PATH = (
    Path(giscore.__file__).resolve().parent / "benchmarks" / "results" / "benchmarks.json"
)

USER_ID_PREFIX = "USR"

STARTED_AT = time.time()


# ======================================================================
# Engine lifecycle
# ======================================================================

class EngineManager:
    """Owns the single, shared SpatialQueryEngine for this process."""

    def __init__(self, dataset: str = DEFAULT_DATASET) -> None:
        self._lock = threading.RLock()
        self._dataset_name = dataset if dataset in DATASETS else DEFAULT_DATASET
        self._engine: Optional[SpatialQueryEngine] = None
        self._dataset: Optional[ChennaiDataset] = None
        self._by_id: dict[str, POI] = {}
        self._load_ms: float = 0.0
        self._loaded_at: float = 0.0
        self._load_count: int = 0
        self._rebuild_count: int = 0
        self._insert_count: int = 0

    # -- loading --------------------------------------------------------

    def ensure_loaded(self) -> SpatialQueryEngine:
        """Return the engine, building it on first use only (thread-safe)."""
        engine = self._engine
        if engine is not None:
            return engine
        with self._lock:
            if self._engine is None:          # second check: another thread may
                self._load_locked()           # have loaded while we waited
            return self._engine

    def _load_locked(self) -> None:
        path = DATASETS[self._dataset_name]
        start = perf_counter()
        # strict=True: a malformed dataset is a startup error, never a silent
        # half-loaded index.
        dataset = load_chennai_dataset(path, strict=True)
        engine = build_engine(dataset)
        elapsed_ms = (perf_counter() - start) * 1000.0

        self._dataset = dataset
        self._engine = engine
        # id -> POI map for GET /api/poi/{id}.  File order is preserved, so the
        # map is deterministic; later inserts extend it.
        self._by_id = {poi.poi_id: poi for poi in engine.pois}
        self._load_ms = round(elapsed_ms, 3)
        self._loaded_at = time.time()
        self._load_count += 1

    # -- properties -----------------------------------------------------

    @property
    def engine(self) -> SpatialQueryEngine:
        return self.ensure_loaded()

    @property
    def dataset(self) -> ChennaiDataset:
        self.ensure_loaded()
        return self._dataset

    @property
    def dataset_name(self) -> str:
        return self._dataset_name

    def by_id(self, poi_id: str) -> Optional[POI]:
        """Look up a POI by id, including POIs inserted at runtime."""
        self.ensure_loaded()
        return self._by_id.get(poi_id)

    def next_user_id(self) -> str:
        """Deterministic, collision-free id for a user-added POI."""
        self.ensure_loaded()
        number = sum(1 for poi in self._engine.pois if poi.user_added) + 1
        candidate = f"{USER_ID_PREFIX}{number:05d}"
        while candidate in self._by_id:         # defensive; keeps ids unique
            number += 1
            candidate = f"{USER_ID_PREFIX}{number:05d}"
        return candidate

    # -- mutation -------------------------------------------------------

    def insert(self, record: dict, *, generated_id: Optional[str] = None) -> POI:
        """Insert a validated POI into the LIVE engine (no rebuild).

        Raises:
            ApiError 409 if the id already exists.
        """
        engine = self.ensure_loaded()
        # The id may be absent: `api.validation.poi_record` leaves it empty when
        # the client did not send one, and this line assigns the generated id.
        poi_id = str(record.get("id") or generated_id or self.next_user_id())
        with self._lock:
            if poi_id in self._by_id:
                raise conflict("duplicate_poi_id",
                               f"A POI with id '{poi_id}' already exists.",
                               [poi_id])
            poi = POI(
                poi_id=poi_id,
                name=record["name"],
                category=record["category"],
                latitude=float(record["latitude"]),
                longitude=float(record["longitude"]),
                address=record.get("address", ""),
                locality=record.get("locality", ""),
                source=record.get("source", "user_api_v1"),
                source_type=record.get("source_type", "generated"),
                user_added=True,
            )
            # The frozen dynamic_insert updates Quad Tree, R-Tree, linear and
            # 1-D baselines in place.  It reports `rebuilt` only when there was
            # no tree at all, which cannot happen here.
            outcome = engine.dynamic_insert(poi)
            self._by_id[poi_id] = poi
            self._insert_count += 1
            if outcome.get("rebuilt"):
                self._rebuild_count += 1
        return poi

    # -- introspection --------------------------------------------------

    def info(self) -> dict:
        """Lifecycle facts: how the engine was built and what happened since."""
        loaded = self._engine is not None
        return {
            "dataset": self._dataset_name,
            "path": str(DATASETS[self._dataset_name]),
            "loaded": loaded,
            "load_ms": self._load_ms,
            "loaded_at_unix": round(self._loaded_at, 3) if loaded else None,
            "loads": self._load_count,          # must stay 1 for the process
            "rebuilds": self._rebuild_count,    # must stay 0
            "inserts": self._insert_count,
            "total_pois": len(self._engine.pois) if loaded else 0,
            "user_added": (sum(1 for poi in self._engine.pois if poi.user_added)
                           if loaded else 0),
        }

    # -- testing / admin ------------------------------------------------

    def reset(self, dataset: Optional[str] = None) -> None:
        """Drop the engine and build a fresh one (used by tests only)."""
        with self._lock:
            if dataset is not None:
                self._dataset_name = dataset if dataset in DATASETS else DEFAULT_DATASET
            self._engine = None
            self._dataset = None
            self._by_id = {}
            self._load_count = 0
            self._rebuild_count = 0
            self._insert_count = 0
        self.ensure_loaded()


def _initial_dataset() -> str:
    """Which dataset to load: GISCORE_DATASET env var, else "demo".

    Read from the environment (not from Django settings) so that this module
    stays framework-independent.
    """
    name = os.environ.get("GISCORE_DATASET", DEFAULT_DATASET)
    return name if name in DATASETS else DEFAULT_DATASET


# The process-wide singleton.  Created at import time, filled on first use.
engine_manager = EngineManager(_initial_dataset())


def warm_up() -> None:
    """Build the indexes at process start (called from api/apps.py `ready`)."""
    engine_manager.ensure_loaded()


# ======================================================================
# Read services
# ======================================================================

def health() -> dict:
    """Service status -- cheap, and it proves the engine is warm."""
    engine_manager.ensure_loaded()                # no-op after startup warm-up
    manager_info = engine_manager.info()
    stats = engine_manager.engine.stats()
    return {
        "status": "ok",
        "service": "smart-city-gis-api",
        "version": API_VERSION,
        "config": {
            "dataset": engine_manager.dataset_name,
            "available_datasets": sorted(DATASETS),
            "indexes": list(INDEX_LABELS),
            "categories": len(CATEGORY_KEYS),
        },
        "engine": manager_info,
        "index_sizes": {
            "quadtree": stats.get("quadtree", {}).get("size"),
            "rtree": stats.get("rtree", {}).get("size"),
            "linear": stats.get("linear", {}).get("size"),
            "oned": stats.get("oned", {}).get("size"),
        },
        "uptime_seconds": round(time.time() - STARTED_AT, 3),
    }


def dataset_summary() -> dict:
    """Everything the frontend needs to describe the loaded dataset.

    Counts are computed LIVE from the engine so that POIs added through
    POST /api/poi are reflected immediately; the file-level facts (validation
    report, projection origin) come from the Phase-2 dataset object.
    """
    engine = engine_manager.engine
    dataset = engine_manager.dataset
    pois = engine.pois

    by_category = {key: 0 for key in CATEGORY_KEYS}
    by_source_type = {key: 0 for key in SOURCE_TYPES}
    for poi in pois:
        by_category[poi.category] = by_category.get(poi.category, 0) + 1
        by_source_type[poi.source_type] = by_source_type.get(poi.source_type, 0) + 1

    file_summary = dataset.summary()
    return {
        "dataset": engine_manager.dataset_name,
        "path": str(dataset.path) if dataset.path else None,
        "total": len(pois),
        "curated": sum(1 for poi in pois if poi.source_type == "curated"),
        "generated": sum(1 for poi in pois if poi.source_type == "generated"),
        "user_added": sum(1 for poi in pois if poi.user_added),
        "by_category": by_category,
        "by_source_type": by_source_type,
        "localities": len({poi.locality for poi in pois if poi.locality}),
        "bounds": dataset.bounds(),
        "records_in_file": len(dataset.records),
        "metadata": dataset.metadata,
        "validation": dataset.report.to_dict(),
        "projection_origin": file_summary.get("projection_origin"),
        "engine": engine_manager.info(),
        "indexes": engine.stats(),
    }


def categories() -> dict:
    """The central taxonomy plus live counts (single source of truth)."""
    counts: dict[str, int] = {key: 0 for key in CATEGORY_KEYS}
    for poi in engine_manager.engine.pois:
        counts[poi.category] = counts.get(poi.category, 0) + 1
    return {
        "count": len(CATEGORY_KEYS),
        "categories": [
            {
                "key": key,
                "label": category_label(key),
                "color": category_color(key),
                "icon": CATEGORIES[key].get("icon", ""),
                "count": counts.get(key, 0),
            }
            for key in CATEGORY_KEYS
        ],
    }


def get_poi(poi_id: str) -> dict:
    """GET /api/poi/{id} -- 404 when unknown."""
    poi = engine_manager.by_id(poi_id)
    if poi is None:
        raise not_found("poi_not_found", f"No POI with id '{poi_id}'.")
    from .serializers import poi_json
    return {"poi": poi_json(poi)}


def create_poi(record: dict) -> dict:
    """POST /api/poi -- insert into the live engine and return it."""
    poi = engine_manager.insert(record)
    from .serializers import poi_json
    return {
        "inserted": True,
        "poi": poi_json(poi),
        "engine": engine_manager.info(),
    }


# ======================================================================
# Search services
# ======================================================================

def search_nearest(*, latitude: float, longitude: float, k: int,
                   category: Optional[str], index: str,
                   with_trace: bool = False) -> dict:
    from .serializers import query_json

    result = engine_manager.engine.nearest_neighbor(
        latitude, longitude, k, category=category, index=index,
        with_trace=with_trace)
    query = {
        "type": "nearest",
        "latitude": latitude,
        "longitude": longitude,
        "k": k,
        "category": category,
    }
    return query_json(result, query, include_trace=with_trace)


def search_range(*, box: dict, category: Optional[str], index: str,
                 with_trace: bool = False) -> dict:
    from .serializers import query_json

    result = engine_manager.engine.range_query(
        box["min_lat"], box["min_lon"], box["max_lat"], box["max_lon"],
        category=category, index=index, with_trace=with_trace)
    query = {"type": "range", "category": category, **box}
    return query_json(result, query, include_trace=with_trace)


def search_route(*, route: list[dict], buffer_km: float,
                 category: Optional[str], index: str) -> dict:
    from .serializers import query_json

    # The engine raises ValueError on a too-short route; validation already
    # guarantees >= 2 points, but never trust a layer boundary blindly.
    result = engine_manager.engine.route_filter(
        route, buffer_km=buffer_km, category=category, index=index)
    query = {
        "type": "route",
        "points": len(route),
        "buffer_km": buffer_km,
        "category": category,
        "route": route,
    }
    return query_json(result, query)


def search_point(*, latitude: float, longitude: float, radius_km: float,
                 category: Optional[str], index: str) -> dict:
    from .serializers import query_json

    result = engine_manager.engine.point_location(
        latitude, longitude, radius_km=radius_km, category=category, index=index)
    query = {
        "type": "point",
        "latitude": latitude,
        "longitude": longitude,
        "radius_km": radius_km,
        "category": category,
    }
    return query_json(result, query)


# ======================================================================
# Structure geometry (read-only introspection, for DSA visualisation)
# ======================================================================
#
# These functions WALK the frozen structures and serialise what is already
# there.  Nothing is rebuilt, nothing is recomputed, and no algorithm is
# touched: `QuadTreeNode` and `RTreeNode` already expose `node_id`, their
# rectangle (`boundary` / `mbr`), `parent` and `entries`.
#
# The node ids reported here are the SAME ids `QueryTrace` records in
# `visited_nodes` / `pruned_nodes`, which is what lets the frontend paint the
# cells and MBRs a query actually opened or skipped.  A test asserts that
# correspondence so it can never silently drift.

COORD_PRECISION = 3          # 1 metre in the km plane -- plenty for drawing


def _round(value: float) -> float:
    return round(float(value), COORD_PRECISION)


def quadtree_structure(max_depth: Optional[int] = None) -> dict:
    """Serialize the LIVE Quad Tree: every node's rectangle, depth and fill."""
    engine = engine_manager.engine
    quadtree = engine.quadtree
    if quadtree is None:
        raise unavailable("index_unavailable",
                          "The Quad Tree has not been built in this process.")

    nodes = []
    for node in quadtree.root.iter_nodes():
        depth = int(node.depth)
        if max_depth is not None and depth > max_depth:
            continue
        boundary = node.boundary
        nodes.append({
            "id": node.node_id,
            "parent_id": node.parent.node_id if node.parent is not None else None,
            "min_x": _round(boundary.min_x),
            "min_y": _round(boundary.min_y),
            "max_x": _round(boundary.max_x),
            "max_y": _round(boundary.max_y),
            "depth": depth,
            "points": node.point_count(),
            "leaf": bool(node.is_leaf),
            "quadrant": node.quadrant or "root",
        })

    stats = quadtree.stats()
    root = quadtree.root.boundary
    return {
        "structure": "quadtree",
        "index": "quadtree",
        "label": "Quad Tree",
        "coordinate_system": ("local Chennai planar projection, kilometres "
                              "(same x_km / y_km as every POI)"),
        "parameters": {
            "capacity": quadtree.capacity,
            "max_depth": quadtree.max_depth,
        },
        "stats": stats,
        "root": {"min_x": _round(root.min_x), "min_y": _round(root.min_y),
                 "max_x": _round(root.max_x), "max_y": _round(root.max_y)},
        "total_nodes": int(stats.get("nodes", 0)),
        "returned_nodes": len(nodes),
        "max_depth_filter": max_depth,
        "max_depth_present": max((node["depth"] for node in nodes), default=0),
        "nodes": nodes,
    }


def rtree_structure(max_level: Optional[int] = None) -> dict:
    """Serialize the LIVE R-Tree: every node's MBR, level and entries."""
    engine = engine_manager.engine
    rtree = engine.rtree
    if rtree is None:
        raise unavailable("index_unavailable",
                          "The R-Tree has not been built in this process.")

    levels: dict[int, int] = {rtree.root.node_id: 0}

    def level_of(node) -> int:
        """Distance from the root.  Derived from the real parent chain."""
        if node.node_id in levels:
            return levels[node.node_id]
        chain = []
        current = node
        while current is not None and current.node_id not in levels:
            chain.append(current)
            current = current.parent
        base = levels.get(current.node_id, 0) if current is not None else 0
        for offset, item in enumerate(reversed(chain), start=1):
            levels[item.node_id] = base + offset
        return levels[node.node_id]

    nodes = []
    for node in rtree.iter_nodes():
        level = level_of(node)
        if max_level is not None and level > max_level:
            continue
        mbr = node.mbr
        entry = {
            "id": node.node_id,
            "parent_id": node.parent.node_id if node.parent is not None else None,
            "min_x": _round(mbr.min_x),
            "min_y": _round(mbr.min_y),
            "max_x": _round(mbr.max_x),
            "max_y": _round(mbr.max_y),
            "level": level,
            "entries": len(node.entries),
            "leaf": bool(node.is_leaf),
        }
        if node.is_leaf:
            # Real data: which POIs this leaf actually holds.
            entry["poi_ids"] = [item.poi.poi_id for item in node.entries
                                if item.poi is not None]
        else:
            entry["children"] = [item.child.node_id for item in node.entries
                                 if item.child is not None]
        nodes.append(entry)

    stats = rtree.stats()
    root_mbr = rtree.root.mbr
    return {
        "structure": "rtree",
        "index": "rtree",
        "label": "R-Tree",
        "coordinate_system": ("local Chennai planar projection, kilometres "
                              "(same x_km / y_km as every POI)"),
        "parameters": {
            "max_entries": rtree.max_entries,
            "min_entries": rtree.root.min_entries,
        },
        "stats": stats,
        "root": {"min_x": _round(root_mbr.min_x), "min_y": _round(root_mbr.min_y),
                 "max_x": _round(root_mbr.max_x), "max_y": _round(root_mbr.max_y)},
        "total_nodes": int(stats.get("nodes", 0)),
        "returned_nodes": len(nodes),
        "height": rtree.height(),
        "max_level_filter": max_level,
        "nodes": nodes,
    }


def list_pois(category: Optional[str] = None,
              source_type: Optional[str] = None,
              limit: Optional[int] = None) -> dict:
    """A compact read-only view of the LIVE POI collection (for the map layer).

    Nothing is invented or duplicated: every row is serialised from a POI that
    is already inside the engine (including POIs inserted through POST /api/poi).
    Colours and labels are NOT repeated here -- the frontend gets them once from
    GET /api/categories.
    """
    pois = engine_manager.engine.pois
    selected = []
    for poi in pois:
        if category is not None and poi.category != category:
            continue
        if source_type is not None and poi.source_type != source_type:
            continue
        selected.append(poi)
        if limit is not None and len(selected) >= limit:
            break

    return {
        "total": len(pois),
        "returned": len(selected),
        "count": len(selected),
        "category": category,
        "source_type": source_type,
        "limit": limit,
        "pois": [
            {
                "id": poi.poi_id,
                "name": poi.name,
                "category": poi.category,
                "latitude": round(poi.latitude, 6),
                "longitude": round(poi.longitude, 6),
                "locality": poi.locality,
                "source": poi.source,
                "source_type": poi.source_type,
                "user_added": bool(poi.user_added),
                "x_km": _round(poi.x),
                "y_km": _round(poi.y),
            }
            for poi in selected
        ],
    }


# ======================================================================
# Benchmark summary (precomputed, never re-run)
# ======================================================================

_BENCHMARK_CACHE: Optional[dict] = None
_BENCHMARK_LOCK = threading.Lock()


def benchmark_summary() -> dict:
    """Read the precomputed benchmark tables produced by Phase 1.

    Running the benchmark suite takes minutes; an HTTP request must never do
    that.  We therefore read `giscore/benchmarks/results/benchmarks.json`
    (written by `python -m giscore.benchmarks.run_benchmarks`) and cache the
    parsed result for the lifetime of the process.
    """
    global _BENCHMARK_CACHE
    if _BENCHMARK_CACHE is not None:
        return _BENCHMARK_CACHE

    with _BENCHMARK_LOCK:
        if _BENCHMARK_CACHE is not None:
            return _BENCHMARK_CACHE
        if not BENCHMARK_RESULTS_PATH.exists():
            raise unavailable(
                "benchmark_data_unavailable",
                "No precomputed benchmark results were found at "
                f"{BENCHMARK_RESULTS_PATH}. Run "
                "`python -m giscore.benchmarks.run_benchmarks` to generate them.")
        try:
            raw = json.loads(BENCHMARK_RESULTS_PATH.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise unavailable("benchmark_data_unreadable",
                              f"Could not read the benchmark results: {exc}")

        summary = _summarise_benchmarks(raw)
        _BENCHMARK_CACHE = summary
        return summary


def _summarise_benchmarks(raw: dict) -> dict:
    """Flatten the benchmark JSON into a compact, frontend-friendly summary."""
    meta = raw.get("meta", {})
    results = raw.get("results", {})

    def knn_rows(distribution: dict) -> list[dict]:
        rows = []
        for size_key in sorted(distribution, key=lambda item: int(item)):
            block = distribution[size_key].get("knn", {})
            if not block:
                continue
            rows.append(_row(size_key, block,
                             extra=("points_examined_per_query",),
                             results_key=None))
        return rows

    def range_rows(distribution: dict) -> dict[str, list[dict]]:
        out: dict[str, list[dict]] = {}
        first = next(iter(distribution.values()), {})
        for selectivity in sorted(first.get("range", {})):
            rows = []
            for size_key in sorted(distribution, key=lambda item: int(item)):
                block = distribution[size_key].get("range", {}).get(selectivity, {})
                if not block:
                    continue
                rows.append(_row(size_key, block,
                                 extra=("results_per_query",
                                        "points_examined_per_query"),
                                 results_key="results_per_query"))
            out[selectivity] = rows
        return out

    knn = {name: knn_rows(dist) for name, dist in results.items()}
    ranges = {name: range_rows(dist) for name, dist in results.items()}

    return {
        "source": str(BENCHMARK_RESULTS_PATH.relative_to(
            Path(giscore.__file__).resolve().parent.parent)),
        "note": ("Precomputed results from Phase 1: measured with "
                 "time.perf_counter, correctness re-verified against brute "
                 "force. The API never re-runs the benchmarks."),
        "generated_at_utc": meta.get("generated_at_utc"),
        "method": {
            "python": meta.get("python"),
            "platform": meta.get("platform"),
            "timer": meta.get("timer"),
            "trials": meta.get("trials"),
            "queries_per_size": meta.get("queries_per_size"),
            "k": meta.get("k"),
            "sizes": meta.get("sizes"),
            "selectivities": meta.get("selectivities"),
            "distributions": meta.get("distributions"),
            "quadtree_capacity": meta.get("quadtree_capacity"),
            "rtree_max_entries": meta.get("rtree_max_entries"),
        },
        "knn": knn,
        "range": ranges,
        "dynamic_insert": raw.get("dynamic_insert", {}),
        "index_labels": dict(INDEX_LABELS),
    }


def _row(size_key: str, block: dict, *, extra: tuple[str, ...],
         results_key: Optional[str]) -> dict:
    """One measurement row: timings, speed-ups and work done per query."""
    row: dict[str, Any] = {"n": int(size_key)}
    for structure in ("linear", "oned", "quadtree", "rtree"):
        stats = block.get(structure, {})
        row[f"{structure}_ms"] = round(stats.get("mean_query_ms", 0.0), 4)
        row[f"{structure}_speedup"] = round(stats.get("speedup_vs_linear", 0.0), 2)
    for field in extra:
        # reported per structure (they differ -- that is the whole point)
        row[field] = {
            structure: round(block.get(structure, {}).get(field, 0.0), 2)
            for structure in ("linear", "oned", "quadtree", "rtree")
        }
    row["correctness_ok"] = block.get("correctness_ok")
    return row


def reset_benchmark_cache() -> None:
    """Drop the cached benchmark summary (tests / regeneration)."""
    global _BENCHMARK_CACHE
    with _BENCHMARK_LOCK:
        _BENCHMARK_CACHE = None
