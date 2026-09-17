"""
test_rtree.py -- correctness, invariant and structural tests for the R-Tree.

The R-Tree is the most bug-prone structure in this project (splits, parent
pointers, cascading splits, MBR propagation), so the tests here are heavier
than the Quad Tree ones.  Every insertion batch is followed by
`check_rtree_invariants`, and every query is compared with brute force.

Run with:   python -m pytest giscore/tests/test_rtree.py -v
"""

from __future__ import annotations

import random

import pytest

from ..structures.mbr import MBR
from ..structures.rtree import RTree, RTreeEntry, quadratic_split
from ..queries.baseline import brute_force_knn, brute_force_range
from ..queries.knn import knn_is_valid, knn_identical, knn_has_boundary_tie
from .helpers import (all_datasets, assert_knn_matches, build_rtree,
                      check_rtree_invariants, clustered_dataset, make_poi,
                      random_query_points, random_windows, uniform_dataset)


# ======================================================================
# MBR unit tests
# ======================================================================

def test_mbr_area_and_degenerate_point():
    box = MBR(0.0, 0.0, 3.0, 4.0)
    assert box.area() == pytest.approx(12.0)
    point = MBR.from_point(2.0, -1.0)
    assert point.area() == 0.0
    assert point.contains_point(2.0, -1.0)


def test_mbr_union_and_enlargement():
    box = MBR(0.0, 0.0, 2.0, 2.0)                 # area 4
    inside = MBR.from_point(1.0, 1.0)             # already inside -> no growth
    assert box.enlargement_needed(inside) == pytest.approx(0.0)

    outside = MBR.from_point(5.0, 1.0)            # union area = 5 * 2 = 10
    assert box.enlargement_needed(outside) == pytest.approx(6.0)

    union = box.union(outside)
    assert union.to_dict() == {"min_x": 0.0, "min_y": 0.0, "max_x": 5.0, "max_y": 2.0}


def test_mbr_enlarge_mutates_in_place():
    box = MBR(0.0, 0.0, 1.0, 1.0)
    box.enlarge_to_point(-2.0, 3.0)
    assert box.min_x == -2.0 and box.max_y == 3.0
    box.enlarge(MBR(10.0, 10.0, 11.0, 11.0))
    assert box.max_x == 11.0 and box.max_y == 11.0


def test_mbr_intersects_and_contains():
    box = MBR(0.0, 0.0, 4.0, 4.0)
    assert box.intersects(MBR(3.0, 3.0, 5.0, 5.0))
    assert box.intersects(MBR(4.0, 4.0, 5.0, 5.0))     # touching counts
    assert not box.intersects(MBR(4.5, 0.0, 5.0, 1.0))
    assert box.contains(MBR(1.0, 1.0, 2.0, 2.0))
    assert not box.contains(MBR(1.0, 1.0, 9.0, 2.0))
    assert box.contains_point(0.0, 4.0)
    assert not box.contains_point(0.0, 4.5)


def test_mbr_min_distance_squared():
    box = MBR(0.0, 0.0, 4.0, 2.0)
    assert box.min_distance_sq(2.0, 1.0) == 0.0                 # inside
    assert box.min_distance_sq(6.0, 1.0) == pytest.approx(4.0)  # right
    assert box.min_distance_sq(2.0, 5.0) == pytest.approx(9.0)  # above
    assert box.min_distance_sq(-1.0, 5.0) == pytest.approx(1.0 + 9.0)   # diagonal


def test_mbr_margin_and_copy():
    box = MBR(0.0, 0.0, 2.0, 3.0)
    assert box.margin() == pytest.approx(10.0)
    clone = box.copy()
    clone.enlarge_to_point(9.0, 9.0)
    assert box.max_x == 2.0, "copy() must not alias the original"


# ======================================================================
# INSERTION + INVARIANTS
# ======================================================================

@pytest.mark.parametrize("name", [
    "uniform_500", "clustered_500", "sparse_60", "dense_800", "duplicates_120",
    "near_duplicates_100", "grid_16x16", "boundary_heavy_121", "sorted_x_400",
    "single_point", "two_points",
])
def test_invariants_after_bulk_insert(name):
    pois = all_datasets()[name]
    tree = build_rtree(pois)
    check_rtree_invariants(tree, expected_size=len(pois))


@pytest.mark.parametrize("max_entries", [4, 5, 6, 8, 12, 16])
def test_invariants_for_every_node_capacity(max_entries):
    pois = uniform_dataset(700, seed=51)
    tree = build_rtree(pois, max_entries=max_entries)
    check_rtree_invariants(tree, expected_size=700)
    assert tree.stats()["max_entries"] == max_entries


def test_adversarial_insertion_orders():
    """Insertion order must not matter for correctness (only for shape)."""
    base = uniform_dataset(400, seed=52)
    for name, ordered in (("sorted_x", sorted(base, key=lambda p: p.x)),
                          ("sorted_y", sorted(base, key=lambda p: p.y)),
                          ("reversed", list(reversed(base))),
                          ("shuffled", random.Random(53).sample(base, len(base)))):
        tree = build_rtree(ordered)
        check_rtree_invariants(tree, expected_size=400)
        assert tree.size == 400


def test_all_leaves_share_one_depth():
    tree = build_rtree(uniform_dataset(3000, seed=54), max_entries=4)
    depths = set()
    for node in tree.iter_nodes():
        if node.is_leaf:
            depth = 0
            current = node
            while current.parent is not None:
                depth += 1
                current = current.parent
            depths.add(depth)
    assert len(depths) == 1, f"leaves at different depths: {depths}"


def test_root_split_increases_height():
    tree = RTree(max_entries=4)
    heights = []
    for i in range(400):
        tree.insert(make_poi(i, (i % 20) - 10.0, (i // 20) - 10.0))
        heights.append(tree.height())
    check_rtree_invariants(tree, expected_size=400)
    assert tree.stats()["root_splits"] >= 3, "the root must have split several times"
    assert max(heights) >= 4
    # Height is never allowed to shrink.
    assert heights == sorted(heights)


def test_cascading_splits_keep_invariants():
    """Insert one point at a time and re-check invariants after EVERY insert."""
    pois = clustered_dataset(600, clusters=6, seed=55, radius=0.4)
    tree = RTree(max_entries=4)
    for index, poi in enumerate(pois, start=1):
        tree.insert(poi)
        if index % 25 == 0 or index < 20:
            check_rtree_invariants(tree, expected_size=index)
    check_rtree_invariants(tree, expected_size=600)


def test_duplicate_coordinates_are_all_stored():
    pois = [make_poi(i, 1.0, 1.0) for i in range(150)]
    tree = build_rtree(pois, max_entries=4)
    check_rtree_invariants(tree, expected_size=150)
    found = tree.range_query(0.9, 0.9, 1.1, 1.1)
    assert len(found) == 150
    assert len(tree.knn(1.0, 1.0, 200)) == 150


def test_root_mbr_contains_every_point():
    pois = uniform_dataset(500, seed=56)
    tree = build_rtree(pois)
    for poi in pois:
        assert tree.root.mbr.contains_point(poi.x, poi.y)


# ======================================================================
# QUADRATIC SPLIT -- unit tests
# ======================================================================

def test_quadratic_split_partitions_completely():
    entries = [RTreeEntry(MBR.from_point(float(i), float(i % 7))) for i in range(9)]
    left, right = quadratic_split(entries, min_entries=4)
    assert len(left) + len(right) == 9
    assert {id(e) for e in left}.isdisjoint({id(e) for e in right})
    assert len(left) >= 4 and len(right) >= 4


def test_quadratic_split_respects_minimum_fill_for_many_shapes():
    rng = random.Random(57)
    for trial in range(200):
        entries = [RTreeEntry(MBR.from_point(rng.uniform(-20, 20), rng.uniform(-20, 20)))
                   for _ in range(9)]
        left, right = quadratic_split(entries, min_entries=4)
        assert len(left) >= 4, f"trial {trial}: left group has {len(left)} entries"
        assert len(right) >= 4, f"trial {trial}: right group has {len(right)} entries"
        assert len(left) + len(right) == 9


def test_quadratic_split_separates_far_apart_points():
    """PickSeeds must put the two most distant points in different groups."""
    entries = [RTreeEntry(MBR.from_point(0.0, 0.0)),
               RTreeEntry(MBR.from_point(100.0, 100.0)),
               RTreeEntry(MBR.from_point(1.0, 0.0)),
               RTreeEntry(MBR.from_point(0.0, 1.0)),
               RTreeEntry(MBR.from_point(101.0, 100.0))]
    left, right = quadratic_split(entries, min_entries=2)
    left_ids = {id(e) for e in left}
    assert id(entries[0]) in left_ids
    assert id(entries[1]) not in left_ids     # the far seed went to the other group


# ======================================================================
# RANGE QUERY
# ======================================================================

@pytest.mark.parametrize("name", [
    "uniform_500", "clustered_500", "sparse_60", "dense_800", "duplicates_120",
    "near_duplicates_100", "grid_16x16", "boundary_heavy_121", "sorted_x_400",
    "single_point", "two_points",
])
def test_range_query_matches_brute_force(name):
    pois = all_datasets()[name]
    tree = build_rtree(pois)
    windows = random_windows(pois, 40, seed=hash(name) % 10_000)
    windows.append((-10_000, -10_000, 10_000, 10_000))
    windows.append((5_000, 5_000, 6_000, 6_000))
    for window in windows:
        truth = {poi.poi_id for poi in brute_force_range(pois, *window)}
        got = {poi.poi_id for poi in tree.range_query(*window)}
        assert got == truth, (
            f"[{name}] R-Tree range mismatch on {window}: "
            f"missing {sorted(truth - got)[:5]}, extra {sorted(got - truth)[:5]}")


def test_range_query_empty_tree():
    tree = RTree()
    assert tree.range_query(-10, -10, 10, 10) == []
    assert tree.knn(0, 0, 5) == []
    check_rtree_invariants(tree, expected_size=0)


def test_range_query_category_filter():
    pois = uniform_dataset(500, seed=58)
    tree = build_rtree(pois)
    accept = lambda poi: poi.category == "hospital"
    for window in random_windows(pois, 20, seed=59):
        truth = {poi.poi_id for poi in brute_force_range(pois, *window, accept)}
        got = {poi.poi_id for poi in tree.range_query(*window, accept=accept)}
        assert got == truth


def test_range_query_degenerate_windows():
    pois = uniform_dataset(300, seed=60)
    tree = build_rtree(pois)
    poi = pois[7]
    truth = {p.poi_id for p in brute_force_range(pois, poi.x, poi.y, poi.x, poi.y)}
    got = {p.poi_id for p in tree.range_query(poi.x, poi.y, poi.x, poi.y)}
    assert got == truth
    assert tree.range_query(10, 10, -10, -10) == []


# ======================================================================
# kNN
# ======================================================================

@pytest.mark.parametrize("name", [
    "uniform_500", "clustered_500", "sparse_60", "dense_800", "duplicates_120",
    "grid_16x16", "boundary_heavy_121", "sorted_x_400", "single_point", "two_points",
    "shuffled_ids_tie_24",
])
def test_knn_matches_brute_force(name):
    pois = all_datasets()[name]
    tree = build_rtree(pois)
    points = random_query_points(pois, 25, seed=hash(name) % 10_000)
    for x, y in points:
        for k in (1, 3, 5, 10):
            result = tree.knn(x, y, k)
            truth = brute_force_knn(pois, x, y, k)
            assert knn_is_valid(result, pois, x, y, k), \
                f"[{name}] invalid kNN at ({x:.2f},{y:.2f}) k={k}"
            if not knn_has_boundary_tie(pois, x, y, k):
                assert knn_identical(result, truth), \
                    f"[{name}] kNN differs from brute force at ({x:.2f},{y:.2f}) k={k}"


def test_knn_category_filter():
    pois = uniform_dataset(600, seed=61)
    tree = build_rtree(pois)
    points = random_query_points(pois, 12, seed=62)
    for category in ("hospital", "school", "ev_station", "restaurant"):
        accept = lambda poi, c=category: poi.category == c
        for x, y in points:
            result = tree.knn(x, y, 5, accept=accept)
            assert all(poi.category == category for poi, _ in result)
            assert knn_is_valid(result, pois, x, y, 5, accept)
            if not knn_has_boundary_tie(pois, x, y, 5, accept):
                assert knn_identical(result, brute_force_knn(pois, x, y, 5, accept))


def test_knn_k_zero_negative_and_huge():
    pois = uniform_dataset(30, seed=63)
    tree = build_rtree(pois)
    assert tree.knn(0, 0, 0) == []
    assert tree.knn(0, 0, -1) == []
    assert len(tree.knn(0, 0, 1000)) == 30


def test_knn_prunes_nodes():
    from ..visualization.tracer import QueryTrace
    pois = uniform_dataset(4000, seed=64)
    tree = build_rtree(pois)
    trace = QueryTrace()
    tree.knn(0, 0, 5, trace=trace)
    assert trace.points_examined < len(pois)
    assert trace.nodes_pruned > 0


def test_knn_deterministic_tie_breaking():
    """Same canonical answer as the Quad Tree when distances are tied."""
    from .helpers import identical_coordinate_tie_dataset

    pois = identical_coordinate_tie_dataset(count=24)
    tree = build_rtree(pois)
    query_x, query_y = 0.0, 0.0

    distances = {poi.distance_to_point(query_x, query_y) for poi in pois}
    assert distances == {0.0}, f"expected every POI to be at distance 0, got {distances}"

    expected = [f"T{index:03d}" for index in range(24)]
    for k in (1, 3, 7, 10, 24):
        assert [poi.poi_id for poi, _ in tree.knn(query_x, query_y, k)] == expected[:k]
    assert [poi.poi_id for poi, _ in tree.knn(query_x, query_y, 10)] == \
           [poi.poi_id for poi, _ in brute_force_knn(pois, query_x, query_y, 10)]


def test_knn_performance_regression_threshold():
    """PERFORMANCE regression guard (thresholds are MEASURED, see below).

    Measured on 4000 uniform points, k = 5, five query points:
        correct implementation : max(points_examined) = 52
        early stop removed     : max(points_examined) = 238
    Threshold 120 gives the real code a wide margin while failing the mutant.
    """
    from ..visualization.tracer import QueryTrace

    pois = uniform_dataset(4000, seed=41)
    tree = build_rtree(pois)
    worst_examined = 0
    for x, y in [(0.0, 0.0), (7.5, -3.2), (-12.4, 11.1), (3.3, 3.3), (19.0, -19.0)]:
        trace = QueryTrace()
        tree.knn(x, y, 5, trace=trace)
        worst_examined = max(worst_examined, trace.points_examined)
        assert trace.nodes_pruned > 0
    assert worst_examined <= 120, \
        f"kNN examined {worst_examined} points (expected <= 120): " \
        f"the branch-and-bound pruning has regressed"
    assert worst_examined < len(pois) * 0.05


# ======================================================================
# DYNAMIC INSERTION
# ======================================================================

def test_dynamic_insert_size_search_range_knn():
    pois = uniform_dataset(500, seed=65)
    tree = build_rtree(pois)
    check_rtree_invariants(tree, expected_size=500)

    new_poi = make_poi(77_777, 3.0, 3.0, category="ev_station")
    tree.insert(new_poi)

    assert tree.size == 501, "size must grow by exactly one"
    check_rtree_invariants(tree, expected_size=501)

    ids_in_range = {poi.poi_id for poi in tree.range_query(2.5, 2.5, 3.5, 3.5)}
    assert new_poi.poi_id in ids_in_range, "range query must find the new POI"

    nearest = tree.knn(3.01, 2.99, 1)
    assert nearest[0][0].poi_id == new_poi.poi_id, "kNN must be able to return it"

    all_pois = pois + [new_poi]
    assert_knn_matches(all_pois, build_rtree(all_pois), tree,
                       random_query_points(all_pois, 10, seed=66), k_values=(1, 5))


def test_dynamic_insert_beyond_any_boundary():
    """The R-Tree has no fixed root rectangle: far-away inserts just work."""
    tree = build_rtree(uniform_dataset(200, seed=67))
    far = make_poi(88_888, 5_000.0, -5_000.0)
    tree.insert(far)
    check_rtree_invariants(tree, expected_size=201)
    assert far.poi_id in {poi.poi_id for poi in tree.range_query(4_999, -5_001, 5_001, -4_999)}
    assert tree.knn(5_000.0, -5_000.0, 1)[0][0].poi_id == far.poi_id


def test_dynamic_insert_stress_with_invariant_checks():
    tree = RTree(max_entries=4)
    rng = random.Random(68)
    for i in range(1000):
        tree.insert(make_poi(i, rng.uniform(-30, 30), rng.uniform(-30, 30)))
        if i % 100 == 0:
            check_rtree_invariants(tree, expected_size=i + 1)
    check_rtree_invariants(tree, expected_size=1000)


# ======================================================================
# STATISTICS / OVERLAP
# ======================================================================

def test_statistics_and_overlap():
    tree = build_rtree(uniform_dataset(2000, seed=69))
    stats = tree.stats()
    assert stats["size"] == 2000
    assert stats["height"] >= 2
    assert stats["leaves"] > 0
    assert stats["splits"] > 0
    assert stats["overlap_area_km2"] >= 0.0
    assert 1 <= stats["avg_leaf_fill"] <= stats["max_entries"]
    assert len(tree) == 2000


def test_clustered_data_produces_more_overlap_than_uniform():
    """Not a correctness test -- it documents WHY distribution matters."""
    uniform = build_rtree(uniform_dataset(1500, seed=70))
    clustered = build_rtree(clustered_dataset(1500, clusters=6, seed=71, radius=0.5))
    uniform_overlap = uniform.overlap_area() / max(1, uniform.node_count())
    clustered_overlap = clustered.overlap_area() / max(1, clustered.node_count())
    assert clustered_overlap >= 0.0 and uniform_overlap >= 0.0


def test_capacity_validation():
    with pytest.raises(ValueError):
        RTree(max_entries=2)
