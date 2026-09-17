"""
helpers.py -- shared dataset builders and invariant checkers for the test suite.

Nothing here is part of the "product"; it only exists so the four test modules
can express *what* they are checking instead of repeating boilerplate.

The datasets below deliberately cover the cases that break naive spatial code:
uniform, clustered, sparse, dense, duplicate coordinates, boundary-heavy
(points exactly on subdivision lines) and perfect grids.
"""

from __future__ import annotations

import random
from typing import Callable, Optional

from ..data.poi_model import POI, CATEGORIES
from ..structures.geometry import unproject
from ..structures.quadtree import QuadTree, QuadTreeNode
from ..structures.rtree import RTree, RTreeNode
from ..queries.baseline import brute_force_range, brute_force_knn
from ..queries.knn import knn_is_valid, knn_identical, knn_is_canonical

CATEGORY_KEYS = list(CATEGORIES.keys())


# ======================================================================
# Dataset builders
# ======================================================================

def make_poi(index: int, x: float, y: float, category: Optional[str] = None,
             source: str = "test") -> POI:
    lat, lon = unproject(x, y)
    if category is None:
        category = CATEGORY_KEYS[index % len(CATEGORY_KEYS)]
    return POI(poi_id=f"P{index:05d}", name=f"Test POI {index}", category=category,
               latitude=lat, longitude=lon, locality="test", source=source)


def uniform_dataset(count: int = 500, seed: int = 1, spread: float = 20.0) -> list[POI]:
    rng = random.Random(seed)
    return [make_poi(i, rng.uniform(-spread, spread), rng.uniform(-spread, spread))
            for i in range(count)]


def clustered_dataset(count: int = 500, clusters: int = 8, seed: int = 2,
                      spread: float = 20.0, radius: float = 0.8) -> list[POI]:
    rng = random.Random(seed)
    centres = [(rng.uniform(-spread, spread), rng.uniform(-spread, spread))
               for _ in range(clusters)]
    pois = []
    for i in range(count):
        cx, cy = centres[i % clusters]
        pois.append(make_poi(i, cx + rng.gauss(0, radius), cy + rng.gauss(0, radius)))
    return pois


def sparse_dataset(count: int = 60, seed: int = 3, spread: float = 400.0) -> list[POI]:
    """Very few points over a huge area -- most queries return nothing."""
    rng = random.Random(seed)
    return [make_poi(i, rng.uniform(-spread, spread), rng.uniform(-spread, spread))
            for i in range(count)]


def dense_dataset(count: int = 800, seed: int = 4, spread: float = 1.5) -> list[POI]:
    """Many points packed into a tiny area -- stresses subdivision/splitting."""
    rng = random.Random(seed)
    return [make_poi(i, rng.uniform(-spread, spread), rng.uniform(-spread, spread))
            for i in range(count)]


def duplicate_dataset(count: int = 120, seed: int = 5) -> list[POI]:
    """Roughly 60% of the points share EXACTLY the same coordinates."""
    rng = random.Random(seed)
    hotspots = [(0.0, 0.0), (5.0, 5.0), (-7.5, 2.5), (12.0, -3.0)]
    pois = []
    for i in range(count):
        if i % 5 < 3:                      # 3 out of 5 land on a hotspot
            x, y = hotspots[i % len(hotspots)]
        else:
            x, y = rng.uniform(-20, 20), rng.uniform(-20, 20)
        pois.append(make_poi(i, x, y))
    return pois


def near_duplicate_dataset(count: int = 100, seed: int = 6) -> list[POI]:
    """Coordinates that differ by ~1e-12 -- the floating-point danger zone.

    (The seed parameter keeps the signature consistent with the other
    generators; these coordinates are deterministic by construction.)
    """
    return [make_poi(i, 3.0 + i * 1e-12, -2.0 + i * 1e-12) for i in range(count)]


def grid_dataset(side: int = 16, spacing: float = 1.0) -> list[POI]:
    """A perfect grid: points land exactly on subdivision lines at many levels."""
    pois = []
    half = (side - 1) * spacing / 2.0
    index = 0
    for i in range(side):
        for j in range(side):
            pois.append(make_poi(index, -half + i * spacing, -half + j * spacing))
            index += 1
    return pois


def boundary_dataset() -> list[POI]:
    """Points placed exactly on powers of two, on the root border and at the
    exact centre -- the classic 'point on a subdivision line' trap."""
    coords = [-16.0, -8.0, -4.0, -2.0, -1.0, 0.0, 1.0, 2.0, 4.0, 8.0, 16.0]
    pois = []
    index = 0
    for x in coords:
        for y in coords:
            pois.append(make_poi(index, x, y))
            index += 1
    return pois


def sorted_order_dataset(count: int = 400, seed: int = 7) -> list[POI]:
    """Insertion in sorted x order is adversarial for many insert strategies."""
    rng = random.Random(seed)
    points = [(rng.uniform(-20, 20), rng.uniform(-20, 20)) for _ in range(count)]
    points.sort(key=lambda item: item[0])
    return [make_poi(i, x, y) for i, (x, y) in enumerate(points)]


def single_category_dataset(count: int = 300, seed: int = 8,
                            category: str = "hospital") -> list[POI]:
    rng = random.Random(seed)
    return [make_poi(i, rng.uniform(-20, 20), rng.uniform(-20, 20), category=category)
            for i in range(count)]


def identical_coordinate_tie_dataset(count: int = 24) -> list[POI]:
    """EXACT ties: every POI at the very same coordinate (distance 0).

    The (distance, poi_id) rule then fully determines the answer: the k
    smallest ids.  Any structure that breaks ties by "whatever order it met
    them" will fail.  Categories alternate so the category-filtered kNN can be
    checked with the same dataset.
    """
    pois: list[POI] = []
    for index in range(count):
        lat, lon = unproject(0.0, 0.0)
        pois.append(POI(poi_id=f"T{index:03d}", name=f"Tie POI {index}",
                        category="hospital" if index % 2 == 0 else "school",
                        latitude=lat, longitude=lon, locality="tie",
                        source="test_tie"))
    return pois


def shuffled_ids_tie_dataset(count: int = 24, seed: int = 31337) -> list[POI]:
    """POIs at the SAME coordinate whose ids are in SCRAMBLED order.

    Why this matters: Python's sort is stable, so with ascending ids a "sort by
    distance only" tie-break produces the same answer as the canonical
    (distance, poi_id) rule -- a broken tie-break would go undetected.  With
    scrambled ids the two rules disagree, which is exactly what mutation M12/M13
    in run_mutation_checks.py exploits.
    """
    rng = random.Random(seed)
    ids = [f"S{index:03d}" for index in range(count)]
    rng.shuffle(ids)
    pois: list[POI] = []
    for poi_id in ids:
        lat, lon = unproject(0.0, 0.0)
        pois.append(POI(poi_id=poi_id, name=f"Shuffled {poi_id}", category="hospital",
                        latitude=lat, longitude=lon, locality="tie",
                        source="test_tie_shuffled"))
    return pois


def near_equidistant_tie_dataset(per_hotspot: int = 12) -> list[POI]:
    """Two hotspots at the SAME nominal distance from the query point (5, 0).

        A = (-3, 4) and B = (13, 4) are both sqrt(80) km away, but after the
        latitude/longitude round trip they can differ by ~1e-12 km, so these
        are NEAR ties rather than bit-identical ones.  Used to check that all
        structures still agree on one answer -- whichever way the tiny
        floating-point difference falls.
    """
    pois: list[POI] = []
    for index in range(per_hotspot * 2):
        x, y = (-3.0, 4.0) if index % 2 == 0 else (13.0, 4.0)
        lat, lon = unproject(x, y)
        pois.append(POI(poi_id=f"N{index:03d}", name=f"Near-tie POI {index}",
                        category="hospital" if index % 2 == 0 else "school",
                        latitude=lat, longitude=lon, locality="tie",
                        source="test_near_tie"))
    return pois


def all_datasets() -> dict[str, list[POI]]:
    """Every dataset the correctness tests loop over."""
    return {
        "uniform_500": uniform_dataset(),
        "clustered_500": clustered_dataset(),
        "sparse_60": sparse_dataset(),
        "dense_800": dense_dataset(),
        "duplicates_120": duplicate_dataset(),
        "shuffled_ids_tie_24": shuffled_ids_tie_dataset(),
        "near_duplicates_100": near_duplicate_dataset(),
        "grid_16x16": grid_dataset(),
        "boundary_heavy_121": boundary_dataset(),
        "sorted_x_400": sorted_order_dataset(),
        "single_point": [make_poi(0, 1.0, 2.0)],
        "two_points": [make_poi(0, 1.0, 2.0), make_poi(1, -3.0, 4.0)],
        "empty": [],
    }


# ======================================================================
# Convenience builders
# ======================================================================

def build_quadtree(pois: list[POI], capacity: int = 4, max_depth: int = 20,
                   margin: float = 1.0) -> QuadTree:
    return QuadTree.from_points(pois, margin=margin, capacity=capacity,
                                max_depth=max_depth)


def build_rtree(pois: list[POI], max_entries: int = 8) -> RTree:
    tree = RTree(max_entries=max_entries)
    tree.insert_many(pois)
    return tree


# ======================================================================
# Invariant checkers -- they raise AssertionError with a clear message
# ======================================================================

def check_quadtree_invariants(tree: QuadTree, expected_size: Optional[int] = None) -> None:
    """Structural rules a correct point Quad Tree must satisfy."""
    if expected_size is not None:
        assert tree.size == expected_size, f"size {tree.size} != {expected_size}"

    seen_ids: dict[str, int] = {}
    total_points = 0

    def walk(node: QuadTreeNode) -> None:
        nonlocal total_points
        assert node.depth <= tree.max_depth, f"depth {node.depth} exceeds max_depth"

        if node.divided:
            assert len(node.children) == 4, "a divided node must have exactly 4 children"
            assert node.depth < tree.max_depth, "a node at max_depth must not subdivide"
            # The four children must tile the parent exactly (no gaps, no overlap).
            for child in node.children:
                assert child.parent is node, "child -> parent pointer is wrong"
                assert node.boundary.contains_rectangle(child.boundary), \
                    "child quadrant escapes the parent rectangle"
            quadrants = [child.boundary for child in node.children]
            assert abs(sum(q.area() for q in quadrants) - node.boundary.area()) < 1e-6, \
                "the four quadrants do not tile the parent exactly"
        else:
            # A leaf may exceed capacity ONLY at the maximum depth (that is the
            # duplicate-coordinate safety valve).
            if len(node.points) > tree.capacity:
                assert node.depth >= tree.max_depth, \
                    f"leaf with {len(node.points)} points at depth {node.depth} " \
                    f"(capacity {tree.capacity}) is not at max_depth"

        for poi in node.points:
            assert node.boundary.contains_point(poi.x, poi.y), \
                f"POI {poi.poi_id} stored outside the node rectangle"
            seen_ids[poi.poi_id] = seen_ids.get(poi.poi_id, 0) + 1
            total_points += 1

        for child in node.children:
            walk(child)

    walk(tree.root)
    assert total_points == tree.size, f"{total_points} stored points != size {tree.size}"
    duplicates = {key: count for key, count in seen_ids.items() if count > 1}
    assert not duplicates, f"POIs stored more than once: {list(duplicates.items())[:5]}"


def check_rtree_invariants(tree: RTree, expected_size: Optional[int] = None) -> None:
    """Structural rules a correct R-Tree must satisfy (the checkpoint list)."""
    if expected_size is not None:
        assert tree.size == expected_size, f"size {tree.size} != {expected_size}"
    if tree.size == 0:
        return

    # 1. every leaf at the same depth
    leaf_depths: set[int] = set()

    # 2./3. occupancy rules
    nodes = list(tree.iter_nodes())
    assert nodes, "tree has no nodes"

    def depth_of(node: RTreeNode) -> int:
        depth = 0
        current = node
        while current.parent is not None:
            depth += 1
            current = current.parent
        return depth

    seen_ids: dict[str, int] = {}
    leaf_poi_count = 0

    for node in nodes:
        depth = depth_of(node)
        entry_count = len(node.entries)

        if node is not tree.root:
            assert entry_count <= node.max_entries, \
                f"node #{node.node_id} holds {entry_count} > max {node.max_entries}"
            assert entry_count >= node.min_entries, \
                f"node #{node.node_id} holds {entry_count} < min {node.min_entries}"
        else:
            assert entry_count >= 1, "root is empty"
            assert entry_count <= node.max_entries or not node.is_leaf, \
                f"root holds {entry_count} > max {node.max_entries}"

        # 4. node MBR == union of entry MBRs, and internal entries match children
        union = None
        for entry in node.entries:
            union = entry.mbr.copy() if union is None else union.union(entry.mbr)
            if node.is_leaf:
                assert entry.poi is not None and entry.child is None, \
                    "leaf entry must hold a POI and no child"
                assert abs(entry.mbr.min_x - entry.mbr.max_x) < 1e-12, \
                    "leaf entry MBR must be a single point"
                assert entry.mbr.contains_point(entry.poi.x, entry.poi.y), \
                    "leaf entry MBR does not contain its POI"
                seen_ids[entry.poi.poi_id] = seen_ids.get(entry.poi.poi_id, 0) + 1
                leaf_poi_count += 1
            else:
                assert entry.child is not None and entry.poi is None, \
                    "internal entry must hold a child and no POI"
                assert entry.child.parent is node, \
                    f"child #{entry.child.node_id} has the wrong parent pointer"
                # entry MBR must contain (we keep it ==) the child's MBR
                assert entry.mbr.contains(entry.child.mbr), \
                    f"entry MBR does not contain child #{entry.child.node_id} MBR"
        if union is not None:
            assert abs(union.area() - node.mbr.area()) < 1e-9 and \
                   abs(union.min_x - node.mbr.min_x) < 1e-9 and \
                   abs(union.min_y - node.mbr.min_y) < 1e-9 and \
                   abs(union.max_x - node.mbr.max_x) < 1e-9 and \
                   abs(union.max_y - node.mbr.max_y) < 1e-9, \
                   f"node #{node.node_id} MBR is not the union of its entries"

        if node.is_leaf:
            leaf_depths.add(depth)

    assert len(leaf_depths) == 1, f"leaves are at different depths: {leaf_depths}"
    assert leaf_poi_count == tree.size, \
        f"{leaf_poi_count} POIs in leaves != size {tree.size}"
    duplicates = {key: count for key, count in seen_ids.items() if count > 1}
    assert not duplicates, f"POIs stored more than once: {list(duplicates.items())[:5]}"

    # 5. root MBR contains the whole dataset
    for node in nodes:
        if node.is_leaf:
            for entry in node.entries:
                assert tree.root.mbr.contains_point(entry.poi.x, entry.poi.y), \
                    "root MBR does not contain every POI"


# ======================================================================
# Query comparison helpers
# ======================================================================

def random_windows(pois: list[POI], count: int, seed: int = 11,
                   max_fraction: float = 0.6) -> list[tuple[float, float, float, float]]:
    """Random query rectangles spread over the data's bounding box."""
    if not pois:
        return [(0.0, 0.0, 1.0, 1.0)] * min(count, 3)
    rng = random.Random(seed)
    xs = [poi.x for poi in pois]
    ys = [poi.y for poi in pois]
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)
    span_x = max(1e-6, (max_x - min_x) * max_fraction)
    span_y = max(1e-6, (max_y - min_y) * max_fraction)
    windows = []
    for _ in range(count):
        cx = rng.uniform(min_x, max_x)
        cy = rng.uniform(min_y, max_y)
        w = rng.uniform(0.05, 1.0) * span_x
        h = rng.uniform(0.05, 1.0) * span_y
        windows.append((cx - w, cy - h, cx + w, cy + h))
    return windows


def random_query_points(pois: list[POI], count: int, seed: int = 12,
                        inside: bool = True) -> list[tuple[float, float]]:
    rng = random.Random(seed)
    if not pois:
        return [(0.0, 0.0)] * min(count, 3)
    xs = [poi.x for poi in pois]
    ys = [poi.y for poi in pois]
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)
    if inside:
        return [(rng.uniform(min_x, max_x), rng.uniform(min_y, max_y)) for _ in range(count)]
    pad = max(1.0, (max_x - min_x) * 0.5)
    return [(rng.uniform(min_x - pad, max_x + pad),
             rng.uniform(min_y - pad, max_y + pad)) for _ in range(count)]


def assert_range_matches(pois: list[POI], quadtree: QuadTree, rtree: RTree,
                         windows, accept: Optional[Callable[[POI], bool]] = None) -> None:
    """Brute force == Quad Tree == R-Tree for every window (set equality)."""
    for window in windows:
        truth = {poi.poi_id for poi in brute_force_range(pois, *window, accept)}
        quad_ids = {poi.poi_id for poi in quadtree.range_query(*window, accept=accept)}
        rtree_ids = {poi.poi_id for poi in rtree.range_query(*window, accept=accept)}
        assert quad_ids == truth, (
            f"Quad Tree range query mismatch on window {window}: "
            f"missing {sorted(truth - quad_ids)[:5]}, extra {sorted(quad_ids - truth)[:5]}")
        assert rtree_ids == truth, (
            f"R-Tree range query mismatch on window {window}: "
            f"missing {sorted(truth - rtree_ids)[:5]}, extra {sorted(rtree_ids - truth)[:5]}")


def assert_knn_matches(pois: list[POI], quadtree: QuadTree, rtree: RTree,
                       points, k_values=(1, 3, 5, 10),
                       accept: Optional[Callable[[POI], bool]] = None,
                       check_identical: bool = True) -> None:
    """Validate kNN answers against brute force using the documented rules.

    RULE 1 (validity) is always checked.  RULE 2/3 (identical, in order) is now
    checked ALWAYS as well: because every structure breaks ties by
    (distance, poi_id), there is a single correct ordered answer even when
    dozens of POIs are equidistant -- so a mismatch is a real bug, not a
    tie artefact.
    """
    for x, y in points:
        for k in k_values:
            truth = brute_force_knn(pois, x, y, k, accept)
            quad = quadtree.knn(x, y, k, accept=accept)
            rtree_result = rtree.knn(x, y, k, accept=accept)

            assert knn_is_valid(quad, pois, x, y, k, accept), \
                f"Quad Tree kNN is not a valid answer at ({x:.3f},{y:.3f}) k={k}: " \
                f"got {[p.poi_id for p, _ in quad]}"
            assert knn_is_valid(rtree_result, pois, x, y, k, accept), \
                f"R-Tree kNN is not a valid answer at ({x:.3f},{y:.3f}) k={k}: " \
                f"got {[p.poi_id for p, _ in rtree_result]}"

            if check_identical:
                assert knn_identical(quad, truth), \
                    f"Quad Tree kNN differs from brute force at ({x:.3f},{y:.3f}) k={k}: " \
                    f"{[p.poi_id for p, _ in quad]} != {[p.poi_id for p, _ in truth]}"
                assert knn_identical(rtree_result, truth), \
                    f"R-Tree kNN differs from brute force at ({x:.3f},{y:.3f}) k={k}: " \
                    f"{[p.poi_id for p, _ in rtree_result]} != {[p.poi_id for p, _ in truth]}"
                assert knn_is_canonical(quad, pois, x, y, k, accept)
                assert knn_is_canonical(rtree_result, pois, x, y, k, accept)
