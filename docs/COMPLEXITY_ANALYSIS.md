# Complexity Analysis — Qualified, Not Simplified

This document is the single source of truth for complexity claims in this
project. Every statement here is deliberately qualified. **We do not claim
"Quad Tree = O(log n) always" or "R-Tree range query = O(log n) always", because
both statements are false** and a viva examiner will (rightly) challenge them.

---

## 0. Notation

| Symbol | Meaning |
|--------|---------|
| `n`    | number of indexed POIs |
| `h`    | height of the tree (number of levels) |
| `C`    | Quad Tree node capacity (points stored per leaf before splitting) — we use 4 |
| `M`    | R-Tree maximum entries per node — we use 8; `m = M/2` is the minimum fill |
| `r`    | number of results a query returns |
| `k`    | number of neighbours requested |
| `d`    | dimensionality (2 here) |
| `V`    | number of **nodes visited** by a query |
| `E`    | number of **points examined** (distance/predicate tests actually performed) |

`V` and `E` are the quantities that decide real running time. Tree height `h`
alone does **not** determine query cost.

---

## 1. Linear Scan (baseline)

| Operation | Cost | Note |
|-----------|------|------|
| build     | O(n) | just store the list |
| range query | **O(n)** always | every POI is tested, no exceptions |
| kNN (sort) | O(n log n) | we sort all distances |
| kNN (heap) | O(n log k) | possible variant; we use the sort for clarity in the ground truth |
| insert   | O(1) amortised | append |

**Why O(n)?** The algorithm contains exactly one loop over all `n` records. It
cannot be sub-linear because it has no information that would let it skip a
record. This is the yardstick every other structure is measured against.

---

## 2. Simulated 1D Index (sorted by X, binary search)

| Operation | Cost | Note |
|-----------|------|------|
| build     | O(n log n) | one sort |
| range query | O(log n + s + r) | `s` = rows whose x falls in the window |
| kNN       | O(log n + s) per expanding round | rounds double the window, so O(log n + s·log(needed/start)) |
| insert    | O(n) memmove with `bisect` + `list.insert` | a real B-Tree would be O(log n) |

**Why it can be as bad as O(n):** if the query window is wide in x, then `s ≈ n`
— the index only helps in one dimension and the y-filter is a scan. This is the
honest answer to "can't you just use a normal database index?".

---

## 3. Quad Tree (point / bucket Quad Tree)

Three things must be kept apart — mixing them up is the classic viva trap.

### 3.1 Theoretical point Quad Tree (textbook, **no depth limit**)

The height depends on the **data distribution**, not on `n` alone.

* Uniformly spread data: `h = O(log n)` — each level quarters the area, so a
  leaf at depth `d` covers `area / 4^d` and stops splitting once it holds ≤ `C`
  points.
* Pathological data (points crowded along a curve, or clustered so that every
  subdivision leaves nearly all points in one quadrant): the height can grow to
  **`O(n)`**. There is **no height guarantee** in the abstract data structure.

### 3.2 OUR implementation (**depth is bounded — hard guarantee**)

| property | value |
|---|---|
| depth of any node | **always ≤ `max_depth`** |
| height of the tree | **always ≤ `max_depth + 1`** |

A node refuses to subdivide once `depth == max_depth`, so **no data set can make
the implemented tree exceed `max_depth`**. This is asserted by
`test_max_depth_is_never_exceeded` and
`test_max_depth_guarantee_under_pathological_clustering` (300 points zooming
into a corner, capacity 1, `max_depth = 8`), and re-checked by
`check_quadtree_invariants()` after every insertion test in the suite.

When the root is grown to accept a far-away POI, node depths **and**
`max_depth` are both shifted by +1 (`QuadTree._shift_depths`), so the invariant
"depth ≤ max_depth" still holds — the tree simply becomes one level taller.

### 3.3 The terminal overflow bucket (what happens *at* `max_depth`)

The node that cannot split further keeps the extra points in its list, so a leaf
may hold **more than `capacity`** points — and that is only ever allowed at
`max_depth` (the invariant checker enforces exactly this).

Consequences, stated plainly:

* 100 POIs at the identical address all land in one bucket; insertion still
  terminates and memory stays bounded (`test_duplicate_coordinates_do_not_recurse_forever`).
* Range and kNN queries that reach that bucket **scan it linearly**, so for
  those points the cost is `O(bucket size)`.
* This is a deliberate trade: **guaranteed termination instead of perfect
  balance**.

### 3.4 Operation costs in our implementation

With `n` points, height `h` (≤ `max_depth + 1`), capacity `C`, `r` results
returned, `V` = nodes visited, `E` = points examined:

| operation | expected (spread-out data) | worst case in OUR tree |
|-----------|---------------------------|------------------------|
| insert | O(h) ≈ O(log n) | **O(max_depth)** — bounded |
| point search | O(h) ≈ O(log n) | O(max_depth + bucket) |
| range query | O(V + E), ≈ O(h + r) | **O(n)** — a window covering everything must return everything |
| kNN (k ≪ n) | O(h log h + E log k), `E` ≈ O(k·C) | **O(n log n)** — if every point is at the same distance the bound cannot prune |

`V` and `E` are reported by `QueryTrace` for every query and are printed by the
website, so the claims above are checkable, not rhetorical.

## 4. R-Tree

### Height — the guarantee

* **Guaranteed:** `h = O(log_m n)` for **all** data distributions, because every
  node (except the root) is kept between `m` and `M` entries and all leaves sit
  at the same depth. This is the R-Tree's structural advantage over a point
  Quad Tree: clustered data cannot make it lopsided.
* **Guaranteed height ≠ guaranteed query cost.** See overlap, below.

### Operations

| Operation | Expected / average | Worst case | Explanation |
|-----------|-------------------|------------|-------------|
| insert | **O(h · M²)** ≈ O(log n) for fixed M | O(h · M²) plus cascading splits (still O(h·M²), rare) | descend by least enlargement (O(M) per level, so O(h·M)); on overflow run a quadratic split (O(M²)) and propagate |
| split (quadratic) | **O(M²)** | O(M²) | PickSeeds examines every pair: `M(M−1)/2` — with M = 8 that is 28 tests |
| range query | **O(h + r)** when overlap is low | **O(n)** | a query must visit every node whose MBR intersects the window |
| kNN | **O(h log h + E log k)**, `E` small when overlap is low | **O(n log n)** | best-first branch and bound over MBRs |
| MBR update | O(M) per level, O(h·M) total per insert | same | union of entry rectangles |

### 4.1 Overlap — the reason R-Tree queries are not always logarithmic

Sibling MBRs are **allowed to overlap**. Consequences:

1. A query window that falls in the overlap region matches **more than one**
   child, so the search must follow **several branches** at that level.
2. In the pathological case (every MBR overlaps every other — easy to build
   with badly packed data) the search visits **every node**: O(n).
3. The measured `nodes_visited` column in our benchmarks is therefore the
   honest metric, not `h`.

What keeps overlap low in practice:

* **Least-enlargement child selection** at insert time (Guttman's rule): a child
  that does not need to grow at all is preferred (enlargement 0).
* **Quadratic split** with PickSeeds: the two entries chosen as seeds are the
  pair that would waste the most space if stored together, which tends to
  produce two compact, well-separated groups.
* **Choosing `M` sensibly.** Bigger `M` → shallower tree but fatter MBRs;
  smaller `M` → tighter MBRs but more levels. We use M = 8 so the structure is
  easy to draw and explain; production systems use 50–200.

The dashboard reports `overlap_area_km2` (sum of pairwise sibling overlaps) so
this effect is visible rather than hypothetical.

---

## 5. Side-by-side summary

| | Linear Scan | 1D Index | Quad Tree | R-Tree |
|---|---|---|---|---|
| build | O(n) | O(n log n) | O(n log n) avg / O(n·h) worst | O(n log n) |
| height guarantee | — | — | **none** in theory; **≤ max_depth + 1** in our implementation | **O(log_m n)** |
| range query (avg) | O(n) | O(log n + s) | O(h + r) | O(h + r) |
| range query (worst) | O(n) | O(n) | O(n) | O(n) (overlap) |
| kNN (avg) | O(n log n) | O(log n + s) | far below n (branch & bound) | far below n (branch & bound) |
| kNN (worst) | O(n log n) | O(n log n) | O(n log n) | O(n log n) |
| insert | O(1) | O(n) | O(h), h ≤ max_depth + 1 | O(h·M²) |
| space | O(n) | O(n) | O(nodes) = O(n) | O(n/M) nodes |

The only columns with a guarantee are the ones saying so. Everything else is
*expected* behaviour that the benchmark section measures instead of assuming.

---

## 6. What we explicitly do NOT claim

* ❌ "Quad Tree is O(log n)." — only when the data is reasonably spread out.
* ❌ "R-Tree range query is O(log n)." — the height is logarithmic, the number
  of visited nodes is not, because of MBR overlap.
* ❌ "Spatial indexes always beat a linear scan." — for a query returning most
  of the dataset (`r ≈ n`) all structures cost O(n) and the constant factors of
  the tree make it *slower*. Our selectivity sweep shows this honestly.
* ❌ "This is as fast as PostGIS / a real R-Tree." — we have not benchmarked
  PostGIS or the `rtree` C library, and we use neither.
* ❌ "Distances are exact great-circle distances." — they are planar
  approximations; the measured error is documented in
  `docs/measured_projection_accuracy.json`.

---

## 7. Where the numbers come from

Every figure quoted in the report and on the website is read from
`giscore/benchmarks/results/benchmarks.json`, which is produced by

```
python -m giscore.benchmarks.run_benchmarks
```

Timing uses `time.perf_counter()`. Each structure answers the *same* query set
with the *same* distance model; dataset generation and index building are timed
separately; counters come from an untimed traced pass.

*(Measured results are appended to this file by the report generator after a
benchmark run — see §8.)*

---

## 8. Measured evidence

See `giscore/benchmarks/results/benchmark_summary.md` for the full tables
produced by the most recent run, including:

* mean ms per query for range (3 selectivities) and kNN,
* nodes visited / pruned and **points examined** per query (the metric that
  explains the speed difference),
* build times and dynamic-insert costs,
* a correctness flag that is checked on every single benchmark row.
