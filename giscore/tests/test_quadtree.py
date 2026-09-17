"""
test_quadtree.py -- correctness tests for the point Quad Tree.

Every randomised test compares the tree answer with the brute-force answer
computed by scanning the whole list.  The rule for this file:

        BRUTE FORCE RESULT  ==  QUAD TREE RESULT        (or the test fails)

Run with:   python -m pytest giscore/tests/test_quadtree.py -v
"""

from __future__ import annotations

import random

import pytest

from ..structures.geometry import Rectangle, distance
from ..queries.baseline import brute_force_range, brute_force_knn
from ..queries.knn import knn_is_valid, knn_identical, knn_has_boundary_tie
from .helpers import (all_datasets, assert_knn_matches, assert_range_matches,
                      build_quadtree, build_rtree, check_quadtree_invariants,
                      duplicate_dataset, make_poi, random_query_points,
                      random_windows, uniform_dataset, grid_dataset,
                      near_duplicate_dataset, boundary_dataset)


# ======================================================================
# INSERTION
# ======================================================================

def test_insert_every_point_is_stored():
    pois = uniform_dataset(300, seed=21)
    tree = build_quadtree(pois)
    assert tree.size == len(pois)
    check_quadtree_invariants(tree, expected_size=len(pois))


def test_points_outside_boundary_are_rejected():
    pois = uniform_dataset(100, seed=22)
    # A tight boundary: only the origin neighbourhood is inside.
    tree = build_quadtree(pois, margin=0.0)
    outside = make_poi(999, 10_000.0, 10_000.0)
    # grow=False keeps the strict "outside the boundary -> reject" behaviour.
    assert tree.insert(outside, grow=False) is False
    assert tree.size == len(pois)
    assert tree.rejected == 1
    # ...and the rejected point must not appear in any query.
    assert outside.poi_id not in {poi.poi_id for poi in
                                  tree.range_query(-10_000, -10_000, 10_000, 10_000)}


def test_duplicate_coordinates_do_not_recurse_forever():
    """200 POIs at EXACTLY the same coordinate with capacity 1.

    This is the classic infinite-subdivision bug: every insert lands in the
    same child, so the tree would try to split forever.  max_depth must stop it.
    """
    pois = [make_poi(i, 4.0, -4.0) for i in range(200)]
    tree = build_quadtree(pois, capacity=1, max_depth=12)
    assert tree.size == 200
    assert tree.height() <= 13          # depth protection actually engaged
    check_quadtree_invariants(tree, expected_size=200)
    # All 200 must still be findable -- by range query AND by point search.
    found = tree.range_query(3.9, -4.1, 4.1, -3.9)
    assert len(found) == 200
    assert len(tree.search(4.0, -4.0)) == 200


def test_near_duplicate_coordinates():
    pois = near_duplicate_dataset(150, seed=23)
    tree = build_quadtree(pois, capacity=2, max_depth=24)
    check_quadtree_invariants(tree, expected_size=150)
    windows = random_windows(pois, 20, seed=24)
    assert_range_matches(pois, tree, build_quadtree(pois), windows)


def test_insert_grows_instead_of_dropping_points():
    """Default insertion must never silently lose a POI (grow=True)."""
    pois = uniform_dataset(100, seed=22)
    tree = build_quadtree(pois, margin=0.0)
    outside = make_poi(999, 10_000.0, 10_000.0)
    assert tree.insert(outside) is True
    assert tree.size == 101
    check_quadtree_invariants(tree, expected_size=101)
    assert outside.poi_id in {poi.poi_id for poi in
                              tree.range_query(9_999, 9_999, 10_001, 10_001)}


def test_max_depth_is_never_exceeded():
    pois = [make_poi(i, 0.0, 0.0) for i in range(50)]
    tree = build_quadtree(pois, capacity=1, max_depth=6)
    for node in tree.root.iter_nodes():
        assert node.depth <= 6
    assert tree.height() <= 7


def test_max_depth_guarantee_under_pathological_clustering():
    """The hard guarantee the documentation claims: depth <= max_depth, ALWAYS.

    Dataset: 300 points that zoom into a corner (each one is twice as close to
    the corner as the previous).  For a textbook point Quad Tree this is the
    pathological case that would produce a chain of ~300 levels.  Our tree must
    stop at max_depth and let the deepest leaf become an overflow bucket.
    """
    pois = []
    for index in range(300):
        scale = 8.0 * (0.5 ** index)          # exponential zoom -> endless splits
        pois.append(make_poi(index, -10.0 + scale, -10.0 + scale))

    tree = build_quadtree(pois, capacity=1, max_depth=8)

    for node in tree.root.iter_nodes():
        assert node.depth <= 8, f"node #{node.node_id} reached depth {node.depth}"
    assert tree.height() <= 9, f"height {tree.height()} exceeded max_depth + 1"
    assert tree.size == 300
    check_quadtree_invariants(tree, expected_size=300)

    # Behaviour (c): the terminal bucket overflows instead of splitting further.
    overflow_leaves = [node for node in tree.root.iter_nodes()
                       if node.is_leaf and len(node.points) > tree.capacity]
    assert overflow_leaves, "expected a terminal overflow bucket for clustered data"
    assert all(node.depth == 8 for node in overflow_leaves), \
        "overflow is only allowed at max_depth"

    # ...and the answers are still correct.
    for poi in pois:
        assert any(candidate.poi_id == poi.poi_id
                   for candidate in tree.search(poi.x, poi.y))
    assert_range_matches(pois, tree, build_rtree(pois),
                         random_windows(pois, 20, seed=77))


def test_quadrant_assignment_on_subdivision_lines():
    """A point exactly on the centre line must land in exactly ONE quadrant."""
    tree = build_quadtree([make_poi(0, 0.0, 0.0)], margin=8.0)   # root = [-8, 8]
    root = tree.root
    assert root.boundary.centre_x == pytest.approx(0.0)
    assert root.boundary.centre_y == pytest.approx(0.0)

    # Right half / top half  -> NE (index 1)
    assert root.quadrant_index_for(0.0, 0.0) == 1
    assert root.quadrant_index_for(0.0, 5.0) == 1
    assert root.quadrant_index_for(5.0, 0.0) == 1
    # Left half / top half   -> NW (index 0)
    assert root.quadrant_index_for(-0.0000001, 0.0) == 0
    # Left half / bottom     -> SW (index 2)
    assert root.quadrant_index_for(-3.0, -3.0) == 2
    # Right half / bottom    -> SE (index 3)
    assert root.quadrant_index_for(3.0, -3.0) == 3

    # And every quadrant covers the parent without gaps or overlap.
    tree.insert(make_poi(1, 0.0, 0.0))
    tree.insert(make_poi(2, 0.0, -0.0))
    check_quadtree_invariants(tree)


def test_boundary_heavy_dataset_is_complete():
    pois = boundary_dataset()
    tree = build_quadtree(pois, capacity=4, max_depth=16)
    check_quadtree_invariants(tree, expected_size=len(pois))
    stored = {poi.poi_id for poi in tree.range_query(-100, -100, 100, 100)}
    assert stored == {poi.poi_id for poi in pois}


def test_grid_dataset_is_complete():
    pois = grid_dataset(side=16)
    tree = build_quadtree(pois, capacity=4, max_depth=20)
    check_quadtree_invariants(tree, expected_size=len(pois))
    stored = {poi.poi_id for poi in tree.range_query(-100, -100, 100, 100)}
    assert stored == {poi.poi_id for poi in pois}


# ======================================================================
# POINT SEARCH
# ======================================================================

def test_point_search_finds_inserted_points():
    pois = uniform_dataset(400, seed=25)
    tree = build_quadtree(pois, capacity=4)
    for poi in random.sample(pois, 40):
        found = tree.search(poi.x, poi.y)
        assert any(candidate.poi_id == poi.poi_id for candidate in found)


def test_point_search_misses_absent_points():
    pois = uniform_dataset(200, seed=26)
    tree = build_quadtree(pois)
    rng = random.Random(26)
    for _ in range(30):
        x, y = rng.uniform(-1000, 1000), rng.uniform(-1000, 1000)
        if all(abs(poi.x - x) > 1e-6 or abs(poi.y - y) > 1e-6 for poi in pois):
            assert tree.search(x, y) == []


def test_point_search_with_duplicates():
    pois = duplicate_dataset(60, seed=27)
    tree = build_quadtree(pois)
    hotspot = make_poi(9999, 0.0, 0.0)
    expected = sum(1 for poi in pois if poi.x == 0.0 and poi.y == 0.0)
    assert len(tree.search(hotspot.x, hotspot.y)) >= expected


# ======================================================================
# RANGE QUERY -- every dataset
# ======================================================================

@pytest.mark.parametrize("name", [
    "uniform_500", "clustered_500", "sparse_60", "dense_800", "duplicates_120",
    "near_duplicates_100", "grid_16x16", "boundary_heavy_121", "sorted_x_400",
    "single_point", "two_points",
])
def test_range_query_matches_brute_force(name):
    pois = all_datasets()[name]
    quadtree = build_quadtree(pois)
    from .helpers import build_rtree
    rtree = build_rtree(pois)
    windows = random_windows(pois, 40, seed=hash(name) % 10_000)
    # Always include the whole-space window (must return everything) ...
    windows.append((-10_000, -10_000, 10_000, 10_000))
    # ... and a window that returns nothing.
    windows.append((5_000, 5_000, 6_000, 6_000))
    assert_range_matches(pois, quadtree, rtree, windows)


def test_range_query_empty_dataset():
    tree = build_quadtree([])
    assert tree.range_query(-10, -10, 10, 10) == []
    assert tree.knn(0, 0, 5) == []
    check_quadtree_invariants(tree, expected_size=0)


def test_range_query_with_category_filter():
    pois = uniform_dataset(400, seed=28)
    tree = build_quadtree(pois)
    for category in ("hospital", "bus_stop", "ev_station"):
        accept = lambda poi, c=category: poi.category == c
        windows = random_windows(pois, 15, seed=29)
        for window in windows:
            truth = {poi.poi_id for poi in brute_force_range(pois, *window, accept)}
            got = {poi.poi_id for poi in tree.range_query(*window, accept=accept)}
            assert got == truth


def test_range_query_zero_area_window_still_finds_points_on_the_line():
    pois = uniform_dataset(300, seed=30)
    tree = build_quadtree(pois)
    poi = pois[0]
    # A degenerate rectangle: width and height zero, exactly on a POI.
    found = tree.range_query(poi.x, poi.y, poi.x, poi.y)
    ids = {candidate.poi_id for candidate in found}
    assert poi.poi_id in ids
    # Brute force must agree.
    truth = {candidate.poi_id for candidate in
             brute_force_range(pois, poi.x, poi.y, poi.x, poi.y)}
    assert ids == truth


def test_range_query_inverted_window_returns_nothing():
    pois = uniform_dataset(200, seed=31)
    tree = build_quadtree(pois)
    assert tree.range_query(10, 10, -10, -10) == []
    assert brute_force_range(pois, 10, 10, -10, -10) == []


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
    quadtree = build_quadtree(pois)
    from .helpers import build_rtree
    rtree = build_rtree(pois)
    points = random_query_points(pois, 25, seed=hash(name) % 10_000)
    assert_knn_matches(pois, quadtree, rtree, points, k_values=(1, 3, 5, 10))


def test_knn_from_outside_the_dataset_area():
    pois = uniform_dataset(300, seed=32)
    tree = build_quadtree(pois)
    points = random_query_points(pois, 20, seed=33, inside=False)
    for x, y in points:
        for k in (1, 4, 9):
            result = tree.knn(x, y, k)
            assert knn_is_valid(result, pois, x, y, k)
            if not knn_has_boundary_tie(pois, x, y, k):
                assert knn_identical(result, brute_force_knn(pois, x, y, k))


def test_knn_k_larger_than_dataset():
    pois = uniform_dataset(12, seed=34)
    tree = build_quadtree(pois)
    result = tree.knn(0, 0, 50)
    assert len(result) == 12
    assert knn_is_valid(result, pois, 0, 0, 50)


def test_knn_k_zero_and_negative():
    pois = uniform_dataset(20, seed=35)
    tree = build_quadtree(pois)
    assert tree.knn(0, 0, 0) == []
    assert tree.knn(0, 0, -3) == []


def test_knn_category_filter():
    """nearest 5 hospitals / schools / EV stations against brute force."""
    pois = uniform_dataset(600, seed=36)
    tree = build_quadtree(pois)
    points = random_query_points(pois, 12, seed=37)
    for category in ("hospital", "school", "ev_station", "police_station"):
        accept = lambda poi, c=category: poi.category == c
        for x, y in points:
            result = tree.knn(x, y, 5, accept=accept)
            truth = brute_force_knn(pois, x, y, 5, accept)
            assert all(poi.category == category for poi, _ in result)
            assert knn_is_valid(result, pois, x, y, 5, accept)
            if not knn_has_boundary_tie(pois, x, y, 5, accept):
                assert knn_identical(result, truth)


def test_knn_category_filter_with_missing_category():
    pois = uniform_dataset(200, seed=38, )
    for poi in pois:                       # remove every hospital
        if poi.category == "hospital":
            poi.category = "park"
    tree = build_quadtree(pois)
    result = tree.knn(0, 0, 5, accept=lambda poi: poi.category == "hospital")
    assert result == []


def test_knn_distances_are_sorted_and_positive():
    pois = uniform_dataset(300, seed=39)
    tree = build_quadtree(pois)
    for x, y in random_query_points(pois, 15, seed=40):
        result = tree.knn(x, y, 7)
        distances = [dist for _, dist in result]
        assert distances == sorted(distances)
        assert all(d >= 0 for d in distances)
        for poi, dist in result:
            assert dist == pytest.approx(distance(x, y, poi.x, poi.y), abs=1e-9)


def test_knn_deterministic_tie_breaking():
    """Many POIs at EXACTLY the same distance -> the answer must be canonical.

    Expected answer = the k smallest (distance, poi_id) pairs, which here means
    the ids T000, T001, T002, ... alternating between the two equidistant
    hotspots.
    """
    from .helpers import identical_coordinate_tie_dataset

    pois = identical_coordinate_tie_dataset(count=24)
    tree = build_quadtree(pois, capacity=4)
    query_x, query_y = 0.0, 0.0

    # Sanity: the tie is EXACT (all distances are 0), so the test cannot pass
    # by accident -- only the poi_id rule can decide the order.
    distances = {poi.distance_to_point(query_x, query_y) for poi in pois}
    assert distances == {0.0}, f"expected every POI to be at distance 0, got {distances}"

    expected = [f"T{index:03d}" for index in range(24)]
    result = tree.knn(query_x, query_y, 10)
    assert [poi.poi_id for poi, _ in result] == expected[:10]
    # and the same answer whatever k we ask for
    for k in (1, 3, 7, 12, 24):
        assert [poi.poi_id for poi, _ in tree.knn(query_x, query_y, k)] == \
               expected[:k]
    # identical to the brute-force reference, order included
    assert [poi.poi_id for poi, _ in tree.knn(query_x, query_y, 10)] == \
           [poi.poi_id for poi, _ in brute_force_knn(pois, query_x, query_y, 10)]


def test_ranked_candidate_ordering_rule():
    """The shared (distance, poi_id) rule used by every structure."""
    from ..structures.candidate import RankedCandidate

    near = RankedCandidate(1.0, make_poi(1, 0.0, 0.0))          # id P00001
    far = RankedCandidate(4.0, make_poi(2, 0.0, 0.0))
    near_twin = RankedCandidate(1.0, make_poi(0, 0.0, 0.0))     # id P00000

    assert near.is_better_than(far)
    assert not far.is_better_than(near)
    # equal distance -> smaller poi_id wins
    assert near_twin.is_better_than(near)
    assert not near.is_better_than(near_twin)
    # heap order is the reverse: the WORST candidate must sit at index 0
    import heapq
    heap = [near, far, near_twin]
    heapq.heapify(heap)
    assert heap[0] is far
    heap.sort(key=RankedCandidate.sort_key)
    assert [candidate.poi_id for candidate in heap] == ["P00000", "P00001", "P00002"]


def test_knn_prunes_more_than_it_visits_on_large_data():
    """Sanity check that kNN really is sub-linear in the points examined."""
    pois = uniform_dataset(4000, seed=41)
    tree = build_quadtree(pois, capacity=4)
    from ..visualization.tracer import QueryTrace
    trace = QueryTrace()
    tree.knn(0, 0, 5, trace=trace)
    assert trace.points_examined < len(pois), \
        "kNN examined every point -- the pruning is not working"
    assert trace.nodes_pruned > 0


def test_knn_performance_regression_threshold():
    """PERFORMANCE regression guard (thresholds are MEASURED, see below).

    Removing the branch-and-bound early stop does not change the ANSWER, so
    correctness tests alone cannot detect it.  This test can.

    Measured on 4000 uniform points, k = 5, five query points
    (python giscore/tests/run_mutation_checks.py):
        correct implementation : max(points_examined) = 23
        early stop removed     : max(points_examined) = 37
    Threshold 30 therefore passes the real code with margin and fails the
    mutated one.  A linear scan would examine all 4000.
    """
    from ..visualization.tracer import QueryTrace

    pois = uniform_dataset(4000, seed=41)
    tree = build_quadtree(pois, capacity=4)
    worst_examined = 0
    for x, y in [(0.0, 0.0), (7.5, -3.2), (-12.4, 11.1), (3.3, 3.3), (19.0, -19.0)]:
        trace = QueryTrace()
        tree.knn(x, y, 5, trace=trace)
        worst_examined = max(worst_examined, trace.points_examined)
        assert trace.nodes_pruned > 0
    assert worst_examined <= 30, \
        f"kNN examined {worst_examined} points (expected <= 30): " \
        f"the branch-and-bound pruning has regressed"
    assert worst_examined < len(pois) * 0.02


# ======================================================================
# DYNAMIC INSERTION
# ======================================================================

def test_dynamic_insert_size_and_searchability():
    pois = uniform_dataset(500, seed=42)
    tree = build_quadtree(pois)
    check_quadtree_invariants(tree, expected_size=500)

    new_poi = make_poi(10_000, 7.0, -3.5, category="ev_station")
    assert tree.insert(new_poi) is True
    assert tree.size == 501
    check_quadtree_invariants(tree, expected_size=501)

    # searchable
    assert any(p.poi_id == new_poi.poi_id for p in tree.search(new_poi.x, new_poi.y))
    # range query finds it
    window = (new_poi.x - 0.5, new_poi.y - 0.5, new_poi.x + 0.5, new_poi.y + 0.5)
    assert new_poi.poi_id in {p.poi_id for p in tree.range_query(*window)}
    # kNN can return it
    result = tree.knn(new_poi.x + 0.01, new_poi.y - 0.01, 1)
    assert result[0][0].poi_id == new_poi.poi_id
    # and brute force still agrees for everything
    all_pois = pois + [new_poi]
    assert RangeOk(tree, all_pois)


def RangeOk(tree, pois):
    windows = random_windows(pois, 20, seed=99)
    for window in windows:
        truth = {p.poi_id for p in brute_force_range(pois, *window)}
        got = {p.poi_id for p in tree.range_query(*window)}
        if got != truth:
            return False
    return True


def test_dynamic_insert_outside_root_grows_the_tree():
    pois = uniform_dataset(300, seed=43)
    tree = build_quadtree(pois, margin=1.0)
    original_boundary = tree.root.boundary
    original_height = tree.height()

    far_away = make_poi(20_000, original_boundary.max_x + 250.0,
                        original_boundary.max_y + 250.0)
    grew = tree.grow_to_include(far_away.x, far_away.y)
    assert grew is True
    assert tree.root.boundary.contains_point(far_away.x, far_away.y)
    assert tree.insert(far_away) is True
    assert tree.size == 301

    check_quadtree_invariants(tree, expected_size=301)
    assert tree.height() >= original_height

    # Everything that was there before must still be there, and queryable.
    stored = {poi.poi_id for poi in tree.range_query(-10_000, -10_000, 10_000, 10_000)}
    assert stored == {poi.poi_id for poi in pois} | {far_away.poi_id}

    # ... and queries remain exact after growth.
    all_pois = pois + [far_away]
    from .helpers import build_rtree
    assert_range_matches(all_pois, tree, build_rtree(all_pois),
                         random_windows(all_pois, 25, seed=44))
    assert_knn_matches(all_pois, tree, build_rtree(all_pois),
                       random_query_points(all_pois, 15, seed=45), k_values=(1, 5))


def test_dynamic_insert_many_points_no_rebuild():
    pois = uniform_dataset(200, seed=46)
    tree = build_quadtree(pois)
    for i in range(500):
        tree.insert(make_poi(50_000 + i, (i % 50) - 25.0, (i // 50) - 5.0))
    check_quadtree_invariants(tree, expected_size=700)
    assert tree.size == 700


# ======================================================================
# STATISTICS
# ======================================================================

def test_tree_statistics_are_consistent():
    pois = uniform_dataset(1000, seed=47)
    tree = build_quadtree(pois, capacity=4, max_depth=20)
    stats = tree.stats()
    assert stats["size"] == 1000
    assert stats["nodes"] == tree.node_count()
    assert stats["leaves"] == tree.leaf_count()
    assert stats["height"] == tree.height()
    assert stats["capacity"] == 4
    assert stats["max_depth"] == 20
    assert stats["leaves"] <= stats["nodes"]
    assert stats["max_depth_reached"] <= 20
    assert len(tree) == 1000


def test_capacity_affects_shape_but_not_results():
    pois = uniform_dataset(400, seed=48)
    windows = random_windows(pois, 20, seed=49)
    points = random_query_points(pois, 10, seed=50)
    for capacity in (1, 2, 4, 8, 16):
        tree = build_quadtree(pois, capacity=capacity, max_depth=24)
        check_quadtree_invariants(tree, expected_size=400)
        assert_range_matches(pois, tree, build_rtree(pois), windows)
        assert_knn_matches(pois, tree, build_rtree(pois), points, k_values=(3,))


def test_rectangle_geometry_helpers():
    rect = Rectangle(0.0, 0.0, 10.0, 10.0)
    assert rect.contains_point(0.0, 0.0)
    assert rect.contains_point(10.0, 10.0)
    assert not rect.contains_point(10.5, 5.0)
    assert rect.intersects(Rectangle(9.0, 9.0, 20.0, 20.0))
    assert not rect.intersects(Rectangle(11.0, 11.0, 20.0, 20.0))
    assert rect.min_distance_sq_to_point(5.0, 5.0) == 0.0
    assert rect.min_distance_sq_to_point(13.0, 5.0) == pytest.approx(9.0)
    assert rect.min_distance_sq_to_point(13.0, 14.0) == pytest.approx(9.0 + 16.0)
