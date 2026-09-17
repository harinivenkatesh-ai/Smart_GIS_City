"""
geometry.py -- basic 2D geometry helpers used by every spatial structure.

WHY THIS FILE EXISTS
--------------------
Both the Quad Tree and the R-Tree need the same low level geometry operations:

    * Is a point inside a rectangle?
    * Do two rectangles overlap?
    * What is the closest possible distance between a point and a rectangle?

Putting them in one place means the two trees can be compared fairly:
they call the *same* code, so any speed difference comes from the tree
structure (which is what we want to study) and not from one of them using a
faster distance formula.

COORDINATE SYSTEM (important for the viva)
------------------------------------------
The raw data is latitude / longitude in degrees.  Degrees are NOT a uniform
unit of length: one degree of longitude is ~111 km at the equator but only
~40 km near the poles, and one degree of latitude is ~111 km everywhere.
If we measured distance directly in degrees, "nearest" would be distorted
(the map would be stretched horizontally).

So we convert every POI once, at load time, into a *local planar projection*
(an "equirectangular projection" centred on Chennai):

    x (km) = (longitude - lon0) * 111.320 * cos(lat0)
    y (km) = (latitude  - lat0) * 110.574

Inside a single city this approximation is extremely accurate
(error well under 0.1% over tens of kilometres) and, crucially, it lets us
use ordinary Euclidean / Pythagoras distance, which is what the textbooks
assume when they describe Quad Tree and R-Tree pruning.

`haversine_km()` is still provided so we can *prove* (in the test suite) that
the planar ordering of results matches the true great-circle ordering for a
city-sized area.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

EARTH_RADIUS_KM = 6371.0088

# Centre of Chennai -- the origin (0, 0) of our local planar coordinate system.
CHENNAI_LAT0 = 13.0827
CHENNAI_LON0 = 80.2707

KM_PER_DEG_LAT = 111.320  # roughly constant everywhere on Earth
KM_PER_DEG_LON_AT_EQUATOR = 111.320

# Two floating point numbers are treated as "the same coordinate" if they
# differ by less than this.  Needed for duplicate-coordinate handling.
EPSILON = 1e-9


def km_per_deg_lon(latitude: float) -> float:
    """How many kilometres one degree of longitude is at a given latitude."""
    return KM_PER_DEG_LON_AT_EQUATOR * math.cos(math.radians(latitude))


def project(latitude: float, longitude: float) -> tuple[float, float]:
    """Convert (lat, lon) in degrees -> (x, y) in kilometres from Chennai centre.

    Why: gives us a flat, uniform, metres-like plane so Pythagoras is valid.
    """
    x = (longitude - CHENNAI_LON0) * km_per_deg_lon(CHENNAI_LAT0)
    y = (latitude - CHENNAI_LAT0) * KM_PER_DEG_LAT
    return x, y


def unproject(x: float, y: float) -> tuple[float, float]:
    """Inverse of `project()`: (x, y) in km -> (latitude, longitude) in degrees."""
    lat = y / KM_PER_DEG_LAT + CHENNAI_LAT0
    lon = x / km_per_deg_lon(CHENNAI_LAT0) + CHENNAI_LON0
    return lat, lon


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """True great-circle distance in km (the 'textbook correct' answer).

    Used by the tests to verify that our fast planar distance gives the same
    ordering of results at city scale.  NOT used inside the trees because a
    square root + 4 trigonometric calls per comparison would slow every
    benchmark down without changing the pruning logic.
    """
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = phi2 - phi1
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2.0) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2.0) ** 2
    return 2.0 * EARTH_RADIUS_KM * math.asin(math.sqrt(a))


def distance_sq(ax: float, ay: float, bx: float, by: float) -> float:
    """Squared Euclidean distance between two planar points.

    Why *squared*?  Comparing distances does not need the square root, and
    sqrt() is one of the slowest basic operations.  kNN does millions of
    comparisons, so we compare squares and take one sqrt at the very end.
    """
    dx = ax - bx
    dy = ay - by
    return dx * dx + dy * dy


def distance(ax: float, ay: float, bx: float, by: float) -> float:
    """Euclidean distance in kilometres (planar projection)."""
    return math.sqrt(distance_sq(ax, ay, bx, by))


def point_to_segment_distance_sq(
    px: float, py: float,
    ax: float, ay: float,
    bx: float, by: float,
) -> float:
    """Shortest squared distance from point P to the line segment AB.

    Used by the route (corridor) filter.

    Method: project P onto the infinite line AB, but *clamp* the projection
    parameter t to [0, 1].  Clamping is what makes it a segment instead of an
    infinite line -- if the perpendicular foot falls before A (t < 0) the
    closest point is A itself; if it falls after B (t > 1) it is B.
    """
    dx, dy = bx - ax, by - ay
    length_sq = dx * dx + dy * dy
    if length_sq == 0.0:              # A and B are the same point (degenerate)
        return distance_sq(px, py, ax, ay)
    t = ((px - ax) * dx + (py - ay) * dy) / length_sq
    if t < 0.0:
        t = 0.0
    elif t > 1.0:
        t = 1.0
    cx, cy = ax + t * dx, ay + t * dy   # closest point on the segment
    return distance_sq(px, py, cx, cy)


# ---------------------------------------------------------------------------
# Rectangle -- the boundary of a Quad Tree node
# ---------------------------------------------------------------------------

@dataclass
class Rectangle:
    """An axis-aligned rectangle described by its four sides.

    A Quad Tree node *owns* a rectangle: every point stored inside that node
    (or anywhere below it) is guaranteed to lie inside this rectangle.  That
    guarantee is exactly what allows pruning: if the query window does not
    overlap this rectangle, then no point below it can possibly be an answer,
    so we can skip millions of points with a single comparison.
    """

    min_x: float
    min_y: float
    max_x: float
    max_y: float

    # -- basic measurements -------------------------------------------------

    @property
    def width(self) -> float:
        return self.max_x - self.min_x

    @property
    def height(self) -> float:
        return self.max_y - self.min_y

    @property
    def centre_x(self) -> float:
        return (self.min_x + self.max_x) / 2.0

    @property
    def centre_y(self) -> float:
        return (self.min_y + self.max_y) / 2.0

    def area(self) -> float:
        return self.width * self.height

    # -- the three tests the Quad Tree needs --------------------------------

    def contains_point(self, x: float, y: float) -> bool:
        """Is (x, y) inside this rectangle?  Edges count as inside.

        Why inclusive (<= and >=)?  A point exactly on a subdivision line must
        still belong to *some* node, otherwise insertion would silently drop it.
        """
        return (self.min_x - EPSILON <= x <= self.max_x + EPSILON
                and self.min_y - EPSILON <= y <= self.max_y + EPSILON)

    def intersects(self, other: "Rectangle") -> bool:
        """Do two rectangles share at least one point?

        The fastest way to answer this is to ask the opposite question
        ("are they completely separated?") and negate it.  Two axis-aligned
        rectangles are separated if one is entirely left/right/above/below
        the other.

        WHY THE EPSILON SLACK?  (bug found by the audit suite -- do not remove)
        This test decides whether we PRUNE a whole subtree; the leaf test that
        actually reports a POI (`contains_point`) is EPSILON-tolerant, because
        coordinates built by repeated halving can land 1 ULP outside the box
        they logically belong to.  If this test were strict while the leaf test
        were tolerant, the two would disagree: a node sitting a nanometre
        outside the query window would be pruned even though its POIs WOULD
        have been reported -> a FALSE NEGATIVE.  Making the prune test at
        least as permissive as the report test removes that class of bug:
        we may open a few extra nodes, we may never lose an answer.
        """
        return not (other.max_x < self.min_x - EPSILON
                    or other.min_x > self.max_x + EPSILON
                    or other.max_y < self.min_y - EPSILON
                    or other.min_y > self.max_y + EPSILON)

    def contains_rectangle(self, other: "Rectangle") -> bool:
        """Does this rectangle completely contain `other`?

        EPSILON slack is deliberate: rectangles are built by repeated halving
        and doubling, so a side can end up 1 ULP shorter than the box it is
        supposed to cover.  Without the slack, QuadTree root growth would
        reject its own old root (bug found by test_engine_dynamic_insert_stress).
        """
        return (self.min_x - EPSILON <= other.min_x and self.max_x + EPSILON >= other.max_x
                and self.min_y - EPSILON <= other.min_y and self.max_y + EPSILON >= other.max_y)

    def min_distance_sq_to_point(self, x: float, y: float) -> float:
        """Smallest possible squared distance from (x, y) to ANY point of this
        rectangle (including its interior).

        This is the heart of Quad Tree kNN pruning:
          * point inside the rectangle            -> distance 0
          * point to the left / right of it       -> horizontal gap
          * point above / below it                -> vertical gap
          * point diagonally outside (e.g. NW)    -> Pythagoras on both gaps

        If this minimum distance is already larger than our k-th best answer
        so far, then *nothing* inside the rectangle can beat it, so the whole
        subtree can be thrown away.  That is "branch and bound".
        """
        # EPSILON slack, for the same reason `intersects` has it: a point that
        # sits a nanometre outside the rectangle is logically ON it.  Treating
        # it as "inside, distance 0" only makes the kNN bound slightly more
        # conservative, which is the safe direction -- a bound that is too
        # small prunes nothing, a bound that is too large can lose an answer.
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

    # -- helpers ------------------------------------------------------------

    def expanded(self, margin: float) -> "Rectangle":
        """Grow the rectangle by `margin` on all four sides (used by buffering)."""
        return Rectangle(self.min_x - margin, self.min_y - margin,
                         self.max_x + margin, self.max_y + margin)

    def to_dict(self) -> dict:
        return {"min_x": self.min_x, "min_y": self.min_y,
                "max_x": self.max_x, "max_y": self.max_y}

    @staticmethod
    def from_points(points, margin: float = 0.0) -> "Rectangle":
        """Build the smallest rectangle that contains every point in `points`.

        `points` may be anything with .x / .y attributes.
        """
        xs = [p.x for p in points]
        ys = [p.y for p in points]
        return Rectangle(min(xs) - margin, min(ys) - margin,
                         max(xs) + margin, max(ys) + margin)

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return (f"Rectangle(x[{self.min_x:.3f},{self.max_x:.3f}], "
                f"y[{self.min_y:.3f},{self.max_y:.3f}])")
