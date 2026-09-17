# Smart City GIS — Professor Demo Guide

This guide is based on the deployed application checked on 16 September 2026. It deliberately distinguishes what the application **measures** from what it only illustrates.

## 1. What this project actually is

This project answers location questions over a 2,000-record Chennai point-of-interest (POI) demonstration dataset: for example, “which five hospitals are nearest to Chennai Central?” or “which POIs are inside this rectangle?” A POI is one named map record with a category and coordinate.

Checking every POI for every question is a linear scan: correct and simple, but O(n) per query. Spatial indexes store information about *where* records lie, so a query can reject a whole region or bounding rectangle before examining its points.

The academic contribution is the manual Python implementation of:

- a point Quad Tree with fixed NW/NE/SW/SE subdivision;
- a Guttman R-Tree with least-enlargement descent and quadratic splitting;
- k-nearest-neighbour (kNN) branch-and-bound search;
- rectangle range queries, point/radius queries, route-corridor filtering, and dynamic insertion;
- Linear Scan and a sorted-by-x 1-D baseline for correctness and comparison; and
- `QueryTrace`, which records actual visited/pruned tree nodes and examined points.

The React interface only renders API results. The Django layer calls `SpatialQueryEngine`; the engine calls the manually implemented indexes and baselines. It does not use a spatial-index library.

The dataset is a demonstration dataset, not a field-verified inventory: 186 curated named Chennai anchors and 1,814 deterministic generated records (seed `20260911`). The app exposes source type so those are not confused.

## 2. Website tour

| Page | Show the professor | Do not spend time on |
|---|---|---|
| `/` Overview | The project purpose and a single route into Explorer. | Decorative overview copy once the purpose is clear. |
| `/explorer` | One kNN query, its map marker/results, QueryTrace, and a Quad Tree or R-Tree structure overlay. | Toggling every category layer; visibility is display-only. |
| `/compare` | The identical result IDs from four implementations and their work counters. | Treating one elapsed-time sample as a benchmark. |
| `/benchmarks` | Methodology, selective range-query sweep, and the 5% counterexample. | Reading every row of every table. |
| `/algorithms` | The relevant Quad Tree/R-Tree and kNN/range sections when asked. | Reciting every complexity table unprompted. |
| `/about` | Dataset provenance, architecture, and limitations. | Claiming the dataset is an exhaustive real-world directory. |

## 3. Exact professor demo script

### Step 1 — frame the problem (Overview or About)

Say: “This is a spatial-search DSA project. The question is not whether a hospital search can be answered, but how to avoid checking every POI while preserving the exact same answer.”

Click: **GIS Explorer**.

Professor should understand: the visual website is evidence for the data-structure work, not the contribution by itself.

### Step 2 — run the deterministic nearest-hospital example

On Explorer leave **Nearest neighbour**, choose **Quad Tree**, choose **Hospital**, set **K = 5**, and use the default demo point near Chennai Central (`13.0827, 80.2707`). Ensure **Attach QueryTrace** is on; click **Run query**.

Say: “The result list is the five nearest hospitals. The important evidence is beside it: the engine reports exactly which nodes it visited or pruned, and how many actual POIs it examined.”

Show: result labels, distances, source type, and the performance card. In the verified Compare run this scenario returned identical hospital IDs from all four implementations.

### Step 3 — show why a Quad Tree skips work

Select **Quad Tree** under Structure visualisation; optionally click **Play Traversal**.

Say: “Each rectangle is a real node of the built tree. A visited node was opened; a pruned one was rejected because its rectangle cannot improve the current answer. The trace is not an animation invented by the UI.”

Show: node inspector and the “Why the search stopped” message. The visible condition for kNN is that the nearest unvisited region is farther than the current k-th best answer.

### Step 4 — compare methods

Open **Compare**. Keep **Nearest neighbour**, **Hospital**, **K = 5**, default Chennai Central coordinates; click **Run on all four indexes**.

Say: “All four implementations must return the same ID sequence. Pruning is allowed to change work, never the answer.”

Show: **IDENTICAL** result equality check and the work-and-time table. For the verified deployment run: Quad Tree examined 57 points, R-Tree 93, 1-D baseline 716, and Linear Scan 2,000. Do **not** quote the displayed milliseconds as a general speed claim; that table is a single machine sample.

### Step 5 — establish honest performance evidence

Open **Benchmarks**.

Say: “These are the repeatable measurements: mean of 3 trials × 30 queries per configuration, with every row checked against brute force. The live query time is not this benchmark.”

Show: the range-selectivity chart at 100,000 uniform records. Say: “At 0.1% selectivity, the trees win strongly; at 5%, Quad Tree is 0.74× and R-Tree 0.96× against Linear Scan. That is the limitation, not a failure we hide.”

### Step 6 — close

Open **About** or **Algorithms**.

Say: “The structures are manual Python implementations; the frontend contains no spatial computation. The dataset is mixed curated/deterministic demonstration data, and distances use a documented local planar projection rather than claiming great-circle precision.”

## 4. The five-minute demo

“Our project searches a 2,000-record Chennai POI dataset. A linear scan tests every record; we implemented a Quad Tree and R-Tree to eliminate regions that cannot contain an answer.

Here is a nearest-five-hospitals query near Chennai Central. The red query marker is the input, and the result list contains the nearest five records. The adjacent counts are actual work counters from the backend: points examined, nodes visited, and nodes pruned.

When I select Quad Tree, the rectangles are its real subdivisions. The trace says which rectangles the search opened or rejected. For kNN, branch-and-bound stops when the closest unvisited region is already farther than our current fifth-best answer.

On Compare, all four implementations return the same IDs in the same order. The difference is work: the two spatial indexes examine a small subset; Linear Scan examines all 2,000. The sorted-x baseline shows that indexing one dimension helps, but cannot replace a true spatial index.

Finally, our benchmarks use repeated trials and verify correctness against brute force. They show the benefit on selective queries, and also show that at high selectivity the tree overhead can make an index no better, or worse, than Linear Scan. So the claim is measured workload-dependent pruning, not a universal winner.”

## 5. The ten-minute extension

After the five-minute path, show:

1. **Range query** on Explorer: drag/type a modest rectangle, run it, and point out the visible query geometry and trace. A rectangle covering most of the city is a useful counterexample because it returns many records and leaves little to prune.
2. Switch the structure overlay to **R-Tree**. Explain that its rectangles are MBRs around groups of objects, may overlap, and are not fixed spatial quadrants.
3. On Algorithms, show the stated implementation parameters: Quad Tree capacity 4 / max depth 20; R-Tree M=8 / min fill=4.
4. Demonstrate **Route filter** only if asked: it first range-queries a padded route envelope, then makes an exact point-to-segment corridor test on candidates. Its UI correctly reports no QueryTrace because the backend does not provide one.
5. On About, show curated vs generated counts and planar-distance limitation.

## 6. Explaining the Quad Tree

A Quad Tree partitions a node rectangle into four equal quadrants. A leaf receives points until capacity is exceeded; then it subdivides and routes each point to one child. In this implementation capacity is 4 and maximum depth is 20. A leaf at maximum depth may retain an overflow list, deliberately guaranteeing termination for duplicate/pathological coordinates. If a point lands outside the root, the root square grows by doubling; the tree is not rebuilt.

For a range query, a child whose rectangle does not intersect the query rectangle is pruned. For kNN, a priority queue orders nodes by their minimum possible distance to the query point. Once k answers exist, a node whose minimum distance exceeds the k-th best distance cannot improve the answer and is pruned. Sibling Quad Tree regions do not overlap, so a point has one path.

Expected work is often near logarithmic height plus the returned/examined items, but no honest blanket O(log n) query claim is valid. A broad range query or poor/clustered geometry can force O(n) work. The implementation caps depth; it does not promise perfect balance.

Memorise: “A Quad Tree cuts *space* into four fixed rectangles. I follow only rectangles that can still contain a result, and the trace shows exactly which rectangles were opened or rejected.”

## 7. Explaining the R-Tree

An R-Tree groups spatial objects. Each node stores an MBR (minimum bounding rectangle) covering all entries below it. Insert descends to the child whose MBR needs the least enlargement, preferring no enlargement. On overflow it uses Guttman’s quadratic split: PickSeeds chooses the pair that wastes most area together, then other entries go to the group requiring less enlargement. Parent MBRs are recomputed and propagated upward; a root split increases height.

Here `M = 8`, minimum fill is 4, and all leaves have the same depth. M is deliberately small so the structure is easy to inspect; it is not a claim of production fan-out. Its height is balanced, but query work is not guaranteed logarithmic: sibling MBRs can overlap, so a query in an overlap may have to search multiple branches and can degrade to O(n).

Memorise: “An R-Tree groups *objects* inside bounding rectangles. It is height-balanced, but overlapping boxes can make a query follow more than one branch. That is why we report nodes visited instead of claiming the height alone predicts time.”

## 8. Explaining QueryTrace

- **Visited** means a tree node the algorithm actually opened and processed.
- **Pruned** means a tree node the algorithm rejected after a real geometric bound proved it could not contribute a result.
- **Examined** means individual POIs whose predicate or distance was tested.
- The overlay uses the engine’s own node IDs and returned geometry.
- The trace does **not** prove a universal speedup or show every instantaneous operation. The backend stores visited and pruned as separate ordered lists, so playback cannot reconstruct their exact interleaving. Node-ID lists may be capped for transport while the counts remain exact.

Tree-less methods have no nodes, so visited/pruned are **N/A**, not zero work. Route filtering also reports no trace: do not infer counters that the backend does not expose.

## 9. Explaining Compare

Quad Tree uses fixed non-overlapping space partitions. R-Tree uses potentially overlapping MBR groups. Linear Scan tests every eligible record and is the ground-truth reference. The 1-D baseline keeps records sorted by x, binary-searches an x-window, and still tests y candidates; it demonstrates what a simple single-column index can and cannot do.

**Agreement** compares backend-returned POI IDs: `=` same ID sequence, `≈` same ID set/different order, `≠` a different result set. **Points examined**, **nodes visited**, and **nodes pruned** are deterministic work counters for the exact query. **Elapsed** is one sample on the current machine; it may vary and is not a benchmark. Results can vary with category, geometry, data distribution, cache/host state, selectivity, R-Tree overlap, and fixed overhead.

## 10. Professor questions and answers

1. **Why Quad Tree?**  “It is a transparent spatial partition: fixed quadrants make region pruning and map visualisation easy to inspect.”  *Deeper:* “Sibling regions do not overlap, but clustered data can make a deep subtree; our max depth prevents nontermination.”
2. **Why R-Tree?**  “It groups objects by MBRs rather than fixed cells, which models spatial-object indexing.”  *Deeper:* “The trade-off is MBR overlap and potentially multiple search branches.”
3. **Why not PostGIS?**  “The learning objective is to implement and inspect the structures, so external spatial indexes would hide the DSA contribution.”  *Deeper:* “We do not claim performance relative to PostGIS.”
4. **Why no existing R-Tree library?**  “For the same reason: the tree, split and instrumentation are ours.”  *Deeper:* “Libraries are only serving/visualisation/data tooling.”
5. **Is Quad Tree O(log n)?**  “Its expected height is often logarithmic for distributed data; query work is data- and query-dependent.”  *Deeper:* “Broad queries can be O(n); this implementation also caps depth at 20.”
6. **Is R-Tree O(log n)?**  “Height is logarithmic for fixed M, but overlap can make a query visit many branches.”  *Deeper:* “Worst-case query work is O(n).”
7. **What is an MBR?**  “The smallest axis-aligned rectangle covering the entries below a node.”  *Deeper:* “It provides a lower-bound distance and intersection test for pruning.”
8. **Why quadratic split?**  “It chooses seeds that waste most area together, then distributes entries by least enlargement.”  *Deeper:* “With M=8, PickSeeds checks 28 pairs.”
9. **Why can R-Tree MBRs overlap?**  “Objects are grouped by insertion decisions, not fixed grid cells.”  *Deeper:* “Overlap is the price of flexible grouping and increases query branching.”
10. **What is branch-and-bound?**  “Use a geometric lower bound for a region and reject it when it cannot beat the current k-th best result.”  *Deeper:* “Nodes are priority-queued by minimum possible distance.”
11. **Why a heap for kNN?**  “It exposes the nearest potentially useful node first and maintains the bound.”  *Deeper:* “The documented indexed kNN bound includes priority-queue operations.”
12. **How is distance to a rectangle computed?**  “Use zero if the point lies within the interval on an axis; otherwise use the gap, then combine x/y gaps geometrically.”  *Deeper:* “It is a lower bound, not a claim that a POI lies at that rectangle distance.”
13. **What happens at boundaries?**  “The geometry predicates consistently include the relevant boundary; deterministic ID tie-breaking stabilises equal-distance results.”  *Deeper:* “Show the shared `(distance, poi_id)` ordering rule.”
14. **How is floating-point precision handled?**  “The app uses a documented local planar projection and must not claim exact geodesic distance.”  *Deeper:* “Projection accuracy is recorded in `docs/measured_projection_accuracy.json`.”
15. **What happens on dynamic insertion?**  “The structures accept the record and it is immediately searchable.”  *Deeper:* “Quad Tree grows its root rather than rebuilding; R-Tree can split and propagate MBR updates.”
16. **Does insertion rebuild the tree?**  “Not for the Quad Tree root-growth path; it doubles the root as needed.”  *Deeper:* “Dynamic insert timing is shown separately in Benchmarks.”
17. **What happens with clustered data?**  “Quad Tree can develop a dense branch; R-Tree can gain overlap depending on grouping.”  *Deeper:* “Both are benchmarked for uniform and clustered distributions.”
18. **How was correctness validated?**  “Indexed answers are checked against brute force; every benchmark row has a correctness flag.”  *Deeper:* “Compare exposes backend ID agreement for one live query.”
19. **Why can Linear Scan be competitive?**  “At small n or high selectivity, index traversal and geometric checks can cost more than simply scanning.”  *Deeper:* “The 5% selectivity benchmark visibly demonstrates this.”
20. **What does the benchmark prove?**  “Measured performance for these implementations, workloads, sizes, and machine—not a universal ranking.”  *Deeper:* “It uses 3 trials × 30 queries per configuration.”
21. **Is the dataset real?**  “It is mixed: 186 curated approximate anchors plus 1,814 deterministic generated records.”  *Deeper:* “It is internally consistent demonstration data, not an exhaustive verified inventory.”
22. **Why a 1-D baseline?**  “It tests whether a simple x-index helps and makes the value of two-dimensional pruning concrete.”  *Deeper:* “It still scans the candidate x slice in y.”
23. **Why do result orders differ sometimes?**  “The shared intended rule is `(distance, poi_id)`; Compare says whether the backend ID sequences agree.”  *Deeper:* “A same-set/different-order outcome is explicitly marked `≈`, not hidden.”
24. **Why is the live elapsed time different next run?**  “It is one sample and depends on machine/runtime conditions; use deterministic work counters or the benchmark means for claims.”  *Deeper:* “The UI explicitly separates those two evidence types.”
25. **What are the main limitations?**  “Planar local distances, demonstration data, no comparison with external spatial systems, workload-dependent performance, and route filtering without QueryTrace.”  *Deeper:* “Each is presented in About/Algorithms rather than omitted.”

## 11. Things never to claim

- “Quad Tree/R-Tree is always O(log n).”
- “The index is always faster than Linear Scan.”
- “This beats PostGIS or the C `rtree` library.”
- “The dataset is an exhaustive or field-verified Chennai directory.”
- “Distances are exact great-circle distances.”
- “A single Compare-page millisecond number is benchmark proof.”
- “Zero visited/pruned nodes means the baseline did tree work.”

## 12. If the professor clicks randomly

- **Changes K:** “The k-th answer sets the branch-and-bound stopping bound; larger k generally leaves fewer regions provably irrelevant.”
- **Changes category:** “That is a real query filter; the map-layer toggles only change display.”
- **Moves point:** “The query geometry changes, so result IDs and work counters can change; that is expected.”
- **Chooses R-Tree:** “Now the overlay shows MBRs, not a grid. Check overlap and visited count.”
- **Chooses range:** “The rectangle is the actual predicate; non-intersecting tree rectangles are pruned.”
- **Asks route filtering:** “It is coarse padded-envelope index filtering followed by exact point-to-segment tests; no trace is reported.”
- **Opens Algorithms:** “Use the stated implementation parameters and the ‘where the story breaks’ caveat.”
- **Opens Benchmarks:** “Point to methodology and selectivity; do not cherry-pick a winner.”
- **Asks for code:** “Open the locations below, then trace from engine to structure.”
- **Asks why one query is slower:** “Check selectivity, candidate count, overlap, and fixed overhead before inferring a general result.”

## 13. Code locations

The deployed UI explicitly names these paths; verify the remaining filenames in the repository before relying on them, because the repository was not bundled with this guide.

| Area | Path / entry point |
|---|---|
| Dataset generator | `giscore/data/build_chennai_dataset.py` |
| Route filtering | `giscore/queries/route_filter.py` |
| Complexity source | `docs/COMPLEXITY_ANALYSIS.md` |
| Projection evidence | `docs/measured_projection_accuracy.json` |
| Benchmark results | `giscore/benchmarks/results/benchmarks.json` |
| Quad Tree / R-Tree / engine / baselines / API / frontend | Start from `giscore/` and the frontend route components; locate the named class/module with `rg "class QuadTree|class RTree|SpatialQueryEngine"`. Do not invent a path if the checkout differs. |

## 14. Final cheat sheet

**One sentence:** A manually implemented Quad Tree and R-Tree answer spatial POI queries by pruning impossible regions, while Linear Scan and a 1-D index provide correctness and performance baselines.

**Structures:** Quad Tree (capacity 4, max depth 20), R-Tree (M=8, min fill 4), Linear Scan, sorted-x baseline.

**Algorithms:** kNN branch-and-bound, range intersection pruning, point/radius query, two-stage route corridor filter, dynamic insertion.

**Complexities:** Linear range O(n); Quad/R range expected selective but worst O(n); R-Tree height O(log n) for fixed M but overlap can make search O(n); indexed kNN worst O(n log n). 1-D range is O(log n + s + r), worst O(n).

**Key metrics:** identical IDs = correctness; examined/visited/pruned = deterministic work; elapsed = one sample; benchmark time = repeated mean.

**Key limitation:** indexes help chiefly when the query is selective; they are not universal winners.

**Thirty seconds:** “We built the actual spatial indexes ourselves and compare them with brute force. A live query shows the real regions visited/pruned and points examined; Compare proves every implementation returns the same IDs; Benchmarks show the benefit on selective queries and the honest high-selectivity limitation.”

**Two minutes:** Use Steps 2–5 above: run nearest-five hospitals at Chennai Central, expose Quad Tree trace, compare all four indexes, then show the benchmark selectivity sweep and state the caveats.
