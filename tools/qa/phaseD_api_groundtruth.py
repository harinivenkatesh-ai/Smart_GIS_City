"""Phase D API ground truth.

Establishes, BEFORE any browser test, exactly what the backend says for the
Phase D demo sequence.  Every number the browser test asserts is checked
against the JSON this script writes.

Run:  python3 tools/qa/phaseD_api_groundtruth.py      (backend must be on :8000)

Sections
  A. structure payload field + range audit
  B. demo kNN (nearest 5 hospitals from Chennai Central) on all four indexes
  C. range query on quadtree + rtree
  D. trace id integrity: every visited/pruned id is a real node, sets disjoint
"""
import json
import os
import urllib.request
import urllib.error
from collections import Counter

BASE = os.environ.get("API_BASE", "http://localhost:8000")
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "phaseD_api_groundtruth.json")
PASS, FAIL = [], []


def check(name, ok, detail=""):
    (PASS if ok else FAIL).append(name)
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}{(' :: ' + detail) if detail else ''}")


def get(path):
    with urllib.request.urlopen(f"{BASE}{path}", timeout=60) as r:
        return json.load(r)


def post(path, body):
    req = urllib.request.Request(
        f"{BASE}{path}",
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        return json.load(e)


print("=" * 78)
print("A. STRUCTURE PAYLOAD AUDIT")
print("=" * 78)

qt = get("/api/structure/quadtree")
rt = get("/api/structure/rtree")

qt_nodes, rt_nodes = qt["nodes"], rt["nodes"]
print(f"  quadtree nodes: {len(qt_nodes)}   rtree nodes: {len(rt_nodes)}")
print(f"  quadtree sample node: {json.dumps(qt_nodes[0], sort_keys=True)}")

# The serialiser ships these under the shorter names `leaf` / `points` /
# `entries`; they carry exactly the information the spec asks for.
qt_required = {"id", "parent_id", "min_x", "min_y", "max_x", "max_y",
               "depth", "quadrant", "points", "leaf"}
sample = qt_nodes[0]
present = qt_required.issubset(sample.keys())
check("QuadTree node carries every required field", present,
      f"missing={sorted(qt_required - set(sample.keys()))}" if not present else "")
check("Every QuadTree node has all fields",
      not [n["id"] for n in qt_nodes if not qt_required.issubset(n.keys())])

rsample = rt_nodes[0]
print(f"  rtree sample node: {json.dumps(rsample, sort_keys=True)}")
rt_required = {"id", "parent_id", "min_x", "min_y", "max_x", "max_y",
               "level", "entries", "leaf"}
rpresent = rt_required.issubset(rsample.keys())
check("RTree node carries every required field", rpresent,
      f"missing={sorted(rt_required - set(rsample.keys()))}" if not rpresent else "")
check("Every RTree node has all fields",
      not [n["id"] for n in rt_nodes if not rt_required.issubset(n.keys())])

bad = [n["id"] for n in qt_nodes + rt_nodes
       if not (n["max_x"] >= n["min_x"] and n["max_y"] >= n["min_y"])]
check("All node rectangles are well formed (max >= min)", not bad, f"{len(bad)} bad")

qt_depths = sorted({n["depth"] for n in qt_nodes})
rt_levels = sorted({n["level"] for n in rt_nodes})
print(f"  quadtree depth range present: {qt_depths[0]}..{qt_depths[-1]}")
print(f"  rtree    level range present: {rt_levels[0]}..{rt_levels[-1]}")
check("Quad Tree and R-Tree depth ranges are NOT assumed identical",
      qt_depths != rt_levels, f"qt max depth {qt_depths[-1]} vs rtree max level {rt_levels[-1]}")

qt_by_depth = Counter(n["depth"] for n in qt_nodes)
rt_by_level = Counter(n["level"] for n in rt_nodes)
print(f"  quadtree nodes per depth: {dict(sorted(qt_by_depth.items()))}")
print(f"  rtree    nodes per level: {dict(sorted(rt_by_level.items()))}")

qt_ids = {n["id"] for n in qt_nodes}
rt_ids = {n["id"] for n in rt_nodes}
check("QuadTree parent ids all resolve",
      not [n["id"] for n in qt_nodes if n["parent_id"] is not None and n["parent_id"] not in qt_ids])
check("RTree parent ids all resolve",
      not [n["id"] for n in rt_nodes if n["parent_id"] is not None and n["parent_id"] not in rt_ids])
check("QuadTree has exactly one root",
      len([n["id"] for n in qt_nodes if n["parent_id"] is None]) == 1)
check("RTree has exactly one root",
      len([n["id"] for n in rt_nodes if n["parent_id"] is None]) == 1)
check("RTree leaf nodes expose their POI ids",
      not [n["id"] for n in rt_nodes if n["leaf"] and "poi_ids" not in n])
check("RTree internal node children all resolve",
      not [c for n in rt_nodes if not n["leaf"] for c in n.get("children", []) if c not in rt_ids])


def overlaps(a, b, eps=1e-9):
    return (min(a["max_x"], b["max_x"]) - max(a["min_x"], b["min_x"]) > eps and
            min(a["max_y"], b["max_y"]) - max(a["min_y"], b["min_y"]) > eps)


def sibling_overlaps(nodes, leaf_key="leaf"):
    by_parent = {}
    for n in nodes:
        if n[leaf_key] and n["parent_id"] is not None:
            by_parent.setdefault(n["parent_id"], []).append(n)
    pairs = 0
    for sibs in by_parent.values():
        for i in range(len(sibs)):
            for j in range(i + 1, len(sibs)):
                if overlaps(sibs[i], sibs[j]):
                    pairs += 1
    return pairs


quad_pairs = sibling_overlaps(qt_nodes)
rtree_pairs = sibling_overlaps(rt_nodes)
print(f"  overlapping SIBLING pairs -> QuadTree: {quad_pairs}, RTree: {rtree_pairs}")
check("Quad Tree siblings partition space (0 sibling overlaps)", quad_pairs == 0, f"{quad_pairs}")
check("R-Tree sibling MBRs overlap (object grouping, not a partition)", rtree_pairs > 0,
      f"{rtree_pairs} overlapping sibling pairs")

print()
print("=" * 78)
print("B. DEMO QUERY - nearest 5 hospitals from Chennai Central, all four indexes")
print("=" * 78)

DEMO = {"latitude": 13.0827, "longitude": 80.2707, "k": 5,
        "category": "hospital", "trace": True}
INDEXES = ["quadtree", "rtree", "linear", "oned"]

knn = {}
for idx in INDEXES:
    r = post("/api/search/nearest", dict(DEMO, index=idx))
    knn[idx] = r
    tr = r.get("trace") or {}
    print(f"\n  --- {idx} ---")
    for i, res in enumerate(r.get("results", []), 1):
        print(f"      {i}. {res['name'][:44]:44s} {res.get('distance_km')} km  [{res['id']}]")
    print(f"    trace: visited={len(tr.get('visited_nodes', []))} "
          f"pruned={len(tr.get('pruned_nodes', []))} "
          f"points_examined={r.get('points_examined')} "
          f"pruning_ratio={r.get('pruning_ratio')} elapsed={r.get('elapsed_ms')} ms")

signatures = {idx: tuple((res["id"], round(float(res["distance_km"]), 12))
                         for res in knn[idx].get("results", [])) for idx in INDEXES}
check("All four indexes return the same number of results",
      len({len(v) for v in signatures.values()}) == 1, str({k: len(v) for k, v in signatures.items()}))
check("All four indexes return IDENTICAL ordered kNN results",
      len(set(signatures.values())) == 1,
      "identical" if len(set(signatures.values())) == 1 else "MISMATCH")
for idx in INDEXES:
    d = [s[1] for s in signatures[idx]]
    check(f"  {idx}: distances non-decreasing", d == sorted(d), str(d))

print()
print("=" * 78)
print("C. RANGE QUERY")
print("=" * 78)

RANGE = {"min_lat": 13.02, "min_lon": 80.20, "max_lat": 13.12, "max_lon": 80.33,
         "category": "hospital", "trace": True}
rng = {}
for idx in ["quadtree", "rtree"]:
    r = post("/api/search/range", dict(RANGE, index=idx))
    rng[idx] = r
    tr = r.get("trace") or {}
    print(f"  range/{idx}: results={r.get('count')} visited={tr.get('nodes_visited')} "
          f"pruned={tr.get('nodes_pruned')} examined={r.get('points_examined')} "
          f"truncated={tr.get('truncated')}")

a = {res["id"] for res in rng["quadtree"].get("results", [])}
b = {res["id"] for res in rng["rtree"].get("results", [])}
check("Range query: QuadTree and RTree return the same result SET", a == b,
      f"qt={len(a)} rt={len(b)} symmetric_difference={len(a ^ b)}")

print()
print("=" * 78)
print("D. TRACE ID INTEGRITY  (the anti-fabrication gate)")
print("=" * 78)

combos = [("quadtree", "knn", knn["quadtree"]), ("rtree", "knn", knn["rtree"]),
          ("quadtree", "range", rng["quadtree"]), ("rtree", "range", rng["rtree"])]
node_sets = {"quadtree": qt_ids, "rtree": rt_ids}

for idx, kind, payload in combos:
    tr = payload.get("trace") or {}
    visited, pruned = tr.get("visited_nodes", []), tr.get("pruned_nodes", [])
    universe = node_sets[idx]
    check(f"{idx}/{kind}: trace present", bool(visited or pruned),
          f"visited={len(visited)} pruned={len(pruned)}")
    check(f"{idx}/{kind}: every VISITED id is a real {idx} node",
          not [i for i in visited if i not in universe])
    check(f"{idx}/{kind}: every PRUNED id is a real {idx} node",
          not [i for i in pruned if i not in universe])
    check(f"{idx}/{kind}: visited INTERSECT pruned is EMPTY",
          not (set(visited) & set(pruned)), f"{len(set(visited) & set(pruned))} shared")

qt_only, rt_only = qt_ids - rt_ids, rt_ids - qt_ids
qv = set(knn["quadtree"].get("trace", {}).get("visited_nodes", []))
rv = set(knn["rtree"].get("trace", {}).get("visited_nodes", []))
check("Quad Tree trace ids never leak into the R-Tree id space and vice versa",
      not (qv & rt_only) and not (rv & qt_only),
      f"qt-trace∩rt-only={len(qv & rt_only)} rt-trace∩qt-only={len(rv & qt_only)}")

for idx, kind, payload in combos:
    tr = payload.get("trace") or {}
    nc, listed = tr.get("nodes_visited"), len(tr.get("visited_nodes", []))
    if nc is None:
        continue
    if tr.get("truncated"):
        check(f"{idx}/{kind}: truncated trace discloses truncation and caps the list",
              listed <= nc and tr["truncated"] is True,
              f"listed={listed} exact_count={nc} truncated=True")
    else:
        check(f"{idx}/{kind}: trace.nodes_visited == len(visited_nodes)", nc == listed,
              f"reported={nc} actual={listed}")

print()
print("=" * 78)
print("E. FIELD-NAMING EQUIVALENCE  (cosmetic deviation, verified semantically)")
print("=" * 78)
print("  spec name        -> serialiser key")
print("  is_leaf          -> leaf")
print("  point_count      -> points")
print("  entry_count      -> entries")
print("  (no rename: backend tests + frontend depend on the shipped keys)")

# We do NOT rename; we PROVE the shipped keys carry the exact spec semantics.

qt_children = {}
for n in qt_nodes:
    if n["parent_id"] is not None:
        qt_children.setdefault(n["parent_id"], []).append(n["id"])
check("QuadTree `leaf` means exactly 'has no children' (is_leaf semantics)",
      all(n["leaf"] == (n["id"] not in qt_children) for n in qt_nodes))
check("QuadTree `leaf` is a real boolean on every node",
      all(isinstance(n["leaf"], bool) for n in qt_nodes))
qt_leaf_points = sum(n["points"] for n in qt_nodes if n["leaf"])
check("QuadTree sum of `points` over leaves == dataset size (point_count semantics)",
      qt_leaf_points == qt["stats"]["size"],
      f"sum={qt_leaf_points} dataset={qt['stats']['size']}")
check("QuadTree `points` is a non-negative int on every node",
      all(isinstance(n["points"], int) and n["points"] >= 0 for n in qt_nodes))

rt_children = {}
for n in rt_nodes:
    if n["parent_id"] is not None:
        rt_children.setdefault(n["parent_id"], []).append(n["id"])
check("RTree `leaf` means exactly 'has no children' (is_leaf semantics)",
      all(n["leaf"] == (n["id"] not in rt_children) for n in rt_nodes))
check("RTree `leaf` is a real boolean on every node",
      all(isinstance(n["leaf"], bool) for n in rt_nodes))
rt_leaf_entries = sum(n["entries"] for n in rt_nodes if n["leaf"])
check("RTree sum of `entries` over leaves == dataset size (entry_count semantics)",
      rt_leaf_entries == rt["stats"]["size"],
      f"sum={rt_leaf_entries} dataset={rt['stats']['size']}")
check("RTree internal `entries` == len(children) (entry_count semantics)",
      all(n["entries"] == len(n.get("children", [])) for n in rt_nodes if not n["leaf"]))
check("RTree leaf `entries` == len(poi_ids)",
      all(n["entries"] == len(n.get("poi_ids", [])) for n in rt_nodes if n["leaf"]))

print(f"  quadtree stats: {json.dumps(qt['stats'], sort_keys=True)}")
print(f"  rtree    stats: {json.dumps(rt['stats'], sort_keys=True)}")
check("RTree reports a non-zero measured overlap area (MBR overlap is real)",
      rt["stats"].get("overlap_area_km2", 0) > 0, f"{rt['stats'].get('overlap_area_km2')} km2")
check("RTree keeps M = 8 and min fill 4",
      rt["stats"].get("max_entries") == 8 and rt["stats"].get("min_entries") == 4,
      f"M={rt['stats'].get('max_entries')} min={rt['stats'].get('min_entries')}")

print()
print("=" * 78)
print(f"RESULT: {len(PASS)} passed, {len(FAIL)} failed")
for f in FAIL:
    print("   FAILED:", f)
print("=" * 78)

with open(OUT, "w") as fh:
    json.dump({"qt_nodes": len(qt_nodes), "rt_nodes": len(rt_nodes),
               "qt_depths": qt_depths, "rt_levels": rt_levels,
               "qt_by_depth": dict(qt_by_depth), "rt_by_level": dict(rt_by_level),
               "knn_signatures": {k: list(v) for k, v in signatures.items()},
               "knn_metrics": {k: {kk: knn[k].get(kk) for kk in
                                   ("elapsed_ms", "points_examined", "nodes_visited",
                                    "nodes_pruned", "pruning_ratio")} for k in INDEXES},
               "quad_stats": qt["stats"], "rtree_stats": rt["stats"],
               "range_metrics": {k: {kk: rng[k].get(kk) for kk in
                                     ("elapsed_ms", "points_examined", "nodes_visited",
                                      "nodes_pruned", "pruning_ratio")} for k in rng},
               "passed": PASS, "failed": FAIL}, fh, indent=2, default=str)
print("written:", OUT)
raise SystemExit(1 if FAIL else 0)
