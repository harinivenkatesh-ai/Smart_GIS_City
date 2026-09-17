"""
benchmark_range.py -- measured range-query performance.

BENCHMARK INTEGRITY RULES (these are the project's promises):
  1. Every number comes from real execution with time.perf_counter(); nothing
     is estimated, extrapolated or hand-written.
  2. All structures answer the SAME query set, in the same order, over the
     SAME list of POIs, using the SAME distance model (planar km) and the same
     category-filter rule.  Otherwise the comparison would be meaningless.
  3. A short warm-up runs before timing so that one-off costs (imports, branch
     prediction, memory allocation) do not distort the first structure.
  4. Timing is averaged over several trials; the spread is reported too.
  5. Node/point counters are collected in a SEPARATE traced pass, so the
     instrumentation never inflates the reported times.
  6. Dataset generation is never included in the timings.

Run:  python -m giscore.benchmarks.run_benchmarks
"""

from __future__ import annotations

import random
import statistics
import time
from ..data.poi_model import POI
from ..queries.baseline import LinearScanIndex, OneDimensionalIndex
from ..structures.quadtree import QuadTree
from ..structures.rtree import RTree
from ..visualization.tracer import QueryTrace


# ======================================================================
# Query generation
# ======================================================================

def build_query_windows(pois: list[POI], count: int, seed: int = 2024,
                        selectivity: float = 0.05) -> list[tuple[float, float, float, float]]:
    """Random rectangles whose area is `selectivity` of the dataset's extent.

    Why fix the selectivity?  A range query that returns 90% of the data will
    make every structure look equally slow (the answer dominates the cost),
    while a query returning 0.001% makes everything look fast.  Pinning the
    selectivity keeps the comparison honest and reproducible.
    """
    rng = random.Random(seed)
    xs = [poi.x for poi in pois]
    ys = [poi.y for poi in pois]
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)
    width = (max_x - min_x) * (selectivity ** 0.5)
    height = (max_y - min_y) * (selectivity ** 0.5)
    windows = []
    for _ in range(count):
        cx = rng.uniform(min_x, max_x)
        cy = rng.uniform(min_y, max_y)
        windows.append((cx - width / 2, cy - height / 2,
                        cx + width / 2, cy + height / 2))
    return windows


# ======================================================================
# One structure, measured
# ======================================================================

def measure_range(index, windows: list[tuple[float, float, float, float]],
                  trials: int = 3) -> dict:
    """Time `index.range_query` over every window, `trials` times.

    Returns mean/per-query milliseconds plus the counters from one traced pass.
    """
    # ---- warm-up (not timed) -----------------------------------------
    for window in windows[:min(3, len(windows))]:
        index.range_query(*window)

    # ---- timed runs ---------------------------------------------------
    trial_times: list[float] = []
    total_results = 0
    for _ in range(trials):
        start = time.perf_counter()
        count = 0
        for window in windows:
            count += len(index.range_query(*window))
        elapsed = time.perf_counter() - start
        trial_times.append(elapsed * 1000.0)          # milliseconds
        total_results = count

    # ---- counters (separate traced pass, not timed) -------------------
    trace = QueryTrace()
    for window in windows:
        index.range_query(*window, trace=trace)
    per_query_visited = trace.nodes_visited / max(1, len(windows))
    per_query_pruned = trace.nodes_pruned / max(1, len(windows))
    per_query_examined = trace.points_examined / max(1, len(windows))

    return {
        "mean_query_ms": statistics.mean(trial_times) / len(windows),
        "min_query_ms": min(trial_times) / len(windows),
        "max_query_ms": max(trial_times) / len(windows),
        "total_ms": statistics.mean(trial_times),
        "results_per_query": total_results / max(1, len(windows)),
        "nodes_visited_per_query": round(per_query_visited, 2),
        "nodes_pruned_per_query": round(per_query_pruned, 2),
        "points_examined_per_query": round(per_query_examined, 2),
        "trials": trials,
        "queries": len(windows),
    }


# ======================================================================
# Whole comparison for one dataset
# ======================================================================

def run_range_benchmark(pois: list[POI], windows=None, trials: int = 3,
                        query_count: int = 30, seed: int = 2024,
                        quad_capacity: int = 4, rtree_max_entries: int = 8) -> dict:
    """Build every structure and measure it on the same rectangle queries."""
    if windows is None:
        windows = build_query_windows(pois, query_count, seed=seed)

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
        "quadtree": measure_range(quadtree, windows, trials),
        "rtree": measure_range(rtree, windows, trials),
        "linear": measure_range(linear, windows, trials),
        "oned": measure_range(oned, windows, trials),
    }
    for name, result in results.items():
        result["build_ms"] = round(build_times[name], 2)

    # Correctness gate -- a benchmark is worthless if the answers are wrong.
    from ..queries.baseline import brute_force_range
    sample = windows[0]
    truth = {poi.poi_id for poi in brute_force_range(pois, *sample)}
    results["correctness_ok"] = all(
        {poi.poi_id for poi in
         (quadtree if name == "quadtree" else rtree if name == "rtree"
          else linear if name == "linear" else oned).range_query(*sample)} == truth
        for name in ("quadtree", "rtree", "linear", "oned"))
    return results
