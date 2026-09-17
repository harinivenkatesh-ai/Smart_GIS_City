"""
run_mutation_checks.py -- MUTATION TESTING: proof that the test suite has teeth.

A test suite that passes proves nothing unless it can also FAIL.  This script
deliberately injects bugs (mutations) into the DSA core, re-runs the test suite
against the broken copy, and records whether the tests caught it.

    CAUGHT   = at least one test failed  -> the suite protects this behaviour
    SURVIVED = all tests still passed    -> gap in the test suite (or the
                                            mutated code is only an optimisation)

Usage:  python giscore/tests/run_mutation_checks.py
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

MUTATIONS = [
    {
        "id": "M1",
        "title": "Quad Tree: remove the floating-point snap in quadrant assignment",
        "file": "giscore/structures/quadtree.py",
        "find": "east = x >= cx - EPSILON      # right half?",
        "replace": "east = x >= cx               # right half?",
        "expect": "CAUGHT",
    },
    {
        "id": "M2",
        "title": "Quad Tree: range query uses strict inequality (loses points on the border)",
        "file": "giscore/structures/quadtree.py",
        "find": "            if window.contains_point(poi.x, poi.y):",
        "replace": "            if (window.min_x < poi.x < window.max_x and\n                    window.min_y < poi.y < window.max_y):",
        "expect": "CAUGHT",
    },
    {
        "id": "M3",
        "title": "Quad Tree kNN: never stop early (remove the branch-and-bound bound)",
        "file": "giscore/structures/quadtree.py",
        "find": "            if len(best) >= k and node_dist_sq > worst_dist_sq:",
        "replace": "            if False:  # MUTATION: bound removed",
        "expect": "CAUGHT",
    },
    {
        "id": "M4",
        "title": "R-Tree: stop refreshing parent entry MBRs from their children",
        "file": "giscore/structures/rtree.py",
        "find": "        if not self.is_leaf:\n            for entry in self.entries:\n                if entry.child is not None:\n                    entry.mbr = entry.child.mbr.copy()",
        "replace": "        if False:  # MUTATION: entry MBR refresh removed\n            pass",
        "expect": "CAUGHT",
    },
    {
        "id": "M5",
        "title": "R-Tree kNN: never stop early (remove the branch-and-bound bound)",
        "file": "giscore/structures/rtree.py",
        "find": "            if len(best) >= k and node_dist_sq > worst_dist_sq:",
        "replace": "            if False:  # MUTATION: bound removed",
        "expect": "CAUGHT",
    },
    {
        "id": "M6",
        "title": "R-Tree kNN: stop pruning children (always descend into every branch)",
        "file": "giscore/structures/rtree.py",
        "find": "                    if len(best) < k or child_dist_sq <= worst_dist_sq:",
        "replace": "                    if True:  # MUTATION: no pruning",
        "expect": "CAUGHT",
    },
    {
        "id": "M7",
        "title": "Quad Tree: remove the max-depth duplicate-coordinate safety valve",
        "file": "giscore/structures/quadtree.py",
        "find": "if not self.divided and (len(self.points) < self.capacity or self.depth >= self.max_depth):",
        "replace": "if not self.divided and len(self.points) < self.capacity:  # MUTATION",
        "expect": "CAUGHT",
    },
    {
        "id": "M8",
        "title": "Geometry: rectangle minimum distance ignores the vertical gap",
        "file": "giscore/structures/geometry.py",
        "find": "        dy = 0.0\n        if y < self.min_y:\n            dy = self.min_y - y\n        elif y > self.max_y:\n            dy = y - self.max_y\n\n        return dx * dx + dy * dy",
        "replace": "        return dx * dx  # MUTATION: vertical component dropped",
        "expect": "CAUGHT",
    },
    {
        "id": "M9",
        "title": "Route filter: skip the exact stage-2 geometry check (return all candidates)",
        "file": "giscore/queries/route_filter.py",
        "find": "            if best_sq <= buffer_sq:\n                scored.append((best_sq, poi))",
        "replace": "            scored.append((best_sq, poi))  # MUTATION: no exact filter",
        "expect": "CAUGHT",
    },
    {
        "id": "M11",
        "title": "Shared tie-break: ignore poi_id (ties fall back to discovery order)",
        "file": "giscore/structures/candidate.py",
        "find": "        return self.poi_id < other.poi_id",
        "replace": "        return False  # MUTATION: no deterministic tie-break",
        "expect": "CAUGHT",
    },
    {
        "id": "M12",
        "title": "Brute force reference: sort by distance only, forget poi_id",
        "file": "giscore/queries/baseline.py",
        "find": "    scored.sort(key=lambda item: (item[0], item[1].poi_id))",
        "replace": "    scored.sort(key=lambda item: item[0])  # MUTATION",
        "expect": "CAUGHT",
    },
    {
        "id": "M13",
        "title": "1D index kNN: sort by distance only, forget poi_id",
        "file": "giscore/queries/baseline.py",
        "find": "            best.sort(key=lambda item: (item[0], item[1].poi_id))",
        "replace": "            best.sort(key=lambda item: item[0])  # MUTATION",
        "expect": "CAUGHT",
    },
    {
        "id": "M10",
        "title": "R-Tree: pick a random child instead of least enlargement (quality only)",
        "file": "giscore/structures/rtree.py",
        "find": "                if best_key is None or key < best_key:",
        "replace": "                if best_key is None or (key < best_key and len(node.entries) % 3 == 0):",
        "expect": "SURVIVED (heuristic, not correctness)",
    },
]


def run_mutation(mutation: dict) -> dict:
    tmp = Path(tempfile.mkdtemp(prefix="mutation_"))
    try:
        # Copy the whole package so the mutation cannot damage the real code.
        for item in ("giscore",):
            shutil.copytree(ROOT / item, tmp / item,
                            ignore=shutil.ignore_patterns("__pycache__"))
        target = tmp / mutation["file"]
        source = target.read_text(encoding="utf-8")
        if mutation["find"] not in source:
            return {"id": mutation["id"], "result": "PATCH-FAILED",
                    "title": mutation["title"], "detail": "search string not found"}
        target.write_text(source.replace(mutation["find"], mutation["replace"], 1),
                          encoding="utf-8")

        proc = subprocess.run(
            [sys.executable, "-m", "pytest", "giscore/tests/", "-q",
             "-x", "-p", "no:cacheprovider"],
            cwd=tmp, capture_output=True, text=True, timeout=900)
        failed = proc.returncode != 0
        lines = [line.strip() for line in proc.stdout.strip().splitlines() if line.strip()]
        # Guard against mistaking a pytest usage error for a caught mutation.
        if proc.returncode != 0 and not any("passed" in line or "failed" in line
                                            or "error" in line.lower() for line in lines):
            return {"id": mutation["id"], "result": "HARNESS-ERROR",
                    "title": mutation["title"], "detail": " | ".join(lines[-3:])}
        tail = lines[-4:]
        return {"id": mutation["id"], "result": "CAUGHT" if failed else "SURVIVED",
                "title": mutation["title"], "expect": mutation["expect"],
                "detail": " | ".join(tail)}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main() -> int:
    print("=" * 78)
    print("MUTATION TESTING -- deliberately breaking the DSA core")
    print("=" * 78)
    rows = []
    for mutation in MUTATIONS:
        outcome = run_mutation(mutation)
        rows.append(outcome)
        print(f"[{outcome['id']:>3}] {outcome['result']:<9} {outcome['title']}")
        if outcome["result"] == "PATCH-FAILED":
            print(f"        !! {outcome['detail']}")
        else:
            print(f"        expected: {outcome['expect']}")
            print(f"        tail: {outcome['detail'][:160]}")

    caught = sum(1 for row in rows if row["result"] == "CAUGHT")
    survived = [row for row in rows if row["result"] == "SURVIVED"]
    print("-" * 78)
    print(f"mutations: {len(rows)}   caught: {caught}   survived: {len(survived)}")
    for row in survived:
        print(f"   SURVIVED: [{row['id']}] {row['title']} -> {row['expect']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
