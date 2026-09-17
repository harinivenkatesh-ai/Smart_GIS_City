"""
quadtree.py -- Point Quad Tree, written from scratch for this project.

=============================================================================
WHAT IS A QUAD TREE?
=============================================================================
A Quad Tree is a tree in which every internal node has exactly FOUR children.
It is used to index two-dimensional points by recursively cutting space into
four equal quadrants:

        +-----------+-----------+
        |    NW     |    NE     |
        | (x<xc,    | (x>=xc,   |
        |  y>=yc)   |  y>=yc)   |
        +-----------+-----------+
        |    SW     |    SE     |
        | (x<xc,    | (x>=xc,   |
        |  y<yc)    |  y<yc)    |
        +-----------+-----------+

Each node stores up to `capacity` points.  The moment a (capacity+1)-th point
arrives, the node SPLITS: it creates four children covering the four quadrants
and pushes its existing points down into them.  Dense areas therefore end up
splitting again and again, while empty areas stay as one big leaf.  That
property -- the tree adapts its shape to the data -- is the whole point.

=============================================================================
KEY DIFFERENCE FROM THE R-TREE (viva favourite)
=============================================================================
* Quad Tree splits SPACE: the four quadrants are decided by geometry alone,
  before looking at the data.  Boundaries are fixed and never overlap.
* R-Tree splits DATA: it groups entries by how close they are to each other,
  so its boxes are data-dependent and are allowed to overlap.

Consequence: Quad Trees are simple and never have overlapping regions, but
they can become deep and unbalanced on clustered data.  R-Trees stay shallow
and balanced, but may need to visit several branches because of overlap.

=============================================================================
COMPLEXITY -- THREE DIFFERENT THINGS THAT ARE OFTEN CONFUSED
=============================================================================
(a) THEORETICAL point Quad Tree (textbook, no depth limit):
    The height depends on the DATA DISTRIBUTION, not on n alone.  Uniformly
    spread data gives h = O(log n).  Pathological data -- e.g. n points packed
    ever closer along a curve, or clustered so that every subdivision still
    leaves almost all points in one quadrant -- can drive the height up to
    O(n).  There is no height guarantee.

(b) OUR IMPLEMENTATION (what this file actually does):
        depth of every node is ALWAYS <= max_depth            (hard guarantee)
        height of the tree is therefore <= max_depth + 1      (hard guarantee)
    A node refuses to subdivide once depth == max_depth, so the tree can never
    grow deeper than max_depth, whatever the data looks like.  That bound is
    checked by test_max_depth_is_never_exceeded and by
    check_quadtree_invariants() after every insertion test.
    (When the root is grown to accept a far-away point, node depths AND
    max_depth are both shifted by +1 -- see _shift_depths -- so the invariant
    "depth <= max_depth" remains true; the tree simply becomes one level
    taller.)

(c) THE TERMINAL OVERFLOW BUCKET (what happens at max_depth):
    The node that cannot split any further simply keeps the extra points in its
    list, so a leaf may hold MORE than `capacity` points -- only ever at
    max_depth.  Duplicate coordinates (100 POIs at the same address) all pile
    into that one bucket.  Consequence, stated plainly:
        * insertion still terminates and memory stays bounded;
        * range/kNN queries that reach that bucket scan it linearly, so the
          cost for those points is O(bucket size).
    This is a deliberate trade -- guaranteed termination instead of perfect
    balance -- and it is covered by
    test_duplicate_coordinates_do_not_recurse_forever.

With n points, height h (<= max_depth + 1), capacity C, r results returned:

    operation     expected (spread-out data)   worst case in OUR tree
    ----------------------------------------------------------------------
    insert        O(h) ~ O(log n)              O(max_depth)  [bounded]
    point search  O(h) ~ O(log n)              O(max_depth + bucket)
    range query   O(V + E), ~ O(h + r)         O(n) -- a window covering
                                               everything returns everything
    kNN           O(h log h + E log k)         O(n log n) -- when every point
                                               sits at the same distance the
                                               bound cannot prune anything

    V = nodes whose rectangle intersects the query;
    E = points actually distance-tested (reported by QueryTrace).

Do NOT claim "Quad Tree = O(log n)".  Claim only what is proved above.

EDGE CASES HANDLED HERE (they are tested in tests/test_quadtree.py)
=============================================================================
1. Points outside the root boundary      -> rejected, insertion returns False.
2. DUPLICATE / near-identical coordinates-> they keep landing in the same
   child, so the tree would try to split forever.  We stop at `max_depth`
   and let the deepest node overflow gracefully.  No infinite recursion.
3. Points exactly on a subdivision line  -> every point is assigned using
   HALF-OPEN intervals (west = x < centre, east = x >= centre), so each point
   belongs to exactly one child and can never be lost.
"""

from __future__ import annotations

import heapq
import itertools
from typing import Callable, Iterable, Iterator, Optional

from .candidate import RankedCandidate
from .geometry import EPSILON, Rectangle, distance_sq
from ..data.poi_model import POI
from ..visualization.tracer import QueryTrace

# Counter used to give every node a stable id (the visualiser refers to these).
_NODE_IDS = itertools.count(1)

# Human names of the four children, in the order stored in `children`.
QUADRANTS = ("NW", "NE", "SW", "SE")


class QuadTreeNode:
    """One node = one rectangle of space + the points inside it."""

    __slots__ = ("node_id", "boundary", "points", "children", "divided",
                 "depth", "capacity", "max_depth", "parent", "quadrant")

    def __init__(self,
                 boundary: Rectangle,
                 depth: int = 0,
                 capacity: int = 4,
                 max_depth: int = 16,
                 parent: Optional["QuadTreeNode"] = None,
                 quadrant: str = "") -> None:
        self.node_id: int = next(_NODE_IDS)
        self.boundary = boundary          # the region of space this node owns
        self.points: list[POI] = []       # points stored directly here (leaf only)
        self.children: list[QuadTreeNode] = []   # empty until we subdivide
        self.divided = False
        self.depth = depth
        self.capacity = capacity
        self.max_depth = max_depth
        self.parent = parent
        self.quadrant = quadrant          # which child of the parent am I? (NW/NE/SW/SE)

    # ------------------------------------------------------------------
    # basic questions
    # ------------------------------------------------------------------

    @property
    def is_leaf(self) -> bool:
        return not self.divided

    def point_count(self) -> int:
        """Number of points stored in this subtree (used by the visualiser)."""
        if not self.divided:
            return len(self.points)
        return len(self.points) + sum(child.point_count() for child in self.children)

    # ------------------------------------------------------------------
    # SUBDIVISION
    # ------------------------------------------------------------------

    def subdivide(self) -> None:
        """Cut this node's rectangle into four equal quadrants.

        Why do we split?  Because this node received more points than its
        `capacity` allows, and pushing them into smaller regions keeps the
        number of points we must test inside any one node small -- which is
        exactly what makes queries fast.
        """
        cx, cy = self.boundary.centre_x, self.boundary.centre_y

        # NORTH-WEST: left half (x < cx), top half (y >= cy)
        nw = Rectangle(self.boundary.min_x, cy, cx, self.boundary.max_y)
        # NORTH-EAST: right half (x >= cx), top half (y >= cy)
        ne = Rectangle(cx, cy, self.boundary.max_x, self.boundary.max_y)
        # SOUTH-WEST: left half (x < cx), bottom half (y < cy)
        sw = Rectangle(self.boundary.min_x, self.boundary.min_y, cx, cy)
        # SOUTH-EAST: right half (x >= cx), bottom half (y < cy)
        se = Rectangle(cx, self.boundary.min_y, self.boundary.max_x, cy)

        child_depth = self.depth + 1
        self.children = [
            QuadTreeNode(nw, child_depth, self.capacity, self.max_depth, self, "NW"),
            QuadTreeNode(ne, child_depth, self.capacity, self.max_depth, self, "NE"),
            QuadTreeNode(sw, child_depth, self.capacity, self.max_depth, self, "SW"),
            QuadTreeNode(se, child_depth, self.capacity, self.max_depth, self, "SE"),
        ]
        self.divided = True

    def quadrant_index_for(self, x: float, y: float) -> int:
        """Which of the four children should own the point (x, y)?

        We use HALF-OPEN intervals: the west children own x < centre and the
        east children own x >= centre (same for north/south).  This guarantees
        that every point inside the boundary maps to EXACTLY ONE child.
        If we used `<=` on both sides, a point exactly on the centre line
        would fit two quadrants, and if we used `<` on both it would fit none
        and would be silently dropped.  That is the classic student bug.

        WHY THE `- EPSILON` SNAP?  (bug found by the test suite -- do not
        remove)  Floating point arithmetic is not exact: a coordinate can sit
        at 3.9999999999999996 while we later search for the "same" point at
        4.0.  With a plain `x >= cx` test those two values land in DIFFERENT
        quadrants (one west, one east), so `search()` would walk a different
        path from `insert()` and report "not found" for a point that really is
        in the tree.  By treating everything within EPSILON (1 nanometre in our
        km units) of the centre line as belonging to the east/north side, BOTH
        operations make the same decision.  Snapping costs nothing and makes
        the structure robust; the child rectangles still "contain" the point
        because Rectangle.contains_point() allows the same EPSILON.
        """
        cx, cy = self.boundary.centre_x, self.boundary.centre_y
        east = x >= cx - EPSILON      # right half?
        north = y >= cy - EPSILON     # top half?
        if north:
            return 1 if east else 0     # NE = 1, NW = 0
        return 3 if east else 2         # SE = 3, SW = 2

    # ------------------------------------------------------------------
    # INSERTION
    # ------------------------------------------------------------------

    def insert(self, poi: POI) -> bool:
        """Insert a point into this subtree.  Returns True on success.

        Algorithm (the 5 steps from the project brief):
          1. Does the point belong to my rectangle?  If not -> reject.
          2. If I am a leaf and have room -> store it here and stop.
          3. If I am a leaf but FULL -> subdivide and redistribute.
          4. If I am an internal node -> hand the point to the right child.
          5. Safety net: if I am already at `max_depth`, never subdivide
             again; just keep the point here even if I exceed capacity.
        """
        # (1) rejection test -- also the first pruning opportunity
        if not self.boundary.contains_point(poi.x, poi.y):
            return False

        # (5) depth protection FIRST, so duplicates cannot recurse forever
        if not self.divided and (len(self.points) < self.capacity or self.depth >= self.max_depth):
            self.points.append(poi)
            return True

        if not self.divided:
            # (3) full leaf -> split, then push the points we already had down
            self.subdivide()
            # Redistribute: existing points move into the new children.
            # (We must copy the list first because we are re-assigning it.)
            old_points = self.points
            self.points = []
            for existing in old_points:
                self._insert_into_child(existing)

        # (4) internal node -> forward to the correct quadrant
        return self._insert_into_child(poi)

    def _insert_into_child(self, poi: POI) -> bool:
        index = self.quadrant_index_for(poi.x, poi.y)
        return self.children[index].insert(poi)

    # ------------------------------------------------------------------
    # POINT SEARCH (where is this point? / is it already indexed?)
    # ------------------------------------------------------------------

    def search(self, x: float, y: float, tolerance: float = EPSILON) -> list[POI]:
        """Return every stored POI whose coordinates equal (x, y) within tolerance.

        Why is this fast?  We walk down ONE path from the root: at each level
        only one quadrant can contain the point, so the cost is proportional
        to the tree height instead of the number of points.
        """
        if not self.boundary.contains_point(x, y):
            return []
        found: list[POI] = []
        for poi in self.points:
            if abs(poi.x - x) <= tolerance and abs(poi.y - y) <= tolerance:
                found.append(poi)
        if self.divided:
            found.extend(self.children[self.quadrant_index_for(x, y)].search(x, y, tolerance))
        return found

    # ------------------------------------------------------------------
    # RANGE QUERY
    # ------------------------------------------------------------------

    def range_query(self, window: Rectangle, trace: Optional[QueryTrace] = None) -> list[POI]:
        """Return every POI inside the axis-aligned rectangle `window`.


        Algorithm:
          1. If my rectangle does NOT intersect the window -> return nothing.
             WHY IS THIS SAFE?  Because every point below me lies inside my
             rectangle; if that rectangle and the window share no point at
             all, then no descendant can be an answer.  One test replaces
             thousands of point tests.  This is "pruning".
          2. Otherwise test the points stored in me.
          3. Then recurse ONLY into children whose rectangle intersects the
             window.  Children that miss are pruned.
        """
        return self._range_query(window, trace)

    def _range_query(self, window: Rectangle,
                     trace: Optional[QueryTrace] = None) -> list[POI]:
        # Step 1: the pruning test.
        if not self.boundary.intersects(window):
            if trace is not None:
                trace.prune(self.node_id)
            return []
        if trace is not None:
            trace.visit(self.node_id)

        found: list[POI] = []
        # Step 2: points stored directly in this node.
        for poi in self.points:
            if trace is not None:
                trace.examine()
            if window.contains_point(poi.x, poi.y):
                found.append(poi)

        # Step 3: only the intersecting children.
        if self.divided:
            for child in self.children:
                if child.boundary.intersects(window):
                    found.extend(child._range_query(window, trace))
                elif trace is not None:
                    # We looked at the child's rectangle and decided not to open it.
                    trace.prune(child.node_id)
        return found

    # ------------------------------------------------------------------
    # k-NEAREST-NEIGHBOUR (branch and bound)
    # ------------------------------------------------------------------

    def knn(self, x: float, y: float, k: int,
            accept: Optional[Callable[[POI], bool]] = None,
            trace: Optional[QueryTrace] = None) -> list[tuple[POI, float]]:
        """Return the `k` nearest POIs to (x, y) as [(poi, distance_km), ...]
        sorted nearest-first.

        HOW IT WORKS (this is the part to explain in the viva):
        -------------------------------------------------------
        We keep a MIN-HEAP of tree nodes keyed by "the closest the query point
        could possibly be to anything inside that node"
        (= rectangle.min_distance_sq_to_point).  Always opening the node with
        the smallest such value is called BEST-FIRST search.

        At the same time we keep a MAX-HEAP (`best`) holding our current k best
        POIs.  We store distances NEGATED because Python's `heapq` is a
        min-heap, and a min-heap of negatives behaves like a max-heap: the
        first element is the WORST of our current answers.

        The pruning rule (branch and bound):
            if we already have k answers, and the closest unopened node is
            farther than our worst answer, STOP.  Everything still in the heap
            (and everything below it) is at least that far away, so no
            remaining point can enter the top k.

        We deliberately do NOT scan every point and sort.  The number of
        points we actually distance-test (`trace.points_examined`) is normally
        a tiny fraction of n -- that is the measurable win we report in the
        benchmark section.

        DETERMINISTIC TIE-BREAK: candidates are ranked by (distance, poi_id) —
        nearer wins, and equidistant POIs are ordered by poi_id.  The rule is
        implemented once in structures/candidate.py and used identically by the
        Quad Tree, the R-Tree and the brute-force reference, so all of them
        return the SAME ordered list even when dozens of POIs share a distance.

        `accept` is an optional predicate (e.g. "category == hospital").
        Filtering inside the search is still correct: we only prune a subtree
        when even its closest possible point is farther than our current
        k-th best *accepted* answer.
        """
        if k <= 0:
            return []

        # Heap of (min_possible_dist_sq, tie_breaker, node)
        node_heap: list[tuple[float, int, QuadTreeNode]] = []
        counter = itertools.count()
        node_heap.append((self.boundary.min_distance_sq_to_point(x, y), next(counter), self))

        # Heap of our k best candidates; the WORST one sits at index 0
        # (see RankedCandidate.__lt__) so it can be evicted in O(log k).
        best: list[RankedCandidate] = []
        worst_dist_sq = float("inf")              # distance of our current k-th best

        while node_heap:
            node_dist_sq, _, node = heapq.heappop(node_heap)

            # ---- BOUND: can anything in the remaining heap still win? -------
            if len(best) >= k and node_dist_sq > worst_dist_sq:
                if trace is not None:
                    trace.step(
                        f"Stop: the nearest unvisited region is "
                        f"{node_dist_sq ** 0.5:.3f} km away, which is farther than our "
                        f"current {k}-th best answer ({worst_dist_sq ** 0.5:.3f} km). "
                        f"Nothing left can improve the result, so the search ends."
                    )
                # Everything still queued is at least this far -> prune them all.
                if trace is not None:
                    for _, _, leftover in node_heap:
                        trace.prune(leftover.node_id)
                break

            if trace is not None:
                trace.visit(node.node_id)

            if node.divided:
                for child in node.children:
                    child_dist_sq = child.boundary.min_distance_sq_to_point(x, y)
                    # Only queue a child if it could still contain a winner.
                    if len(best) < k or child_dist_sq <= worst_dist_sq:
                        heapq.heappush(node_heap, (child_dist_sq, next(counter), child))
                    elif trace is not None:
                        trace.prune(child.node_id)
            else:
                for poi in node.points:
                    if trace is not None:
                        trace.examine()
                    if accept is not None and not accept(poi):
                        continue
                    dist_sq = distance_sq(x, y, poi.x, poi.y)
                    candidate = RankedCandidate(dist_sq, poi)
                    if len(best) < k:
                        heapq.heappush(best, candidate)
                        if len(best) == k:
                            worst_dist_sq = best[0].dist_sq
                    elif candidate.is_better_than(best[0]):
                        # Better than our worst -> evict the worst, insert this.
                        heapq.heapreplace(best, candidate)
                        worst_dist_sq = best[0].dist_sq

        # Sort with the published rule: (distance, poi_id) ascending.
        best.sort(key=RankedCandidate.sort_key)
        results = [(candidate.poi, candidate.dist_sq ** 0.5) for candidate in best]
        if trace is not None:
            for poi, _ in results:
                trace.result(poi.poi_id)
        return results

    # ------------------------------------------------------------------
    # iteration / debugging
    # ------------------------------------------------------------------

    def iter_nodes(self) -> Iterator["QuadTreeNode"]:
        yield self
        for child in self.children:
            yield from child.iter_nodes()

    def height(self) -> int:
        if not self.divided:
            return 1
        return 1 + max(child.height() for child in self.children)


class QuadTree:
    """The public face of the structure: owns the root and global settings."""

    def __init__(self, boundary: Rectangle, capacity: int = 4, max_depth: int = 16) -> None:
        if capacity < 1:
            raise ValueError("capacity must be at least 1")
        if max_depth < 0:
            raise ValueError("max_depth must be >= 0")
        self.boundary = boundary
        self.capacity = capacity
        self.max_depth = max_depth
        self.root = QuadTreeNode(boundary, 0, capacity, max_depth)
        self._size = 0          # number of points successfully inserted
        self._rejected = 0      # points that fell outside the boundary

    # -- construction -------------------------------------------------------

    @classmethod
    def from_points(cls, points: Iterable[POI], margin: float = 1.0,
                    capacity: int = 4, max_depth: int = 16) -> "QuadTree":
        """Build a tree whose root rectangle comfortably contains all points."""
        points = list(points)
        if not points:
            boundary = Rectangle(0.0, 0.0, 1.0, 1.0)
            return cls(boundary, capacity, max_depth)
        xs = [p.x for p in points]
        ys = [p.y for p in points]
        min_x, max_x = min(xs), max(xs)
        min_y, max_y = min(ys), max(ys)
        # Make it SQUARE: a non-square root produces thin quadrants, which
        # makes pruning less effective and the picture harder to explain.
        side = max(max_x - min_x, max_y - min_y) + 2.0 * margin
        centre_x = (min_x + max_x) / 2.0
        centre_y = (min_y + max_y) / 2.0
        boundary = Rectangle(centre_x - side / 2.0, centre_y - side / 2.0,
                             centre_x + side / 2.0, centre_y + side / 2.0)
        tree = cls(boundary, capacity, max_depth)
        for poi in points:
            tree.insert(poi)
        return tree

    # -- mutation -----------------------------------------------------------

    def insert(self, poi: POI, grow: bool = True) -> bool:
        """Dynamic insertion -- no rebuild required.

        `grow=True` (the default) grows the root rectangle upwards when the new
        POI lies outside the current boundary, so a valid POI can NEVER be
        silently dropped.  Pass grow=False only when you explicitly want the
        strict "reject anything outside the boundary" behaviour (used by one
        test); rejected points are counted in `self.rejected`.
        """
        if grow and not self.root.boundary.contains_point(poi.x, poi.y):
            self.grow_to_include(poi.x, poi.y)
        ok = self.root.insert(poi)
        if ok:
            self._size += 1
        else:
            self._rejected += 1
        return ok

    def grow_to_include(self, x: float, y: float) -> bool:
        """Make the root rectangle big enough to contain (x, y).

        WHY IS THIS NEEDED?  Dynamic insertion must work for a brand-new POI
        that lies OUTSIDE the rectangle we started with (a user might add an
        EV station in Sriperumbudur when the dataset only covered the city).
        The lazy fix would be to rebuild the whole tree -- that means
        re-inserting every point, O(n) inserts -- which would contradict
        the whole point of dynamic insertion.

        The standard trick is to grow UPWARD: create a new root whose square is
        twice as wide, and hang the old root inside one of its four quadrants.
        Because we double a SQUARE and keep it aligned, the old root always
        lands exactly in one quadrant, so the existing tree can be reused
        untouched (only the stored `depth` values shift by +1).

        Returns True if the tree was actually grown.
        """
        grown = False
        while not self.root.boundary.contains_point(x, y):
            self._grow_root_once(x, y)
            grown = True
        return grown

    def _grow_root_once(self, x: float, y: float) -> None:
        """One doubling step of the root square (see grow_to_include)."""
        old_root = self.root
        old_box = old_root.boundary
        side = max(old_box.width, old_box.height)      # our roots are square

        # Move the origin one full side to the left / down only if the new
        # point is off that edge; otherwise the old square stays in place and
        # we simply extend to the right / up.  This keeps the old square
        # exactly aligned with one quadrant of the new square.
        new_min_x = old_box.min_x - side if x < old_box.min_x else old_box.min_x
        new_min_y = old_box.min_y - side if y < old_box.min_y else old_box.min_y
        new_boundary = Rectangle(new_min_x, new_min_y,
                                 new_min_x + 2.0 * side, new_min_y + 2.0 * side)

        new_root = QuadTreeNode(new_boundary, 0, self.capacity, self.max_depth)
        new_root.subdivide()

        # Which quadrant does the old root occupy?  Its centre point decides.
        index = new_root.quadrant_index_for(old_box.centre_x, old_box.centre_y)
        quadrant_box = new_root.children[index].boundary
        if not quadrant_box.contains_rectangle(old_box):
            # Safety net: should be impossible for a square root.  If it ever
            # fired we would silently lose points, so fail loudly instead.
            raise RuntimeError(
                "QuadTree root growth failed: old root does not fit one quadrant")

        new_root.children[index] = old_root
        old_root.parent = new_root
        old_root.quadrant = QUADRANTS[index]
        self._shift_depths(old_root, +1)
        self.root = new_root

    @staticmethod
    def _shift_depths(node: QuadTreeNode, delta: int) -> None:
        """Add `delta` to the recorded depth of every node in this subtree.

        Needed after root growth: depths are only used for the max-depth
        safety rule and for statistics, but they must stay accurate or the
        duplicate-coordinate protection would kick in at the wrong level.
        """
        for current in node.iter_nodes():
            current.depth += delta
            current.max_depth += delta

    def contains_point(self, x: float, y: float, tolerance: float = EPSILON) -> bool:
        return bool(self.root.search(x, y, tolerance))

    def search(self, x: float, y: float, tolerance: float = EPSILON) -> list[POI]:
        return self.root.search(x, y, tolerance)

    # -- queries ------------------------------------------------------------

    def range_query(self, min_x: float, min_y: float, max_x: float, max_y: float,
                    trace: Optional[QueryTrace] = None,
                    accept: Optional[Callable[[POI], bool]] = None) -> list[POI]:
        window = Rectangle(min_x, min_y, max_x, max_y)
        results = self.root.range_query(window, trace)
        if accept is not None:
            results = [poi for poi in results if accept(poi)]
        return results

    def knn(self, x: float, y: float, k: int,
            accept: Optional[Callable[[POI], bool]] = None,
            trace: Optional[QueryTrace] = None) -> list[tuple[POI, float]]:
        return self.root.knn(x, y, k, accept=accept, trace=trace)

    # -- statistics ---------------------------------------------------------

    @property
    def size(self) -> int:
        return self._size

    @property
    def rejected(self) -> int:
        return self._rejected

    def node_count(self) -> int:
        return sum(1 for _ in self.root.iter_nodes())

    def leaf_count(self) -> int:
        return sum(1 for node in self.root.iter_nodes() if node.is_leaf)

    def height(self) -> int:
        return self.root.height()

    def stats(self) -> dict:
        nodes = list(self.root.iter_nodes())
        depths = [node.depth for node in nodes]
        return {
            "structure": "QuadTree",
            "size": self._size,
            "rejected": self._rejected,
            "capacity": self.capacity,
            "max_depth": self.max_depth,
            "nodes": len(nodes),
            "leaves": sum(1 for n in nodes if n.is_leaf),
            "height": self.root.height(),
            "max_depth_reached": max(depths) if depths else 0,
            "avg_leaf_fill": (round(sum(len(n.points) for n in nodes if n.is_leaf)
                                    / max(1, sum(1 for n in nodes if n.is_leaf)), 2)),
        }

    def __len__(self) -> int:
        return self._size

    def __repr__(self) -> str:  # pragma: no cover
        return (f"QuadTree(size={self._size}, nodes={self.node_count()}, "
                f"height={self.height()}, capacity={self.capacity})")
