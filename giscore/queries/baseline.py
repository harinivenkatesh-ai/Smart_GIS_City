"""
baseline.py -- the "before" picture: what you would do WITHOUT a spatial index.

Everything a Quad Tree or R-Tree does has to be compared against something.
We implement two baselines that a student would realistically write:

1. LinearScanIndex
      Keep the POIs in a plain Python list and test every single one.
      Cost: O(n) per query, always.  Simple, always correct, hopeless at scale.

2. OneDimensionalIndex  (a SIMULATED "database index")
      Real databases (MySQL, PostgreSQL without PostGIS) can only index ONE
      dimension efficiently with a B-Tree.  The usual trick is therefore:
          * keep the rows sorted by x (that is the "index"),
          * use binary search (bisect) to jump straight to the slice of rows
            whose x lies inside the query window,
          * then filter that slice by y.
      Cost: O(log n + m + r) where m = rows in the x-slice and r = matches.
      Better than O(n) when the window is narrow, but useless when it is wide
      (then m ~ n).

      IMPORTANT ACADEMIC NOTE: this is a *simplified teaching model* of a 1D
      index, not a real database engine.  We do not claim to have benchmarked
      PostgreSQL/PostGIS.  It exists to answer the viva question "couldn't you
      just use a normal database index?" with measured numbers.
"""

from __future__ import annotations

import bisect
from typing import Callable, Iterable, Optional

from ..data.poi_model import POI
from ..structures.geometry import distance_sq
from ..visualization.tracer import QueryTrace


# ======================================================================
# Ground truth (also used by the correctness tests)
# ======================================================================

def brute_force_range(pois: list[POI], min_x: float, min_y: float,
                      max_x: float, max_y: float,
                      accept: Optional[Callable[[POI], bool]] = None) -> list[POI]:
    """Scan every POI and keep the ones inside the rectangle.

    This is the reference answer: it is obviously correct because it makes no
    assumptions at all.  Every tree query is checked against it.
    """
    result = []
    for poi in pois:
        if (min_x <= poi.x <= max_x) and (min_y <= poi.y <= max_y):
            if accept is None or accept(poi):
                result.append(poi)
    return result


def brute_force_knn(pois: list[POI], x: float, y: float, k: int,
                    accept: Optional[Callable[[POI], bool]] = None
                    ) -> list[tuple[POI, float]]:
    """Scan every POI, compute every distance, sort, keep the first k.

    O(n log n) because of the sort (O(n) if a heap is used).  Correct by
    construction -- this is the ground truth the trees must reproduce exactly.

    The sort key is (distance, poi_id): the SAME deterministic tie-break the
    Quad Tree and the R-Tree use (structures/candidate.py), so that a tie never
    produces different "correct" answers in different structures.
    """
    scored: list[tuple[float, POI]] = []
    for poi in pois:
        if accept is not None and not accept(poi):
            continue
        scored.append((distance_sq(x, y, poi.x, poi.y), poi))
    scored.sort(key=lambda item: (item[0], item[1].poi_id))
    return [(poi, dist_sq ** 0.5) for dist_sq, poi in scored[:k]]


# ======================================================================
# 1. Linear scan
# ======================================================================

class LinearScanIndex:
    """The naive baseline: a list, and a loop over all of it."""

    name = "Linear Scan"

    def __init__(self, pois: Optional[Iterable[POI]] = None) -> None:
        self.pois: list[POI] = list(pois) if pois else []

    def insert(self, poi: POI) -> bool:
        self.pois.append(poi)
        return True

    def range_query(self, min_x: float, min_y: float, max_x: float, max_y: float,
                    accept: Optional[Callable[[POI], bool]] = None,
                    trace: Optional["QueryTrace"] = None) -> list[POI]:
        # The trace argument exists so that ALL indexes share one call
        # signature (see the "equivalent query semantics" rule in the project
        # brief).  A linear scan has no nodes to prune, and it tests every
        # single point -- which is exactly the number we want to display next
        # to the trees' much smaller counters.
        if trace is not None:
            trace.examine(len(self.pois))
        return brute_force_range(self.pois, min_x, min_y, max_x, max_y, accept)

    def knn(self, x: float, y: float, k: int,
            accept: Optional[Callable[[POI], bool]] = None,
            trace: Optional["QueryTrace"] = None) -> list[tuple[POI, float]]:
        if trace is not None:
            trace.examine(len(self.pois))
        return brute_force_knn(self.pois, x, y, k, accept)

    def __len__(self) -> int:
        return len(self.pois)

    def stats(self) -> dict:
        return {"structure": "LinearScan", "size": len(self.pois)}


# ======================================================================
# 2. Simulated 1D (B-Tree style) index on the x coordinate
# ======================================================================

class OneDimensionalIndex:
    """Sort by x, binary-search the x-window, then filter by y.

    Mirrors what a single-column database index can do.  Two queries are
    implemented:

    * range_query: bisect twice -> O(log n + m)
    * knn: expanding square search using the sorted x array -> O(log n + m)
      where m is the number of rows whose x fell inside the final window.
    """

    name = "1D Index (sorted by X)"

    def __init__(self, pois: Optional[Iterable[POI]] = None) -> None:
        self.pois: list[POI] = sorted(pois or [], key=lambda poi: poi.x)
        self._xs: list[float] = [poi.x for poi in self.pois]
        self._dirty = False

    # -- maintenance ---------------------------------------------------

    def _rebuild_if_dirty(self) -> None:
        if self._dirty:
            self.pois.sort(key=lambda poi: poi.x)
            self._xs = [poi.x for poi in self.pois]
            self._dirty = False

    def insert(self, poi: POI) -> bool:
        # A real B-Tree inserts in O(log n).  Re-sorting would be O(n log n),
        # so we insert in the correct position with bisect (O(n) memmove, but
        # no comparison work) -- close enough to a real index for teaching.
        self._rebuild_if_dirty()
        index = bisect.bisect_left(self._xs, poi.x)
        self.pois.insert(index, poi)
        self._xs.insert(index, poi.x)
        return True

    # -- queries -------------------------------------------------------

    def range_query(self, min_x: float, min_y: float, max_x: float, max_y: float,
                    accept: Optional[Callable[[POI], bool]] = None,
                    trace: Optional[QueryTrace] = None) -> list[POI]:
        """Binary search the x-slice, then filter by y inside that slice.

        Why this can still be slow: if the query window is wide in x, the
        slice is almost the whole table and we are back to O(n) -- merely with
        extra bookkeeping.  A spatial index does not have that weakness.
        """
        self._rebuild_if_dirty()
        if not self.pois:
            return []
        left = bisect.bisect_left(self._xs, min_x)
        right = bisect.bisect_right(self._xs, max_x)
        if trace is not None:
            trace.examine(right - left)      # every row in the x-slice is tested
        results = []
        for poi in self.pois[left:right]:
            if min_y <= poi.y <= max_y:
                if accept is None or accept(poi):
                    results.append(poi)
        return results

    def knn(self, x: float, y: float, k: int,
            accept: Optional[Callable[[POI], bool]] = None,
            trace: Optional[QueryTrace] = None) -> list[tuple[POI, float]]:
        """Expanding-window kNN on a 1D index.

        1. Start with a small half-window w around the query x.
        2. Collect every row with |row.x - qx| <= w using bisect.
        3. If we do not yet have k answers, or the window is still smaller
           than our k-th best distance, DOUBLE w and repeat.

        Why is step 3's second condition needed?  A row outside the window has
        |dx| > w, so its distance is at least w.  Once w >= (k-th best distance)
        any row outside the window is at least as far as our k-th answer and
        can be ignored -- the result is then exact, not approximate.
        """
        self._rebuild_if_dirty()
        if k <= 0 or not self.pois:
            return []

        w = 0.5  # km, initial half-window
        best: list[tuple[float, POI]] = []
        while True:
            left = bisect.bisect_left(self._xs, x - w)
            right = bisect.bisect_right(self._xs, x + w)
            candidates = self.pois[left:right]
            if trace is not None:
                trace.examine(len(candidates))
            best = []
            for poi in candidates:
                if accept is not None and not accept(poi):
                    continue
                best.append((distance_sq(x, y, poi.x, poi.y), poi))
            # Same deterministic tie-break as every other structure.
            best.sort(key=lambda item: (item[0], item[1].poi_id))

            have_enough = len(best) >= k
            window_safe = len(best) >= k and (w * w) >= best[k - 1][0]
            if (have_enough and window_safe) or w > 1e6:
                break
            w *= 2.0

        return [(poi, dist_sq ** 0.5) for dist_sq, poi in best[:k]]

    def __len__(self) -> int:
        return len(self.pois)

    def stats(self) -> dict:
        return {"structure": "OneDimensionalIndex", "size": len(self.pois)}
