"""
tracer.py -- records WHAT a query did, so the website can show it.

Academic goal: a spatial index is only impressive if you can *see* that it
skipped most of the data.  A Tracer is a small object passed into a query;
the tree calls it every time it visits a node, prunes a node, or examines a
point.  Afterwards the frontend paints:

    VISITED  (amber)  - regions the algorithm actually opened
    PRUNED   (faded)  - regions it refused to open, and why
    RESULT   (green)  - the POIs that came back

The tracer is optional (default None) and adds no cost to benchmarks because
the benchmark code deliberately does not pass one.
"""

from __future__ import annotations

from typing import Any


class QueryTrace:
    """Collects statistics plus a human-readable story of one query."""

    def __init__(self, algorithm: str = "", query: str = "") -> None:
        self.algorithm = algorithm            # e.g. "Quad Tree kNN"
        self.query = query                    # e.g. "Nearest 5 hospitals"
        self.visited_nodes: list[int] = []    # ids of nodes we opened
        self.pruned_nodes: list[int] = []     # ids of nodes we skipped
        self.result_ids: list[str] = []       # ids of returned POIs
        self.nodes_visited = 0
        self.nodes_pruned = 0
        self.points_examined = 0              # how many POIs were distance-tested
        self.steps: list[str] = []            # "Explain this query" narration
        self.extra: dict[str, Any] = {}

    # -- recording ----------------------------------------------------------

    def visit(self, node_id: int) -> None:
        self.visited_nodes.append(node_id)
        self.nodes_visited += 1

    def prune(self, node_id: int) -> None:
        self.pruned_nodes.append(node_id)
        self.nodes_pruned += 1

    def examine(self, count: int = 1) -> None:
        self.points_examined += count

    def result(self, poi_id: str) -> None:
        self.result_ids.append(poi_id)

    def step(self, text: str) -> None:
        self.steps.append(text)

    # -- output -------------------------------------------------------------

    @property
    def pruning_ratio(self) -> float:
        """Fraction of *known* nodes that were skipped (0..1)."""
        total = self.nodes_visited + self.nodes_pruned
        return (self.nodes_pruned / total) if total else 0.0

    def to_dict(self) -> dict:
        return {
            "algorithm": self.algorithm,
            "query": self.query,
            "visited_nodes": self.visited_nodes,
            "pruned_nodes": self.pruned_nodes,
            "result_ids": self.result_ids,
            "nodes_visited": self.nodes_visited,
            "nodes_pruned": self.nodes_pruned,
            "points_examined": self.points_examined,
            "pruning_ratio": round(self.pruning_ratio, 4),
            "steps": self.steps,
            "extra": self.extra,
        }

    def __repr__(self) -> str:  # pragma: no cover
        return (f"QueryTrace(visited={self.nodes_visited}, pruned={self.nodes_pruned}, "
                f"examined={self.points_examined})")
