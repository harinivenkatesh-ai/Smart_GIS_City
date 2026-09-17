"""
mbr.py -- Minimum Bounding Rectangle, the building block of the R-Tree.

WHAT IS AN MBR?
---------------
An MBR ("Minimum Bounding Rectangle") is the smallest axis-aligned rectangle
that completely contains a set of entries.  The R-Tree stores one MBR per
entry:

    * a leaf entry wraps exactly ONE point  -> an MBR with zero width/height
    * an internal entry wraps ONE CHILD NODE -> an MBR that covers every point
      stored anywhere below that child

WHY DOES THE R-TREE USE MBRs?
-----------------------------
Because testing "does the query window overlap this rectangle?" is 4 cheap
comparisons, while visiting a child means walking pointers and testing
hundreds of points.  MBRs are a *summary*: if the query window misses the
summary, it must also miss everything the summary describes, so we can prune
a whole subtree instantly.  That is the entire reason R-Trees are fast.

The catch -- and the reason R-Tree research exists -- is that MBRs of
different nodes are allowed to OVERLAP.  Overlap means a query sometimes has
to visit more than one branch.  A good insertion/split strategy keeps overlap
small; that is why we spend effort choosing the child that needs the least
enlargement.

COST OF AN MBR
--------------
Storing an MBR costs only 4 floats per entry, so a node with capacity M=8
needs ~32 numbers of bookkeeping.  The price is tiny compared to the pruning
power it buys.
"""

from __future__ import annotations

from dataclasses import dataclass

from .geometry import EPSILON


@dataclass
class MBR:
    """Minimum Bounding Rectangle: the four sides of a box, nothing more."""

    min_x: float
    min_y: float
    max_x: float
    max_y: float

    # ------------------------------------------------------------------
    # construction
    # ------------------------------------------------------------------

    @staticmethod
    def from_point(x: float, y: float) -> "MBR":
        """A 'degenerate' MBR that contains a single point (zero area)."""
        return MBR(x, y, x, y)

    @staticmethod
    def from_points(points, margin: float = 0.0) -> "MBR":
        """Smallest MBR covering all given points (objects with .x/.y)."""
        xs = [p.x for p in points]
        ys = [p.y for p in points]
        return MBR(min(xs) - margin, min(ys) - margin,
                   max(xs) + margin, max(ys) + margin)

    def copy(self) -> "MBR":
        return MBR(self.min_x, self.min_y, self.max_x, self.max_y)

    # ------------------------------------------------------------------
    # measurements
    # ------------------------------------------------------------------

    @property
    def width(self) -> float:
        return self.max_x - self.min_x

    @property
    def height(self) -> float:
        return self.max_y - self.min_y

    def area(self) -> float:
        """Area of the rectangle.

        Why do we care?  Because 'how much bigger does this box get?' is the
        main question the R-Tree asks when deciding where to insert.
        A zero-area MBR is a single point (a leaf entry).
        """
        width = max(0.0, self.max_x - self.min_x)
        height = max(0.0, self.max_y - self.min_y)
        return width * height

    def margin(self) -> float:
        """Perimeter.  Used as a secondary splitting criterion (smaller
        perimeter => squarer boxes => less overlap in practice)."""
        return 2.0 * (self.width + self.height)

    # ------------------------------------------------------------------
    # growth
    # ------------------------------------------------------------------

    def union(self, other: "MBR") -> "MBR":
        """Smallest MBR that contains both this MBR and `other`."""
        return MBR(min(self.min_x, other.min_x),
                   min(self.min_y, other.min_y),
                   max(self.max_x, other.max_x),
                   max(self.max_y, other.max_y))

    def enlargement_needed(self, other: "MBR") -> float:
        """How much extra area would this MBR gain if it had to cover `other`?

        This is THE number Guttman's original R-Tree paper minimises during
        insertion.  Zero means `other` already fits inside (perfect choice --
        nothing grows, so no extra overlap is created anywhere in the tree).
        """
        return self.union(other).area() - self.area()

    def enlarge(self, other: "MBR") -> "MBR":
        """Grow this MBR in place so that it also covers `other`.

        Called after inserting into a child: the parent's summary must stay
        true, so it has to stretch to include the new point.  The stretch is
        then propagated all the way up to the root.
        """
        self.min_x = min(self.min_x, other.min_x)
        self.min_y = min(self.min_y, other.min_y)
        self.max_x = max(self.max_x, other.max_x)
        self.max_y = max(self.max_y, other.max_y)
        return self

    def enlarge_to_point(self, x: float, y: float) -> "MBR":
        """Same as `enlarge()` but for a single point (avoids allocating)."""
        if x < self.min_x:
            self.min_x = x
        if x > self.max_x:
            self.max_x = x
        if y < self.min_y:
            self.min_y = y
        if y > self.max_y:
            self.max_y = y
        return self

    # ------------------------------------------------------------------
    # tests
    # ------------------------------------------------------------------

    def intersects(self, other: "MBR") -> bool:
        """Do the two boxes overlap (touching counts)?

        Answered by asking 'are they separated?' and negating -- 4 comparisons.

        WHY THE EPSILON SLACK?  (bug found by the audit suite -- do not remove)
        This test decides whether we PRUNE a whole subtree, while the leaf test
        that decides whether to REPORT a POI (`contains_point`) is
        EPSILON-tolerant.  With a strict test here and a tolerant test there,
        the two disagree: a node lying a nanometre outside the query window is
        pruned even though its POIs would have been reported -> FALSE
        NEGATIVES (29 of them on the 16x16 grid dataset with the window
        [-7.5, 7.5]).  Pruning must never be stricter than reporting, so both
        use the same EPSILON notion of "touching".
        """
        return not (other.max_x < self.min_x - EPSILON
                    or other.min_x > self.max_x + EPSILON
                    or other.max_y < self.min_y - EPSILON
                    or other.min_y > self.max_y + EPSILON)

    def contains(self, other: "MBR") -> bool:
        return (self.min_x <= other.min_x and self.max_x >= other.max_x
                and self.min_y <= other.min_y and self.max_y >= other.max_y)

    def contains_point(self, x: float, y: float) -> bool:
        """Is the point inside?  Edges are considered inside so that a point
        lying exactly on a border is never lost."""
        return (self.min_x - EPSILON <= x <= self.max_x + EPSILON
                and self.min_y - EPSILON <= y <= self.max_y + EPSILON)

    def min_distance_sq(self, x: float, y: float) -> float:
        """Minimum possible squared distance from (x, y) to this box.

        Identical logic to Rectangle.min_distance_sq_to_point:
          * inside the box  -> 0
          * purely horizontal/vertical gap -> that gap
          * diagonal gap    -> sqrt is deferred, we return the square

        The R-Tree kNN search uses this to order which node to open first
        (best-first search) and to stop early: once the closest unopened node
        is farther than our k-th best answer, no new answer can win.
        """
        # EPSILON slack, for the same reason `intersects` has it: a query
        # point a nanometre outside the box is logically ON it, so the lower
        # bound must be 0.  A bound that is too small is harmless (we simply
        # open the node); a bound that is too large can lose an answer.
        dx = 0.0
        if x < self.min_x - EPSILON:
            dx = self.min_x - x
        elif x > self.max_x + EPSILON:
            dx = x - self.max_x

        dy = 0.0
        if y < self.min_y - EPSILON:
            dy = self.min_y - y
        elif y > self.max_y + EPSILON:
            dy = y - self.max_y

        return dx * dx + dy * dy

    # ------------------------------------------------------------------
    # helpers
    # ------------------------------------------------------------------

    def to_dict(self) -> dict:
        return {"min_x": self.min_x, "min_y": self.min_y,
                "max_x": self.max_x, "max_y": self.max_y}

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return (f"MBR(x[{self.min_x:.3f},{self.max_x:.3f}], "
                f"y[{self.min_y:.3f},{self.max_y:.3f}])")
