"""
rtree.py -- R-Tree, written from scratch for this project.

=============================================================================
WHAT IS AN R-TREE?
=============================================================================
An R-Tree ("Rectangle Tree", Guttman 1984) is a balanced, height-balanced
search tree for spatial objects, in the same family as a B-Tree:

    * ALL data lives in the LEAVES, all leaves are at the SAME depth.
    * Every node holds between m and M entries (we use M = 8, m = M//2).
    * Each entry carries an MBR (Minimum Bounding Rectangle) that summarises
      everything stored below it, plus a pointer to the child (internal node)
      or to the actual POI (leaf).

Because it is height-balanced, the HEIGHT (and therefore the length of one
root-to-leaf path) is guaranteed to be O(log_m n) regardless of how badly
clustered the data is -- that is the main structural advantage over a
point Quad Tree, whose height depends on the data distribution.

IMPORTANT QUALIFICATION (do not skip this in the viva):
    guaranteed height  !=  guaranteed query cost.
A range or kNN query may have to visit SEVERAL branches at every level,
because the MBRs of sibling nodes are allowed to OVERLAP.  In the worst case
(every MBR overlaps every other one) a query degenerates to visiting the whole
tree, i.e. O(n).  The average case is good precisely because the insertion and
split heuristics keep MBRs small and overlap low -- which is why we spend so
much effort on "least enlargement" and on a sensible split.  See
docs/COMPLEXITY_ANALYSIS.md and the measured overlap figures on the dashboard.

=============================================================================
INSERTION IN ONE SENTENCE
=============================================================================
Descend from the root, at each level choosing the child whose MBR would grow
the LEAST to accommodate the new point; insert into the leaf; then walk back
up fixing MBRs and splitting any node that overflowed (a split may cascade all
the way up and even create a new root, which is how the tree grows taller).

=============================================================================
WHY "LEAST ENLARGEMENT"?
=============================================================================
Area is a proxy for "dead space": an MBR with a large area probably contains a
lot of empty room that future queries will have to walk through.  Choosing the
child that grows least keeps MBRs tight, tight MBRs overlap less, and less
overlap means fewer branches per query.  Zero enlargement (the new point is
already inside the child's box) is the best possible outcome.

=============================================================================
SPLITTING
=============================================================================
When a node ends up with M+1 entries it must be split into two nodes, each
with at least m entries.  We implement Guttman's QUADRATIC split:

    PickSeeds : find the two entries that would waste the most space if they
                were stored together (largest dead area) -- they clearly
                belong in different groups, so use them as the two seeds.
    Distribute: repeatedly take the entry with the strongest preference
                (largest |d1 - d2|) and give it to the group that needs the
                least enlargement, balancing by area / count on ties.
    Min-fill  : stop dumping entries into a group once the other group must
                receive the remainder to reach the minimum m.

It is called "quadratic" because PickSeeds looks at every PAIR of entries:
O(M^2).  With M = 8 that is 28 comparisons -- trivial, and much better than
the naive "first half / second half" split, which produces badly overlapping
boxes.  (A linear-cost variant exists; we deliberately keep the quadratic one
because it is easier to explain and gives visibly better pictures.)
"""

from __future__ import annotations

import heapq
import itertools
from typing import Callable, Iterable, Iterator, Optional

from .candidate import RankedCandidate
from .geometry import distance_sq
from .mbr import MBR
from ..data.poi_model import POI
from ..visualization.tracer import QueryTrace

_NODE_IDS = itertools.count(1)

# Default node capacities.  Small M is good for teaching/visualising;
# real systems often use M = 50..200 to match disk page sizes.
DEFAULT_MAX_ENTRIES = 8


class RTreeEntry:
    """One slot inside an R-Tree node.

    Either:
        child=RTreeNode, poi=None   -> internal entry (points to a subtree), or
        child=None,      poi=POI    -> leaf entry (points to real data).

    In both cases `mbr` is the summary rectangle of what the slot contains.
    """

    __slots__ = ("mbr", "child", "poi")

    def __init__(self, mbr: MBR, child: Optional["RTreeNode"] = None,
                 poi: Optional[POI] = None) -> None:
        self.mbr = mbr
        self.child = child
        self.poi = poi

    @property
    def is_leaf_entry(self) -> bool:
        return self.poi is not None

    def __repr__(self) -> str:  # pragma: no cover
        if self.poi is not None:
            return f"RTreeEntry(poi={self.poi.poi_id}, mbr={self.mbr})"
        return f"RTreeEntry(child=#{self.child.node_id}, mbr={self.mbr})"


class RTreeNode:
    """A node of the R-Tree: a list of entries plus their combined MBR."""

    __slots__ = ("node_id", "entries", "parent", "is_leaf", "max_entries",
                 "min_entries", "_mbr")

    def __init__(self,
                 is_leaf: bool = True,
                 parent: Optional["RTreeNode"] = None,
                 entries: Optional[list[RTreeEntry]] = None,
                 max_entries: int = DEFAULT_MAX_ENTRIES) -> None:
        self.node_id: int = next(_NODE_IDS)
        self.entries: list[RTreeEntry] = entries if entries is not None else []
        self.parent = parent
        self.is_leaf = is_leaf
        self.max_entries = max_entries
        # Minimum fill: half the capacity (at least 2).  Keeping nodes at least
        # half full is what makes the tree balanced and the height logarithmic.
        self.min_entries = max(2, max_entries // 2)
        self._mbr: Optional[MBR] = None
        if self.entries:
            self.recompute_mbr()

    # ------------------------------------------------------------------

    @property
    def mbr(self) -> MBR:
        """The node's bounding box = union of the MBRs of its entries."""
        if self._mbr is None:
            self.recompute_mbr()
        return self._mbr

    def recompute_mbr(self) -> None:
        """Recalculate this node's MBR from its entries.

        Called after every insertion and every split, all the way up to the
        root (RTree._fix_tree_after_insert).

        TWO JOBS HAPPEN HERE -- the second one is the subtle one:
          1. the node's own MBR = union of the MBRs of its entries;
          2. for an INTERNAL node, each entry's MBR is refreshed from the
             child it points at.

        Why (2)?  An entry MBR is a CACHE of the child's rectangle.  When a
        child grows (a point was inserted into it) WITHOUT overflowing, the
        parent is not split and nothing else would update that cache -- it
        would silently stay too small.  A later query would then test the
        query window against an out-of-date rectangle, decide "no overlap",
        prune the subtree, and MISS real answers.  This exact bug was caught
        by tests/test_rtree.py::test_invariants_after_bulk_insert: after
        inserting a 10th point, the root's entry for the right-hand leaf still
        described only the first 8 points.

        Doing the refresh here (one place) rather than at every call site
        makes the invariant impossible to forget.
        """
        if not self.entries:
            self._mbr = MBR(0.0, 0.0, 0.0, 0.0)
            return

        if not self.is_leaf:
            for entry in self.entries:
                if entry.child is not None:
                    entry.mbr = entry.child.mbr.copy()

        first = self.entries[0].mbr
        box = MBR(first.min_x, first.min_y, first.max_x, first.max_y)
        for entry in self.entries[1:]:
            box.enlarge(entry.mbr)
        self._mbr = box

    def add_entry(self, entry: RTreeEntry) -> None:
        self.entries.append(entry)
        if self._mbr is None:
            self._mbr = entry.mbr.copy()
        else:
            self._mbr.enlarge(entry.mbr)

    def is_full(self) -> bool:
        return len(self.entries) > self.max_entries

    def point_count(self) -> int:
        if self.is_leaf:
            return len(self.entries)
        return sum(entry.child.point_count() for entry in self.entries if entry.child)


class RTree:
    """The public R-Tree: root, configuration and all operations."""

    def __init__(self, max_entries: int = DEFAULT_MAX_ENTRIES,
                 min_entries: Optional[int] = None) -> None:
        if max_entries < 4:
            raise ValueError("max_entries must be at least 4 for a usable R-Tree")
        self.max_entries = max_entries
        self.root = RTreeNode(is_leaf=True, max_entries=max_entries)
        if min_entries is not None:
            self._min_override = max(2, min_entries)
            self.root.min_entries = self._min_override
        else:
            self._min_override = None
        self._size = 0          # number of POIs stored
        self._splits = 0        # how many node splits have happened
        self._root_splits = 0   # how many times the tree grew a level taller

    # ==================================================================
    # INSERTION
    # ==================================================================

    def insert(self, poi: POI) -> bool:
        """Insert one POI.  Dynamic -- the tree is never rebuilt.

        Steps:
          1. Choose the leaf (descend by least enlargement).
          2. Add the entry to that leaf.
          3. Walk back up: recompute MBRs; if a node now holds M+1 entries,
             split it (which may itself overflow the parent, and so on).
        """
        entry_mbr = MBR.from_point(poi.x, poi.y)
        leaf = self._choose_leaf(entry_mbr)
        leaf.add_entry(RTreeEntry(entry_mbr, poi=poi))
        self._size += 1
        self._fix_tree_after_insert(leaf)
        return True

    def insert_many(self, pois: Iterable[POI]) -> int:
        count = 0
        for poi in pois:
            self.insert(poi)
            count += 1
        return count

    def _choose_leaf(self, entry_mbr: MBR) -> RTreeNode:
        """Descend from the root to the leaf where the new entry belongs.

        At each internal node we score every child with
        (enlargement needed, child area, child entry count) and take the
        smallest -- a lexicographic tuple, so Python does the tie-breaking for
        us in exactly the order described in the project brief:

            least enlargement  ->  smallest area  ->  fewest entries
        """
        node = self.root
        while not node.is_leaf:
            best_entry: Optional[RTreeEntry] = None
            best_key: Optional[tuple] = None
            for entry in node.entries:
                child = entry.child
                if child is None:            # defensive: should not happen
                    continue
                enlargement = entry.mbr.enlargement_needed(entry_mbr)
                key = (enlargement, entry.mbr.area(), len(child.entries))
                if best_key is None or key < best_key:
                    best_key = key
                    best_entry = entry
            if best_entry is None or best_entry.child is None:
                break
            node = best_entry.child
        return node

    def _fix_tree_after_insert(self, node: RTreeNode) -> None:
        """Walk from `node` up to the root, repairing MBRs and splitting."""
        while node is not None:
            node.recompute_mbr()
            if len(node.entries) > node.max_entries:
                node = self._split_node(node)   # returns the parent to continue from
                continue
            node = node.parent
        # Keep the root's MBR fresh even when nothing split.
        self.root.recompute_mbr()

    def _split_node(self, node: RTreeNode) -> Optional[RTreeNode]:
        """Split an overflowing node and propagate the change to its parent.

        Returns the node that should be examined next (the parent, or None if
        we created a brand-new root and are therefore finished).
        """
        self._splits += 1
        left_entries, right_entries = quadratic_split(node.entries, node.min_entries)

        node.entries = left_entries
        node.recompute_mbr()

        sibling = RTreeNode(is_leaf=node.is_leaf, parent=node.parent,
                            entries=right_entries, max_entries=node.max_entries)
        if self._min_override is not None:
            sibling.min_entries = self._min_override
        sibling.recompute_mbr()

        # The entries that moved to the sibling may point at children (internal
        # node) -- those children now have a new parent.
        if not sibling.is_leaf:
            for entry in sibling.entries:
                if entry.child is not None:
                    entry.child.parent = sibling

        parent = node.parent
        if parent is None:
            # ---- ROOT SPLIT: the tree becomes one level taller -------------
            self._root_splits += 1
            new_root = RTreeNode(is_leaf=False, max_entries=node.max_entries,
                                 entries=[
                                     RTreeEntry(node.mbr.copy(), child=node),
                                     RTreeEntry(sibling.mbr.copy(), child=sibling),
                                 ])
            if self._min_override is not None:
                new_root.min_entries = self._min_override
            new_root.recompute_mbr()
            node.parent = new_root
            sibling.parent = new_root
            self.root = new_root
            return None

        # ---- normal split: register the new sibling with the parent -------
        # (The parent's entry for `node` is refreshed automatically by
        #  recompute_mbr(), which _fix_tree_after_insert calls on the parent.)
        parent.add_entry(RTreeEntry(sibling.mbr.copy(), child=sibling))
        return parent

    # ==================================================================
    # RANGE QUERY
    # ==================================================================

    def range_query(self, min_x: float, min_y: float, max_x: float, max_y: float,
                    trace: Optional[QueryTrace] = None,
                    accept: Optional[Callable[[POI], bool]] = None) -> list[POI]:
        """Return every POI inside the query rectangle.

        1. Build the query MBR.
        2. If a node's MBR does not intersect it -> PRUNE the whole subtree.
           Why is that legal?  The node's MBR contains every point below it,
           so "no overlap with the MBR" implies "no point below can be inside
           the query window".
        3. At a leaf, test the actual points.
        """
        window = MBR(min_x, min_y, max_x, max_y)
        if self._size == 0 or not self.root.mbr.intersects(window):
            if trace is not None:
                trace.prune(self.root.node_id)
            return []
        results: list[POI] = []
        self._range_search(self.root, window, results, trace)
        if accept is not None:
            results = [poi for poi in results if accept(poi)]
        return results

    def _range_search(self, node: RTreeNode, window: MBR,
                      results: list[POI], trace: Optional[QueryTrace]) -> None:
        if not node.mbr.intersects(window):
            if trace is not None:
                trace.prune(node.node_id)
            return
        if trace is not None:
            trace.visit(node.node_id)

        if node.is_leaf:
            for entry in node.entries:
                if trace is not None:
                    trace.examine()
                if entry.poi is not None and window.contains_point(entry.poi.x, entry.poi.y):
                    results.append(entry.poi)
        else:
            for entry in node.entries:
                child = entry.child
                if child is None:
                    continue
                if entry.mbr.intersects(window):
                    self._range_search(child, window, results, trace)
                elif trace is not None:
                    trace.prune(child.node_id)

    # ==================================================================
    # k-NEAREST-NEIGHBOUR  (best-first branch and bound)
    # ==================================================================

    def knn(self, x: float, y: float, k: int,
            accept: Optional[Callable[[POI], bool]] = None,
            trace: Optional[QueryTrace] = None) -> list[tuple[POI, float]]:
        """Return the k nearest POIs as [(poi, distance_km), ...], nearest first.

        Same strategy as the Quad Tree kNN so the two are directly comparable:

            * a MIN-HEAP of nodes ordered by `MBR.min_distance_sq` (the closest
              the query point could possibly be to anything in that subtree);
            * a MAX-HEAP of size k holding the current best answers
              (negated distances, because heapq is a min-heap);
            * stop as soon as the nearest unopened node is farther than our
              k-th best answer -- branch and bound.

        DETERMINISTIC TIE-BREAK: candidates are ranked by (distance, poi_id),
        the same rule the Quad Tree and the brute-force reference use
        (structures/candidate.py), so all structures return the SAME ordered
        list even when many POIs are equidistant.

        Why a heap instead of sorting?  Sorting needs all n distances first
        (O(n log n) and n distance tests).  The heap lets us stop early, often
        after examining a handful of nodes.
        """
        if k <= 0 or self._size == 0:
            return []

        counter = itertools.count()
        node_heap: list[tuple[float, int, RTreeNode]] = [
            (self.root.mbr.min_distance_sq(x, y), next(counter), self.root)
        ]
        # Heap of our k best candidates, worst at index 0 (see RankedCandidate).
        best: list[RankedCandidate] = []
        worst_dist_sq = float("inf")

        while node_heap:
            node_dist_sq, _, node = heapq.heappop(node_heap)

            if len(best) >= k and node_dist_sq > worst_dist_sq:
                if trace is not None:
                    trace.step(
                        f"Stop: nearest unvisited MBR is at least "
                        f"{node_dist_sq ** 0.5:.3f} km away while our {k}-th best answer is "
                        f"{worst_dist_sq ** 0.5:.3f} km. No remaining MBR can contain a "
                        f"better candidate."
                    )
                    for _, _, leftover in node_heap:
                        trace.prune(leftover.node_id)
                break

            if trace is not None:
                trace.visit(node.node_id)

            if node.is_leaf:
                for entry in node.entries:
                    if entry.poi is None:
                        continue
                    if trace is not None:
                        trace.examine()
                    if accept is not None and not accept(entry.poi):
                        continue
                    dist_sq = distance_sq(x, y, entry.poi.x, entry.poi.y)
                    candidate = RankedCandidate(dist_sq, entry.poi)
                    if len(best) < k:
                        heapq.heappush(best, candidate)
                        if len(best) == k:
                            worst_dist_sq = best[0].dist_sq
                    elif candidate.is_better_than(best[0]):
                        heapq.heapreplace(best, candidate)
                        worst_dist_sq = best[0].dist_sq
            else:
                for entry in node.entries:
                    child = entry.child
                    if child is None:
                        continue
                    child_dist_sq = entry.mbr.min_distance_sq(x, y)
                    # Do not even queue a branch that cannot contain a winner.
                    # NOTE (measured, see tests/run_mutation_checks.py mutation M6):
                    # with the best-first early stop above, skipping this test
                    # changes neither the answer nor the number of points
                    # examined -- it only avoids pushing hopeless entries onto
                    # the heap.  It is kept because it is the textbook form of
                    # branch and bound, it bounds heap memory, and it is what
                    # lets the visualiser show pruned branches.
                    if len(best) < k or child_dist_sq <= worst_dist_sq:
                        heapq.heappush(node_heap, (child_dist_sq, next(counter), child))
                    elif trace is not None:
                        trace.prune(child.node_id)

        best.sort(key=RankedCandidate.sort_key)     # (distance, poi_id) ascending
        results = [(candidate.poi, candidate.dist_sq ** 0.5) for candidate in best]
        if trace is not None:
            for poi, _ in results:
                trace.result(poi.poi_id)
        return results

    # ==================================================================
    # stats / traversal helpers
    # ==================================================================

    @property
    def size(self) -> int:
        return self._size

    def iter_nodes(self) -> Iterator[RTreeNode]:
        stack = [self.root]
        while stack:
            node = stack.pop()
            yield node
            if not node.is_leaf:
                stack.extend(entry.child for entry in node.entries if entry.child)

    def node_count(self) -> int:
        return sum(1 for _ in self.iter_nodes())

    def leaf_count(self) -> int:
        return sum(1 for node in self.iter_nodes() if node.is_leaf)

    def height(self) -> int:
        """Number of levels (a tree with only a root leaf has height 1)."""
        height = 1
        node = self.root
        while not node.is_leaf:
            height += 1
            first = next((e.child for e in node.entries if e.child), None)
            if first is None:
                break
            node = first
        return height

    def overlap_area(self) -> float:
        """Total pairwise overlap between sibling MBRs at every level.

        A quick health indicator reported on the dashboard: 0 means perfectly
        separated boxes (best case), a large value means queries will have to
        visit several branches.
        """
        total = 0.0
        for node in self.iter_nodes():
            boxes = [entry.mbr for entry in node.entries]
            for i in range(len(boxes)):
                for j in range(i + 1, len(boxes)):
                    a, b = boxes[i], boxes[j]
                    overlap_x = min(a.max_x, b.max_x) - max(a.min_x, b.min_x)
                    overlap_y = min(a.max_y, b.max_y) - max(a.min_y, b.min_y)
                    if overlap_x > 0 and overlap_y > 0:
                        total += overlap_x * overlap_y
        return total

    def stats(self) -> dict:
        nodes = list(self.iter_nodes())
        leaves = [n for n in nodes if n.is_leaf]
        leaf_sizes = [len(n.entries) for n in leaves]
        return {
            "structure": "RTree",
            "size": self._size,
            "max_entries": self.max_entries,
            "min_entries": self.root.min_entries,
            "nodes": len(nodes),
            "leaves": len(leaves),
            "height": self.height(),
            "splits": self._splits,
            "root_splits": self._root_splits,
            "avg_leaf_fill": round(sum(leaf_sizes) / len(leaf_sizes), 2) if leaf_sizes else 0,
            "overlap_area_km2": round(self.overlap_area(), 3),
        }

    def __len__(self) -> int:
        return self._size

    def __repr__(self) -> str:  # pragma: no cover
        return (f"RTree(size={self._size}, nodes={self.node_count()}, "
                f"height={self.height()}, M={self.max_entries})")


# ======================================================================
# QUADRATIC SPLIT  (Guttman 1984)
# ======================================================================

def quadratic_split(entries: list[RTreeEntry], min_entries: int) -> tuple[list[RTreeEntry], list[RTreeEntry]]:
    """Split M+1 entries into two groups of at least `min_entries` each.

    PICK SEEDS
        For every pair (i, j) compute the area of the box that would cover
        both, minus the two individual areas.  That difference is the DEAD
        SPACE created by storing them together.  Pick the pair with the
        largest dead space: they are the two most incompatible entries, so
        they become the first member of each group.

    DISTRIBUTE
        For each remaining entry compute d1 = enlargement of group 1 and
        d2 = enlargement of group 2.  Handle the entry with the largest
        |d1 - d2| first (it is the one we are least indifferent about).
        Give it to the group with the smaller d; break ties with smaller
        area, then fewer entries, then group 1.

    MIN FILL
        If one group has so few slots left that the other group could not
        reach `min_entries`, dump every remaining entry into the needy group.
        Without this rule a split could produce a node with 1 entry, which
        would break the "at least half full" guarantee of the R-Tree.
    """
    # --- PICK SEEDS ---------------------------------------------------
    seed1_idx, seed2_idx = 0, 1
    worst_waste = -1.0
    for i in range(len(entries)):
        for j in range(i + 1, len(entries)):
            a, b = entries[i].mbr, entries[j].mbr
            waste = a.union(b).area() - a.area() - b.area()
            if waste > worst_waste:
                worst_waste = waste
                seed1_idx, seed2_idx = i, j

    group1 = [entries[seed1_idx]]
    group2 = [entries[seed2_idx]]
    mbr1 = entries[seed1_idx].mbr.copy()
    mbr2 = entries[seed2_idx].mbr.copy()

    remaining = [e for idx, e in enumerate(entries) if idx not in (seed1_idx, seed2_idx)]

    # --- DISTRIBUTE ---------------------------------------------------
    while remaining:
        total_needed = len(remaining)

        # Min-fill guard: if group1 is full enough that group2 must take the
        # rest (or vice versa), assign everything at once.
        if len(group1) + total_needed <= min_entries:
            group1.extend(remaining)
            remaining = []
            break
        if len(group2) + total_needed <= min_entries:
            group2.extend(remaining)
            remaining = []
            break

        # Find the entry with the strongest preference for one group.
        best_pos = 0
        best_diff = -1.0
        best_d1 = best_d2 = 0.0
        for pos, entry in enumerate(remaining):
            d1 = mbr1.enlargement_needed(entry.mbr)
            d2 = mbr2.enlargement_needed(entry.mbr)
            diff = abs(d1 - d2)
            if diff > best_diff:
                best_diff = diff
                best_pos = pos
                best_d1, best_d2 = d1, d2

        entry = remaining.pop(best_pos)
        if best_d1 < best_d2:
            target, target_mbr = group1, mbr1
        elif best_d2 < best_d1:
            target, target_mbr = group2, mbr2
        else:
            # Tie-break 1: smaller area.  Tie-break 2: fewer entries.
            if mbr1.area() < mbr2.area():
                target, target_mbr = group1, mbr1
            elif mbr2.area() < mbr1.area():
                target, target_mbr = group2, mbr2
            elif len(group1) <= len(group2):
                target, target_mbr = group1, mbr1
            else:
                target, target_mbr = group2, mbr2
        target.append(entry)
        target_mbr.enlarge(entry.mbr)

    return group1, group2
