# Smart City GIS for Dynamic POI Search Using Quad Trees and R-Trees

## Capstone Project Report

**Academic report status:** Prepared from the current repository implementation and committed experimental artifacts. Items shown as `[TO BE PROVIDED]` are not recorded in the project and must be completed by the student/team before submission.

---

# Cover Page

**Project Title:** Smart City GIS for Dynamic POI Search Using Quad Trees and R-Trees  
**Student Name(s):** [TO BE PROVIDED]  
**Register Number(s):** [TO BE PROVIDED]  
**Course Name:** [TO BE PROVIDED]  
**Course Code:** [TO BE PROVIDED]  
**Department:** [TO BE PROVIDED]  
**Institution:** [TO BE PROVIDED]  
**Academic Year:** [TO BE PROVIDED]  
**Faculty/Project Guide:** [TO BE PROVIDED]  
**Submission Date:** [TO BE PROVIDED]

> This report describes the implemented Smart City GIS project in the supplied workspace. It does not claim personal authorship, institutional details, hardware specifications, or experiments that are absent from the repository.

---

# Table of Contents

1. [Introduction](#1-introduction)  
2. [Domain Overview](#2-domain-overview)  
3. [Existing System and Limitations](#3-existing-system-and-limitations)  
4. [Problem Formulation](#4-problem-formulation)  
5. [Problem Statement](#5-problem-statement)  
6. [Objectives](#6-objectives)  
7. [Selected Data Structures and Algorithms](#7-selected-data-structures-and-algorithms)  
8. [Justification for Data Structure Selection](#8-justification-for-data-structure-selection)  
9. [Methodology](#9-methodology)  
10. [Algorithm Design and Pseudocode](#10-algorithm-design-and-pseudocode)  
11. [Implementation](#11-implementation)  
12. [Complexity Analysis](#12-complexity-analysis)  
13. [Experimental Setup and Test Cases](#13-experimental-setup-and-test-cases)  
14. [Results and Discussion](#14-results-and-discussion)  
15. [Conclusion and Future Scope](#15-conclusion-and-future-scope)  
16. [References](#16-references)  
17. [Appendix](#17-appendix)

---

# 1. Introduction

Location-based services are required to answer questions such as “Which hospitals are nearest to this point?”, “Which POIs lie inside this area?”, and “Which facilities are close to a route?” These questions operate on spatial records rather than on ordinary scalar values. When the number of records grows, examining every record for every query becomes expensive. The fundamental computational issue is therefore not only storing POIs, but organizing them so that regions that cannot contain an answer can be rejected early.

This project implements a Smart City GIS demonstration for Chennai points of interest (POIs). The system stores a validated POI dataset and supports nearest-neighbour, rectangular range, point/radius, and route-corridor queries. Its central DSA contribution is a manual implementation of a bucket Quad Tree and an R-Tree, accompanied by a Linear Scan and a sorted-X one-dimensional baseline. The baselines provide comparison and correctness references rather than being treated as spatial tree alternatives of equal structure.

The system has three layers. The `giscore` package contains the spatial data structures, geometric predicates, query algorithms, data model, ingestion pipeline, and benchmark harness. The Django backend validates HTTP input, manages one live in-memory engine per process, serializes results, exposes query and tree-structure endpoints, and supports runtime POI insertion. The React/Vite frontend provides the GIS Explorer, map-like canvas, query controls, QueryTrace display, node inspection, Quad Tree/R-Tree overlays, comparison page, benchmark page, algorithm explanations, and project information.

The role of DSA is visible in the complete query path. POIs are converted to a local planar kilometre coordinate system. The Quad Tree partitions space into fixed quadrants. The R-Tree groups objects under minimum bounding rectangles (MBRs). Both indexed kNN implementations use lower-bound distances and best-first traversal. The frontend does not reproduce these algorithms; it renders answers, trace data, and serialized structure geometry returned by the backend.

The project also implements Dynamic Insertion. A POI submitted through the API is validated, assigned an ID when needed, inserted into the existing Quad Tree, R-Tree, Linear Scan index, and one-dimensional index, and returned to the frontend. The operation is intended to be an in-place update rather than a rebuild. The result becomes searchable immediately within the running process.

**Suggested Figure 1 insertion:** Screenshot of the light-theme GIS Explorer showing the POI layer, query controls, and structure-visualization controls. A project screenshot is not currently committed, so the student should capture it from the running application and add a caption.

---

# 2. Domain Overview

## 2.1 Domain

The project belongs to spatial information systems and location-based query processing. A spatial database normally stores objects with coordinates and answers geometric predicates or distance-based questions. This implementation narrows that domain to POIs such as hospitals, schools, police stations, bus stops, parks, EV stations, supermarkets, pharmacies, restaurants, and public utilities in the Chennai service area.

The application is a teaching and demonstration system, not a production navigation or emergency-dispatch platform. The curated coordinates are locality-level approximations, and generated records are synthetic. The repository explicitly distinguishes `curated` and `generated` provenance so that synthetic records are not presented as surveyed real-world locations.

## 2.2 Domain background

A spatial query has two important characteristics. First, coordinates have geometric relationships: distance, containment, intersection, and proximity matter. Second, a query often concerns a small part of the full space. A nearest-neighbour query near Chennai Central does not usually need to inspect a POI in a distant region if a valid lower bound proves that region cannot improve the answer.

A linear scan is the direct approach: iterate through all eligible POIs, test the query predicate or compute a distance, and return the required result. It is simple and serves as a ground truth. Its limitation is that it has no spatial organization that allows it to skip records.

## 2.3 Domain challenges

The implemented system addresses the following challenges:

- organizing two-dimensional points for efficient search;
- handling both evenly distributed and clustered points;
- supporting duplicate and near-duplicate coordinates without non-termination;
- preserving correctness when geometric bounds lie near floating-point boundaries;
- supporting different query types with different predicates;
- maintaining indexes after a runtime insertion;
- comparing structures using the same query and deterministic result ordering;
- explaining a query through visited nodes, pruned nodes, and examined points; and
- distinguishing measured work counters from variable single-query elapsed time.

## 2.4 Computational techniques

The core techniques are:

- local equirectangular projection from latitude/longitude to kilometre coordinates;
- Euclidean squared distance for internal planar calculations;
- rectangle and MBR intersection tests;
- branch-and-bound kNN search;
- priority queues for best-first spatial traversal;
- candidate heaps for retaining the best `k` results;
- binary search over the X coordinate in the one-dimensional baseline;
- least-enlargement descent and quadratic splitting in the R-Tree;
- dynamic in-place insertion; and
- brute-force comparison used for correctness verification.

The frontend uses a canvas for visualization and performs world-to-screen rendering only. It does not select query results, compute spatial matches, or build tree structures.

---

# 3. Existing System and Limitations

## 3.1 Current approach

The current project replaces a single undifferentiated search approach with four queryable structures maintained by `SpatialQueryEngine`:

1. **Linear Scan:** keeps the POI collection and tests every record.
2. **Sorted-X 1-D baseline:** sorts records by projected X, narrows the X interval with binary search, and checks candidate Y values.
3. **Quad Tree:** recursively partitions a square region into NW, NE, SW, and SE child regions.
4. **R-Tree:** stores POIs in leaves and groups them through MBRs that may overlap.

The engine builds all four at startup from the validated dataset. The backend’s `EngineManager` retains one process-wide engine, and `ApiConfig.ready()` warms it when the Django application starts. Queries select an index by the names `quadtree`, `rtree`, `linear`, or `oned`.

## 3.2 Data management

The project uses JSON files rather than a database. The data layer contains a POI dataclass, central category taxonomy, Chennai bounds, provenance fields, validation, deterministic generation, and ingestion. The demo file contains 2,000 records: 186 curated records and 1,814 generated records. A separate curated file contains 186 records.

Each POI has latitude and longitude plus derived `x` and `y` coordinates in kilometres. The engine stores POI objects in the indexes. The API serializes them into JSON-safe dictionaries and does not expose internal Python objects.

## 3.3 Searching and retrieval

The backend exposes:

- nearest-neighbour search with `k`, optional category, selected index, and optional trace;
- rectangular range search with optional category, index, and trace;
- point/radius search;
- route-corridor search with a route and buffer distance;
- POI listing, categories, dataset summary, and individual POI retrieval;
- serialized Quad Tree and R-Tree geometry; and
- a diagnostic query-trace endpoint for kNN and range queries.

The frontend Explorer submits the same semantic query to the backend and renders the result. The Compare page submits one query to all four indexes and compares returned POI IDs. The Benchmarks page displays precomputed benchmark data and does not execute the benchmark suite in the browser.

## 3.4 Technical limitations of the current system

The project has important limitations that are part of its documented design:

- POIs inserted at runtime are held in memory and are lost when the backend process restarts.
- The engine is process-local. Multiple workers have independent in-memory collections; an insertion in one worker is not automatically visible in another.
- No delete, update, or rebalancing API is implemented.
- The service area is fixed to latitude 12.75–13.35 and longitude 79.95–80.40.
- The projection is planar and approximate, not an exact great-circle distance model.
- Route filtering has no QueryTrace output and can have traversal-dependent order for equal distances.
- R-Tree MBRs can overlap, so logarithmic height does not imply logarithmic query work.
- Quad Tree depth is bounded in this implementation, but the tree is not guaranteed to be perfectly balanced.
- The committed project contains no memory benchmark or memory-measurement method.
- No formal hardware specification for the benchmark run is recorded in the repository.
- The manually curated coordinates have no external source list in the project and are described as approximate, non-scraped data.

---

# 4. Problem Formulation

## 4.1 Input

The principal input is a collection of POI records:

```text
POI = (id, name, category, latitude, longitude,
       locality, address, source, source_type)
```

The shipped demo contains 2,000 such records. The input also includes query parameters:

- query coordinate `(latitude, longitude)` for nearest and point queries;
- integer `k` for nearest-neighbour search;
- category filter, optionally absent;
- index choice;
- range bounds `(min_lat, min_lon, max_lat, max_lon)`;
- route points and buffer distance; or
- Dynamic Insertion fields: name, category, latitude, longitude, and optional API fields.

## 4.2 Operations

The system performs:

1. dataset loading and validation;
2. projection to local planar coordinates;
3. construction of four indexes;
4. nearest-neighbour search;
5. range search;
6. point/radius search;
7. route-corridor filtering;
8. category-filtered search;
9. QueryTrace collection for supported tree queries;
10. structure serialization for visualization; and
11. dynamic insertion into the live indexes.

## 4.3 Processing

For an indexed query, the selected structure uses geometric bounds to decide which nodes or candidates may still contribute. The Quad Tree uses node rectangles. The R-Tree uses MBRs. The baselines use complete scanning or an X-sorted candidate interval. The engine applies the category predicate within the query operation and assigns deterministic ranks for kNN using `(distance, poi_id)`.

For insertion, the API validates the request first. `EngineManager` creates a `POI`, calls `SpatialQueryEngine.dynamic_insert`, updates its ID map, increments insertion counters, and returns the serialized record. The engine updates all four indexes without a normal rebuild.

## 4.4 Output

Outputs are JSON response objects containing:

- query type, index, count, total points, elapsed time, and explanation;
- serialized POI records with IDs, names, categories, coordinates, provenance, and projected coordinates;
- optional distances and ranks for nearest results;
- trace counts and capped ID lists;
- tree-structure nodes with rectangles/MBRs and parent/child metadata;
- insertion result, generated ID, and updated engine counters; and
- validation errors using a structured error envelope.

---

# 5. Problem Statement

A Smart City GIS must answer spatial POI queries over a changing collection of records. A direct linear scan is correct but examines every eligible POI, making query work proportional to the dataset size. The computational challenge is to preserve exact result correctness while reducing unnecessary distance and predicate tests through spatial organization.

The project therefore addresses the following problem:

> Design and implement a validated spatial-query engine for a Chennai POI dataset using a Quad Tree and an R-Tree, support nearest, range, point, and route queries, maintain correctness against baseline methods, expose the search process for visualization, and accept new POIs at runtime without rebuilding the complete index.

The expected outcome is a working DSA-focused system in which:

- indexed and baseline methods return equivalent nearest results under the project’s deterministic ordering rule;
- range and route outputs satisfy the implemented geometric semantics;
- tree queries expose actual visited/pruned behavior;
- the frontend visualizes backend-owned results and structure geometry; and
- a dynamically inserted POI becomes part of subsequent map and query responses.

---

# 6. Objectives

1. Model a Chennai POI collection with validated coordinates, categories, and provenance.
2. Convert geographic coordinates to a local planar system suitable for the implemented structures.
3. Implement a bucket Quad Tree with subdivision, bounded depth, duplicate handling, querying, and root growth.
4. Implement an R-Tree with MBRs, least-enlargement descent, quadratic split, MBR propagation, querying, and root splitting.
5. Implement Linear Scan and sorted-X baselines for comparison and correctness checking.
6. Support nearest-neighbour, range, point/radius, route-corridor, and category-filtered spatial queries.
7. Use branch-and-bound and lower-bound distances to avoid unnecessary tree traversal for selective queries.
8. Provide Dynamic Insertion that updates the live Quad Tree, R-Tree, and baselines without a full rebuild.
9. Instrument supported queries with QueryTrace data describing actual visited and pruned nodes.
10. Expose backend-owned metrics and tree geometry through a Django API.
11. Build an interactive light-theme GIS Explorer without duplicating spatial logic in the frontend.
12. Compare all four index choices using the same query inputs and returned POI IDs.
13. Analyze time and space complexity using qualified best, average, and worst-case statements.
14. Evaluate correctness using structural tests, brute-force agreement, API tests, and benchmark correctness flags.
15. Document limitations, unavailable measurements, and realistic future work rather than making unsupported claims.

---

# 7. Selected Data Structures and Algorithms

## 7.1 POI record and projected geometry

A `POI` is a dataclass containing identity, descriptive fields, category, latitude/longitude, provenance, and derived planar `x`/`y`. The project uses a local equirectangular-style projection centered on Chennai at latitude 13.0827 and longitude 80.2707. Internal distances use Euclidean distance in kilometres. Haversine distance is used for validation and projection-error analysis, not as the tree’s repeated query primitive.

## 7.2 Quad Tree

A bucket Quad Tree represents a square spatial region. Each node stores a rectangle and a collection of points until its capacity is exceeded. The implementation uses capacity 4 in the documented configuration, fixed NW/NE/SW/SE subdivision, epsilon-aware boundary handling, and a maximum depth. At maximum depth, additional coincident or highly clustered records remain in a terminal overflow bucket, guaranteeing termination.

Operations actually performed include insertion, child selection, subdivision, point search, range search, kNN, statistics, node traversal for serialization, and root growth. Root growth doubles the containing square when a runtime point lies outside the current root; it does not rebuild all indexes.

## 7.3 R-Tree

An R-Tree groups spatial objects using axis-aligned MBRs. Each internal node stores child entries and each leaf stores POI entries. The implemented maximum entry count is `M = 8`, with minimum fill `m = 4`. Insertion selects a child by least MBR enlargement, resolves ties using area/entry considerations, and splits overflowing nodes using Guttman’s quadratic split. Parent MBRs are recomputed after insertion and splits propagate toward the root.

Actual operations include insertion, root splitting, MBR propagation, range search, kNN search, node statistics, overlap measurement, and structure serialization. Sibling MBRs may overlap, so a query may follow multiple branches.

## 7.4 Linear Scan baseline

The Linear Scan is the correctness reference. It loops through the live POI collection, applies the optional category filter, computes the required predicate or distance, and returns the answer according to the shared ordering rule.

## 7.5 Sorted-X one-dimensional baseline

The one-dimensional baseline sorts POIs by projected X. It uses binary search to identify a candidate X interval and then examines candidates for the Y condition or distance. It demonstrates the difference between a single-coordinate index and a two-dimensional spatial structure.

## 7.6 Query algorithms

The project implements:

- **kNN:** best-first traversal using minimum possible distance to a tree region/MBR and a size-`k` candidate structure;
- **range query:** recursively or iteratively rejects nodes whose rectangle/MBR does not intersect the query window;
- **point/radius query:** evaluates POIs within the requested radius through the selected index;
- **route filtering:** queries a padded route bounding box, then applies an exact point-to-segment distance test to candidates;
- **category filtering:** applies category acceptance during query traversal rather than truncating a result and filtering afterward; and
- **deterministic kNN ordering:** ranks by `(distance, poi_id)`.

## 7.7 QueryTrace

QueryTrace records the algorithm label, query description, visited node IDs, pruned node IDs, points examined, result IDs, and selected explanatory steps. The API caps transported lists while preserving exact aggregate counts. It does not fabricate an interleaved event timeline; visited and pruned lists remain separate because that is what the backend records.

---

# 8. Justification for Data Structure Selection

## 8.1 Requirements

The project requires a structure that supports two-dimensional points, selective nearest/range queries, runtime insertion, visualization, and comparison with brute force. It also needs to remain understandable for a DSA capstone and to expose internal decisions for QueryTrace and the Explorer.

## 8.2 Why a Quad Tree

A Quad Tree directly represents spatial partitioning. Every node divides its rectangle into four fixed subregions, making the geometry easy to draw and explain. Range queries can reject a non-intersecting region. kNN can prioritize nodes by a lower-bound distance. The structure is also suitable for dynamic insertion because a point can descend through existing regions and the root can grow when necessary.

Its trade-offs are equally important. Dense or clustered data can create deep local branches, broad queries can touch much of the tree, and a terminal overflow bucket may be scanned linearly. The implementation’s maximum-depth rule prevents unbounded recursion but does not make every query logarithmic.

## 8.3 Why an R-Tree

An R-Tree represents grouped spatial objects rather than fixed spatial cells. MBRs are useful for range intersection and lower-bound distance tests. Least-enlargement insertion and quadratic splitting provide a meaningful implementation of object-oriented spatial indexing. R-Tree leaves are at the same depth, and the structure can grow through splits as new POIs arrive.

The trade-off is overlap. Two sibling MBRs may both intersect a query, so height alone does not predict work. This is precisely why the project reports nodes visited and points examined rather than claiming an unconditional logarithmic query time.

## 8.4 Why retain baselines

A Linear Scan establishes a correctness reference and exposes the full cost of checking all records. The sorted-X baseline demonstrates partial benefit from one-dimensional ordering. Keeping both baselines makes comparison more meaningful: an index is valuable only if it preserves the answer and reduces work for the workloads where pruning is possible.

## 8.5 Alternatives considered

The repository does not implement a database spatial index, PostGIS, Shapely, GeoPandas, an external R-Tree package, a k-d tree, or a grid index. Those alternatives must not be reported as experimentally compared. The manual Quad Tree and R-Tree were selected because the stated project is a DSA implementation and visualization exercise, not a benchmark against external production libraries.

---

# 9. Methodology

## 9.1 Input acquisition and validation

The data layer reads JSON documents containing metadata and records. Validation checks required fields, duplicate IDs, numeric finite coordinates, service-area bounds, categories, source types, and other schema rules. Strict loading rejects invalid records before they reach the engine.

Dynamic API input follows a separate HTTP validation path that applies the same core record rules. The frontend also provides immediate name, category, numeric, and Chennai-bounds feedback, but the backend remains authoritative.

## 9.2 Preprocessing and representation

For each valid record:

1. retain the original latitude/longitude for API and display use;
2. compute projected `x` and `y` in kilometres;
3. construct a `POI` object;
4. preserve source and source type; and
5. pass the POI collection to the engine builder.

## 9.3 Structure construction

`SpatialQueryEngine.build` stores the POI list, constructs the Quad Tree from points, creates an R-Tree and inserts all POIs, creates the Linear Scan index, and creates the sorted-X one-dimensional index. The backend performs this once per process through `EngineManager`; query requests reuse the resulting object.

## 9.4 Search and retrieval workflow

A frontend query follows this path:

```mermaid
flowchart TD
    A[User selects query and index] --> B[React Explorer sends JSON]
    B --> C[Django view reads request]
    C --> D[Validation checks coordinates and options]
    D --> E[EngineManager selects live engine]
    E --> F[Selected index executes query]
    F --> G[QueryResult and optional QueryTrace]
    G --> H[Serializer creates JSON]
    H --> I[Explorer renders POIs, metrics and overlays]
```

The engine applies the category filter during query execution. For kNN, it computes lower-bound distances for candidate regions, explores the nearest potentially useful region first, examines POIs when reached, and stops when the next region cannot improve the current top `k`. For range queries, nodes whose spatial bounds do not intersect the query window are rejected. For route queries, a coarse route envelope reduces candidates before the exact segment-distance test.

## 9.5 Dynamic Insertion workflow

```mermaid
flowchart TD
    A[User enters POI form] --> B[Frontend validation]
    B --> C[POST /api/poi]
    C --> D[Backend validation]
    D --> E[Create POI and assign USR id if needed]
    E --> F[Quad Tree dynamic insert]
    E --> G[R-Tree insert and split if needed]
    E --> H[Linear and sorted-X updates]
    F --> I[Return serialized POI]
    G --> I
    H --> I
    I --> J[Merge into map and refresh counts]
    J --> K[Invalidate cached tree geometry]
```

The insertion path does not write to the JSON source file. Persistence across process restarts is not implemented.

## 9.6 Architecture

```mermaid
flowchart LR
    UI[React/Vite light-theme UI] --> API[Django API]
    API --> S[EngineManager]
    S --> E[SpatialQueryEngine]
    E --> Q[Quad Tree]
    E --> R[R-Tree]
    E --> L[Linear Scan]
    E --> O[Sorted-X 1-D]
    E --> D[POI dataset and projection]
```

**Suggested Figure 2 insertion:** Render this architecture diagram as a figure if the submission template does not support Mermaid.

## 9.7 Output and visualization

The Explorer receives POIs with projected coordinates, serialized structure nodes, results, and trace IDs. It draws a light canvas background, POIs, query geometry, result highlights, tree layers, trace highlights, node labels when enabled, and scale information. The background is visual only; it does not provide an external map dataset or alter spatial calculations.

---

# 10. Algorithm Design and Pseudocode

The pseudocode below describes the implemented core at an algorithmic level. It intentionally omits UI event handling and HTTP boilerplate.

## 10.1 Coordinate projection

**Name:** Local geographic projection  
**Purpose:** Convert latitude/longitude into the planar coordinates used by all indexes.  
**Input:** latitude, longitude  
**Output:** `(x_km, y_km)`

```text
PROJECT(latitude, longitude):
    y_km = (latitude  - LATITUDE_ORIGIN)  * KM_PER_DEGREE_LATITUDE
    x_km = (longitude - LONGITUDE_ORIGIN) * KM_PER_DEGREE_LONGITUDE
    return (x_km, y_km)
```

The actual geometry module defines the project’s constants and projection origin. Haversine calculations are reserved for validation comparisons.

## 10.2 Quad Tree insertion

**Name:** Bucket Quad Tree insertion  
**Purpose:** Store a POI in one spatial quadrant, subdividing when capacity is exceeded.  
**Input:** POI `(x, y)`, current node, capacity `C`, maximum depth  
**Output:** Updated tree

```text
INSERT_QUAD(node, poi):
    if poi is outside node boundary:
        grow root until the root contains poi

    if node is a leaf:
        if node.depth == max_depth OR node.points.size < C:
            append poi to node.points
            return
        subdivide node into NW, NE, SW, SE
        move every existing point into its child

    child = quadrant_containing(node, poi.x, poi.y)
    INSERT_QUAD(child, poi)
```

The implementation uses epsilon-aware boundary handling so insertion and later search make consistent decisions near centre lines and rectangle edges. At maximum depth, the leaf remains an overflow bucket.

## 10.3 Quad Tree range query

**Name:** Quad Tree range search  
**Purpose:** Return all POIs inside an inclusive query rectangle while pruning disjoint regions.  
**Input:** node, query rectangle, optional category predicate  
**Output:** matching POIs and trace counters

```text
RANGE_QUAD(node, query, accept):
    if node.boundary does not intersect query:
        record node as pruned
        return empty

    record node as visited
    matches = empty list

    if node is a leaf:
        for poi in node.points:
            if query contains poi and accept(poi):
                append poi to matches
        return matches

    for child in node.children:
        matches.extend(RANGE_QUAD(child, query, accept))
    return matches
```

The intersection predicate uses the same tolerance policy as point containment so that pruning is not stricter than reporting.

## 10.4 Quad Tree kNN

**Name:** Quad Tree best-first kNN  
**Purpose:** Find the nearest `k` POIs while pruning regions that cannot improve the candidate set.  
**Input:** query point, `k`, optional category predicate  
**Output:** ordered nearest POIs, distances, and trace

```text
KNN_QUAD(root, query, k, accept):
    node_queue = min-heap ordered by min_distance(root.boundary, query)
    candidate_heap = empty bounded heap of size k

    while node_queue is not empty:
        node, lower_bound = pop node_queue
        if candidate_heap has k items and lower_bound > worst_candidate_distance:
            record node as pruned
            continue

        record node as visited
        if node is a leaf:
            for poi in node.points:
                record one point examined
                if accept(poi):
                    add (distance(query, poi), poi.id, poi) to candidate_heap
        else:
            for child in node.children:
                push child with min_distance(child.boundary, query)

    return candidates ordered by (distance, poi.id)
```

The exact implementation may use an internal reversed ordering for a bounded heap, but the result rule is `(distance, poi_id)`.

## 10.5 R-Tree least-enlargement insertion

**Name:** R-Tree insertion with least enlargement  
**Purpose:** Add an object to a leaf while keeping MBR growth small.  
**Input:** root, POI rectangle, maximum entries `M = 8`  
**Output:** Updated R-Tree

```text
INSERT_RTREE(root, poi):
    leaf = CHOOSE_LEAF(root, poi.rectangle)
    append poi entry to leaf
    UPDATE_MBRS_AND_SPLIT(leaf)

CHOOSE_LEAF(node, rectangle):
    if node is a leaf:
        return node
    choose child with minimum MBR enlargement
    break ties using smaller area, then fewer entries
    return CHOOSE_LEAF(chosen_child, rectangle)
```

## 10.6 R-Tree quadratic split

**Name:** Guttman quadratic split  
**Purpose:** Divide an overflowing node into two groups while reducing wasted MBR area.  
**Input:** overflowing entries, minimum fill `m = 4`, maximum entry parameter `M = 8`  
**Output:** Two valid nodes and updated parent links

```text
QUADRATIC_SPLIT(entries):
    seed_a, seed_b = pair with maximum dead space if grouped together
    group_a = {seed_a}
    group_b = {seed_b}
    remaining = entries minus the seeds

    while remaining is not empty:
        if group_a plus remaining cannot reach minimum fill:
            move all remaining to group_a
            break
        if group_b plus remaining cannot reach minimum fill:
            move all remaining to group_b
            break

        entry = remaining entry with greatest preference difference
        enlargement_a = enlargement(group_a.MBR, entry)
        enlargement_b = enlargement(group_b.MBR, entry)
        assign entry to the group with less enlargement
        break ties by smaller area and then smaller group

    recompute both MBRs
    return group_a, group_b
```

## 10.7 R-Tree range query

**Name:** MBR-intersection range search  
**Purpose:** Search all branches whose MBR may intersect the query rectangle.  
**Input:** R-Tree node, query rectangle, category predicate  
**Output:** matching POIs and trace

```text
RANGE_RTREE(node, query, accept):
    if node.MBR does not intersect query:
        record node as pruned
        return empty
    record node as visited

    if node is a leaf:
        return every POI entry inside query and accepted

    matches = empty list
    for child in node.children:
        matches.extend(RANGE_RTREE(child, query, accept))
    return matches
```

Because MBRs can overlap, more than one child can be explored at a level.

## 10.8 Route-corridor filtering

**Name:** Two-stage route filter  
**Purpose:** Find POIs within a buffer of a polyline route.  
**Input:** route points, buffer distance, category predicate, selected index  
**Output:** POIs within the route corridor

```text
ROUTE_FILTER(route, buffer, index, accept):
    coarse_box = bounding_box(route) expanded by buffer
    candidates = RANGE_QUERY(index, coarse_box, accept)
    matches = empty list
    for poi in candidates:
        if point_to_polyline_distance(poi, route) <= buffer:
            append poi to matches
    return matches
```

The project documents that this operation does not expose QueryTrace through the API.

## 10.9 Dynamic insertion

**Name:** Live multi-index insertion  
**Purpose:** Add one validated POI to all existing query structures without a full rebuild.  
**Input:** validated POI  
**Output:** inserted POI and updated engine counters

```text
DYNAMIC_INSERT(poi):
    ensure live engine exists
    reject duplicate id
    quad_tree.dynamic_insert(poi)
    rtree.insert(poi)
    linear_scan.insert(poi)
    sorted_x_index.insert(poi)
    append poi to engine.pois
    add poi to id map
    increment insert counter
    return poi
```

If the Quad Tree root does not contain the point, its root-growth operation expands the spatial boundary before insertion. The API does not persist the record to the source JSON file.

---

# 11. Implementation

## 11.1 Language and environment

The core is implemented in Python using the standard library. The HTTP backend uses Django 6.1.1 and gunicorn 23.0.0 as declared in `backend/requirements.txt`. The frontend uses React 18.3.1, React Router 6.26.2, Vite, and the Vite React plugin. No external spatial-index library is used.

The repository was audited in a Windows workspace. The committed benchmark metadata records a benchmark environment of Python 3.13.14 on Linux 6.1.158 x86_64 with glibc 2.41. The exact CPU model, RAM, storage, and complete host configuration are not recorded and are therefore not claimed here.

## 11.2 Module organization

| Module | Responsibility |
|---|---|
| `giscore/structures/geometry.py` | projection, rectangles, distances, geometric predicates |
| `giscore/structures/mbr.py` | MBR operations and lower-bound geometry |
| `giscore/structures/quadtree.py` | bucket Quad Tree insertion and queries |
| `giscore/structures/rtree.py` | R-Tree insertion, splits, MBRs, queries |
| `giscore/structures/candidate.py` | deterministic ranked candidate ordering |
| `giscore/queries/baseline.py` | Linear Scan and sorted-X baseline |
| `giscore/queries/knn.py` | kNN validation/comparison helpers |
| `giscore/queries/route_filter.py` | buffered route filtering |
| `giscore/queries/spatial_query_engine.py` | common engine and query API |
| `giscore/data/poi_model.py` | POI model, taxonomy, bounds, provenance |
| `giscore/data/ingestion.py` | loading, validation, and engine construction |
| `giscore/visualization/tracer.py` | QueryTrace records |
| `backend/api/services.py` | process-wide EngineManager and service functions |
| `backend/api/validation.py` | HTTP input validation |
| `backend/api/serializers.py` | JSON-safe output serialization |
| `frontend/src/pages/Explorer.jsx` | Explorer state and query orchestration |
| `frontend/src/components/canvas/SpatialCanvas.jsx` | canvas interaction and rendering |
| `frontend/src/pages/Compare.jsx` | same-query comparison across four indexes |
| `frontend/src/pages/Benchmarks.jsx` | precomputed benchmark display |

## 11.3 API/backend implementation

Django views are thin adapters. They read JSON, validate it, call a service, and return a JSON response. `ApiError` creates a stable error envelope. `EngineManager` uses a lock around initialization and insertion, maintains an ID map, tracks loads/rebuilds/inserts, and returns live counts.

The API has no ORM/database path. Dataset reads happen at startup, and the application’s state is the in-memory engine. This is appropriate for the demonstration but explains why runtime inserts do not survive restart.

## 11.4 Frontend implementation

The React application uses `BrowserRouter` for the project routes. `useDataset` fetches the live POI layer and categories. `useTreeStructures` lazily fetches serialized Quad Tree and R-Tree geometry and invalidates its cache after Dynamic Insertion. `SpatialCanvas` uses the backend’s projected coordinates for display and leaves query decisions to the backend.

The current interface uses a light theme and a pastel canvas background. The visual background is not a data source and does not replace the returned POI layer. POI markers and query/structure overlays are drawn on top of it.

## 11.5 Selected implementation snippet

The following shortened excerpt represents the backend insertion boundary; the complete implementation remains in `backend/api/services.py`.

```python
poi = POI(
    poi_id=poi_id,
    name=record["name"],
    category=record["category"],
    latitude=float(record["latitude"]),
    longitude=float(record["longitude"]),
    source_type=record.get("source_type", "generated"),
    user_added=True,
)
outcome = engine.dynamic_insert(poi)
self._by_id[poi_id] = poi
self._insert_count += 1
```

This excerpt is intentionally not a replacement for the complete source. It shows the important contract: construct the validated POI, delegate to the engine’s dynamic insertion, update the ID map, and record the operation.

**Suggested Code Listing 1 insertion:** Full `SpatialQueryEngine.dynamic_insert` method.  
**Suggested Code Listing 2 insertion:** Quad Tree node insertion and subdivision method.  
**Suggested Code Listing 3 insertion:** R-Tree quadratic split method.  
**Suggested Code Listing 4 insertion:** frontend `DynamicInsert.jsx` submit handler.

---

# 12. Complexity Analysis

## 12.1 Variables

- `n`: number of indexed POIs;
- `h`: tree height;
- `C`: Quad Tree leaf capacity, 4 in the documented configuration;
- `M`: R-Tree maximum entries, 8;
- `m`: R-Tree minimum fill, 4;
- `k`: requested number of nearest neighbours;
- `r`: number of returned records;
- `s`: number of records in the sorted-X candidate slice;
- `V`: tree nodes visited;
- `E`: individual points examined.

`V` and `E` are particularly important because tree height alone does not describe query work.

## 12.2 Major-operation complexity table

| Operation | Best Case | Average Case | Worst Case | Space Complexity |
|---|---:|---:|---:|---:|
| Linear build | O(n) | O(n) | O(n) | O(n) |
| Linear range query | O(n) | O(n) | O(n) | O(r) output, O(1) auxiliary |
| Linear kNN with sorting | O(n log n) | O(n log n) | O(n log n) | O(n) for distances/results |
| Linear insertion | O(1) | O(1) amortized | O(1) append | O(1) auxiliary |
| Sorted-X build | O(n log n) | O(n log n) | O(n log n) | O(n) |
| Sorted-X range query | O(log n + r) | O(log n + s + r) | O(n) | O(r) output |
| Sorted-X insertion | O(1) if append position is end | O(n) | O(n) | O(1) auxiliary |
| Quad Tree build | O(n) in simple distribution | approximately O(n log n) | O(nh) under repeated local descent | O(n) nodes/entries |
| Quad Tree insertion | O(1) at a terminal leaf | O(h) | O(max_depth) plus root growth | O(1) auxiliary; O(n) total |
| Quad Tree range | O(h) for a highly pruned empty region | O(V + E) | O(n) | O(r) output plus traversal stack |
| Quad Tree kNN | near O(h log h) when pruning is strong | O(h log h + E log k) | O(n log n) | O(V + k) frontier/candidates |
| R-Tree build | O(n) for trivial/root cases | approximately O(n log n) | depends on repeated splits | O(n) entries/nodes |
| R-Tree insertion | O(hM) without split | O(hM²) with fixed M | O(hM²) plus cascading splits | O(1) auxiliary per operation; O(n) total |
| R-Tree range | O(h + r) with little overlap | O(V + E) | O(n) due to overlap | O(r) output plus traversal frontier |
| R-Tree kNN | near O(h log h) with little overlap | O(h log h + E log k) | O(n log n) | O(V + k) frontier/candidates |
| Dynamic multi-index insertion | depends on all selected structures | Quad Tree + R-Tree + baselines | includes R-Tree cascading split and sorted-list movement | O(1) auxiliary; O(n) live state |

These are qualified bounds for the implemented approaches, not claims that every spatial query is logarithmic. The Quad Tree is depth-bounded in this implementation. The R-Tree has logarithmic height under its occupancy rules, but overlapping MBRs can still force broad traversal. A query returning most records necessarily has substantial output and predicate work.

## 12.3 Comparison with alternatives

Linear Scan has the simplest update and predictable O(n) query behavior. The sorted-X baseline reduces work in one coordinate but can approach a full scan when the X interval is broad. Quad Tree and R-Tree add construction and maintenance overhead but can reduce `E` substantially for selective queries. The benchmark results show that this advantage is workload-dependent: at high range selectivity, tree overhead can equal or exceed a linear scan.

---

# 13. Experimental Setup and Test Cases

## 13.1 Available experimental setup

The repository records the following benchmark setup:

| Item | Verified value |
|---|---|
| Benchmark source | `giscore/benchmarks/results/benchmarks.json` |
| Benchmark timestamp | `2026-09-12T11:12:37+00:00` in the committed metadata |
| Recorded benchmark runtime | Python 3.13.14 on Linux 6.1.158, x86_64, glibc 2.41 |
| Dataset sizes | 100, 500, 1,000, 5,000, 10,000, 20,000, 50,000, 100,000 |
| Distributions | uniform and clustered |
| Trials | 3 per query set |
| Queries | 30 per size/configuration |
| kNN parameter | k = 5 |
| Range selectivity | 0.1%, 1%, and 5% |
| Timer | Python `time.perf_counter` |
| Correctness | every benchmark row checked against brute force |
| Dynamic insertion | 500 inserts into n = 10,000 |
| Quad Tree capacity | 4 |
| R-Tree maximum entries | 8 |

The repository does not record the benchmark CPU model, RAM, storage device, or operating-system image beyond the metadata above. These must be added if the institution requires a complete hardware table. Memory usage was not measured in the committed benchmark artifact.

## 13.2 Dataset characteristics

The demo dataset has 2,000 POIs, comprising 186 curated approximate records and 1,814 generated records. The generation seed is `20260911`. There are ten categories. Valid coordinates lie within latitude 12.75–13.35 and longitude 79.95–80.40. The generated records are synthetic and not a real-world inventory.

The benchmark harness separately generates uniform and clustered point distributions at the sizes in the table above. Those benchmark distributions should not be confused with the 2,000-record Chennai demo file.

## 13.3 Software/tools

Verified project tools include Python, Django, pytest-based GIS tests, React, Vite, the browser-based frontend, and PowerShell/command-line execution in the current workspace. The API can be run with:

```text
cd backend
python manage.py runserver 0.0.0.0:8000 --noreload
```

The frontend can be built with:

```text
cd frontend
npm run build
```

The exact version of pytest used for every historical GIS-core run is not present in the current report evidence. Record it before final submission if required.

## 13.4 Test cases

The following table summarizes tests implemented in the repository. “Actual output” reports the repository-supported outcome rather than inventing a new manual run.

| Test case | Input | Expected output | Actual output | Status |
|---|---|---|---|---|
| Normal nearest query | Chennai Central, k=5, hospital filter, Quad Tree/R-Tree/baselines | Same ordered POI IDs under the project tie rule | Cross-index comparison and API tests report agreement for tested cases | Pass in recorded suites |
| Selective range query | Valid Chennai bounding box | All returned POIs lie in the box | Tree results are compared with brute force | Pass in recorded suites |
| Point/radius query | Valid coordinate and positive radius | Only POIs within radius are returned | API/service tests cover point lookup and radius validation | Pass in recorded suites |
| Route query | 2–50 valid route points and buffer | POIs within exact route corridor | Route tests compare candidate filtering with brute force | Pass in recorded suites |
| Category filter | Valid taxonomy key | Results belong to selected category | Category-filter tests cover indexed and baseline paths | Pass in recorded suites |
| Duplicate coordinates | Multiple POIs at the same coordinate | No infinite subdivision; records remain searchable | Quad Tree/R-Tree duplicate tests and dataset tests cover this | Pass in recorded suites |
| Boundary coordinate | Point on or near spatial boundary | Consistent insertion/search behavior | Epsilon-aware geometry tests cover boundary cases | Pass in recorded suites |
| Quad Tree root growth | Insert point outside current root | Root expands without rebuilding all data | Dynamic insertion tests cover outside-boundary insertion | Pass in recorded suites |
| R-Tree overflow | Insert enough records to split a node | Valid split, parent MBR updates, leaves at equal depth | R-Tree structure and insertion tests cover splits | Pass in recorded suites |
| Dynamic insertion | Valid new POI through `POST /api/poi` | New ID, count +1, all indexes searchable | API/service tests cover immediate search and no rebuild | Pass in recorded suites |
| Invalid coordinates | Missing, non-finite, or outside-bound input | Structured validation error | Backend validation and endpoint tests cover errors | Pass in recorded suites |
| Invalid category | Unknown category | Structured category error | Validation tests cover unknown categories | Pass in recorded suites |
| Duplicate ID | Existing POI ID on insertion | HTTP 409 conflict | Endpoint/service tests cover duplicate IDs | Pass in recorded suites |
| Malformed JSON/method | Empty/malformed body or wrong HTTP method | HTTP 400/405 response | Endpoint tests cover request errors and method restrictions | Pass in recorded suites |
| Large benchmark input | n from 100 to 100,000 | Correctness remains true for each row | All committed benchmark rows report correctness | Pass in recorded benchmark |

**Suggested Table 1 insertion:** Replace the summary test table with the institution’s required test-case template if it demands exact per-test IDs and fresh execution dates.

---

# 14. Results and Discussion

## 14.1 Functional results

The project provides a functioning DSA demonstration across the core workflow:

- validated Chennai POIs are loaded into the engine;
- nearest, range, point, and route queries are exposed through Django;
- the Explorer renders POIs and query results on a light-theme canvas;
- the Quad Tree and R-Tree structures can be displayed from backend serialization;
- QueryTrace highlights actual visited and pruned node IDs for supported queries;
- Compare sends the same configuration to all four index options;
- Benchmarks displays precomputed results rather than running a long experiment in the browser; and
- Dynamic Insertion adds a POI to the live engine and makes it searchable.

The latest local validation recorded in the workspace reports 171 Django API tests passing and a successful frontend production build. The committed audit documentation reports 319 GIS-core tests at the epsilon-fix checkpoint. The exact test command and environment should be rerun and recorded for the final institutional submission because historical test artifacts are not the same as a new run on every machine.

## 14.2 Benchmark methodology

The authoritative result table used here is the current `benchmarks.json` snapshot identified in the project audit. It uses two generated distributions, sizes from 100 to 100,000, three trials, 30 queries per configuration, k=5, and range selectivities of 0.1%, 1%, and 5%. Each row is correctness-checked against brute force. The benchmark report contains both query means and structural work information such as points examined.

The report does not claim a universal speed ranking. Python timing is environment-sensitive, and the repository intentionally emphasizes examined points, visited nodes, pruned nodes, correctness, and selectivity alongside elapsed time.

## 14.3 Representative kNN result

The following values are from the committed benchmark snapshot for uniform data at `n = 100,000` and `k = 5`:

| Index | Mean time per query (ms) | Points examined per query |
|---|---:|---:|
| Linear Scan | 329.6987 | 100,000 |
| Sorted-X 1-D | 6.6072 | not stated in this summary row |
| Quad Tree | 0.0438 | 13 |
| R-Tree | 0.1315 | 47 |

These values show the principal benefit of branch-and-bound on a selective nearest-neighbour workload: the Quad Tree and R-Tree examine far fewer points than the Linear Scan. They do not prove that either tree is always faster for every query, every dataset, or every machine.

**Suggested Graph 1 insertion:** Line chart of kNN mean time versus `n` for uniform data, using the committed benchmark table. Label the source snapshot and test parameters.

**Suggested Graph 2 insertion:** Line chart of points examined versus `n` for Linear Scan, Quad Tree, and R-Tree. This graph is especially useful because it represents structural work rather than only noisy wall-clock timing.

## 14.4 Range-query results

The committed benchmark table reports 0.1%, 1%, and 5% windows. At 0.1% and 1% selectivity, tree methods generally examine fewer candidates and show clear reductions in query time at larger sizes. At 5% selectivity, many records must be returned or tested, and tree bookkeeping can reduce or eliminate the advantage. Some rows explicitly mark the tree as slower than Linear Scan.

This behavior agrees with the complexity analysis. A range query that covers a large portion of the domain cannot avoid processing the output. The result is not a failure of correctness; it is the expected trade-off between indexing overhead and selectivity.

**Suggested Graph 3 insertion:** Grouped bar chart for 0.1%, 1%, and 5% range-query means at selected dataset sizes. Include the warning that these are benchmark means and not universal performance guarantees.

## 14.5 Dynamic insertion results

The benchmark includes 500 inserts into an index of 10,000 records. The committed table reports the following measured mean insertion times:

| Distribution | Linear Scan | Sorted-X 1-D | Quad Tree | R-Tree | All searchable |
|---|---:|---:|---:|---:|---|
| Uniform | 0.0001 ms | 0.0023 ms | 0.0087 ms | 0.0548 ms | yes |
| Clustered | 0.0001 ms | 0.0016 ms | 0.0069 ms | 0.0524 ms | yes |

These results are consistent with the implemented operations. Linear Scan appends cheaply. The sorted-X baseline may move list elements. Quad Tree insertion follows a bounded path and may grow the root. R-Tree insertion may trigger least-enlargement descent, splitting, and MBR propagation. “All searchable” is the important functional condition: the benchmark verifies that inserted records can be found afterward.

## 14.6 Memory usage

No committed experiment reports memory usage. This report therefore does not provide a memory number, memory graph, or claim about peak RAM. The complexity discussion gives asymptotic space estimates only. A future measurement should specify measurement tool, process state, warm-up, dataset size, and whether Python object overhead is included.

## 14.7 Comparison with alternatives

The implemented alternatives are Linear Scan and sorted-X 1-D, so those are the only direct comparison approaches reported. No result is reported against PostGIS, a C R-Tree library, Shapely, GeoPandas, a database index, or another external spatial package because the project does not implement or benchmark them.

The Compare page provides a functional same-query comparison among Quad Tree, R-Tree, Linear Scan, and sorted-X baseline. It compares backend-returned IDs and work counters. For range queries, the page can distinguish the same result set in a different order from a different result set; result order is not silently treated as proof of equality.

## 14.8 Interpretation

The evidence supports four conclusions:

1. The Quad Tree and R-Tree reduce candidate examination for selective spatial workloads.
2. The Linear Scan remains a necessary correctness baseline and can be competitive for small or broad workloads.
3. R-Tree insertion has greater measured overhead than the baselines because of grouping and split maintenance, but it remains searchable after insertion.
4. Correctness and workload selectivity are more defensible conclusions than a universal “best structure” claim.

---

# 15. Conclusion and Future Scope

## 15.1 Conclusion

This project implements a complete DSA-focused Smart City GIS demonstration for Chennai POI search. It models validated POIs, converts them to a local planar coordinate system, builds a bucket Quad Tree and an R-Tree, and retains Linear Scan and sorted-X baselines for comparison. It supports nearest-neighbour, range, point/radius, route-corridor, category-filtered, and traced queries.

The Quad Tree contributes fixed spatial partitioning, bounded-depth insertion, region pruning, and visualizable quadrants. The R-Tree contributes object grouping, MBR-based search, least-enlargement insertion, quadratic splitting, and overlap-aware traversal. The query engine uses lower-bound geometry and branch-and-bound for indexed kNN. Dynamic Insertion extends the live collection to all four structures without a complete rebuild and returns the new POI to the Explorer.

The implementation is supported by structural tests, brute-force comparisons, API tests, and benchmark correctness checks. The available measurements show strong candidate reduction for selective kNN queries and a realistic limitation for broad range queries. The system therefore demonstrates both the benefit and the cost of spatial indexing.

The project is intentionally honest about its boundaries. The demo dataset is not an exhaustive city inventory. Coordinates are approximate or synthetic. Runtime inserts are in-memory. Exact hardware and memory measurements are absent. The report must not turn these limitations into unsupported claims.

## 15.2 Future scope

Realistic future improvements are:

1. Add persistent storage for user-added POIs while preserving the engine’s indexing contract.
2. Define a multi-worker synchronization strategy so inserts are visible across processes.
3. Add update and deletion operations with appropriate tree maintenance and tests.
4. Measure memory usage using a documented, repeatable method.
5. Record a complete benchmark hardware/software environment and repeat the benchmark on controlled machines.
6. Add a formal source register for curated geographic anchors and a workflow for verifying them.
7. Add a production map tile or vector-data layer only if a reliable source and licensing policy are available; the current pastel background is visual decoration, not geographic evidence.
8. Add interleaved trace timestamps only if the backend records them directly; the frontend should not infer event order.
9. Evaluate alternative spatial structures such as a k-d tree or grid only as a separate, measured experiment.
10. Add automated screenshot capture for the final report and name each figure with viewport, route, and query configuration.
11. Improve deployment hardening with production static serving, HTTPS policy, authentication, and rate limiting if the application becomes public.

---

# 16. References

The following references are limited to sources actually present in or directly used by the project. Use the institution’s required citation style to convert this list to IEEE, APA, or another mandated format.

1. Smart City GIS project source repository, `giscore/structures/quadtree.py`, current workspace version. Implementation of the bucket Quad Tree, bounded depth, root growth, range query, and kNN traversal.
2. Smart City GIS project source repository, `giscore/structures/rtree.py`, current workspace version. Implementation of MBR grouping, least-enlargement descent, quadratic splitting, and R-Tree queries.
3. Smart City GIS project source repository, `giscore/structures/geometry.py` and `giscore/structures/mbr.py`, current workspace version. Projection, rectangles, MBR operations, intersection, and lower-bound distance calculations.
4. Smart City GIS project source repository, `giscore/queries/spatial_query_engine.py`, current workspace version. Engine construction, query dispatch, statistics, verification, and Dynamic Insertion.
5. Smart City GIS project source repository, `giscore/queries/baseline.py`, current workspace version. Linear Scan and sorted-X baseline implementations.
6. Smart City GIS project source repository, `giscore/queries/route_filter.py`, current workspace version. Two-stage route-corridor filtering.
7. Smart City GIS project source repository, `giscore/data/poi_model.py`, `giscore/data/ingestion.py`, and `giscore/data/build_chennai_dataset.py`, current workspace version. POI schema, taxonomy, provenance, bounds, projection fields, generation, and ingestion.
8. Smart City GIS project documentation, `docs/COMPLEXITY_ANALYSIS.md`, current workspace version. Qualified complexity analysis and non-claims.
9. Smart City GIS project documentation, `docs/BENCHMARK_RESULTS.md`, generated benchmark tables from `giscore/benchmarks/results/benchmarks.json`.
10. Smart City GIS project documentation, `docs/CHENNAI_DATASET.md`, current workspace version. Dataset schema, provenance, validation, determinism, and limitations.
11. Smart City GIS project documentation, `docs/BACKEND_API.md`, current workspace version. API schemas, lifecycle, Dynamic Insertion, QueryTrace, and limitations.
12. Smart City GIS project documentation, `docs/measured_projection_accuracy.json`, current workspace version. Measured planar-versus-Haversine relative error artifact.
13. Django documentation, “Django documentation,” https://docs.djangoproject.com/ . Consulted for the web framework and management/test conventions used by the backend. Access date: [TO BE PROVIDED].
14. React documentation, “React documentation,” https://react.dev/ . Consulted for the frontend component model. Access date: [TO BE PROVIDED].
15. Vite documentation, “Vite documentation,” https://vite.dev/guide/ . Consulted for the frontend development/build tool. Access date: [TO BE PROVIDED].

**Missing reference information:** The repository does not contain formal external citations for the manually curated Chennai coordinate list. Do not add a map provider or data source citation unless the student/team can identify and verify the actual source used.

---

# 17. Appendix

## Appendix A. Complete source-code location

The complete source code is maintained in the project workspace and should be submitted with this report rather than copied into the 15–20-page main body. The principal source tree is:

```text
smart-city-gis/
├── giscore/
│   ├── data/
│   ├── structures/
│   ├── queries/
│   ├── visualization/
│   ├── benchmarks/
│   └── tests/
├── backend/
│   ├── api/
│   └── config/
├── frontend/
│   └── src/
├── docs/
└── tools/qa/
```

For a printed appendix, include the complete contents of the following core files after the main report, in this order:

1. `giscore/structures/geometry.py`
2. `giscore/structures/mbr.py`
3. `giscore/structures/quadtree.py`
4. `giscore/structures/rtree.py`
5. `giscore/queries/baseline.py`
6. `giscore/queries/knn.py`
7. `giscore/queries/route_filter.py`
8. `giscore/queries/spatial_query_engine.py`
9. `giscore/data/poi_model.py`
10. `giscore/data/ingestion.py`
11. relevant backend service/API files
12. relevant frontend Explorer/Dynamic Insertion files

This ordering keeps the DSA core before the service and UI layers. The full source is not duplicated here because it would make the report unnecessarily long and would duplicate the submitted repository.

## Appendix B. Dataset details

| Item | Value |
|---|---|
| Demo dataset | 2,000 POIs |
| Curated records | 186 |
| Generated records | 1,814 |
| Generation seed | 20260911 |
| Categories | 10 |
| Service bounds | Latitude 12.75–13.35; longitude 79.95–80.40 |
| Curated coordinate character | Locality-level approximate coordinates |
| Generated coordinate character | Synthetic demonstration records |
| Curated duplicate groups | 0 |
| Demo duplicate groups | 10 groups containing 40 POIs |
| Internal coordinates | Projected X/Y in kilometres |

## Appendix C. Available measured benchmark tables

The complete benchmark tables remain in `docs/BENCHMARK_RESULTS.md`. The benchmark artifact records:

- uniform and clustered distributions;
- eight sizes from 100 to 100,000;
- kNN with `k = 5`;
- range windows at 0.1%, 1%, and 5%;
- index build time;
- dynamic insertion of 500 records into n=10,000; and
- correctness checks against brute force.

The report deliberately does not append memory results because none are recorded.

## Appendix D. Figure and screenshot plan

No screenshots are currently committed in the cleaned `docs` folder. Capture the following from the running application before submission:

| Figure | Required capture |
|---|---|
| Figure A1 | Overview page in the light theme |
| Figure A2 | Explorer with POI layer and nearest query |
| Figure A3 | Explorer with Quad Tree overlay and QueryTrace |
| Figure A4 | Explorer with R-Tree MBR overlay and Node Inspector |
| Figure A5 | Dynamic Insertion form before submission |
| Figure A6 | Dynamic Insertion success state with new POI visible |
| Figure A7 | Compare page showing the four index results |
| Figure A8 | Benchmarks page showing kNN/range/dynamic-insert charts or tables |
| Figure A9 | Algorithms page showing qualified complexity notes |
| Figure A10 | About page showing dataset provenance and limitations |

Each figure caption should include route, query parameters, selected index, viewport, and capture date. Do not present the pastel canvas background as an authoritative geographic map.

## Appendix E. Suggested reproducibility commands

```text
# Backend system check
cd backend
python manage.py check

# Backend tests
python manage.py test api

# Run the API locally
python manage.py runserver 127.0.0.1:8000 --noreload

# Frontend production build
cd ../frontend
npm run build

# Generate benchmark tables only when a fresh experiment is intentionally required
cd ..
python -m giscore.benchmarks.run_benchmarks
```

Record the date, Python version, package versions, operating system, CPU/RAM information, benchmark output path, and whether the run used the demo or a generated benchmark distribution for any newly collected result.

## Appendix F. Missing information checklist

Before submission, provide:

- [ ] student name(s);
- [ ] register number(s);
- [ ] course name and code;
- [ ] department and institution;
- [ ] academic year;
- [ ] faculty/project guide;
- [ ] submission date;
- [ ] exact benchmark hardware and OS details;
- [ ] memory measurement, if required by the department;
- [ ] final screenshot set and captions;
- [ ] verified external references for curated geographic data, if available;
- [ ] final test rerun date and environment;
- [ ] repository version/commit identifier, if version control is added.
