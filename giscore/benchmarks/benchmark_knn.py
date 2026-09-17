"""
benchmark_knn.py -- measured k-nearest-neighbour performance.

Same integrity rules as benchmark_range.py (see its docstring).  The extra
points that matter for kNN:

  * The query points are shared by every structure, and k is fixed, so the
    comparison is apples to apples.
  * `points_examined` is the headline metric: it is the number of POIs the
    algorithm actually distance-tested.  For a linear scan this is always n;
    for the trees it should be a small fraction of n.  That single number
    explains WHY the trees are faster, not just that they are.
  * Correctness is re-checked on the same queries (the trees must reproduce the
    brute-force answer, modulo the documented tie rule).
"""

from __future__ import annotations

import random
import statistics
import time
from ..data.poi_model import POI
from ..queries.baseline import LinearScanIndex, OneDimensionalIndex
from ..queries.knn import knn_is_valid
from ..structures.quadtree import QuadTree
from ..structures.rtree import RTree
from ..visualization.tracer import QueryTrace


def build_query_points(pois: list[POI], count: int, seed: int = 2024,
                       inside: bool = True) -> list[tuple[float, float]]:
    """Query points spread over the dataset's bounding box (or just outside)."""
    rng = random.Random(seed)
    xs = [poi.x for poi in pois]
    ys = [poi.y for poi in pois]
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)
    if inside:
        return [(rng.uniform(min_x, max_x), rng.uniform(min_y, max_y))
                for _ in range(count)]
    pad = max(1.0, (max_x - min_x) * 0.25)
    return [(rng.uniform(min_x - pad, max_x + pad), rng.uniform(min_y - pad, max_y + pad))
            for _ in range(count)]


def measure_knn(index, points: list[tuple[float, float]], k: int,
                trials: int = 3) -> dict:
    """Time `index.knn` for every query point, `trials` times."""
    for x, y in points[:min(3, len(points))]:
        index.knn(x, y, k)

    trial_times: list[float] = []
    for _ in range(trials):
        start = time.perf_counter()
        for x, y in points:
            index.knn(x, y, k)
        trial_times.append((time.perf_counter() - start) * 1000.0)

    trace = QueryTrace()
    for x, y in points:
        index.knn(x, y, k, trace=trace)

    return {
        "mean_query_ms": statistics.mean(trial_times) / len(points),
        "min_query_ms": min(trial_times) / len(points),
        "max_query_ms": max(trial_times) / len(points),
        "total_ms": statistics.mean(trial_times),
        "nodes_visited_per_query": round(trace.nodes_visited / max(1, len(points)), 2),
        "nodes_pruned_per_query": round(trace.nodes_pruned / max(1, len(points)), 2),
        "points_examined_per_query": round(trace.points_examined / max(1, len(points)), 2),
        "trials": trials,
        "queries": len(points),
        "k": k,
    }


def run_knn_benchmark(pois: list[POI], k: int = 5, points=None, trials: int = 3,
                      query_count: int = 30, seed: int = 2024,
                      quad_capacity: int = 4, rtree_max_entries: int = 8) -> dict:
    """Build every structure and measure kNN on identical query points."""
    if points is None:
        points = build_query_points(pois, query_count, seed=seed)

    build_times: dict[str, float] = {}

    start = time.perf_counter()
    quadtree = QuadTree.from_points(pois, margin=1.0, capacity=quad_capacity,
                                    max_depth=24)
    build_times["quadtree"] = (time.perf_counter() - start) * 1000.0

    start = time.perf_counter()
    rtree = RTree(max_entries=rtree_max_entries)
    rtree.insert_many(pois)
    build_times["rtree"] = (time.perf_counter() - start) * 1000.0

    start = time.perf_counter()
    linear = LinearScanIndex(pois)
    build_times["linear"] = (time.perf_counter() - start) * 1000.0

    start = time.perf_counter()
    oned = OneDimensionalIndex(pois)
    build_times["oned"] = (time.perf_counter() - start) * 1000.0

    results = {
        "quadtree": measure_knn(quadtree, points, k, trials),
        "rtree": measure_knn(rtree, points, k, trials),
        "linear": measure_knn(linear, points, k, trials),
        "oned": measure_knn(oned, points, k, trials),
    }
    for name, result in results.items():
        result["build_ms"] = round(build_times[name], 2)

    # ---- correctness gate ---------------------------------------------
    mismatches = 0
    for x, y in points:
        if not knn_is_valid(quadtree.knn(x, y, k), pois, x, y, k):
            mismatches += 1
        if not knn_is_valid(rtree.knn(x, y, k), pois, x, y, k):
            mismatches += 1
        if not knn_is_valid(linear.knn(x, y, k), pois, x, y, k):
            mismatches += 1
        if not knn_is_valid(oned.knn(x, y, k), pois, x, y, k):
            mismatches += 1
    results["correctness_mismatches"] = mismatches
    results["correctness_ok"] = (mismatches == 0)
    return results
