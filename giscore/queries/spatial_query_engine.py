"""
spatial_query_engine.py -- the service layer the website talks to.

WHY THIS FILE EXISTS
--------------------
The Quad Tree and the R-Tree have deliberately different internals, but they
must be *usable* in the same way, otherwise a fair comparison is impossible.
SpatialQueryEngine exposes one API:

    point_location()    -> what is at / near this coordinate?
    nearest_neighbor()  -> k closest POIs (optionally of one category)
    range_query()       -> everything inside a rectangle
    route_filter()      -> everything inside a corridor
    dynamic_insert()    -> add a POI at runtime, no rebuild
    category_filter()   -> all POIs of one category

...and each of them takes `index = "quadtree" | "rtree" | "linear" | "oned"`.
The SAME query can therefore be executed on every structure, which is what
makes the benchmark section honest.

The engine also owns the timing (time.perf_counter, the highest resolution
timer Python has) and returns it in every result so the UI can display real
measured numbers.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Callable, Iterable, Optional

from ..data.poi_model import POI, CATEGORIES, category_label
from ..structures.geometry import project, unproject
from ..structures.quadtree import QuadTree
from ..structures.rtree import RTree
from ..visualization.tracer import QueryTrace
from .baseline import LinearScanIndex, OneDimensionalIndex
from .knn import compare_knn, compare_range
from .route_filter import RouteFilter, RouteFilterResult

INDEX_CHOICES = ("quadtree", "rtree", "linear", "oned")

INDEX_LABELS = {
    "quadtree": "Quad Tree",
    "rtree": "R-Tree",
    "linear": "Linear Scan",
    "oned": "1D Index (sorted by X)",
}


@dataclass
class QueryResult:
    """A uniform answer object for every query type."""

    query_type: str
    index: str
    index_label: str
    items: list[dict] = field(default_factory=list)     # POI dicts (+ distance_km)
    count: int = 0
    elapsed_ms: float = 0.0
    nodes_visited: Optional[int] = None
    nodes_pruned: Optional[int] = None
    points_examined: Optional[int] = None
    candidates_examined: Optional[int] = None
    total_points: int = 0
    explanation: list[str] = field(default_factory=list)
    trace: Optional[dict] = None
    extra: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "query_type": self.query_type,
            "index": self.index,
            "index_label": self.index_label,
            "items": self.items,
            "count": self.count,
            "elapsed_ms": round(self.elapsed_ms, 4),
            "nodes_visited": self.nodes_visited,
            "nodes_pruned": self.nodes_pruned,
            "points_examined": self.points_examined,
            "candidates_examined": self.candidates_examined,
            "total_points": self.total_points,
            "explanation": self.explanation,
            "trace": self.trace,
            "extra": self.extra,
        }


class SpatialQueryEngine:
    """Holds the POI collection and one instance of every index."""

    def __init__(self,
                 pois: Optional[Iterable[POI]] = None,
                 quad_capacity: int = 4,
                 quad_max_depth: int = 20,
                 rtree_max_entries: int = 8,
                 boundary_margin: float = 5.0) -> None:
        self.quad_capacity = quad_capacity
        self.quad_max_depth = quad_max_depth
        self.rtree_max_entries = rtree_max_entries
        self.boundary_margin = boundary_margin

        self.pois: list[POI] = []
        self.quadtree: Optional[QuadTree] = None
        self.rtree: Optional[RTree] = None
        self.linear: LinearScanIndex = LinearScanIndex()
        self.oned: OneDimensionalIndex = OneDimensionalIndex()

        if pois is not None:
            self.build(pois)

    # ==================================================================
    # construction / maintenance
    # ==================================================================

    def build(self, pois: Iterable[POI]) -> None:
        """(Re)build every index from scratch.  Called once at startup."""
        self.pois = list(pois)
        # from_points() chooses a square root rectangle that contains all
        # points with some margin, so ordinary dynamic inserts still fit.
        self.quadtree = QuadTree.from_points(
            self.pois, margin=self.boundary_margin,
            capacity=self.quad_capacity, max_depth=self.quad_max_depth)
        self.rtree = RTree(max_entries=self.rtree_max_entries)
        self.rtree.insert_many(self.pois)
        self.linear = LinearScanIndex(self.pois)
        self.oned = OneDimensionalIndex(self.pois)

    def dynamic_insert(self, poi: POI) -> dict:
        """Add a POI at runtime -- NO rebuild of any structure.

        * Quad Tree: descend from the root and split as needed.  If the new
          point lies outside the current root rectangle the root is grown
          upward (see QuadTree.grow_to_include) instead of rebuilding.
        * R-Tree: choose leaf, insert, split and propagate MBRs upward.
        * Baselines: append / bisect-insert.
        """
        if self.quadtree is None:
            self.build([poi])
            return {"inserted": True, "rebuilt": True, "poi": poi.to_dict()}

        grew = self.quadtree.grow_to_include(poi.x, poi.y)
        self.quadtree.insert(poi)
        self.rtree.insert(poi)
        self.linear.insert(poi)
        self.oned.insert(poi)
        self.pois.append(poi)
        return {
            "inserted": True,
            "rebuilt": False,
            "quadtree_grown": grew,
            "poi": poi.to_dict(),
        }

    def index_for(self, index: str):
        index = (index or "quadtree").lower()
        if index == "quadtree":
            return self.quadtree
        if index == "rtree":
            return self.rtree
        if index in ("linear", "linear_scan", "naive"):
            return self.linear
        if index in ("oned", "one_d", "1d"):
            return self.oned
        raise ValueError(f"unknown index '{index}' (choose from {INDEX_CHOICES})")

    @staticmethod
    def _accept(category: Optional[str]) -> Optional[Callable[[POI], bool]]:
        if not category or category in ("all", "any"):
            return None
        return lambda poi: poi.category == category

    # ==================================================================
    # QUERIES
    # ==================================================================

    def nearest_neighbor(self, latitude: float, longitude: float, k: int = 5,
                         category: Optional[str] = None, index: str = "quadtree",
                         with_trace: bool = False) -> QueryResult:
        """k nearest POIs (optionally of one category)."""
        x, y = project(latitude, longitude)
        structure = self.index_for(index)
        accept = self._accept(category)
        trace = QueryTrace(algorithm=f"{INDEX_LABELS.get(index, index)} kNN",
                           query=f"Nearest {k} "
                                 f"{category_label(category) + 's' if category else 'POIs'}") \
            if with_trace else None

        start = time.perf_counter()
        pairs = structure.knn(x, y, k, accept=accept, trace=trace)
        elapsed = (time.perf_counter() - start) * 1000.0

        items = []
        for rank, (poi, dist_km) in enumerate(pairs, start=1):
            data = poi.to_dict()
            data["distance_km"] = round(dist_km, 6)
            data["rank"] = rank
            items.append(data)

        result = QueryResult(
            query_type="nearest_neighbor",
            index=index, index_label=INDEX_LABELS.get(index, index),
            items=items, count=len(items), elapsed_ms=elapsed,
            total_points=len(self.pois),
            explanation=self._explain_knn(index, k, category, latitude, longitude,
                                          items, trace),
        )
        self._attach_trace(result, trace)
        return result

    def range_query(self, min_lat: float, min_lon: float, max_lat: float, max_lon: float,
                    category: Optional[str] = None, index: str = "quadtree",
                    with_trace: bool = False) -> QueryResult:
        """Every POI inside the lat/lon rectangle."""
        x1, y1 = project(min_lat, min_lon)
        x2, y2 = project(max_lat, max_lon)
        min_x, max_x = min(x1, x2), max(x1, x2)
        min_y, max_y = min(y1, y2), max(y1, y2)

        structure = self.index_for(index)
        accept = self._accept(category)
        trace = QueryTrace(algorithm=f"{INDEX_LABELS.get(index, index)} range query",
                           query="POIs inside the selected rectangle") if with_trace else None

        start = time.perf_counter()
        pois = structure.range_query(min_x, min_y, max_x, max_y, accept=accept, trace=trace)
        elapsed = (time.perf_counter() - start) * 1000.0

        items = [poi.to_dict() for poi in pois]
        result = QueryResult(
            query_type="range_query",
            index=index, index_label=INDEX_LABELS.get(index, index),
            items=items, count=len(items), elapsed_ms=elapsed,
            total_points=len(self.pois),
            explanation=self._explain_range(index, category, items, trace),
            extra={"window_km": {"min_x": round(min_x, 3), "min_y": round(min_y, 3),
                                 "max_x": round(max_x, 3), "max_y": round(max_y, 3)}},
        )
        self._attach_trace(result, trace)
        return result

    def route_filter(self, route: list[dict], buffer_km: float = 1.0,
                     category: Optional[str] = None, index: str = "quadtree",
                     with_trace: bool = False) -> QueryResult:
        """POIs inside a corridor around a route given as [{lat, lon}, ...]."""
        if len(route) < 2:
            raise ValueError("a route needs at least two points")
        planar = [project(point["lat"], point["lon"]) for point in route]
        structure = self.index_for(index)
        accept = self._accept(category)
        route_filter = RouteFilter(planar, buffer_km)

        start = time.perf_counter()
        outcome: RouteFilterResult = route_filter.run(structure, accept=accept)
        elapsed = (time.perf_counter() - start) * 1000.0

        items = []
        for rank, poi in enumerate(outcome.pois, start=1):
            data = poi.to_dict()
            data["distance_km"] = round(outcome.distances.get(poi.poi_id, 0.0), 6)
            data["rank"] = rank
            items.append(data)

        result = QueryResult(
            query_type="route_filter",
            index=index, index_label=INDEX_LABELS.get(index, index),
            items=items, count=len(items), elapsed_ms=elapsed,
            total_points=len(self.pois),
            candidates_examined=outcome.candidates,
            explanation=self._explain_route(index, category, buffer_km, route, outcome),
            extra={"route": route, "buffer_km": buffer_km,
                   "corridor_box": outcome.to_dict()},
        )
        return result

    def point_location(self, latitude: float, longitude: float,
                       radius_km: float = 0.3, category: Optional[str] = None,
                       index: str = "quadtree") -> QueryResult:
        """What is at (or within `radius_km` of) this exact coordinate?

        Implemented as a small range query: the point itself is the centre of a
        square of side 2*radius.

        Cost: EXPECTED O(depth) for the Quad Tree (only one root-to-leaf path
        can contain the point, plus the few nodes the square touches).  It is
        NOT a guaranteed O(log n): on tightly clustered data the depth can be
        much larger than log n, and in the worst case (all points forced into
        one deep chain) a lookup degrades towards O(n).
        """
        x, y = project(latitude, longitude)
        min_x, max_x = x - radius_km, x + radius_km
        min_y, max_y = y - radius_km, y + radius_km
        structure = self.index_for(index)
        accept = self._accept(category)

        start = time.perf_counter()
        pois = structure.range_query(min_x, min_y, max_x, max_y, accept=accept)
        elapsed = (time.perf_counter() - start) * 1000.0

        items = []
        for poi in sorted(pois, key=lambda p: p.distance_to_point(x, y)):
            data = poi.to_dict()
            data["distance_km"] = round(poi.distance_to_point(x, y), 6)
            items.append(data)

        return QueryResult(
            query_type="point_location",
            index=index, index_label=INDEX_LABELS.get(index, index),
            items=items, count=len(items), elapsed_ms=elapsed,
            total_points=len(self.pois),
            explanation=self._explain_point(index, latitude, longitude, radius_km, items),
        )

    def category_filter(self, category: str) -> list[dict]:
        """All POIs of one category (a plain filter, no spatial pruning)."""
        return [poi.to_dict() for poi in self.pois if poi.category == category]

    # ==================================================================
    # verification (correctness against brute force)
    # ==================================================================

    def verify(self, kind: str = "knn", **kwargs) -> dict:
        """Run one query on ALL structures and compare with the brute force answer."""
        if kind == "knn":
            lat = kwargs.get("latitude", 13.0827)
            lon = kwargs.get("longitude", 80.2707)
            k = int(kwargs.get("k", 5))
            category = kwargs.get("category")
            x, y = project(lat, lon)
            outcome = compare_knn(self.pois, self.quadtree, self.rtree, x, y, k,
                                  self._accept(category))
            outcome["latitude"] = lat
            outcome["longitude"] = lon
            outcome["category"] = category or "all"
            return outcome

        if kind == "range":
            min_lat = float(kwargs.get("min_lat", 13.0))
            min_lon = float(kwargs.get("min_lon", 80.2))
            max_lat = float(kwargs.get("max_lat", 13.15))
            max_lon = float(kwargs.get("max_lon", 80.32))
            category = kwargs.get("category")
            x1, y1 = project(min_lat, min_lon)
            x2, y2 = project(max_lat, max_lon)
            min_x, max_x = min(x1, x2), max(x1, x2)
            min_y, max_y = min(y1, y2), max(y1, y2)
            return compare_range(self.pois, self.quadtree, self.rtree,
                                 min_x, min_y, max_x, max_y, self._accept(category))

        if kind == "route":
            route = kwargs.get("route") or [
                {"lat": 13.0827, "lon": 80.2707}, {"lat": 13.0067, "lon": 80.2206},
            ]
            buffer_km = float(kwargs.get("buffer_km", 1.0))
            category = kwargs.get("category")
            planar = [project(p["lat"], p["lon"]) for p in route]
            from .route_filter import route_filter_brute_force
            truth = route_filter_brute_force(self.pois, planar, buffer_km,
                                             self._accept(category))
            from .knn import same_set
            quad = RouteFilter(planar, buffer_km).run(self.quadtree,
                                                      accept=self._accept(category)).pois
            rtree_pois = RouteFilter(planar, buffer_km).run(self.rtree,
                                                            accept=self._accept(category)).pois
            return {
                "brute_force": [poi.poi_id for poi in truth],
                "quadtree": [poi.poi_id for poi in quad],
                "rtree": [poi.poi_id for poi in rtree_pois],
                "counts": {"brute_force": len(truth), "quadtree": len(quad),
                           "rtree": len(rtree_pois)},
                "quadtree_matches": same_set(truth, quad),
                "rtree_matches": same_set(truth, rtree_pois),
                "agree": same_set(truth, quad) and same_set(truth, rtree_pois),
            }

        raise ValueError(f"unknown verification kind '{kind}'")

    def random_verification(self, trials: int = 25, seed: int = 1) -> dict:
        """Run many random queries and report how many agreed with brute force.

        Displayed on the "Test Lab" page: 100% agreement is the green light
        that allows us to make performance claims at all.
        """
        import random

        rng = random.Random(seed)
        knn_pass = range_pass = route_pass = 0
        failures: list[dict] = []

        if not self.pois:
            return {"trials": 0, "knn_pass": 0, "range_pass": 0, "route_pass": 0,
                    "all_pass": True, "failures": []}

        xs = [poi.x for poi in self.pois]
        ys = [poi.y for poi in self.pois]
        min_x, max_x = min(xs), max(xs)
        min_y, max_y = min(ys), max(ys)

        for trial in range(trials):
            qx = rng.uniform(min_x, max_x)
            qy = rng.uniform(min_y, max_y)
            k = rng.choice([1, 3, 5, 10])
            category = rng.choice([None] + [c for c in CATEGORIES])

            knn_check = self.verify("knn", **self._latlon(qx, qy), k=k, category=category)
            if knn_check["agree"]:
                knn_pass += 1
            else:
                failures.append({"trial": trial, "type": "knn", "detail": knn_check})

            w = rng.uniform(0.5, (max_x - min_x) / 2.0)
            h = rng.uniform(0.5, (max_y - min_y) / 2.0)
            cx = rng.uniform(min_x, max_x)
            cy = rng.uniform(min_y, max_y)
            range_check = compare_range(self.pois, self.quadtree, self.rtree,
                                        cx - w, cy - h, cx + w, cy + h,
                                        self._accept(category))
            if range_check["agree"]:
                range_pass += 1
            else:
                failures.append({"trial": trial, "type": "range", "detail": range_check})

            a = (rng.uniform(min_x, max_x), rng.uniform(min_y, max_y))
            b = (rng.uniform(min_x, max_x), rng.uniform(min_y, max_y))
            route = [{"lat": lat, "lon": lon} for lat, lon in (unproject(*a), unproject(*b))]
            route_check = self.verify("route", route=route,
                                      buffer_km=round(rng.uniform(0.2, 3.0), 2),
                                      category=category)
            if route_check["agree"]:
                route_pass += 1
            else:
                failures.append({"trial": trial, "type": "route", "detail": route_check})

        return {
            "trials": trials,
            "knn_pass": knn_pass,
            "range_pass": range_pass,
            "route_pass": route_pass,
            "all_pass": (knn_pass == range_pass == route_pass == trials),
            "failures": failures[:5],
        }

    def _latlon(self, x: float, y: float) -> dict:
        lat, lon = unproject(x, y)
        return {"latitude": lat, "longitude": lon}

    # ==================================================================
    # statistics
    # ==================================================================

    def stats(self) -> dict:
        by_category: dict[str, int] = {}
        for poi in self.pois:
            by_category[poi.category] = by_category.get(poi.category, 0) + 1
        return {
            "total_pois": len(self.pois),
            "by_category": by_category,
            "quadtree": self.quadtree.stats() if self.quadtree else {},
            "rtree": self.rtree.stats() if self.rtree else {},
            "linear": self.linear.stats(),
            "oned": self.oned.stats(),
            "user_added": sum(1 for poi in self.pois if poi.user_added),
        }

    # ==================================================================
    # "Explain this query" narration
    # ==================================================================

    @staticmethod
    def _attach_trace(result: QueryResult, trace: Optional[QueryTrace]) -> None:
        if trace is None:
            return
        result.nodes_visited = trace.nodes_visited
        result.nodes_pruned = trace.nodes_pruned
        result.points_examined = trace.points_examined
        result.trace = trace.to_dict()

    @staticmethod
    def _explain_knn(index: str, k: int, category, latitude: float, longitude: float,
                     items: list[dict], trace: Optional[QueryTrace]) -> list[str]:
        label = INDEX_LABELS.get(index, index)
        target = category_label(category) if category else "POIs"
        steps = [
            f"Query: {k} nearest {target} to ({latitude:.4f}, {longitude:.4f}).",
            f"Algorithm: {label} k-nearest-neighbour search (best-first branch and bound).",
        ]
        if index == "quadtree":
            steps += [
                "1. Start at the root rectangle, which covers the whole indexed area.",
                "2. Compute the minimum possible distance from the query point to each "
                "child quadrant (0 if the point is inside it) and push the quadrants "
                "into a min-heap.",
                "3. Always open the quadrant with the smallest minimum distance first.",
                f"4. Keep the current {k} best POIs in a max-heap; when a better POI is "
                f"found it replaces (evicts) the current worst of the {k}.",
                "5. Prune every quadrant whose minimum distance exceeds our current "
                "k-th best distance -- nothing inside it can win.",
                f"6. Return the final {k} nearest, sorted by true distance.",
            ]
        elif index == "rtree":
            steps += [
                "1. Start at the root and put its MBR in a min-heap keyed by the minimum "
                "distance from the query point to that MBR.",
                "2. Pop the most promising MBR; for an internal node push all of its "
                "child MBRs, for a leaf test the stored POIs.",
                "3. Choose-insertion is not involved here: the tree is only read, and the "
                "least-enlargement rule used at insert time is what keeps these MBRs tight.",
                f"4. Maintain the best {k} answers in a max-heap of size {k}.",
                "5. Stop when the nearest unopened MBR is farther than the k-th best answer.",
            ]
        else:
            steps += [
                "1. Walk through every POI in the collection.",
                "2. Compute the distance to each one.",
                "3. Sort (or partially select) and return the first k.",
                f"Cost: O(n) distances -- here that is {len(items)} results after testing "
                "every stored POI.",
            ]
        if trace is not None:
            steps.append(
                f"Measured: {trace.nodes_visited} regions opened, {trace.nodes_pruned} "
                f"regions pruned, {trace.points_examined} POIs distance-tested.")
        return steps

    @staticmethod
    def _explain_range(index: str, category, items: list[dict],
                       trace: Optional[QueryTrace]) -> list[str]:
        label = INDEX_LABELS.get(index, index)
        target = category_label(category) if category else "POIs"
        steps = [
            f"Query: all {target} inside the selected rectangle.",
            f"Algorithm: {label} range query.",
        ]
        if index == "quadtree":
            steps += [
                "1. Compare the query rectangle with the root rectangle.",
                "2. If they do not intersect, the whole subtree is pruned -- every point "
                "below lies inside a region that cannot contain an answer.",
                "3. Otherwise test the points stored in the node, then recurse only into "
                "the quadrants that intersect the query rectangle.",
                "4. Quadrants that miss are never opened, so their points are never even "
                "looked at.",
            ]
        elif index == "rtree":
            steps += [
                "1. Build the query MBR from the selected rectangle.",
                "2. At each node, test the node MBR against the query MBR.",
                "3. No intersection -> prune the whole subtree (the MBR is a summary of "
                "everything below it, so the test is safe).",
                "4. Intersection -> if leaf, test the actual points; if internal, recurse "
                "into the intersecting children only.",
            ]
        else:
            steps += ["1. Test every POI against the rectangle. Cost: O(n)."]
        if trace is not None:
            steps.append(
                f"Measured: {trace.nodes_visited} regions opened, {trace.nodes_pruned} "
                f"regions pruned, {trace.points_examined} POIs tested, "
                f"{len(items)} returned.")
        return steps

    @staticmethod
    def _explain_route(index: str, category, buffer_km: float,
                       route: list[dict], outcome: RouteFilterResult) -> list[str]:
        label = INDEX_LABELS.get(index, index)
        target = category_label(category) if category else "POIs"
        return [
            f"Query: {target} within {buffer_km} km of a route with "
            f"{len(route)} points ({len(route) - 1} segments).",
            f"Algorithm: two-stage corridor filter on the {label}.",
            "STAGE 1 (coarse): compute one rectangle covering the whole route, grow it by "
            f"{buffer_km} km, and ask the index for everything inside. "
            "This can never miss an answer because the corridor lies entirely inside that "
            "rectangle.",
            f"STAGE 1 result: {outcome.candidates} candidate POIs came back from the index.",
            "STAGE 2 (exact): for each candidate compute the true point-to-line-segment "
            "distance to every segment and keep it only if the smallest is <= the buffer. "
            "This removes the false positives the rectangle let through.",
            f"STAGE 2 result: {outcome.matches} POIs are genuinely inside the corridor "
            f"({outcome.candidates - outcome.matches} candidates discarded).",
            "Why two stages? A corridor is a bent shape, which no range query can express; "
            "the index makes stage 2 cheap by shrinking the number of exact tests.",
        ]

    @staticmethod
    def _explain_point(index: str, latitude: float, longitude: float,
                       radius_km: float, items: list[dict]) -> list[str]:
        label = INDEX_LABELS.get(index, index)
        return [
            f"Query: what is at ({latitude:.5f}, {longitude:.5f}) "
            f"(search radius {radius_km} km)?",
            f"Algorithm: {label} point location, implemented as a tiny range query.",
            "1. Convert the latitude/longitude to the projected plane (x, y in km).",
            f"2. Build a square of side {2 * radius_km} km around the point.",
            "3. Run a normal range query with it. In a Quad Tree only ONE root-to-leaf "
            "path can contain the point, so the EXPECTED cost is O(depth) instead of "
            "O(n); the worst case is still O(n) if the tree has degenerated.",
            f"4. {len(items)} POI(s) found inside the square.",
        ]
