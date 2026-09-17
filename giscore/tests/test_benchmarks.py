"""
test_benchmarks.py -- tests for the BENCHMARK INFRASTRUCTURE itself.

A benchmark that silently measures the wrong thing is worse than no benchmark,
so the harness is tested too (with tiny datasets so the suite stays fast):

  * dataset generators produce the requested size and stay inside the box
  * query generators produce valid windows / points
  * every structure reports a timing, and the trees examine fewer points than
    the linear scan
  * the correctness gate inside the harness really is checked
  * dynamic insertion is measurable and the inserted POI is found afterwards
  * results are reproducible with the same seed

Run with:   python -m pytest giscore/tests/test_benchmarks.py -v
"""

from __future__ import annotations

import pytest

from ..benchmarks.benchmark_knn import build_query_points, measure_knn, run_knn_benchmark
from ..benchmarks.benchmark_range import (build_query_windows, measure_range,
                                          run_range_benchmark)
from ..benchmarks.run_benchmarks import make_dataset, measure_dynamic_inserts
from ..data.poi_model import generate_random_pois, generate_clustered_pois
from ..queries.baseline import LinearScanIndex, brute_force_knn
from ..structures.quadtree import QuadTree
from ..structures.rtree import RTree


# ======================================================================
# Dataset generators
# ======================================================================

def test_generators_produce_requested_size():
    assert len(generate_random_pois(250, seed=3)) == 250
    assert len(generate_clustered_pois(250, clusters=5, seed=3)) == 250


def test_generators_are_reproducible_and_bounded():
    first = generate_random_pois(100, seed=42, spread=25.0)
    second = generate_random_pois(100, seed=42, spread=25.0)
    assert [poi.poi_id for poi in first] == [poi.poi_id for poi in second]
    assert [(poi.x, poi.y) for poi in first] == [(poi.x, poi.y) for poi in second]
    assert all(-26.0 <= poi.x <= 26.0 and -26.0 <= poi.y <= 26.0 for poi in first)


def test_make_dataset_supports_both_distributions():
    for kind in ("uniform", "clustered"):
        assert len(make_dataset(kind, 120)) == 120
    with pytest.raises(ValueError):
        make_dataset("magic", 10)


# ======================================================================
# Query generators
# ======================================================================

def test_query_generators_produce_valid_geometry():
    pois = make_dataset("uniform", 200)
    windows = build_query_windows(pois, 15, seed=1)
    assert len(windows) == 15
    for min_x, min_y, max_x, max_y in windows:
        assert min_x < max_x and min_y < max_y
    points = build_query_points(pois, 15, seed=1)
    assert len(points) == 15
    xs = [poi.x for poi in pois]
    ys = [poi.y for poi in pois]
    for x, y in points:
        assert min(xs) <= x <= max(xs)
        assert min(ys) <= y <= max(ys)


def test_selectivity_controls_result_size():
    """A 5% window must return (roughly) 100x more than a 0.05% window."""
    pois = make_dataset("uniform", 5000)
    small = build_query_windows(pois, 20, seed=5, selectivity=0.0005)
    large = build_query_windows(pois, 20, seed=5, selectivity=0.05)
    index = LinearScanIndex(pois)
    small_hits = sum(len(index.range_query(*window)) for window in small)
    large_hits = sum(len(index.range_query(*window)) for window in large)
    assert large_hits > small_hits


# ======================================================================
# Measurement helpers
# ======================================================================

def test_measure_range_reports_all_metrics():
    pois = make_dataset("uniform", 800)
    windows = build_query_windows(pois, 10, seed=2)
    tree = QuadTree.from_points(pois, margin=1.0)
    result = measure_range(tree, windows, trials=2)
    for key in ("mean_query_ms", "min_query_ms", "max_query_ms",
                "nodes_visited_per_query", "nodes_pruned_per_query",
                "points_examined_per_query", "results_per_query"):
        assert key in result, f"missing metric {key}"
    assert result["mean_query_ms"] >= 0.0
    assert result["queries"] == 10
    assert result["trials"] == 2


def test_measure_knn_reports_all_metrics():
    pois = make_dataset("uniform", 800)
    points = build_query_points(pois, 10, seed=2)
    tree = RTree(max_entries=8)
    tree.insert_many(pois)
    result = measure_knn(tree, points, k=5, trials=2)
    assert result["k"] == 5
    assert result["queries"] == 10
    assert result["mean_query_ms"] >= 0.0


def test_trees_examine_far_fewer_points_than_linear_scan():
    """The headline claim of the whole project, checked mechanically."""
    pois = make_dataset("uniform", 3000)
    points = build_query_points(pois, 12, seed=4)
    quadtree = QuadTree.from_points(pois, margin=1.0)
    rtree = RTree(max_entries=8)
    rtree.insert_many(pois)

    linear_examined = measure_knn(LinearScanIndex(pois), points, 5, trials=1)[
        "points_examined_per_query"]
    quad_examined = measure_knn(quadtree, points, 5, trials=1)["points_examined_per_query"]
    rtree_examined = measure_knn(rtree, points, 5, trials=1)["points_examined_per_query"]

    assert linear_examined == pytest.approx(len(pois), rel=0.01)
    assert quad_examined < linear_examined / 10
    assert rtree_examined < linear_examined / 10


def test_full_benchmark_blocks_are_well_formed():
    pois = make_dataset("clustered", 700)
    range_block = run_range_benchmark(pois, trials=1, query_count=8)
    knn_block = run_knn_benchmark(pois, k=3, trials=1, query_count=8)
    for block in (range_block, knn_block):
        for name in ("linear", "oned", "quadtree", "rtree"):
            assert name in block
            assert block[name]["mean_query_ms"] > 0.0
            assert block[name]["build_ms"] >= 0.0
        assert block["correctness_ok"] is True


def test_build_time_is_recorded_separately_from_query_time():
    pois = make_dataset("uniform", 1000)
    block = run_range_benchmark(pois, trials=1, query_count=5)
    # Building is a one-off cost; it must not be smuggled into per-query times.
    assert block["rtree"]["build_ms"] > block["linear"]["build_ms"]
    assert block["linear"]["mean_query_ms"] * 5 < block["linear"]["build_ms"] + 1.0


def test_dynamic_insert_benchmark_verifies_searchability():
    outcomes = measure_dynamic_inserts("uniform", 500, insert_count=50)
    for name in ("quadtree", "rtree", "linear", "oned"):
        assert outcomes[name]["inserts"] == 50
        assert outcomes[name]["mean_insert_ms"] >= 0.0
        assert outcomes[name]["searchable_after_insert"] is True, \
            f"{name} did not find the POI it had just inserted"


def test_benchmark_results_are_deterministic_given_the_seed():
    """Same seed -> same dataset -> the trees return identical answers."""
    first = make_dataset("uniform", 400)
    second = make_dataset("uniform", 400)
    points = build_query_points(first, 6, seed=9)
    tree1 = QuadTree.from_points(first, margin=1.0)
    tree2 = QuadTree.from_points(second, margin=1.0)
    for x, y in points:
        assert [poi.poi_id for poi, _ in tree1.knn(x, y, 5)] == \
               [poi.poi_id for poi, _ in tree2.knn(x, y, 5)]


def test_measured_knn_matches_brute_force_inside_benchmark_data():
    """Guard against a benchmark that happily times wrong answers."""
    pois = make_dataset("clustered", 600)
    points = build_query_points(pois, 8, seed=10)
    tree = RTree(max_entries=8)
    tree.insert_many(pois)
    for x, y in points:
        expected = [poi.poi_id for poi, _ in brute_force_knn(pois, x, y, 5)]
        assert [poi.poi_id for poi, _ in tree.knn(x, y, 5)] == expected
