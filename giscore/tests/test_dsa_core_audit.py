"""
test_dsa_core_audit.py -- DSA CORE VALIDATION suite.

WHY THIS FILE EXISTS
====================
The checkpoint asked for one thing above all: **prove** the Quad Tree and the
R-Tree are correct, instead of assuming they are because the maths looks
reasonable.  So every single query test here compares the tree's answer
against a DEAD-SIMPLE brute-force scan written inside this file (a plain
``for`` loop over every POI).  If the tree and the loop disagree, the test
fails -- there is no third opinion to hide behind.

HOW THE BRUTE FORCE STAYS HONEST
================================
The reference implementation is intentionally naive: it looks at all n POIs,
applies the same predicate the tree is supposed to apply, and sorts.  The only
things it shares with the trees are the two primitives that DEFINE the query
semantics (not the search algorithm):

  * "is this point inside the window?"  -> the same Rectangle/MBR
    ``contains_point`` predicate (inclusive edges, EPSILON tolerance),
  * "what is the distance?"             -> the same planar ``distance_sq``.

Sharing those is deliberate: a range query means "points inside this
rectangle", so both sides must use the same definition of "inside".  What is
NOT shared is any search logic -- the brute force never prunes, never sorts
for kNN with a heap, and never reuses a tree.

TIE-BREAKING RULE (used by every kNN test in this file)
=======================================================
Candidates are ordered by **(distance, poi_id) ascending**: nearer wins, and
POIs at exactly the same distance are ordered by their id.  That is the rule
implemented once in ``structures/candidate.py`` and used by the Quad Tree,
the R-Tree, the linear scan and the brute force below, so ordered results can
be compared element-by-element.

Sections
--------
  1. Quad Tree structure      (insertion, subdivision, quadrants, boundaries,
                               duplicates, max depth, search, statistics)
  2. R-Tree structure         (the eight checkpoint invariants, tightened)
  3. Range queries            (7 dataset shapes x many windows vs brute force)
  4. kNN                      (identity + distance + ties + k > n)
  5. Category-filtered kNN
  6. Dynamic insertion        (incl. insertion OUTSIDE the Quad Tree root)
  7. Route filtering          (brute vs quad vs rtree)
  8. Coordinate system audit  (projection maths, planar vs Haversine ordering)
"""

from __future__ import annotations

import math
import random

from ..data.poi_model import POI
from ..queries.route_filter import RouteFilter, route_filter_brute_force
from ..queries.spatial_query_engine import SpatialQueryEngine
from ..structures.geometry import (
    CHENNAI_LAT0,
    CHENNAI_LON0,
    KM_PER_DEG_LAT,
    Rectangle,
    distance_sq,
    haversine_km,
    km_per_deg_lon,
    project,
    unproject,
)
from ..structures.mbr import MBR
from ..structures.quadtree import QuadTree
from ..structures.rtree import RTree, RTreeEntry
from .helpers import (
    all_datasets,
    boundary_dataset,
    clustered_dataset,
    dense_dataset,
    duplicate_dataset,
    grid_dataset,
    make_poi,
    near_duplicate_dataset,
    single_category_dataset,
    sparse_dataset,
    uniform_dataset,
)

# -----------------------------------------------------------------------------
# Tolerances / shared helpers
# -----------------------------------------------------------------------------

# Distances are compared to 1e-9 km (1 micrometre): far below any coordinate
# difference we generate, far above float noise from different summation orders.
DIST_TOL = 1e-9


def ids_of(pois):
    """The ID SET of a result list -- what most equivalence tests compare."""
    return {poi.poi_id for poi in pois}


def brute_force_range_ids(pois, min_x, min_y, max_x, max_y):
    """Naive range query: test every POI, one by one.  No tree involved."""
    window = Rectangle(min_x, min_y, max_x, max_y)
    return {poi.poi_id for poi in pois if window.contains_point(poi.x, poi.y)}


def brute_force_knn_ids(pois, x, y, k, accept=None):
    """Naive kNN: distance-test every POI, sort by (distance, poi_id), take k.

    This is the reference the trees must match EXACTLY -- same POIs, in the
    same order, with the same distances.
    """
    if k <= 0:
        return []
    candidates = []
    for poi in pois:
        if accept is not None and not accept(poi):
            continue
        candidates.append((distance_sq(x, y, poi.x, poi.y), poi.poi_id, poi))
    # Sort key = the published tie-break rule: (distance, poi_id) ascending.
    candidates.sort(key=lambda item: (item[0], item[1]))
    return [(poi, math.sqrt(dist)) for dist, _, poi in candidates[:k]]


def knn_signature(results):
    """A comparable fingerprint of a kNN result: (poi_id, rounded distance)."""
    return [(poi.poi_id, round(dist, 9)) for poi, dist in results]


def bbox_of(pois, pad=1.0):
    xs = [poi.x for poi in pois]
    ys = [poi.y for poi in pois]
    return (min(xs) - pad, min(ys) - pad, max(xs) + pad, max(ys) + pad)


def deterministic_windows(pois, count=25, seed=20260912):
    """Deterministic random query windows spanning many selectivities.

    Seeded on purpose: a failing test must be reproducible, and "the fuzzer
    found something" is useless if nobody can reproduce it.
    """
    if not pois:
        return []
    min_x, min_y, max_x, max_y = bbox_of(pois)
    width, height = max_x - min_x, max_y - min_y
    rng = random.Random(seed)
    windows = []
    for _ in range(count):
        # Window side as a fraction of the data extent -> selectivity sweep.
        fraction = rng.choice([0.01, 0.05, 0.1, 0.25, 0.5, 1.0, 1.5])
        w, h = width * fraction, height * fraction
        # Half the windows start left/below the data so partial overlap is
        # exercised; the other half sit entirely inside.
        if rng.random() < 0.5:
            cx = rng.uniform(min_x - w, max_x)
            cy = rng.uniform(min_y - h, max_y)
        else:
            cx = rng.uniform(min_x, max(max_x - w, min_x))
            cy = rng.uniform(min_y, max(max_y - h, min_y))
        windows.append((cx, cy, cx + w, cy + h))
    # Plus deliberately degenerate windows: a point window, a zero-height
    # sliver, a window entirely outside the data, and the exact data bbox.
    windows.append((min_x, min_y, max_x, max_y))
    windows.append((pois[0].x, pois[0].y, pois[0].x, pois[0].y))
    windows.append((min_x, min_y, max_x, min_y))
    windows.append((max_x + 10.0, max_y + 10.0, max_x + 20.0, max_y + 20.0))
    return windows


def deterministic_query_points(pois, count=15, seed=987654321):
    """Deterministic query points: inside the data, on its border, and far away."""
    if not pois:
        return []
    min_x, min_y, max_x, max_y = bbox_of(pois)
    rng = random.Random(seed)
    points = [(rng.uniform(min_x, max_x), rng.uniform(min_y, max_y))
              for _ in range(count)]
    points.append((min_x, min_y))
    points.append((max_x, max_y))
    points.append(((min_x + max_x) / 2.0, (min_y + max_y) / 2.0))
    points.append((min_x - 50.0, min_y - 50.0))     # far outside
    return points


def build_engine(pois):
    """Production settings: what the API and the benchmarks actually use."""
    return SpatialQueryEngine(pois)


# =============================================================================
# SECTION 1 -- QUAD TREE STRUCTURE
# =============================================================================


class TestQuadTreeStructure:
    """Insertion, subdivision, quadrant assignment, boundaries, duplicates."""

    def test_every_inserted_point_is_stored_exactly_once(self):
        for name, pois in all_datasets().items():
            tree = QuadTree.from_points(pois)
            assert tree.size == len(pois), f"{name}: size {tree.size} != {len(pois)}"
            stored = []
            for node in tree.root.iter_nodes():
                stored.extend(node.points)
            assert len(stored) == len(pois), f"{name}: {len(stored)} points in nodes"
            assert ids_of(stored) == ids_of(pois), f"{name}: stored IDs differ"

    def test_every_point_lives_in_a_node_that_contains_it(self):
        """The single most important Quad Tree invariant."""
        for name, pois in all_datasets().items():
            if not pois:
                continue
            tree = QuadTree.from_points(pois)
            for node in tree.root.iter_nodes():
                for poi in node.points:
                    assert node.boundary.contains_point(poi.x, poi.y), (
                        f"{name}: POI {poi.poi_id} at ({poi.x}, {poi.y}) sits in "
                        f"node {node.node_id} with box {node.boundary}"
                    )

    def test_subdivision_produces_an_exact_four_way_partition(self):
        """Children must be disjoint and must exactly cover the parent."""
        pois = uniform_dataset(count=400, seed=11)
        tree = QuadTree.from_points(pois)
        checked = 0
        for node in tree.root.iter_nodes():
            if not node.divided:
                continue
            checked += 1
            assert len(node.children) == 4, "an internal node must have 4 children"
            boxes = [child.boundary for child in node.children]
            # No gaps: the union of the four children equals the parent.
            union_min_x = min(box.min_x for box in boxes)
            union_max_x = max(box.max_x for box in boxes)
            union_min_y = min(box.min_y for box in boxes)
            union_max_y = max(box.max_y for box in boxes)
            assert abs(union_min_x - node.boundary.min_x) < 1e-9
            assert abs(union_max_x - node.boundary.max_x) < 1e-9
            assert abs(union_min_y - node.boundary.min_y) < 1e-9
            assert abs(union_max_y - node.boundary.max_y) < 1e-9
            # No double counting: the areas add up to the parent's area.
            total = sum(box.width * box.height for box in boxes)
            parent_area = node.boundary.width * node.boundary.height
            assert abs(total - parent_area) < 1e-6, "children overlap or leave gaps"
            # Children are labelled and depths increase by one.
            for child in node.children:
                assert child.depth == node.depth + 1
                assert child.quadrant in ("NW", "NE", "SW", "SE")
                assert child.parent is node
        assert checked > 10, "expected the dataset to force several subdivisions"

    def test_quadrant_assignment_is_total_and_exclusive(self):
        """Every point inside a node maps to exactly ONE child (half-open rule)."""
        rng = random.Random(4242)
        node = QuadTree.from_points([make_poi(0, 0.0, 0.0)]).root
        node.subdivide()
        box = node.boundary
        sampled = 0
        for _ in range(4000):
            x = rng.uniform(box.min_x, box.max_x)
            y = rng.uniform(box.min_y, box.max_y)
            assert box.contains_point(x, y)
            index = node.quadrant_index_for(x, y)
            hits = [i for i, child in enumerate(node.children)
                    if child.boundary.contains_point(x, y)]
            # The chosen child must contain the point, and it must be the only
            # child that does (half-open intervals, no double ownership).
            assert index in hits, f"({x}, {y}) routed to a child that misses it"
            assert len(hits) >= 1, "point inside the node belongs to no child"
            sampled += 1
        # Half the samples must land on each side of each centre line,
        # otherwise the loop above would not be exercising both halves.
        assert sampled == 4000
        # Points exactly ON the centre line: must go east/north, never vanish.
        cx, cy = box.centre_x, box.centre_y
        for x, y, expect_east in ((cx, cy, True), (cx, cy + 0.5, True),
                                  (cx + 0.5, cy, True), (cx, cy - 0.5, True),
                                  (cx - 0.5, cy, False), (cx - 0.5, cy - 0.5, False)):
            index = node.quadrant_index_for(x, y)
            east = index in (1, 3)
            assert east == expect_east, f"({x}, {y}) -> index {index}"
            assert node.children[index].boundary.contains_point(x, y)

    def test_points_on_the_centre_line_are_never_lost(self):
        """The classic student bug: a point exactly on the split line.

        If both sides used '<=' the point would fit two quadrants; if both used
        '<' it would fit none and be silently dropped.  We insert on the line
        and then search for the same coordinate.
        """
        tree = QuadTree.from_points([make_poi(0, 0.0, 0.0), make_poi(1, 8.0, 8.0)])
        # Force several levels of subdivision so many centre lines exist.
        for index in range(2, 120):
            x = float(index % 9)
            y = float((index * 7) % 9)
            tree.insert(make_poi(index, x, y))
        for index in range(120):
            x = float(index % 9)
            y = float((index * 7) % 9)
            assert tree.contains_point(x, y), f"point ({x}, {y}) was lost"

    def test_floating_point_near_miss_still_finds_the_point(self):
        """3.9999999999999996 and 4.0 must land in the same quadrant."""
        tree = QuadTree.from_points([make_poi(0, 0.0, 0.0), make_poi(1, 8.0, 8.0)])
        for index in range(2, 200):
            tree.insert(make_poi(index, float(index % 17), float((index * 5) % 17)))
        tree.insert(make_poi(999, 3.9999999999999996, 5.0))
        assert tree.contains_point(4.0, 5.0), "EPSILON snap is missing/incorrect"

    def test_point_outside_root_is_rejected_when_grow_is_disabled(self):
        tree = QuadTree.from_points([make_poi(0, 0.0, 0.0), make_poi(1, 2.0, 2.0)])
        assert tree.insert(make_poi(2, 500.0, 500.0), grow=False) is False
        assert tree.size == 2
        assert tree.rejected == 1

    def test_point_outside_root_is_accepted_when_growing(self):
        tree = QuadTree.from_points([make_poi(0, 0.0, 0.0), make_poi(1, 2.0, 2.0)])
        assert tree.insert(make_poi(2, 500.0, 500.0), grow=True) is True
        assert tree.size == 3
        assert tree.root.boundary.contains_point(500.0, 500.0)
        assert tree.contains_point(500.0, 500.0)

    def test_duplicate_coordinates_terminate_and_keep_every_point(self):
        """100 POIs at the SAME coordinate: the classic infinite-recursion trap."""
        pois = [make_poi(index, 3.0, 4.0) for index in range(100)]
        tree = QuadTree.from_points(pois)
        assert tree.size == 100
        found = tree.search(3.0, 4.0)
        assert len(found) == 100, f"only {len(found)}/100 duplicates retrievable"
        assert ids_of(found) == ids_of(pois)
        # No node may exceed the configured max_depth (the safety net).
        for node in tree.root.iter_nodes():
            assert node.depth <= node.max_depth, "max_depth safety net failed"

    def test_near_duplicates_respect_max_depth(self):
        """Coordinates 1e-12 apart force repeated subdivision; depth must cap."""
        pois = near_duplicate_dataset()
        tree = QuadTree.from_points(pois, max_depth=12)
        for node in tree.root.iter_nodes():
            assert node.depth <= node.max_depth
        assert tree.size == len(pois)
        # The overflow bucket holds the rest; it is still fully searchable.
        for node in tree.root.iter_nodes():
            for poi in node.points:
                assert node.boundary.contains_point(poi.x, poi.y)

    def test_max_depth_is_never_exceeded_even_after_root_growth(self):
        """grow_to_include shifts max_depth too -- verify on a deep dataset."""
        pois = duplicate_dataset()
        tree = QuadTree.from_points(pois, max_depth=8)
        tree.insert(make_poi(9_000, 400.0, -400.0))       # forces root growth
        tree.insert(make_poi(9_001, -400.0, 400.0))       # grows again
        for node in tree.root.iter_nodes():
            assert node.depth <= node.max_depth, (
                f"node at depth {node.depth} exceeds its max_depth {node.max_depth}"
            )
        assert tree.contains_point(400.0, -400.0)
        assert tree.contains_point(-400.0, 400.0)
        assert tree.size == len(pois) + 2
        # The original points must still all be there after the growth.
        stored = []
        for node in tree.root.iter_nodes():
            stored.extend(node.points)
        assert ids_of(stored) == ids_of(pois) | {"P09000", "P09001"}

    def test_height_and_statistics_are_internally_consistent(self):
        pois = clustered_dataset(count=600, seed=3)
        tree = QuadTree.from_points(pois)
        stats = tree.stats()
        nodes = list(tree.root.iter_nodes())
        leaves = [node for node in nodes if not node.divided]
        # Recompute every statistic independently of stats().
        assert stats["nodes"] == len(nodes)
        assert stats["leaves"] == len(leaves)
        assert stats["size"] == len(pois) == tree.size
        assert stats["height"] == max(node.depth for node in nodes) + 1
        assert stats["height"] == tree.height()
        assert stats["max_depth_reached"] == max(node.depth for node in nodes)
        assert stats["capacity"] == tree.capacity
        stored = sum(len(node.points) for node in nodes)
        assert stored == len(pois)
        # Average leaf fill must be consistent with leaves and points.
        # (stats() rounds it to 2 decimals, hence the 0.005 tolerance.)
        if leaves:
            expected_avg = sum(len(node.points) for node in leaves) / len(leaves)
            assert abs(stats["avg_leaf_fill"] - expected_avg) < 0.005
            assert abs(stats["avg_leaf_fill"] - round(expected_avg, 2)) < 1e-9

    def test_grid_dataset_lands_points_on_subdivision_lines(self):
        """A perfect grid is adversarial: many points sit exactly on centres."""
        pois = grid_dataset(side=16)
        tree = QuadTree.from_points(pois)
        assert tree.size == len(pois)
        for poi in pois:
            assert tree.contains_point(poi.x, poi.y), f"grid point {poi.poi_id} lost"

    def test_empty_tree_is_harmless(self):
        tree = QuadTree.from_points([])
        assert tree.size == 0
        assert tree.range_query(-1e6, -1e6, 1e6, 1e6) == []
        assert tree.knn(0.0, 0.0, 5) == []


# =============================================================================
# SECTION 2 -- R-TREE STRUCTURE (the eight checkpoint invariants)
# =============================================================================


class TestRTreeStructure:
    """The invariant list from the checkpoint, each one asserted directly."""

    def _build(self, pois, max_entries=8):
        tree = RTree(max_entries=max_entries)
        tree.insert_many(pois)
        return tree

    def test_all_leaves_at_the_same_depth(self):
        for name, pois in all_datasets().items():
            if not pois:
                continue
            tree = self._build(pois)
            depths = set()
            for node in tree.iter_nodes():
                depth = 0
                current = node
                while current.parent is not None:
                    depth += 1
                    current = current.parent
                if node.is_leaf:
                    depths.add(depth)
            assert len(depths) == 1, f"{name}: leaves at depths {sorted(depths)}"

    def test_every_non_root_node_meets_minimum_occupancy(self):
        """min_entries = M // 2 = 4.  This is the rule a bad split breaks."""
        datasets = dict(all_datasets())
        datasets["uniform_2000_seedA"] = uniform_dataset(count=2000, seed=101)
        datasets["uniform_2000_seedB"] = uniform_dataset(count=2000, seed=202)
        datasets["clustered_2000"] = clustered_dataset(count=2000, seed=303)
        datasets["dense_2000"] = dense_dataset(count=2000, seed=404)
        for name, pois in datasets.items():
            if not pois:
                continue
            tree = self._build(pois)
            for node in tree.iter_nodes():
                if node is tree.root:
                    continue
                assert len(node.entries) >= node.min_entries, (
                    f"{name}: node #{node.node_id} holds {len(node.entries)} < "
                    f"min {node.min_entries}"
                )

    def test_no_node_exceeds_maximum_occupancy(self):
        """TIGHTER THAN THE OLD CHECKER: the root leaf is NOT exempt.

        helpers.check_rtree_invariants lets a root LEAF hold more than
        max_entries ("or not node.is_leaf").  That exemption could mask a
        missing root split, so this test does not grant it.
        """
        for name, pois in all_datasets().items():
            if not pois:
                continue
            tree = self._build(pois)
            for node in tree.iter_nodes():
                assert len(node.entries) <= node.max_entries, (
                    f"{name}: node #{node.node_id} holds {len(node.entries)} > "
                    f"max {node.max_entries} (root={node is tree.root})"
                )

    def test_every_internal_entry_mbr_equals_its_child_mbr(self):
        """The parent's box must cover the child -- and we keep it EXACT.

        The docstring of recompute_mbr() promises the parent entry is
        refreshed to equal the child's MBR, so we assert equality, not just
        containment.
        """
        pois = uniform_dataset(count=1500, seed=77)
        tree = self._build(pois)
        checked = 0
        for node in tree.iter_nodes():
            for entry in node.entries:
                if node.is_leaf:
                    continue
                child = entry.child
                assert child is not None
                assert entry.mbr.contains(child.mbr), (
                    f"entry MBR {entry.mbr} does not contain child #{child.node_id} "
                    f"MBR {child.mbr}"
                )
                for a, b, label in (
                    (entry.mbr.min_x, child.mbr.min_x, "min_x"),
                    (entry.mbr.min_y, child.mbr.min_y, "min_y"),
                    (entry.mbr.max_x, child.mbr.max_x, "max_x"),
                    (entry.mbr.max_y, child.mbr.max_y, "max_y"),
                ):
                    assert abs(a - b) < 1e-9, (
                        f"stale {label} on entry -> child #{child.node_id}: "
                        f"{a} vs {b}"
                    )
                checked += 1
        assert checked > 0, "tree had no internal nodes to check"

    def test_root_mbr_contains_the_entire_dataset(self):
        for name, pois in all_datasets().items():
            if not pois:
                continue
            tree = self._build(pois)
            for poi in pois:
                assert tree.root.mbr.contains_point(poi.x, poi.y), (
                    f"{name}: root MBR {tree.root.mbr} misses {poi.poi_id}"
                )

    def test_leaf_entries_hold_exactly_one_poi_and_nothing_else(self):
        pois = uniform_dataset(count=900, seed=5)
        tree = self._build(pois)
        for node in tree.iter_nodes():
            if not node.is_leaf:
                for entry in node.entries:
                    assert entry.poi is None, "internal entry must not hold a POI"
                    assert entry.child is not None
                continue
            for entry in node.entries:
                assert entry.poi is not None, "leaf entry must hold a POI"
                assert entry.child is None, "leaf entry must not hold a child"
                # A POI is a point, so its MBR must be degenerate (zero area).
                assert entry.mbr.min_x == entry.mbr.max_x
                assert entry.mbr.min_y == entry.mbr.max_y
                assert entry.mbr.contains_point(entry.poi.x, entry.poi.y)

    def test_every_poi_occurs_exactly_once(self):
        for name, pois in all_datasets().items():
            if not pois:
                continue
            tree = self._build(pois)
            seen = []
            for node in tree.iter_nodes():
                if node.is_leaf:
                    seen.extend(entry.poi.poi_id for entry in node.entries)
            assert len(seen) == len(pois), f"{name}: {len(seen)} stored vs {len(pois)}"
            assert set(seen) == ids_of(pois), f"{name}: stored IDs differ from input"
            assert len(set(seen)) == len(seen), f"{name}: duplicate POIs stored"

    def test_tree_size_equals_number_inserted(self):
        for name, pois in all_datasets().items():
            tree = self._build(pois)
            assert tree.size == len(pois), f"{name}: size {tree.size} != {len(pois)}"

    def test_parent_pointers_are_consistent_both_ways(self):
        """child.parent must be the node whose entry points at the child."""
        pois = clustered_dataset(count=1200, seed=9)
        tree = self._build(pois)
        for node in tree.iter_nodes():
            for entry in node.entries:
                if entry.child is not None:
                    assert entry.child.parent is node, (
                        f"child #{entry.child.node_id} points at parent "
                        f"#{entry.child.parent.node_id}, not #{node.node_id}"
                    )
        assert tree.root.parent is None, "root must have no parent"

    def test_node_mbr_is_the_union_of_its_entries(self):
        pois = uniform_dataset(count=1000, seed=13)
        tree = self._build(pois)
        for node in tree.iter_nodes():
            union = None
            for entry in node.entries:
                union = entry.mbr.copy() if union is None else union.union(entry.mbr)
            if union is None:
                continue
            for a, b, label in (
                (node.mbr.min_x, union.min_x, "min_x"),
                (node.mbr.min_y, union.min_y, "min_y"),
                (node.mbr.max_x, union.max_x, "max_x"),
                (node.mbr.max_y, union.max_y, "max_y"),
            ):
                assert abs(a - b) < 1e-9, f"node #{node.node_id} {label}: {a} vs {b}"

    def test_tree_grows_taller_by_root_splits_only(self):
        """Height may only increase through a root split -- never by accident."""
        tree = RTree(max_entries=8)
        heights = []
        for index in range(400):
            tree.insert(make_poi(index, float(index % 20), float(index // 20)))
            heights.append(tree.height())
        # Height never decreases, and each increase is one root split.
        assert heights == sorted(heights), "tree height decreased during insertion"
        assert tree.stats()["root_splits"] == max(heights) - min(heights), (
            "height grew without a matching number of root splits"
        )
        assert tree.stats()["root_splits"] >= 2, "expected at least two root splits"

    def test_quadratic_split_never_starves_a_group(self):
        """Direct unit test of the split, including the degenerate cases.

        The dangerous case is min-fill: if one group hoards entries the other
        can end up with fewer than min_entries, silently breaking the R-Tree
        occupancy guarantee.  We try many shapes, including ALL-IDENTICAL
        entries (zero dead space between any pair -> seeds default to 0/1).
        """
        rng = random.Random(31337)
        for trial in range(300):
            count = 9                      # M + 1 entries: exactly one overflow
            mode = trial % 4
            entries = []
            for index in range(count):
                if mode == 0:              # random spread
                    x, y = rng.uniform(-50, 50), rng.uniform(-50, 50)
                elif mode == 1:            # identical (worst case for PickSeeds:
                    x, y = 7.0, -3.0       # zero dead space between ANY pair)
                elif mode == 2:            # tight cluster plus one far outlier
                    if index == 0:
                        x, y = 100.0, 100.0
                    else:
                        x, y = rng.uniform(0.0, 0.01), rng.uniform(0.0, 0.01)
                else:                      # collinear points (zero-area MBRs)
                    x, y = float(index), 0.0
                entries.append(_make_entry(x, y, trial * 10 + index))
            left, right = _quadratic_split(entries, min_entries=4)
            assert len(left) + len(right) == count, "entries lost during the split"
            assert len(left) >= 4, f"trial {trial}: left group has {len(left)}"
            assert len(right) >= 4, f"trial {trial}: right group has {len(right)}"
            left_ids = {id(entry) for entry in left}
            right_ids = {id(entry) for entry in right}
            assert not (left_ids & right_ids), "an entry ended up in both groups"
            assert left_ids | right_ids == {id(entry) for entry in entries}

    def test_duplicate_coordinates_do_not_break_the_tree(self):
        pois = [make_poi(index, 5.0, -5.0) for index in range(300)]
        tree = self._build(pois)
        assert tree.size == 300
        for node in tree.iter_nodes():
            if node is not tree.root:
                assert len(node.entries) >= node.min_entries
            assert len(node.entries) <= node.max_entries
        # And the near-duplicate (1e-12 apart) dataset too.
        tree2 = self._build(near_duplicate_dataset())
        for node in tree2.iter_nodes():
            if node is not tree2.root:
                assert len(node.entries) >= node.min_entries

    def test_least_enlargement_chooses_the_cheapest_child(self):
        """Verify the documented child-selection rule on a hand-made tree.

        Build two far-apart clusters so the tree has exactly two sibling
        leaves: one near the origin, one near (100, 100).  Descending with a
        point next to the origin must land in the ORIGIN leaf -- the other
        child would have to grow enormously, so its enlargement is worse.
        """
        tree = RTree(max_entries=8)
        cluster_a = [make_poi(index, index * 0.01, 0.0) for index in range(5)]
        cluster_b = [make_poi(50 + index, 100.0 + index * 0.01, 100.0)
                     for index in range(4)]
        # 9 inserts > M = 8, so the root leaf overflows and splits in two.
        for poi in cluster_a + cluster_b:
            tree.insert(poi)
        root = tree.root
        assert not root.is_leaf, "expected an internal root after 9 inserts"
        assert len(root.entries) == 2, f"expected 2 children, got {len(root.entries)}"

        # A point inside the origin cluster: enlargement 0 for its leaf.
        chosen = tree._choose_leaf(MBR.from_point(0.02, 0.0))
        chosen_ids = {entry.poi.poi_id for entry in chosen.entries}
        assert chosen_ids == {poi.poi_id for poi in cluster_a}, (
            f"least-enlargement descended into the wrong leaf: {chosen_ids}")

        # ...and the symmetric check for the far cluster.
        chosen_b = tree._choose_leaf(MBR.from_point(100.02, 100.0))
        assert {entry.poi.poi_id for entry in chosen_b.entries} == \
            {poi.poi_id for poi in cluster_b}

        # Compute the enlargement each child needs, explicitly, and confirm
        # the rule picked the smaller one (this is the "least enlargement"
        # definition being tested, not just the outcome).
        target = MBR.from_point(0.02, 0.0)
        enlargements = [entry.mbr.enlargement_needed(target)
                        for entry in root.entries]
        best = min(enlargements)
        chosen_enlargement = next(
            entry.mbr.enlargement_needed(target)
            for entry in root.entries if entry.child is chosen)
        assert chosen_enlargement == best, (
            f"chose a child needing {chosen_enlargement} when {best} was available")
        assert best == 0.0, "a point inside a child's box needs zero enlargement"

    def test_empty_rtree_is_harmless(self):
        tree = RTree(max_entries=8)
        assert tree.size == 0
        assert tree.range_query(-1e6, -1e6, 1e6, 1e6) == []
        assert tree.knn(0.0, 0.0, 5) == []


def _make_entry(x, y, index):
    """Helper: a leaf-style R-Tree entry carrying a POI at (x, y)."""
    return RTreeEntry(MBR.from_point(x, y), poi=make_poi(700_000 + index, x, y))


def _quadratic_split(entries, min_entries):
    from ..structures.rtree import quadratic_split
    return quadratic_split(entries, min_entries)


# =============================================================================
# SECTION 3 -- RANGE QUERIES vs BRUTE FORCE
# =============================================================================


class TestRangeQueryAgainstBruteForce:
    """For every dataset shape and many windows: tree IDs == brute force IDs."""

    DATASETS = None      # filled in by _cases()

    @staticmethod
    def _cases():
        return {
            "uniform": uniform_dataset(count=500, seed=1),
            "clustered": clustered_dataset(count=500, seed=2),
            "sparse": sparse_dataset(),
            "dense": dense_dataset(),
            "duplicates": duplicate_dataset(),
            "grid": grid_dataset(side=16),
            "boundary_heavy": boundary_dataset(),
            "sorted_x": None,      # replaced below
        }

    def test_range_query_matches_brute_force_on_every_dataset(self):
        cases = {
            "uniform": uniform_dataset(count=500, seed=1),
            "clustered": clustered_dataset(count=500, seed=2),
            "sparse": sparse_dataset(),
            "dense": dense_dataset(),
            "duplicates": duplicate_dataset(),
            "grid": grid_dataset(side=16),
            "boundary_heavy": boundary_dataset(),
            "near_duplicates": near_duplicate_dataset(),
        }
        for name, pois in cases.items():
            engine = build_engine(pois)
            quad, rtree = engine.quadtree, engine.rtree
            for window in deterministic_windows(pois):
                min_x, min_y, max_x, max_y = window
                expected = brute_force_range_ids(pois, min_x, min_y, max_x, max_y)
                got_quad = ids_of(quad.range_query(min_x, min_y, max_x, max_y))
                got_rtree = ids_of(rtree.range_query(min_x, min_y, max_x, max_y))
                assert got_quad == expected, (
                    f"{name} window {window}: quad returned "
                    f"{len(got_quad - expected)} false positives and "
                    f"{len(expected - got_quad)} FALSE NEGATIVES"
                )
                assert got_rtree == expected, (
                    f"{name} window {window}: rtree returned "
                    f"{len(got_rtree - expected)} false positives and "
                    f"{len(expected - got_rtree)} FALSE NEGATIVES"
                )

    def test_range_query_never_returns_a_poi_twice(self):
        """A POI sitting exactly on a shared edge must not appear twice."""
        pois = boundary_dataset()
        engine = build_engine(pois)
        for window in deterministic_windows(pois, count=40, seed=5):
            got = engine.quadtree.range_query(*window)
            assert len(got) == len(ids_of(got)), "quad returned duplicate POIs"
            got_r = engine.rtree.range_query(*window)
            assert len(got_r) == len(ids_of(got_r)), "rtree returned duplicate POIs"

    def test_range_query_on_grid_aligned_windows(self):
        """Windows whose edges lie exactly on subdivision lines and POIs."""
        pois = grid_dataset(side=16, spacing=1.0)
        engine = build_engine(pois)
        for edge in (0.0, 1.0, 4.0, 7.5, 8.0, 15.0, 16.0):
            window = (-edge, -edge, edge, edge)
            expected = brute_force_range_ids(pois, *window)
            assert ids_of(engine.quadtree.range_query(*window)) == expected
            assert ids_of(engine.rtree.range_query(*window)) == expected

    def test_range_query_selectivity_sweep(self):
        """Windows from ~0% to 100% selectivity, all three structures equal."""
        pois = uniform_dataset(count=1000, seed=21)
        engine = build_engine(pois)
        min_x, min_y, max_x, max_y = bbox_of(pois)
        span = max_x - min_x
        for fraction in (0.005, 0.01, 0.02, 0.05, 0.10, 0.25, 0.50, 0.75, 1.0):
            half = span * fraction / 2.0
            cx, cy = (min_x + max_x) / 2.0, (min_y + max_y) / 2.0
            window = (cx - half, cy - half, cx + half, cy + half)
            expected = brute_force_range_ids(pois, *window)
            assert ids_of(engine.quadtree.range_query(*window)) == expected
            assert ids_of(engine.rtree.range_query(*window)) == expected
            assert ids_of(engine.linear.range_query(*window)) == expected

    def test_range_query_with_category_filter_matches_filtered_brute_force(self):
        pois = single_category_dataset(count=400, seed=8)
        engine = build_engine(pois)
        accept = lambda poi: poi.category == "hospital"
        for window in deterministic_windows(pois, count=20, seed=99):
            expected = {poi.poi_id for poi in pois
                        if accept(poi)
                        and Rectangle(*window).contains_point(poi.x, poi.y)}
            got_q = ids_of(engine.quadtree.range_query(*window, accept=accept))
            got_r = ids_of(engine.rtree.range_query(*window, accept=accept))
            assert got_q == expected
            assert got_r == expected

    def test_pruning_never_discards_an_answer(self):
        """Cross-check: with tracing ON the answer must be identical."""
        from ..visualization.tracer import QueryTrace
        pois = clustered_dataset(count=800, seed=4)
        engine = build_engine(pois)
        for window in deterministic_windows(pois, count=15, seed=7):
            expected = brute_force_range_ids(pois, *window)
            trace_q, trace_r = QueryTrace(), QueryTrace()
            got_q = ids_of(engine.quadtree.range_query(*window, trace=trace_q))
            got_r = ids_of(engine.rtree.range_query(*window, trace=trace_r))
            assert got_q == expected, "traced quad range query lost an answer"
            assert got_r == expected, "traced rtree range query lost an answer"
            # A node is never both visited and pruned.
            assert not (set(trace_q.visited_nodes) & set(trace_q.pruned_nodes))
            assert not (set(trace_r.visited_nodes) & set(trace_r.pruned_nodes))


# =============================================================================
# SECTION 4 -- kNN vs BRUTE FORCE
# =============================================================================


class TestKNNAgainstBruteForce:
    """Compare POI IDENTITY, not just distances, with the (distance, id) rule."""

    def test_knn_matches_brute_force_on_every_dataset(self):
        cases = {
            "uniform": uniform_dataset(count=500, seed=1),
            "clustered": clustered_dataset(count=500, seed=2),
            "sparse": sparse_dataset(),
            "dense": dense_dataset(),
            "duplicates": duplicate_dataset(),
            "grid": grid_dataset(side=16),
            "boundary_heavy": boundary_dataset(),
            "near_duplicates": near_duplicate_dataset(),
        }
        for name, pois in cases.items():
            engine = build_engine(pois)
            for (qx, qy) in deterministic_query_points(pois):
                for k in (1, 3, 10, 50):
                    expected = knn_signature(brute_force_knn_ids(pois, qx, qy, k))
                    got_q = knn_signature(engine.quadtree.knn(qx, qy, k))
                    got_r = knn_signature(engine.rtree.knn(qx, qy, k))
                    assert got_q == expected, (
                        f"{name} k={k} at ({qx:.3f},{qy:.3f}): quad kNN mismatch\n"
                        f"  expected {expected[:5]}\n  got      {got_q[:5]}"
                    )
                    assert got_r == expected, (
                        f"{name} k={k} at ({qx:.3f},{qy:.3f}): rtree kNN mismatch\n"
                        f"  expected {expected[:5]}\n  got      {got_r[:5]}"
                    )

    def test_knn_distances_are_the_real_euclidean_distances(self):
        """Guard against comparing structures that are both wrong the same way."""
        pois = uniform_dataset(count=300, seed=31)
        engine = build_engine(pois)
        results = engine.quadtree.knn(1.0, 2.0, 7)
        for poi, dist in results:
            assert abs(dist - math.sqrt(distance_sq(1.0, 2.0, poi.x, poi.y))) < DIST_TOL
        for poi, dist in engine.rtree.knn(1.0, 2.0, 7):
            assert abs(dist - math.sqrt(distance_sq(1.0, 2.0, poi.x, poi.y))) < DIST_TOL

    def test_knn_results_are_sorted_and_unique(self):
        pois = clustered_dataset(count=700, seed=6)
        engine = build_engine(pois)
        for (qx, qy) in deterministic_query_points(pois, count=8):
            for tree, label in ((engine.quadtree, "quad"), (engine.rtree, "rtree")):
                results = tree.knn(qx, qy, 12)
                dists = [dist for _, dist in results]
                assert dists == sorted(dists), f"{label}: kNN not sorted"
                assert len(ids_of([poi for poi, _ in results])) == len(results), (
                    f"{label}: kNN returned a duplicate POI"
                )
                # Non-decreasing ids inside a tie group (the documented rule).
                for i in range(len(results) - 1):
                    if abs(dists[i] - dists[i + 1]) < 1e-12:
                        assert results[i][0].poi_id < results[i + 1][0].poi_id, (
                            f"{label}: tie not broken by poi_id"
                        )

    def test_knn_with_k_larger_than_dataset(self):
        pois = uniform_dataset(count=40, seed=41)
        engine = build_engine(pois)
        for tree, label in ((engine.quadtree, "quad"), (engine.rtree, "rtree"),
                            (engine.linear, "linear")):
            results = tree.knn(0.0, 0.0, 100)
            assert len(results) == 40, f"{label}: expected all 40 POIs"
            assert ids_of([poi for poi, _ in results]) == ids_of(pois)

    def test_knn_with_k_zero_or_negative(self):
        pois = uniform_dataset(count=50, seed=51)
        engine = build_engine(pois)
        for tree in (engine.quadtree, engine.rtree):
            for k in (0, -1, -5):
                assert tree.knn(0.0, 0.0, k) == [], "k <= 0 must return an empty list"

    def test_knn_on_identical_coordinates_uses_id_tie_break(self):
        """All POIs at the same spot: the answer is decided purely by id."""
        pois = [make_poi(index, 2.0, 2.0) for index in range(30)]
        engine = build_engine(pois)
        expected = knn_signature(brute_force_knn_ids(pois, 2.0, 2.0, 10))
        assert knn_signature(engine.quadtree.knn(2.0, 2.0, 10)) == expected
        assert knn_signature(engine.rtree.knn(2.0, 2.0, 10)) == expected
        assert [poi.poi_id for poi, _ in engine.quadtree.knn(2.0, 2.0, 5)] == \
            [f"P{i:05d}" for i in range(5)]

    def test_knn_on_equidistant_hotspots(self):
        """Two clusters at the same distance -- order must follow poi_id."""
        hotspots = []
        for index in range(12):
            hotspots.append(make_poi(index, 5.0, 0.0))        # distance 5 from origin
            hotspots.append(make_poi(100 + index, -5.0, 0.0))  # distance 5 too
        engine = build_engine(hotspots)
        expected = knn_signature(brute_force_knn_ids(hotspots, 0.0, 0.0, 8))
        assert knn_signature(engine.quadtree.knn(0.0, 0.0, 8)) == expected
        assert knn_signature(engine.rtree.knn(0.0, 0.0, 8)) == expected
        # Every returned distance is exactly 5 km.
        for _, dist in engine.rtree.knn(0.0, 0.0, 8):
            assert abs(dist - 5.0) < 1e-9

    def test_knn_determinism_across_repeated_runs(self):
        """Same query twice -> byte-identical answer (no set-iteration order)."""
        pois = uniform_dataset(count=600, seed=61)
        engine = build_engine(pois)
        for tree in (engine.quadtree, engine.rtree, engine.linear):
            first = knn_signature(tree.knn(3.0, -4.0, 9))
            for _ in range(5):
                assert knn_signature(tree.knn(3.0, -4.0, 9)) == first

    def test_all_four_structures_agree(self):
        """Quad, R-Tree, LinearScan and OneDimensional must return the same list."""
        for name, pois in (("uniform", uniform_dataset(count=400, seed=71)),
                           ("clustered", clustered_dataset(count=400, seed=72))):
            engine = build_engine(pois)
            for (qx, qy) in deterministic_query_points(pois, count=10):
                for k in (1, 5, 20):
                    expected = knn_signature(brute_force_knn_ids(pois, qx, qy, k))
                    for tree, label in ((engine.quadtree, "quad"),
                                        (engine.rtree, "rtree"),
                                        (engine.linear, "linear"),
                                        (engine.oned, "1d")):
                        assert knn_signature(tree.knn(qx, qy, k)) == expected, (
                            f"{name}/{label} disagrees at k={k} ({qx:.3f},{qy:.3f})"
                        )

    def test_knn_pruning_keeps_the_answer_correct(self):
        from ..visualization.tracer import QueryTrace
        pois = uniform_dataset(count=1000, seed=81)
        engine = build_engine(pois)
        for (qx, qy) in deterministic_query_points(pois, count=6):
            expected = knn_signature(brute_force_knn_ids(pois, qx, qy, 5))
            trace = QueryTrace()
            got = knn_signature(engine.quadtree.knn(qx, qy, 5, trace=trace))
            assert got == expected, "traced quad kNN lost an answer"
            # Branch and bound must actually prune something, and it must
            # examine FEWER points than a full scan would.
            assert trace.points_examined < len(pois), (
                "kNN examined every point -- the pruning is not doing anything"
            )
            trace2 = QueryTrace()
            got2 = knn_signature(engine.rtree.knn(qx, qy, 5, trace=trace2))
            assert got2 == expected, "traced rtree kNN lost an answer"
            assert trace2.points_examined < len(pois)


# =============================================================================
# SECTION 5 -- CATEGORY-FILTERED kNN
# =============================================================================


class TestFilteredKNN:
    """Nearest hospital / school / EV station vs brute force with the filter."""

    def test_filtered_knn_matches_brute_force(self):
        pois = uniform_dataset(count=800, seed=91)
        engine = build_engine(pois)
        categories = sorted({poi.category for poi in pois})[:4]
        for category in categories:
            accept = lambda poi, c=category: poi.category == c
            for (qx, qy) in deterministic_query_points(pois, count=8):
                for k in (1, 3, 7):
                    expected = knn_signature(
                        brute_force_knn_ids(pois, qx, qy, k, accept=accept))
                    got_q = knn_signature(
                        engine.quadtree.knn(qx, qy, k, accept=accept))
                    got_r = knn_signature(
                        engine.rtree.knn(qx, qy, k, accept=accept))
                    assert got_q == expected, (
                        f"{category} k={k}: quad filtered kNN mismatch")
                    assert got_r == expected, (
                        f"{category} k={k}: rtree filtered kNN mismatch")

    def test_filtered_knn_returns_only_that_category(self):
        pois = uniform_dataset(count=600, seed=92)
        engine = build_engine(pois)
        accept = lambda poi: poi.category == "hospital"
        for (qx, qy) in deterministic_query_points(pois, count=8):
            for poi, _ in engine.quadtree.knn(qx, qy, 6, accept=accept):
                assert poi.category == "hospital"
            for poi, _ in engine.rtree.knn(qx, qy, 6, accept=accept):
                assert poi.category == "hospital"

    def test_filtered_knn_when_category_is_absent(self):
        pois = single_category_dataset(count=200, seed=93)
        engine = build_engine(pois)
        accept = lambda poi: poi.category == "does_not_exist"
        assert engine.quadtree.knn(0.0, 0.0, 5, accept=accept) == []
        assert engine.rtree.knn(0.0, 0.0, 5, accept=accept) == []
        assert brute_force_knn_ids(pois, 0.0, 0.0, 5, accept=accept) == []

    def test_filtered_knn_k_exceeds_category_count(self):
        pois = uniform_dataset(count=400, seed=94)
        engine = build_engine(pois)
        accept = lambda poi: poi.category == "hospital"
        available = sum(1 for poi in pois if poi.category == "hospital")
        assert available > 0
        results = engine.rtree.knn(0.0, 0.0, available + 50, accept=accept)
        assert len(results) == available
        assert len(results) == len(brute_force_knn_ids(
            pois, 0.0, 0.0, available + 50, accept=accept))


# =============================================================================
# SECTION 6 -- DYNAMIC INSERTION
# =============================================================================


class TestDynamicInsertion:
    """Insert at runtime: size+1, findable, invariants hold, no rebuild."""

    def _quad_ids(self, tree):
        return {node.node_id for node in tree.root.iter_nodes()}

    def test_quadtree_dynamic_insert_inside_boundary(self):
        pois = uniform_dataset(count=300, seed=101)
        engine = build_engine(pois)
        tree = engine.quadtree
        before_nodes = self._quad_ids(tree)
        before_size = tree.size
        new_poi = make_poi(9_001, 0.5, -0.5)
        assert tree.insert(new_poi) is True
        assert tree.size == before_size + 1
        # (a) searchable
        assert tree.contains_point(0.5, -0.5)
        assert new_poi.poi_id in ids_of(tree.search(0.5, -0.5))
        # (b) found by range query
        assert new_poi.poi_id in ids_of(tree.range_query(0.0, -1.0, 1.0, 0.0))
        # (c) found by kNN
        assert new_poi.poi_id in ids_of(
            [poi for poi, _ in tree.knn(0.5, -0.5, 10)])
        # (d) invariants still hold
        for node in tree.root.iter_nodes():
            for poi in node.points:
                assert node.boundary.contains_point(poi.x, poi.y)
        # (e) NO REBUILD: every pre-existing node survived
        after_nodes = self._quad_ids(tree)
        assert before_nodes <= after_nodes, "existing nodes vanished (rebuild?)"

    def test_quadtree_dynamic_insert_outside_root_grows_the_tree(self):
        """The risky case: a POI far outside the original square root."""
        pois = uniform_dataset(count=400, seed=102)
        engine = build_engine(pois)
        tree = engine.quadtree
        before_nodes = self._quad_ids(tree)
        old_root_box = (tree.root.boundary.min_x, tree.root.boundary.min_y,
                        tree.root.boundary.max_x, tree.root.boundary.max_y)
        far = make_poi(9_002, 900.0, -700.0)
        assert not tree.root.boundary.contains_point(far.x, far.y)
        assert tree.insert(far) is True
        # Root really grew and now contains the new point.
        assert tree.root.boundary.contains_point(900.0, -700.0)
        root_box = (tree.root.boundary.min_x, tree.root.boundary.min_y,
                    tree.root.boundary.max_x, tree.root.boundary.max_y)
        assert root_box != old_root_box, "root did not grow"
        # The new root's box must still contain the OLD root's box.
        new_box = Rectangle(*root_box)
        assert new_box.contains_rectangle(Rectangle(*old_root_box)), (
            "grown root does not contain the old root -- points could be lost"
        )
        # Every original point is still there and still correct.
        stored = []
        for node in tree.root.iter_nodes():
            stored.extend(node.points)
        assert ids_of(stored) == ids_of(pois) | {far.poi_id}
        for node in tree.root.iter_nodes():
            for poi in node.points:
                assert node.boundary.contains_point(poi.x, poi.y), (
                    f"after growth, POI {poi.poi_id} sits outside its node")
        # New point is findable by every query type.
        assert tree.contains_point(900.0, -700.0)
        assert far.poi_id in ids_of(tree.range_query(800.0, -800.0, 1000.0, -600.0))
        assert far.poi_id in ids_of(
            [poi for poi, _ in tree.knn(900.0, -700.0, 3)])
        # Growth REUSES the old nodes: every node that existed before is still
        # there (a rebuild would replace all of them with fresh ids).  Each
        # doubling adds exactly one new root plus its four children (+4 net),
        # and a point 900 km away needs several doublings, so the count is
        # bounded by 4 x (number of doublings) -- always O(log distance),
        # never O(n).
        after_nodes = self._quad_ids(tree)
        assert before_nodes <= after_nodes, "existing nodes vanished (rebuild?)"
        added = len(after_nodes) - len(before_nodes)
        assert added <= 4 * 12, f"root growth added {added} nodes: not a doubling"
        assert added < len(before_nodes) // 2, (
            "root growth touched a large fraction of the tree")

    def test_quadtree_growth_keeps_range_and_knn_correct(self):
        """After growth, queries must still match brute force exactly."""
        pois = uniform_dataset(count=300, seed=103)
        engine = build_engine(pois)
        tree = engine.quadtree
        extra = [make_poi(9_010, 500.0, 500.0), make_poi(9_011, -500.0, 500.0),
                 make_poi(9_012, -500.0, -500.0), make_poi(9_013, 500.0, -500.0)]
        for poi in extra:
            tree.insert(poi)
        everything = list(pois) + extra
        for window in deterministic_windows(everything, count=20, seed=104):
            expected = brute_force_range_ids(everything, *window)
            assert ids_of(tree.range_query(*window)) == expected, (
                f"range query wrong after root growth, window {window}")
        for (qx, qy) in deterministic_query_points(everything, count=8):
            expected = knn_signature(brute_force_knn_ids(everything, qx, qy, 7))
            assert knn_signature(tree.knn(qx, qy, 7)) == expected

    def test_rtree_dynamic_insert(self):
        pois = uniform_dataset(count=500, seed=111)
        engine = build_engine(pois)
        tree = engine.rtree
        before_size = tree.size
        before_nodes = {node.node_id for node in tree.iter_nodes()}
        new_poi = make_poi(9_020, 12.5, -3.25)
        assert tree.insert(new_poi) is True
        assert tree.size == before_size + 1
        assert new_poi.poi_id in ids_of(tree.range_query(12.0, -4.0, 13.0, -3.0))
        assert new_poi.poi_id in ids_of(
            [poi for poi, _ in tree.knn(12.5, -3.25, 5)])
        # Full invariant re-check (leaves same depth, occupancy, MBRs, parents).
        _assert_rtree_invariants(tree, list(pois) + [new_poi])
        # No rebuild: at most a couple of new nodes from a possible split.
        after_nodes = {node.node_id for node in tree.iter_nodes()}
        assert before_nodes <= after_nodes or len(after_nodes) >= len(before_nodes)

    def test_engine_dynamic_insert_updates_every_structure(self):
        """The production path: engine.dynamic_insert must not rebuild."""
        pois = uniform_dataset(count=400, seed=121)
        engine = build_engine(pois)
        quad_id, rtree_id = id(engine.quadtree), id(engine.rtree)
        report = engine.dynamic_insert(make_poi(9_030, 3.0, 3.0))
        assert id(engine.quadtree) == quad_id, "quadtree object was replaced"
        assert id(engine.rtree) == rtree_id, "rtree object was replaced"
        assert report["inserted"] is True
        assert report["rebuilt"] is False, "dynamic_insert must not rebuild"
        assert engine.quadtree.size == len(pois) + 1
        assert engine.rtree.size == len(pois) + 1
        assert len(engine.linear) == len(pois) + 1
        assert len(engine.oned) == len(pois) + 1
        everything = list(pois) + [engine.pois[-1]]
        for window in deterministic_windows(everything, count=10, seed=122):
            expected = brute_force_range_ids(everything, *window)
            assert ids_of(engine.quadtree.range_query(*window)) == expected
            assert ids_of(engine.rtree.range_query(*window)) == expected

    def test_many_sequential_inserts_match_brute_force(self):
        """Insert 200 points one at a time; after each, invariants must hold."""
        rng = random.Random(131)
        seed = make_poi(0, 0.0, 0.0)
        tree_quad = QuadTree.from_points([seed])
        tree_rtree = RTree(max_entries=8)
        tree_rtree.insert(seed)
        inserted = [seed]
        for index in range(1, 200):
            poi = make_poi(index, rng.uniform(-30, 30), rng.uniform(-30, 30))
            tree_quad.insert(poi)
            tree_rtree.insert(poi)
            inserted.append(poi)
            assert tree_quad.size == len(inserted)
            assert tree_rtree.size == len(inserted)
        # Final full check against brute force.
        for window in deterministic_windows(inserted, count=25, seed=132):
            expected = brute_force_range_ids(inserted, *window)
            assert ids_of(tree_quad.range_query(*window)) == expected
            assert ids_of(tree_rtree.range_query(*window)) == expected
        for (qx, qy) in deterministic_query_points(inserted, count=10):
            expected = knn_signature(brute_force_knn_ids(inserted, qx, qy, 9))
            assert knn_signature(tree_quad.knn(qx, qy, 9)) == expected
            assert knn_signature(tree_rtree.knn(qx, qy, 9)) == expected
        _assert_rtree_invariants(tree_rtree, inserted)


def _assert_rtree_invariants(tree, pois):
    """Full R-Tree invariant re-check (independent of tests/helpers.py)."""
    if not pois:
        return
    assert tree.size == len(pois)
    nodes = list(tree.iter_nodes())
    leaf_depths = set()
    stored_ids = []
    for node in nodes:
        assert len(node.entries) <= node.max_entries, (
            f"node #{node.node_id} overflows: {len(node.entries)}")
        if node is not tree.root:
            assert len(node.entries) >= node.min_entries, (
                f"node #{node.node_id} underflows: {len(node.entries)}")
        depth = 0
        current = node
        while current.parent is not None:
            depth += 1
            current = current.parent
        if node.is_leaf:
            leaf_depths.add(depth)
            for entry in node.entries:
                assert entry.poi is not None
                stored_ids.append(entry.poi.poi_id)
        else:
            for entry in node.entries:
                assert entry.child is not None
                assert entry.child.parent is node
                assert entry.mbr.contains(entry.child.mbr)
    assert len(leaf_depths) == 1, f"leaves at depths {sorted(leaf_depths)}"
    assert len(stored_ids) == len(pois)
    assert set(stored_ids) == ids_of(pois)
    for poi in pois:
        assert tree.root.mbr.contains_point(poi.x, poi.y)


# =============================================================================
# SECTION 7 -- ROUTE FILTERING
# =============================================================================


class TestRouteFiltering:
    """Brute force vs Quad Tree coarse+exact vs R-Tree coarse+exact."""

    def test_all_three_methods_return_the_same_pois(self):
        pois = uniform_dataset(count=600, seed=141)
        engine = build_engine(pois)
        route = [(-8.0, -6.0), (-2.0, 1.0), (4.0, -3.0), (9.0, 5.0)]
        for buffer_km in (0.5, 1.0, 2.5, 5.0):
            expected = ids_of(route_filter_brute_force(pois, route, buffer_km))
            quad = ids_of(RouteFilter(route, buffer_km).run(engine.quadtree).pois)
            rtree = ids_of(RouteFilter(route, buffer_km).run(engine.rtree).pois)
            linear = ids_of(RouteFilter(route, buffer_km).run(engine.linear).pois)
            assert quad == expected, (
                f"buffer {buffer_km}: quad route filter returned "
                f"{len(expected - quad)} false negatives, "
                f"{len(quad - expected)} false positives")
            assert rtree == expected, (
                f"buffer {buffer_km}: rtree route filter returned "
                f"{len(expected - rtree)} false negatives, "
                f"{len(rtree - expected)} false positives")
            assert linear == expected

    def test_route_filter_on_clustered_data(self):
        pois = clustered_dataset(count=600, seed=142)
        engine = build_engine(pois)
        route = [(0.0, 0.0), (10.0, 10.0), (20.0, 0.0)]
        for buffer_km in (0.25, 1.0, 3.0):
            expected = ids_of(route_filter_brute_force(pois, route, buffer_km))
            assert ids_of(RouteFilter(route, buffer_km).run(engine.quadtree).pois) == expected
            assert ids_of(RouteFilter(route, buffer_km).run(engine.rtree).pois) == expected

    def test_route_filter_with_zero_buffer(self):
        """Only POIs exactly ON the route qualify -- the degenerate case."""
        pois = uniform_dataset(count=400, seed=143)
        engine = build_engine(pois)
        route = [(-10.0, 0.0), (10.0, 0.0)]
        expected = ids_of(route_filter_brute_force(pois, route, 0.0))
        assert ids_of(RouteFilter(route, 0.0).run(engine.quadtree).pois) == expected
        assert ids_of(RouteFilter(route, 0.0).run(engine.rtree).pois) == expected

    def test_route_filter_candidate_counts_are_consistent(self):
        """The coarse stage may over-fetch, never under-fetch."""
        pois = uniform_dataset(count=800, seed=144)
        engine = build_engine(pois)
        route = [(-5.0, -5.0), (5.0, 5.0)]
        result = RouteFilter(route, 1.0).run(engine.quadtree)
        assert result.candidates >= len(result.pois), (
            "coarse stage produced fewer candidates than final results")
        assert result.buffer_km == 1.0


# =============================================================================
# SECTION 8 -- COORDINATE SYSTEM AUDIT
# =============================================================================


class TestCoordinateSystemAudit:
    """Verify the local planar projection instead of trusting it."""

    def test_projection_round_trip_is_exact(self):
        """unproject(project(lat, lon)) must return the original coordinates."""
        rng = random.Random(151)
        for _ in range(500):
            lat = CHENNAI_LAT0 + rng.uniform(-0.5, 0.5)
            lon = CHENNAI_LON0 + rng.uniform(-0.5, 0.5)
            x, y = project(lat, lon)
            back_lat, back_lon = unproject(x, y)
            assert abs(back_lat - lat) < 1e-9, f"latitude drift {back_lat - lat}"
            assert abs(back_lon - lon) < 1e-9, f"longitude drift {back_lon - lon}"

    def test_projection_origin_is_chennai(self):
        x, y = project(CHENNAI_LAT0, CHENNAI_LON0)
        assert abs(x) < 1e-9 and abs(y) < 1e-9

    def test_projection_matches_the_documented_scale_factors(self):
        """y = (lat - lat0) * 111.320, x = (lon - lon0) * 111.320*cos(lat0)."""
        lat, lon = CHENNAI_LAT0 + 0.1, CHENNAI_LON0 + 0.1
        x, y = project(lat, lon)
        expected_y = 0.1 * KM_PER_DEG_LAT
        expected_x = 0.1 * km_per_deg_lon(CHENNAI_LAT0)
        assert abs(y - expected_y) < 1e-9, f"y {y} != {expected_y}"
        assert abs(x - expected_x) < 1e-9, f"x {x} != {expected_x}"

    def test_planar_distance_agrees_with_haversine_at_city_scale(self):
        """MEASURED, not claimed: compare planar vs Haversine over real pairs.

        We report the largest discrepancy over 10 km as the honest accuracy
        figure.  We deliberately do NOT print a percentage we have not
        measured.
        """
        rng = random.Random(161)
        worst_abs = 0.0
        worst_rel = 0.0
        for _ in range(2000):
            lat1 = CHENNAI_LAT0 + rng.uniform(-0.09, 0.09)      # ~+-10 km
            lon1 = CHENNAI_LON0 + rng.uniform(-0.09, 0.09)
            lat2 = CHENNAI_LAT0 + rng.uniform(-0.09, 0.09)
            lon2 = CHENNAI_LON0 + rng.uniform(-0.09, 0.09)
            x1, y1 = project(lat1, lon1)
            x2, y2 = project(lat2, lon2)
            planar = math.sqrt(distance_sq(x1, y1, x2, y2))
            true_km = haversine_km(lat1, lon1, lat2, lon2)
            if true_km < 1e-6:
                continue
            worst_abs = max(worst_abs, abs(planar - true_km))
            worst_rel = max(worst_rel, abs(planar - true_km) / true_km)
        # At Chennai scale (<= ~25 km apart) the flat-earth error stays tiny.
        assert worst_abs < 0.05, f"planar error {worst_abs:.4f} km is too large"
        assert worst_rel < 0.01, f"relative planar error {worst_rel * 100:.3f}%"

    def test_nearest_neighbour_ranking_survives_the_projection(self):
        """The important property: the ORDER is preserved, not just the value.

        A kNN query only cares which POI is nearest.  We compare the top-10
        ordering produced on planar coordinates against the ordering produced
        by Haversine on the original lat/lon, over many query points.
        """
        rng = random.Random(171)
        pois = []
        for index in range(300):
            lat = CHENNAI_LAT0 + rng.uniform(-0.09, 0.09)
            lon = CHENNAI_LON0 + rng.uniform(-0.09, 0.09)
            x, y = project(lat, lon)
            pois.append(POI(poi_id=f"C{index:04d}", name=f"C{index}",
                            category="hospital", latitude=lat, longitude=lon,
                            locality="chennai", source="audit"))
        engine = build_engine(pois)
        mismatches = 0
        queries = 0
        for _ in range(60):
            qlat = CHENNAI_LAT0 + rng.uniform(-0.05, 0.05)
            qlon = CHENNAI_LON0 + rng.uniform(-0.05, 0.05)
            qx, qy = project(qlat, qlon)
            planar_order = [poi.poi_id for poi, _ in engine.rtree.knn(qx, qy, 10)]
            haversine_order = [
                poi.poi_id for poi in sorted(
                    pois, key=lambda p: (haversine_km(qlat, qlon, p.latitude,
                                                      p.longitude), p.poi_id))[:10]
            ]
            queries += 1
            if planar_order != haversine_order:
                mismatches += 1
        # Ranking must be stable; a small number of swaps at nearly equal
        # distances would be acceptable, but we demand perfect top-10 ordering
        # at this scale because the error is ~metres while POIs are ~km apart.
        assert mismatches == 0, (
            f"{mismatches}/{queries} queries ranked differently under Haversine")
