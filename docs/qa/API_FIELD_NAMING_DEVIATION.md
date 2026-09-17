# API field naming — `/api/structure/quadtree` and `/api/structure/rtree`

**Decision:** keep the shipped key names. **Not** renamed. This is a *cosmetic* API
naming deviation, recorded here with the evidence that the semantics are correct.

**Status:** accepted cosmetic naming, semantically verified.

---

## The deviation

The Phase D spec asked for these node fields:

| Spec name | Key actually shipped | Meaning |
|---|---|---|
| `is_leaf` | `leaf` | Is this node a leaf? |
| `point_count` | `points` | Quad Tree: points stored in this node |
| `entry_count` | `entries` | R-Tree: entries (children, or POIs in a leaf) |

Every other field matches the spec exactly: `id`, `parent_id`, `min_x`, `min_y`,
`max_x`, `max_y`, `depth`, `quadrant` (Quad Tree) and `id`, `parent_id`, bounds,
`level` (R-Tree). The R-Tree additionally exposes `children` on internal nodes
and `poi_ids` on leaves — both were requested ("children / POI IDs where
available").

## Why it was not renamed

Renaming would have been churn with no functional gain, and it would have risked
a regression in code that is already tested and validated:

- `backend/api/tests/test_structure_endpoints.py` asserts on the shipped keys.
- `frontend/src/components/canvas/drawLayers.js`, `SpatialCanvas.jsx`,
  `NodeInspector.jsx`, `TreeLayerControls.jsx` and `pages/Explorer.jsx` all read
  `leaf` / `points` / `entries`.
- The Phase D browser validation (97 checks) asserts on the rendered values.

Per instruction: *"Do not churn working code for cosmetic renaming."*

## Semantic proof (executable, not asserted by hand)

Run `python3 tools/qa/phaseD_api_groundtruth.py` → section **E. FIELD-NAMING
EQUIVALENCE**. Eleven checks, all passing:

1. `QuadTree leaf` means exactly *"has no children"* — recomputed from
   `parent_id` across all 1 661 nodes. → `is_leaf` semantics.
2. `QuadTree leaf` is a real boolean on every node.
3. **`sum(points)` over all Quad Tree leaves = 2 000 = the dataset size.** →
   `points` really is a point *count*.
4. `QuadTree points` is a non-negative int on every node.
5. `RTree leaf` means exactly *"has no children"* — recomputed across all 421 nodes.
6. `RTree leaf` is a real boolean on every node.
7. **`sum(entries)` over all R-Tree leaves = 2 000 = the dataset size.** →
   `entries` really is an entry *count* (every POI lives in exactly one leaf).
8. **Internal R-Tree `entries` == `len(children)`** on every internal node.
9. **Leaf R-Tree `entries` == `len(poi_ids)`** on every leaf.
10. R-Tree reports a non-zero measured overlap area (1 210.169 km²) — so the
    MBRs genuinely overlap rather than merely claiming to.
11. R-Tree keeps **M = 8** and **min fill 4** (user constraint, unchanged).

Checks 3, 7, 8 and 9 are the load-bearing ones: they prove the counts are
internally consistent with the tree structure and with the dataset, which is
exactly what `point_count` / `entry_count` are supposed to mean.

## What is displayed in the UI

`NodeInspector` shows, for a Quad Tree node: ID, Depth, Quadrant, **Points**,
Parent, Boundary, area, leaf/internal state. For an R-Tree node: ID, Level,
**Entries**, Members, Parent, MBR, area, leaf/internal state. The user-visible
labels say "Points" and "Entries" — the information required by the spec is
present and labelled in plain language.

## If a rename is wanted later

Mechanical, but do it as one atomic change and re-run the gate:

1. Serialiser: `backend/api/serializers.py` (or `services.py` — wherever
   `quadtree_structure` / `rtree_structure` build the node dicts).
2. `backend/api/tests/test_structure_endpoints.py`.
3. Frontend: `drawLayers.js`, `SpatialCanvas.jsx`, `NodeInspector.jsx`,
   `TreeLayerControls.jsx`, `Explorer.jsx`.
4. Re-run: `pytest giscore/tests`, `manage.py test api`,
   `tools/qa/phaseD_api_groundtruth.py`, `tools/qa/phaseD_final_validate.mjs`.

Note this changes a public response contract, so any other consumer must be
updated in the same change.
