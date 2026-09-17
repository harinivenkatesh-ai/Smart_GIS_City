"""
route_filter.py -- "find everything along this road / route".

PROBLEM
-------
Given a polyline (a route A -> B -> C -> D) and a corridor width (say 1 km),
return every POI that lies within that corridor.

WHY TWO STAGES?
---------------
The exact test ("is this point within `buffer` km of this line segment?")
needs a square root and some arithmetic, and doing it for all n POIs is fine
once but not in a loop.  The exact test is also impossible to answer with a
plain range query, because a corridor is a bent shape, not a rectangle.

So we use the classic spatial two-stage filter:

    STAGE 1 -- COARSE (cheap, may return false positives)
        Build one rectangle that covers the whole route, grow it by the
        buffer, and ask the spatial index for everything inside.
        The index does the heavy lifting with whatever pruning it provides.
        (Careful: that is NOT a guaranteed O(log n) -- see
        docs/COMPLEXITY_ANALYSIS.md.  The measured numbers are what matter.)

    STAGE 2 -- EXACT (only on the survivors)
        For each candidate, compute the true point-to-segment distance to
        every segment of the route and keep it only if the minimum is
        <= buffer.

Stage 1 can never lose a real answer (the corridor is entirely inside the
padded rectangle), so correctness is preserved; stage 2 only removes the
false positives that stage 1 let through.  The visualiser shows both numbers
("candidates from the index" vs "POIs actually in the corridor"), which is a
nice demonstration of how much work the index saved.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Iterable, Optional, Protocol

from ..data.poi_model import POI
from ..structures.geometry import point_to_segment_distance_sq
from ..structures.mbr import MBR


class SpatialIndex(Protocol):  # pragma: no cover - structural typing only
    """Anything that can answer a rectangle query.

    `Protocol` here just documents the contract: QuadTree, RTree,
    LinearScanIndex and OneDimensionalIndex all satisfy it, which is why the
    route filter can be benchmarked across all of them.
    """

    def range_query(self, min_x: float, min_y: float, max_x: float, max_y: float,
                    accept: Optional[Callable[[POI], bool]] = None) -> list[POI]:
        ...


@dataclass
class RouteFilterResult:
    """Everything the UI needs to explain the two-stage process."""

    pois: list[POI] = field(default_factory=list)          # POIs with distances
    distances: dict[str, float] = field(default_factory=dict)   # poi_id -> km from route
    candidates: int = 0            # stage 1 output size
    matches: int = 0               # stage 2 output size
    bounding_box: Optional[MBR] = None
    buffer_km: float = 0.0
    segments: int = 0

    def to_dict(self) -> dict:
        return {
            "candidates": self.candidates,
            "matches": self.matches,
            "buffer_km": round(self.buffer_km, 3),
            "segments": self.segments,
            "bounding_box": self.bounding_box.to_dict() if self.bounding_box else None,
        }


class RouteFilter:
    """Two-stage corridor query, independent of which index is used."""

    def __init__(self, route_points: Iterable[tuple[float, float]], buffer_km: float) -> None:
        # route_points are (x, y) pairs in projected km.
        self.route_points: list[tuple[float, float]] = [
            (float(px), float(py)) for px, py in route_points
        ]
        self.buffer_km = float(buffer_km)
        if len(self.route_points) < 2:
            raise ValueError("a route needs at least two points")
        if self.buffer_km < 0:
            raise ValueError("buffer must be >= 0")

    # -- stage 1 --------------------------------------------------------

    def coarse_bounding_box(self) -> MBR:
        """The padded rectangle that is guaranteed to contain the corridor."""
        xs = [px for px, _ in self.route_points]
        ys = [py for _, py in self.route_points]
        return MBR(min(xs) - self.buffer_km, min(ys) - self.buffer_km,
                   max(xs) + self.buffer_km, max(ys) + self.buffer_km)

    # -- stage 2 --------------------------------------------------------

    def distance_to_route_km(self, x: float, y: float) -> float:
        """Exact distance from a point to the nearest segment of the route."""
        best_sq = float("inf")
        for (ax, ay), (bx, by) in self.iter_segments():
            dist_sq = point_to_segment_distance_sq(x, y, ax, ay, bx, by)
            if dist_sq < best_sq:
                best_sq = dist_sq
                if best_sq == 0.0:
                    break
        return best_sq ** 0.5

    def iter_segments(self):
        points = self.route_points
        for i in range(len(points) - 1):
            yield points[i], points[i + 1]

    # -- full query -----------------------------------------------------

    def run(self, index: SpatialIndex,
            accept: Optional[Callable[[POI], bool]] = None) -> RouteFilterResult:
        """Stage 1 (index) then stage 2 (exact geometry)."""
        bbox = self.coarse_bounding_box()

        # ---- STAGE 1: coarse spatial pruning --------------------------
        candidates = index.range_query(bbox.min_x, bbox.min_y, bbox.max_x, bbox.max_y,
                                       accept=accept)

        # ---- STAGE 2: exact point-to-segment verification -------------
        buffer_sq = self.buffer_km * self.buffer_km
        result = RouteFilterResult(
            candidates=len(candidates),
            buffer_km=self.buffer_km,
            bounding_box=bbox,
            segments=len(self.route_points) - 1,
        )
        scored: list[tuple[float, POI]] = []
        for poi in candidates:
            best_sq = float("inf")
            for (ax, ay), (bx, by) in self.iter_segments():
                dist_sq = point_to_segment_distance_sq(poi.x, poi.y, ax, ay, bx, by)
                if dist_sq < best_sq:
                    best_sq = dist_sq
            if best_sq <= buffer_sq:
                scored.append((best_sq, poi))
        scored.sort(key=lambda item: item[0])
        result.pois = [poi for _, poi in scored]
        result.distances = {poi.poi_id: dist_sq ** 0.5 for dist_sq, poi in scored}
        result.matches = len(result.pois)
        return result


def route_filter_brute_force(pois: list[POI],
                             route_points: Iterable[tuple[float, float]],
                             buffer_km: float,
                             accept: Optional[Callable[[POI], bool]] = None) -> list[POI]:
    """Ground truth for the route filter: test every POI, no index at all.

    Used by the correctness tests to prove that the two-stage version returns
    exactly the same set (ordering by distance included).
    """
    route_points = [(float(px), float(py)) for px, py in route_points]
    buffer_sq = buffer_km * buffer_km
    scored: list[tuple[float, POI]] = []
    for poi in pois:
        if accept is not None and not accept(poi):
            continue
        best_sq = float("inf")
        for i in range(len(route_points) - 1):
            ax, ay = route_points[i]
            bx, by = route_points[i + 1]
            dist_sq = point_to_segment_distance_sq(poi.x, poi.y, ax, ay, bx, by)
            if dist_sq < best_sq:
                best_sq = dist_sq
        if best_sq <= buffer_sq:
            scored.append((best_sq, poi))
    scored.sort(key=lambda item: item[0])
    return [poi for _, poi in scored]
