# Backend / API

Status: **implemented and validated**. The Django API serves the React/Vite
Smart City GIS Explorer. It has no database or authentication; spatial indexes
live in memory for each server process.

Every endpoint is a thin, validated wrapper around `SpatialQueryEngine`. The
API owns request validation, lifecycle management, serialization, CORS, and
live POI insertion; the DSA core owns all spatial decisions.

---

## A. Architecture

```
                    ┌──────────────────────────────────────┐
  browser / frontend│  React + Vite Explorer (:5173)       │
                    └───────────────┬──────────────────────┘
                                    │  JSON over HTTP  (CORS enabled)
                    ┌───────────────▼──────────────────────┐
                    │  Django : config/ + api/             │
                    │    api/views.py      HTTP only       │
                    │    api/validation.py input checks    │
                    │    api/serializers.py output shaping │
                    └───────────────┬──────────────────────┘
                                    │  plain Python values
                    ┌───────────────▼──────────────────────┐
                    │  api/services.py  (EngineManager)    │
                    │    ONE engine per process            │
                    └───────────────┬──────────────────────┘
                                    │
                    ┌───────────────▼──────────────────────┐
                    │  giscore.data.ingestion              │
                    │    load -> validate -> POI -> x/y    │
                    └───────────────┬──────────────────────┘
                                    │
                    ┌───────────────▼──────────────────────┐
                    │  SpatialQueryEngine (FROZEN)         │
                    │    Quad Tree · R-Tree                │
                    │    Linear scan · 1-D baseline        │
                    └──────────────────────────────────────┘
```

**Dependency direction is one-way and is enforced by inspection:**

| Package | May import | May never import |
| --- | --- | --- |
| `api/` | `giscore`, Django | — |
| `api/services.py` | `giscore` only | Django, HTTP |
| `giscore/` | stdlib | Django, HTTP, `api` |

`giscore` remains independently usable: `python -m giscore.data.ingestion --build-engine`
works with Django uninstalled.

### Why Django, and why so little of it

The final deliverable is a Django web application, so the API lives in a Django
project — but only the parts that earn their keep:

* **used:** URL routing, request/response objects, settings, staticfiles, and
  the test client.
* **not used:** ORM (**no database at all** — the indexes live in memory),
  auth/sessions, templates, admin, Django REST Framework (hand-written
  serializers instead), `django-cors-headers` (~30 lines of middleware instead).

### Layout

```
backend/
├── manage.py
├── requirements.txt              # Django==6.1.1 (only dependency)
├── config/
│   ├── settings.py               # minimal; GISCORE_DATASET, API_* limits, CORS
│   ├── urls.py, wsgi.py, asgi.py
└── api/
    ├── apps.py                   # ready() -> services.warm_up()
    ├── urls.py                   # routes
    ├── views.py                  # HTTP adapters: parse -> validate -> service -> JSON
    ├── validation.py             # every request rule (pure functions)
    ├── serializers.py            # POI / QueryResult / QueryTrace -> JSON-safe dicts
    ├── services.py               # EngineManager + query services (imports giscore)
    ├── errors.py                 # ApiError -> uniform error envelope
    ├── middleware.py             # dependency-free CORS
    └── tests/                    # API, service, and validation tests
```

### Running it

```bash
pip install -r backend/requirements.txt
cd backend
python manage.py runserver 0.0.0.0:8000 --noreload   # --noreload: one engine per process
  python manage.py test api -v 2
```

Environment variables (all optional):

| Variable | Default | Purpose |
| --- | --- | --- |
| `DJANGO_SECRET_KEY` | random per process | no secret is stored in the repo |
| `GISCORE_DEBUG` | `1` | pretty JSON + debug pages |
| `GISCORE_DATASET` | `demo` | `demo` (2 000 POIs) or `curated` (186 real places) |
| `DJANGO_ALLOWED_HOSTS` | localhost,127.0.0.1,0.0.0.0,[::1],.e2b.app | host allow-list |
| `CORS_ALLOWED_ORIGINS` | localhost/127.0.0.1 on :3000/:5173/:8000 | local frontend origins |

---

## B. Endpoints

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/` | machine-readable index of the API |
| GET | `/api/health` | service + engine status (is it loaded? how many POIs?) |
| GET | `/api/dataset` | validated dataset summary: counts, bounds, validation report |
| GET | `/api/categories` | the central taxonomy with live counts |
| POST | `/api/search/nearest` | k nearest POIs, optional category filter |
| POST | `/api/search/range` | POIs inside a lat/lon rectangle |
| POST | `/api/search/route` | POIs inside a corridor around a route |
| POST | `/api/search/point` | POIs at / near an exact coordinate |
| POST | `/api/poi` | insert a POI into the **live** engine |
| GET | `/api/poi/{id}` | fetch one POI by id |
| GET | `/api/benchmark/summary` | precomputed benchmark tables (**never re-run**) |
| GET | `/api/query/trace` | one traced query (`knn` or `range`) |

Every one of these is implemented on top of an existing, frozen engine method —
no new spatial capability was needed.

---

## C. Request schemas

All POST bodies are JSON objects (`Content-Type: application/json`).

### `POST /api/search/nearest`

```json
{
  "latitude": 13.0827,
  "longitude": 80.2707,
  "k": 5,
  "category": "hospital",
  "index": "rtree",
  "trace": false
}
```

| Field | Type | Required | Default | Notes |
| --- | --- | --- | --- | --- |
| `latitude` | number | yes | — | 12.75 – 13.35 |
| `longitude` | number | yes | — | 79.95 – 80.40 |
| `k` | integer | no | 5 | 1 – 100 |
| `category` | string or null | no | null | taxonomy key; `null`/`""`/`"all"` = no filter |
| `index` | string | no | `quadtree` | `quadtree`, `rtree`, `linear`, `oned` |
| `trace` | boolean | no | false | attach a QueryTrace (see section H) |

### `POST /api/search/range`

```json
{"min_lat": 12.97, "min_lon": 80.23, "max_lat": 13.03, "max_lon": 80.28,
 "category": "park", "index": "quadtree", "trace": false}
```

All four bounds are required; each side ≤ 1.0° (the whole service area is only
0.6° × 0.45°, so a city-wide query is legal).

### `POST /api/search/route`

```json
{"route": [{"lat": 13.0067, "lon": 80.2206},
           {"lat": 12.9675, "lon": 80.1490},
           {"lat": 12.9249, "lon": 80.1000}],
 "buffer_km": 1.5, "category": null, "index": "quadtree"}
```

2–50 points; both `{lat, lon}` and `{latitude, longitude}` spellings are accepted.

### `POST /api/search/point`

```json
{"latitude": 13.0827, "longitude": 80.2707, "radius_km": 0.5,
 "category": null, "index": "quadtree"}
```

### `POST /api/poi`

```json
{"name": "Viva Demo EV Hub", "category": "ev_station",
 "latitude": 13.01, "longitude": 80.24,
 "locality": "Guindy", "address": "inserted live through the API"}
```

| Field | Required | Default | Notes |
| --- | --- | --- | --- |
| `name` | yes | — | non-empty, ≤ 200 chars |
| `category` | yes | — | taxonomy key |
| `latitude`, `longitude` | yes | — | inside Chennai bounds |
| `id` | no | `USR00001`, … | auto-generated, collision-free |
| `locality` | no | `""` | |
| `address` | no | `""` | |
| `source` | no | `user_api_v1` | provenance preserved verbatim |
| `source_type` | no | `generated` | **`curated` is never assigned automatically** |

### `GET /api/query/trace`

Query parameters: `lat`, `lon`, `k`, `category`, `index`, `type` (`knn`|`range`),
`radius_km` (for `type=range`).

---

## D. Response schemas

### Search responses (nearest / range / route / point)

```json
{
  "query": {"type": "nearest", "latitude": 13.0827, "longitude": 80.2707,
            "k": 5, "category": "hospital"},
  "query_type": "nearest_neighbor",
  "index": "rtree",
  "index_label": "R-Tree",
  "count": 5,
  "total_points": 2000,
  "elapsed_ms": 0.1975,
  "nodes_visited": null,
  "nodes_pruned": null,
  "points_examined": null,
  "candidates_examined": null,
  "pruning_ratio": null,
  "results": [
    {"id": "HOS001", "name": "Rajiv Gandhi Government General Hospital",
     "category": "hospital", "category_label": "Hospital", "color": "#ff4d6d",
     "latitude": 13.0815, "longitude": 80.275, "locality": "George Town / Broadway",
     "address": "Large government multi-specialty hospital near Park Town.",
     "source": "curated_manual_v1", "source_type": "curated", "user_added": false,
     "x_km": 0.85, "y_km": -0.16, "distance_km": 0.485011, "rank": 1}
  ],
  "explanation": ["Query: 5 nearest Hospital to (13.0827, 80.2707).", "…"]
}
```

* `nodes_visited` / `nodes_pruned` / `points_examined` / `pruning_ratio` are
  populated only when `trace` is requested (they come from the QueryTrace).
* `x_km` / `y_km` are the projected planar kilometres the trees actually use —
  handy for a canvas view that needs no tile server.
* `explanation` is the engine's own "explain this query" narration.
* Route responses additionally carry `extra.route`, `extra.buffer_km` and
  `extra.corridor_box`; range responses carry `extra.window_km`.

**No internal object ever leaves the API.** Everything is dicts, lists, strings
and numbers — a test asserts the payload survives `json.dumps` and contains no
`POI` instance or underscore-prefixed field.

### `GET /api/health`

```json
{"status": "ok", "service": "smart-city-gis-api", "version": "1.0.0",
 "config": {"dataset": "demo", "available_datasets": ["curated", "demo"],
            "indexes": ["quadtree", "rtree", "linear", "oned"], "categories": 10},
 "engine": {"dataset": "demo", "path": "…/chennai_pois_demo.json", "loaded": true,
            "load_ms": 88.69, "loads": 1, "rebuilds": 0, "inserts": 0,
            "total_pois": 2000, "user_added": 0},
 "index_sizes": {"quadtree": 2000, "rtree": 2000, "linear": 2000, "oned": 2000},
 "uptime_seconds": 13.745}
```

### `GET /api/dataset`

`dataset`, `path`, `total`, `curated`, `generated`, `user_added`, `by_category`,
`by_source_type`, `localities`, `bounds`, `records_in_file`, `metadata`,
`validation` (the dataset validation report), `projection_origin`, `engine`, `indexes`.
Counts are computed **live** from the engine, so POIs added through `POST
/api/poi` show up immediately.

### `GET /api/categories`

```json
{"count": 10,
 "categories": [{"key": "hospital", "label": "Hospital", "color": "#ff4d6d",
                 "icon": "H", "count": 229}, …]}
```

### `POST /api/poi` → `201 Created`

```json
{"inserted": true,
 "poi": {"id": "USR00001", "name": "Viva Demo EV Hub", "category": "ev_station",
         "source": "user_api_v1", "source_type": "generated", "user_added": true, …},
 "engine": {"loads": 1, "rebuilds": 0, "inserts": 1, "total_pois": 2001, …}}
```

### `GET /api/poi/{id}` → `200` `{"poi": {…}}`

---

## E. Validation

Everything is checked in `api/validation.py` **before** the engine is touched.

| Input | Rule | Error code |
| --- | --- | --- |
| JSON body | non-empty, valid UTF-8, valid JSON, top-level object | `empty_body`, `invalid_json` |
| `latitude` | number, finite, −90…90, then 12.75…13.35 | `invalid_type`, `invalid_value`, `invalid_coordinate`, `outside_service_area` |
| `longitude` | number, finite, −180…180, then 79.95…80.40 | same as above |
| `k` | whole number, 1…100 | `invalid_type`, `out_of_range` |
| `category` | taxonomy key, or null/`""`/`"all"` | `unknown_category`, `invalid_type` |
| `index` | one of the four index names (case-insensitive) | `unknown_index` |
| bounding box | all four bounds present, min ≤ max, span ≤ 1.0° | `missing_field`, `invalid_bbox`, `bbox_too_large` |
| `route` | list, 2…50 points, each with lat+lon | `invalid_type`, `invalid_route`, `missing_field` |
| `buffer_km`, `radius_km` | > 0 and ≤ 25 | `out_of_range` |
| POI payload | name/category/coords present; unknown `source_type` rejected; reuses the dataset `validate_record` so API and dataset rules cannot drift apart | `missing_field`, `unknown_category`, `unknown_source_type`, `invalid_poi` |
| POI id | duplicate id → `409` | `duplicate_poi_id` |
| unknown POI id | `404` | `poi_not_found` |
| wrong HTTP method | `405` (Django `require_GET` / `require_POST`) | — |

Booleans are rejected where numbers are expected (`True` is not a coordinate),
and `NaN`/`inf` are rejected explicitly.

---

## F. Engine lifecycle

**Rule: the Quad Tree and R-Tree are built once and reused.** `build_engine()`
is O(n)-ish work over 2 000 POIs (≈ 89 ms measured); doing that per request
would dominate every response, and it would also discard POIs inserted through
the API.

```
process start
   └── api/apps.py : ApiConfig.ready()  ->  services.warm_up()
          └── EngineManager.ensure_loaded()      [threading.RLock, double-checked]
                 ├── load_chennai_dataset(path, strict=True)   # dataset pipeline
                 ├── build_engine(dataset)                     # 4 indexes, once
                 └── build {id: POI} map for GET /api/poi/{id}
   ...
   every request
          └── services.<query>()  ->  engine_manager.engine    # same object, no work
```

Guarantees:

* **One engine per process.** `ensure_loaded()` is idempotent and thread-safe
  (double-checked locking), so the first request never races the second.
* **Deterministic startup.** Same file → same POI order → same tree shapes,
  because dataset generation removes every source of nondeterminism.
* **Never silently rebuilt.** `EngineManager.info()` exposes `loads`, `rebuilds`
  and `inserts`; after any number of requests `loads == 1` and `rebuilds == 0`.
  A service test and an HTTP test both assert exactly this.
* **Measured:** 200 mixed HTTP requests → **2.96 ms/request average**, engine
  counters unchanged, all four indexes holding every POI.
* `--noreload` is used for the dev server so the auto-reloader does not create a
  second process (and therefore a second engine).

`/api/health` is the observability surface for all of this: `loads`, `rebuilds`,
`inserts`, `total_pois`, `load_ms`, and the size of each index.

---

## G. Dynamic insertion

`POST /api/poi`:

1. validate with the same rules as the dataset (`validate_record`);
2. preserve provenance — `source`/`source_type` are stored verbatim, and the
   default is `generated`, so a POI typed into a form can never masquerade as
   curated real-world data;
3. assign an id if absent (`USR00001`, …), rejecting duplicates with `409`;
4. `SpatialQueryEngine.dynamic_insert(poi)` — the **frozen** method, which
   updates Quad Tree, R-Tree, linear scan and 1-D baseline in place (growing the
   Quad Tree root instead of rebuilding when a point falls outside it);
5. update the `{id: POI}` map so `GET /api/poi/{id}` finds it;
6. return `201` with the inserted POI.

Verified: insert → `GET /api/poi/USR00001` returns it, and a `k=1` nearest query
at that exact coordinate returns it, on **all four indexes**, with
`rebuilds == 0`.

No deletion and no rebalancing are exposed: the frozen engine does not implement
them, so the API does not pretend to.

The Explorer's **Dynamic Insertion** panel collects name, category, latitude,
and longitude, validates the input locally and again at the API boundary, then
calls this endpoint. The returned POI is merged into the canvas, category
counts are refreshed, and cached tree geometry is invalidated so the Quad Tree
and R-Tree overlays reflect the live indexes.

---

## H. QueryTrace

`QueryTrace` already exists in `giscore/visualization/tracer.py` and is produced
by the engine when `with_trace=True`. The API exposes a **safe, capped**
projection of it (`api/serializers.py::trace_json`):

```json
{"algorithm": "Quad Tree kNN", "query": "Nearest 5 POIs",
 "nodes_visited": 18, "nodes_pruned": 30, "points_examined": 10,
 "result_count": 5, "pruning_ratio": 0.625,
 "visited_nodes": [1, 3, 8, 11, 72, 76, 252, 253],
 "pruned_nodes":  [2, 4, 5, 7, 9, 10, 12, 13],
 "result_ids": ["UTL001", "HOS001", "GEN00916", "BUS020", "GEN00115"],
 "steps": ["Stop: the nearest unvisited region is 0.606 km away, …"],
 "truncated": false}
```

* node ids are integers, `steps` are strings — no Python object ever leaks;
* id lists are capped at 500 entries and `steps` at 200, with `truncated: true`
  when the cap bites (a large range query can visit thousands of nodes);
* available for `nearest` and `range` on all four indexes; **`route_filter`
  produces no trace** (the frozen engine does not pass one) — documented rather
  than faked;
* `pruning_ratio` is the headline number for the "why is this fast?" panel:
  pruned / (visited + pruned).

Live example measured on the demo dataset: Quad Tree kNN, k=5 from Chennai
Central → 18 nodes visited, 30 pruned, **62.5 % pruned**, 10 points examined.

---

## I. Error handling

One envelope for every failure:

```json
{"error": {"code": "invalid_coordinate",
           "message": "latitude must be between -90 and 90 (got 91.0).",
           "details": ["latitude"]}}
```

| Status | Used for | Example codes |
| --- | --- | --- |
| 400 | bad input | `invalid_json`, `empty_body`, `missing_field`, `invalid_type`, `invalid_value`, `invalid_coordinate`, `outside_service_area`, `unknown_category`, `unknown_index`, `out_of_range`, `invalid_bbox`, `bbox_too_large`, `invalid_route`, `invalid_poi`, `unknown_source_type`, `unknown_trace_type` |
| 404 | unknown resource | `poi_not_found` |
| 405 | wrong method | Django's default |
| 409 | state conflict | `duplicate_poi_id` |
| 503 | data not available | `benchmark_data_unavailable` |
| 500 | anything unexpected | `internal_error` |

Unexpected exceptions are logged server-side and returned as a generic
`internal_error` — **no traceback ever reaches the client** (asserted by a test).

---

## J. Testing

```bash
cd backend && python manage.py test api -v 2
cd ..       && python -m pytest giscore/tests/ -q
```

| File | Tests | Covers |
| --- | --- | --- |
| `api/tests/test_validation.py` | validation rules | coordinates, categories, indexes, routes, POI payloads, and malformed requests |
| `api/tests/test_services.py` | service behaviour | lifecycle, all indexes, dynamic insertion, correctness, and serialization |
| `api/tests/test_endpoints.py` | HTTP contract | all routes, errors, CORS, queries, tree structure, and insertion |

These deliberately do **not** duplicate the 175 frozen DSA tests: the algorithms
are already proven there; what is proven here is the boundary. Brute-force
comparisons in the API tests run over `engine.pois` (the live collection), so an
inserted POI is part of the ground truth the indexes must reproduce.

---

## K. Known limitations

1. **In-memory only.** No database: POIs added through `POST /api/poi` are lost
  when the process restarts. Persistence is future work (it must not
   touch the frozen core).
2. **Single process / single worker.** The engine is per-process; running several
   workers means several independent engines, and an insert on one worker is not
   visible on another. Fine for the demo and for `runserver`.
3. **No deletion, update or rebalancing** — the frozen engine has none of these,
   so the API does not expose them.
4. **`route_filter` results have no deterministic order** when several POIs are
   equidistant (e.g. exactly on the route): the frozen implementation sorts by
   distance only, unlike kNN which uses `(distance, poi_id)`. The result *set* is
   correct; documented in `docs/CHENNAI_DATASET.md` §10. Not patched here.
5. **Service area is fixed.** Coordinates outside the Chennai bounding box are
   rejected with `outside_service_area` rather than silently handled.
6. **`GET /api/benchmark/summary` is read-only.** It serves the precomputed JSON
   file; if that file is missing the endpoint returns 503 instead of running the
   (minutes-long) suite.
7. **No auth, no rate limiting, no HTTPS enforcement** — out of scope for this
  deployment; the API is intended to run on localhost or a trusted preview host.
8. **CORS is a minimal implementation** (~30 lines), enough for a local
   frontend; a production deployment would use `django-cors-headers` and a
   proper allow-list.
