"""
knn.py -- k-Nearest-Neighbour search: ground truth, comparison and teaching notes.

=============================================================================
THE ALGORITHM BOTH TREES USE (read this before the viva)
=============================================================================
Goal: given a query point q and a number k, return the k closest POIs.

Naive way (what we do NOT do inside the trees):
    compute the distance from q to every POI, sort, take the first k  -> O(n log n)

Smart way (branch and bound with a priority queue):

    1. Put the root in a MIN-HEAP keyed by "minimum possible distance from q to
       this node's region" (0 if q is inside the region).
    2. Pop the most promising node:
         * internal node -> push its children, each keyed by its own minimum
           possible distance;
         * leaf node     -> test its few POIs and update our answer list.
    3. Keep the answers in a MAX-HEAP of size k.  (Python's heapq is a
       min-heap, so we store NEGATED distances: the smallest element is then
       the *worst* of our current best answers, and "smallest" pops first.)
       WHY ONLY k ELEMENTS?  Because we only ever need to know the current
       k-th best distance to decide whether a new candidate is worth keeping;
       storing more would waste memory and slow the heap down.
    4. Stop as soon as the nearest unopened node is FARTHER than our current
       k-th best answer.  Everything below it is at least that far away, so no
       further point can enter the top k.

Step 4 is the "bound" in "branch and bound": the heap lets us explore branches
in the best order, and the bound lets us stop early.

=============================================================================
WHY A HEAP AND NOT A SORTED LIST?
=============================================================================
Inserting into / replacing the top of a k-element heap costs O(log k) and the
memory is O(k).  Re-sorting a growing list would cost O(k log k) per update.
More importantly, the heap lets us read the current worst answer in O(1)
(`heap[0]`), which is exactly the value the bounding test needs.

This module contains the shared GROUND TRUTH and COMPARISON helpers; the
per-tree implementations live in structures/quadtree.py and structures/rtree.py
so that each file can be read on its own.
"""

from __future__ import annotations

from typing import Callable, Optional

from ..data.poi_model import POI
from ..structures.geometry import distance_sq
from ..structures.quadtree import QuadTree
from ..structures.rtree import RTree
from .baseline import brute_force_knn, brute_force_range, LinearScanIndex, OneDimensionalIndex


def knn_ground_truth(pois: list[POI], x: float, y: float, k: int,
                     accept: Optional[Callable[[POI], bool]] = None
                     ) -> list[tuple[POI, float]]:
    """Reference answer computed by full scan (see baseline.brute_force_knn)."""
    return brute_force_knn(pois, x, y, k, accept)


def same_knn(result_a: list[tuple[POI, float]],
             result_b: list[tuple[POI, float]],
             tolerance: float = 1e-6) -> bool:
    """Are two kNN answers identical?

    Two answers count as identical when they contain the same POIs in the same
    order and every distance agrees to within `tolerance` km.  We compare
    distances as well as ids so that a bug which finds the right POIs but
    computes the wrong distance is still caught.
    """
    if len(result_a) != len(result_b):
        return False
    for (poi_a, dist_a), (poi_b, dist_b) in zip(result_a, result_b):
        if poi_a.poi_id != poi_b.poi_id:
            return False
        if abs(dist_a - dist_b) > tolerance:
            return False
    return True


def same_set(result_a: list[POI], result_b: list[POI]) -> bool:
    """Are two range-query answers the same SET of POIs (order irrelevant)?"""
    return {poi.poi_id for poi in result_a} == {poi.poi_id for poi in result_b}


# =============================================================================
# TIE HANDLING -- read this before trusting any kNN comparison
# =============================================================================
# Two different POIs can be EXACTLY the same distance from the query point
# (e.g. duplicate coordinates, or points placed symmetrically / on a grid).
# When the tie straddles the k-th position, more than one answer is correct:
# "these 5 hospitals" may be any 5 of the 7 that are 3.2 km away.
#
# Our documented tie-breaking rule is therefore:
#
#   RULE 1 (must always hold):  an answer is VALID if it returns k distinct
#       POIs, every reported distance equals that POI's true distance, and the
#       multiset of reported distances equals the multiset of the k smallest
#       true distances in the collection.  Implementation order is irrelevant,
#       so any tie-break is accepted.
#
#   RULE 2 (checked when possible):  if the k-th and (k+1)-th true distances
#       differ, the answer is UNIQUE, and we additionally require the POI ids
#       to match the brute-force answer exactly, in the same order.
#
#   RULE 3 (deterministic tie-break, ALWAYS enforced):  every structure ranks
#       candidates by (distance, poi_id) -- nearer wins, and equidistant POIs
#       are ordered by ascending poi_id.  The rule lives in ONE place
#       (structures/candidate.py: RankedCandidate) and is used by the Quad
#       Tree, the R-Tree, the linear scan and the 1D index alike, so ties can
#       no longer make two structures return different "correct" answers.
#       RULE 3 is therefore checked unconditionally by the tests.
#
# Tests use all three rules (see knn_is_valid / knn_identical /
# knn_is_canonical).
# =============================================================================

def knn_distances_sorted(pois: list[POI], x: float, y: float,
                         accept: Optional[Callable[[POI], bool]] = None) -> list[tuple[float, str]]:
    """Every (distance, poi_id) pair, sorted by distance then id (deterministic)."""
    scored = [(distance_sq(x, y, poi.x, poi.y) ** 0.5, poi.poi_id)
              for poi in pois if accept is None or accept(poi)]
    scored.sort(key=lambda item: (item[0], item[1]))
    return scored


def knn_canonical_ids(pois: list[POI], x: float, y: float, k: int,
                      accept: Optional[Callable[[POI], bool]] = None) -> list[str]:
    """The answer every structure MUST return: sorted by (distance, poi_id)."""
    return [poi_id for _, poi_id in knn_distances_sorted(pois, x, y, accept)[:k]]


def knn_is_canonical(result: list[tuple[POI, float]], pois: list[POI],
                     x: float, y: float, k: int,
                     accept: Optional[Callable[[POI], bool]] = None) -> bool:
    """RULE 3: does `result` equal the deterministic (distance, poi_id) answer?"""
    return [poi.poi_id for poi, _ in result] == knn_canonical_ids(pois, x, y, k, accept)


def knn_is_valid(result: list[tuple[POI, float]], pois: list[POI],
                 x: float, y: float, k: int,
                 accept: Optional[Callable[[POI], bool]] = None,
                 tol: float = 1e-6) -> bool:
    """RULE 1: is `result` a valid kNN answer, whatever tie-break was used?"""
    expected = knn_distances_sorted(pois, x, y, accept)[:k]
    if len(result) != len(expected):
        return False

    # Reported distances must match the true distances, and ids must be unique.
    seen: set[str] = set()
    for poi, reported in result:
        if poi.poi_id in seen:
            return False
        seen.add(poi.poi_id)
        true_distance = distance_sq(x, y, poi.x, poi.y) ** 0.5
        if abs(true_distance - reported) > tol:
            return False

    # The multiset of distances must equal the k smallest true distances.
    got = sorted(dist for dist, _ in
                 ((distance_sq(x, y, poi.x, poi.y) ** 0.5, poi.poi_id) for poi, _ in result))
    want = sorted(dist for dist, _ in expected)
    if len(got) != len(want):
        return False
    return all(abs(a - b) <= tol for a, b in zip(got, want))


def knn_identical(result: list[tuple[POI, float]],
                  reference: list[tuple[POI, float]], tol: float = 1e-6) -> bool:
    """RULE 2: exactly the same POIs, in the same order, same distances."""
    return same_knn(reference, result, tol)


def knn_has_boundary_tie(pois: list[POI], x: float, y: float, k: int,
                         accept: Optional[Callable[[POI], bool]] = None,
                         tol: float = 1e-6) -> bool:
    """Does the tie straddle position k?  If not, the answer is unique."""
    scored = knn_distances_sorted(pois, x, y, accept)
    if len(scored) <= k:
        return False
    return abs(scored[k - 1][0] - scored[k][0]) <= tol


def compare_knn(pois: list[POI],
                quadtree: Optional[QuadTree],
                rtree: Optional[RTree],
                x: float, y: float, k: int,
                accept: Optional[Callable[[POI], bool]] = None) -> dict:
    """Run the same kNN query on every structure and check agreement.

    Returns a dict ready for the /api/verify endpoint and used by
    tests/test_queries.py.  `agree` is the single most important boolean in the
    whole project: if it is False the project is NOT allowed to claim any
    speed-up.
    """
    linear = LinearScanIndex(pois)
    oned = OneDimensionalIndex(pois)

    truth = brute_force_knn(pois, x, y, k, accept)
    quad = quadtree.knn(x, y, k, accept=accept) if quadtree else []
    rtree_result = rtree.knn(x, y, k, accept=accept) if rtree else []
    scan = linear.knn(x, y, k, accept)
    oned_result = oned.knn(x, y, k, accept)

    # VALIDATION (see the big comment block above):
    #   *_valid       -> RULE 1: a mathematically correct answer.
    #   *_identical   -> RULE 2/3: exactly the reference answer, in order.
    #                    Thanks to the deterministic (distance, poi_id)
    #                    tie-break this must now hold ALWAYS, ties or not.
    tie = knn_has_boundary_tie(pois, x, y, k, accept)

    quad_valid = knn_is_valid(quad, pois, x, y, k, accept) if quadtree else True
    rtree_valid = knn_is_valid(rtree_result, pois, x, y, k, accept) if rtree else True
    scan_valid = knn_is_valid(scan, pois, x, y, k, accept)
    oned_valid = knn_is_valid(oned_result, pois, x, y, k, accept)

    quad_canonical = knn_is_canonical(quad, pois, x, y, k, accept) if quadtree else True
    rtree_canonical = knn_is_canonical(rtree_result, pois, x, y, k, accept) if rtree else True
    scan_canonical = knn_is_canonical(scan, pois, x, y, k, accept)
    oned_canonical = knn_is_canonical(oned_result, pois, x, y, k, accept)

    return {
        "k": k,
        "query": {"x": round(x, 6), "y": round(y, 6)},
        "brute_force": [poi.poi_id for poi, _ in truth],
        "quadtree": [poi.poi_id for poi, _ in quad],
        "rtree": [poi.poi_id for poi, _ in rtree_result],
        "linear_scan": [poi.poi_id for poi, _ in scan],
        "one_d_index": [poi.poi_id for poi, _ in oned_result],
        "tie_at_boundary": tie,
        "quadtree_valid": quad_valid,
        "rtree_valid": rtree_valid,
        "linear_valid": scan_valid,
        "one_d_valid": oned_valid,
        "quadtree_identical": knn_identical(quad, truth) if quadtree else True,
        "rtree_identical": knn_identical(rtree_result, truth) if rtree else True,
        "linear_identical": knn_identical(scan, truth),
        "one_d_identical": knn_identical(oned_result, truth),
        "quadtree_canonical": quad_canonical,
        "rtree_canonical": rtree_canonical,
        "linear_canonical": scan_canonical,
        "one_d_canonical": oned_canonical,
        # "matches" is kept as the plain-English "is this answer correct?"
        "quadtree_matches": quad_valid,
        "rtree_matches": rtree_valid,
        "linear_matches": scan_valid,
        "one_d_matches": oned_valid,
        "all_canonical": (quad_canonical and rtree_canonical
                          and scan_canonical and oned_canonical),
        "agree": (quad_valid and rtree_valid and scan_valid and oned_valid
                  and quad_canonical and rtree_canonical
                  and scan_canonical and oned_canonical),
        "distances": [round(dist, 4) for _, dist in truth],
    }


def compare_range(pois: list[POI],
                  quadtree: Optional[QuadTree],
                  rtree: Optional[RTree],
                  min_x: float, min_y: float, max_x: float, max_y: float,
                  accept: Optional[Callable[[POI], bool]] = None) -> dict:
    """Same idea as `compare_knn` but for rectangle queries (set comparison)."""
    linear = LinearScanIndex(pois)
    oned = OneDimensionalIndex(pois)

    truth = brute_force_range(pois, min_x, min_y, max_x, max_y, accept)
    quad = quadtree.range_query(min_x, min_y, max_x, max_y, accept=accept) if quadtree else []
    rtree_result = rtree.range_query(min_x, min_y, max_x, max_y, accept=accept) if rtree else []
    scan = linear.range_query(min_x, min_y, max_x, max_y, accept)
    oned_result = oned.range_query(min_x, min_y, max_x, max_y, accept)

    return {
        "window": {"min_x": round(min_x, 6), "min_y": round(min_y, 6),
                   "max_x": round(max_x, 6), "max_y": round(max_y, 6)},
        "brute_force": sorted(poi.poi_id for poi in truth),
        "quadtree": sorted(poi.poi_id for poi in quad),
        "rtree": sorted(poi.poi_id for poi in rtree_result),
        "linear_scan": sorted(poi.poi_id for poi in scan),
        "one_d_index": sorted(poi.poi_id for poi in oned_result),
        "counts": {
            "brute_force": len(truth),
            "quadtree": len(quad),
            "rtree": len(rtree_result),
            "linear_scan": len(scan),
            "one_d_index": len(oned_result),
        },
        "quadtree_matches": same_set(truth, quad),
        "rtree_matches": same_set(truth, rtree_result),
        "linear_matches": same_set(truth, scan),
        "one_d_matches": same_set(truth, oned_result),
        "agree": (same_set(truth, quad) if quadtree else True)
                 and (same_set(truth, rtree_result) if rtree else True)
                 and same_set(truth, scan)
                 and same_set(truth, oned_result),
    }
