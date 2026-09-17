"""
candidate.py -- the ONE rule that decides which POIs win a kNN query.

WHY THIS FILE EXISTS
--------------------
With duplicate coordinates (or any symmetric layout) many POIs can be at
EXACTLY the same distance from the query point.  If each structure broke those
ties however it happened to meet them, the Quad Tree, the R-Tree and the
brute-force reference could all return *correct* but *different* top-k lists —
which looks like a bug to an examiner and makes the benchmark impossible to
verify rigorously.

So the whole project uses one published ordering:

        A candidate is BETTER if  (distance, poi_id)  is smaller.

    nearer beats farther; equidistant POIs are ordered by poi_id (ascending).

Both trees need the same rule in two different shapes:
    * `is_better_than()` — the human-readable comparison used when a new
      candidate tries to evict the current worst answer;
    * `__lt__()` — the *reverse* of that, because Python's `heapq` is a
      MIN-heap and we need the WORST candidate at index 0 so that evicting it
      costs O(log k).  ("worse" must therefore compare as "smaller".)

Both methods are defined here, once, so the Quad Tree, the R-Tree and the
brute-force reference cannot drift apart.
"""

from __future__ import annotations

from typing import Any


class RankedCandidate:
    """A kNN candidate (POI + distance) that knows how to compare itself."""

    __slots__ = ("dist_sq", "poi_id", "poi")

    def __init__(self, dist_sq: float, poi: Any) -> None:
        self.dist_sq = dist_sq          # SQUARED distance (no sqrt until the end)
        self.poi_id = poi.poi_id        # cached: tie-break key
        self.poi = poi

    # -- the published ordering ----------------------------------------

    def is_better_than(self, other: "RankedCandidate") -> bool:
        """True if `self` should beat `other` in the final ranking.

        (distance, poi_id) ascending: nearer wins; equal distance -> the
        smaller poi_id wins.  Deterministic for every structure.
        """
        if self.dist_sq != other.dist_sq:
            return self.dist_sq < other.dist_sq
        return self.poi_id < other.poi_id

    def __lt__(self, other: "RankedCandidate") -> bool:
        """Heap order: the WORST candidate must sit at index 0.

        `heapq` keeps the SMALLEST element at index 0, so we deliberately
        reverse the published ordering: "worse" behaves as "smaller".
        """
        return other.is_better_than(self)

    def sort_key(self) -> tuple[float, str]:
        """Key that reproduces the published ordering with a normal sort."""
        return (self.dist_sq, self.poi_id)

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"RankedCandidate({self.poi_id}, dist_sq={self.dist_sq:.6f})"
