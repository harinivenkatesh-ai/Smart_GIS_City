# Chennai POI Dataset

Status: **validated dataset schema and ingestion reference**.
This document describes the data layer only. It does **not** modify any part of
the frozen DSA core (Quad Tree, R-Tree, kNN, MBR, route filter, benchmarks).

---

## 1. What this layer is for

The algorithms are benchmarked on synthetic point clouds. A Smart City
demonstration needs data that looks like a city: recognisable localities, ten
amenity categories, and enough points to make a map and a search box meaningful.

This layer provides:

| Piece | File |
| --- | --- |
| Canonical POI schema | `giscore/data/poi_model.py` (`POI` dataclass) |
| Taxonomy + provenance + bounds | `giscore/data/poi_model.py` |
| Hand-written Chennai anchors + places | `giscore/data/chennai_seed.py` |
| Deterministic dataset builder | `giscore/data/build_chennai_dataset.py` |
| Validation rules | `giscore/data/validation.py` |
| Ingestion into the query engine | `giscore/data/ingestion.py` |
| Shipped datasets (JSON) | `giscore/data/chennai_pois.json`, `chennai_pois_demo.json` |
| Tests | `giscore/tests/test_chennai_dataset.py` (80 tests) |

---

## 2. Canonical schema

One representation only. Everything downstream (`POI` objects, Quad Tree,
R-Tree, `SpatialQueryEngine`, the later Django layer) uses this dataclass.

| Field | Type | Required | Notes |
| --- | --- | --- | --- |
| `id` | str | yes | Primary key. Curated: `HOS001`, `BUS016`, `EV003`, … Generated: `GEN00001`… |
| `name` | str | yes | Human-readable name |
| `category` | str | yes | Must be one of the 10 taxonomy keys (§3) |
| `latitude` | float | yes | Degrees, must be inside `-90 … 90` and inside `CHENNAI_BOUNDS` |
| `longitude` | float | yes | Degrees, must be inside `-180 … 180` and inside `CHENNAI_BOUNDS` |
| `locality` | str | yes | Human-readable locality name, e.g. `"T. Nagar"` |
| `address` | str | yes | Free text / description |
| `source` | str | yes | Where the record came from (see §4) |
| `source_type` | str | yes | `"curated"` or `"generated"` (see §4) |
| `x`, `y` | float | derived | Projected planar km, computed automatically in `POI.__post_init__` |

`source_type` was added to `poi_model.py` **additively** — no existing field,
method or behaviour was changed. An unknown `source_type` value is normalised to
`"generated"` (the conservative choice: never label a record as real unless it
provably is).

### Taxonomy (centralised, not scattered strings)

Defined once in `giscore/data/poi_model.py` as `CATEGORIES`; every dataset,
validator and test imports it. There are no hard-coded category strings anywhere
in the data layer.

| Key | Display name | Prefix (curated IDs) |
| --- | --- | --- |
| `hospital` | Hospital | `HOS` |
| `school` | School | `SCH` |
| `police_station` | Police Station | `POL` |
| `bus_stop` | Bus Stop | `BUS` |
| `park` | Park | `PRK` |
| `ev_station` | EV Charging Station | `EV` |
| `pharmacy` | Pharmacy | `PHA` |
| `supermarket` | Supermarket / Department Store | `SUP` |
| `restaurant` | Restaurant | `RES` |
| `public_utility` | Public Utility | `UTL` |

---

## 3. Provenance — what is real and what is synthetic

Every single record carries `source` and `source_type`. This is the rule the
whole dataset obeys: **a generated location is never presented as a real fact.**

### 3.1 `source_type = "curated"` (186 records)

Hand-entered, publicly known Chennai places: government and teaching hospitals,
well-known schools, named police stations, MTC bus termini, major parks, big
pharmacy/supermarket branches, landmark restaurants, and public utilities
(railway stations, airport, water/treatment works, libraries).

* `source` = `"curated_manual_v1"`.
* Coordinates are **locality-level approximations**, typically within
  ±0.3–1.0 km of the true entrance. They are compiled from general knowledge of
  Chennai geography, **not** surveyed and **not** scraped from any service.
* Several curated entries share a locality (e.g. a police station and a bus
  terminus in T. Nagar). While authoring the seed table the later entries were
  shifted 50–150 m off the exact locality centroid, so the curated file contains
  **no accidental duplicate coordinates**.
* The 8 `ev_station` entries are the least reliable: EV charging infrastructure
  changes fast. They carry an explicit *"verify before use"* disclaimer in the
  address field and should be treated as illustrative, not authoritative.

### 3.2 `source_type = "generated"` (1 814 records in the demo file)

Synthetic points produced by `build_chennai_dataset.py`:

* `source` = `"synthetic_generator_v1"`.
* Each point is placed around one of the same 56 locality anchors using a
  Gaussian offset of σ ≈ 1.1 km, clamped at 3.0 km and clamped to
  `CHENNAI_BOUNDS`.
* Names are deliberately generic (`"Neighbourhood Hospital (demo 7.3) -
  Perumbakkam"`) so nobody mistakes a synthetic record for a real branch of a
  real chain.
* These records exist so the map looks like a city and so search, kNN and range
  queries have meaningful scale. **They are not real places.** A UI must either
  hide them or label them clearly.

### 3.3 Which dataset to use for what

| Dataset | Size | Use it for |
| --- | --- | --- |
| `chennai_pois.json` | 186 curated | Anything user-facing that claims to show real places; viva/demo honesty; regression tests that must not depend on synthetic data |
| `chennai_pois_demo.json` | 2 000 (186 curated + 1 814 generated) | UI demos, map density, duplicate-coordinate handling, integration and load checks |
| `poi_model.generate_random_pois` / `generate_clustered_pois` | unchanged | **Algorithm benchmarks.** Never replaced, never modified |

---

## 4. Geographic scope

`CHENNAI_BOUNDS` in `poi_model.py`: latitude **12.75 – 13.35**, longitude
**79.95 – 80.40**. Every record is validated against it.

Coverage is organised into 5 regions and 56 locality anchors:

| Region | Example localities | Curated POIs |
| --- | --- | --- |
| Central (71) | George Town, T. Nagar, Nungambakkam, Egmore, Mylapore, Triplicane, Anna Nagar, Kilpauk | 71 |
| South (62) | Adyar, Besant Nagar, Velachery, Guindy, Saidapet, Tambaram, Chromepet, Pallavaram | 62 |
| West (38) | Vadapalani, Porur, Ambattur, Avadi, Poonamallee, K.K. Nagar, Kodambakkam | 38 |
| North (11) | Perambur, Washermanpet, Royapuram, Ennore, Tondiarpet | 11 |
| IT Corridor (4) | Perungudi, Sholinganallur, Kelambakkam | 4 |

Measured extents of the shipped files:

| File | Latitude | Longitude | Projected x | Projected y |
| --- | --- | --- | --- | --- |
| curated | 12.7900 – 13.2274 | 80.0600 – 80.3287 | −22.85 – 6.29 km | −32.58 – 16.11 km |
| demo | 12.7670 – 13.2516 | 80.0346 – 80.3428 | −25.60 – 7.82 km | −35.15 – 18.81 km |

**This is not exhaustive real-world coverage.** It is a teaching dataset whose
localities are recognisable so that results can be sanity-checked by hand
("the nearest hospital to Chennai Central should be in Georgetown/Park Town").
There is no claim of completeness for any category.

---

## 5. Validation rules

Implemented in `giscore/data/validation.py`; run over any file with

```bash
python -m giscore.data.validation giscore/data/chennai_pois_demo.json
```

### Errors (reject the dataset)

* missing required field (`id`, `name`, `category`, `latitude`, `longitude`,
  `locality`, `address`, `source`, `source_type`);
* **duplicate `id`**;
* non-numeric, `NaN` or infinite coordinate;
* latitude outside −90…90, longitude outside −180…180;
* coordinate outside `CHENNAI_BOUNDS`;
* unknown category (not one of the 10 taxonomy keys);
* unknown or missing `source_type`; empty `source`.

### Warnings (accepted, reported)

* unexpected/extra keys in a record.

### Explicitly allowed

**Duplicate coordinates are counted, never rejected.** Multiple POIs may legitimately
share a point (a bus stop inside a railway station, shops in the same mall, or
the deliberate co-located clusters below). Rejecting them would have been a bug,
not a feature — and it would have broken the Quad Tree/R-Tree duplicate
handling that Phase 1 tested deliberately.

* curated file: **0 duplicate groups / 0 POIs** (by design, see §3.1);
* demo file: **10 duplicate groups / 40 POIs** — the builder injects 10
  deliberately co-located clusters of 3 synthetic POIs sharing one exact
  coordinate; in each case the cluster sits on a locality centroid that also
  holds a curated POI, giving groups of 4.

---

## 6. Determinism

Same JSON → same POI ordering → same projected coordinates, always.

* The curated table is literal data in `chennai_seed.py`.
* Synthetic points use `random.Random(SEED)` with a fixed default seed
  `20260911`; localities and categories are iterated in sorted order; no
  `set`/`dict` iteration over unordered data.
* No timestamps or UUIDs are written into the datasets.
* `records_to_pois()` preserves **file order**; projection happens in
  `POI.__post_init__`, so `x`/`y` are a pure function of (lat, lon).
* Verified by tests: rebuilding twice produces byte-identical files
  (md5 `22d9b22eafc64d78dc7a323e04507630` curated,
  `c6f3c0fedf7b2721328050daa9bd378a` demo), and loading twice yields identical
  id order and identical `(x, y)`.

`--seed` is exposed so a reviewer can prove the generator is seeded rather than
lucky: different seeds give different generated records, identical curated ones.

---

## 7. Ingestion pipeline

```
JSON file
   └─ load_json_document()        # metadata + records, file order preserved
        └─ validate_records()     # errors / warnings / duplicate counts
             └─ records_to_pois() # dict -> POI dataclass (x, y auto-projected)
                  └─ SpatialQueryEngine(...)   # builds Quad Tree + R-Tree
                                               # + linear scan + 1-D baseline
```

```python
from giscore.data.ingestion import load_chennai_dataset, build_engine

dataset = load_chennai_dataset("giscore/data/chennai_pois_demo.json")  # strict=True
engine  = build_engine(dataset)                                        # frozen engine
engine.nearest_neighbor(13.0827, 80.2707, 5, category="hospital", index="rtree")
engine.range_query(12.97, 80.23, 13.03, 80.28, index="quadtree")
engine.route_filter([{"lat": 13.0067, "lon": 80.2206}, ...], buffer_km=1.5)
```

Convenience wrappers: `build_demo_engine()`, `build_curated_engine()`, and a CLI:

```bash
python -m giscore.data.ingestion --build-engine
python -m giscore.data.build_chennai_dataset                       # regenerate both files
python -m giscore.data.build_chennai_dataset --demo-size 5000 --seed 20260911
python -m giscore.data.validation giscore/data/chennai_pois.json
```

`load_chennai_dataset(..., strict=True)` raises `POIValidationError` on any
error, so a malformed file can never silently reach the index.

---

## 8. Regenerating / expanding the synthetic set

The demo expansion is a **separate, clearly identified mechanism** that does not
touch the benchmark generators:

```bash
# rebuild the shipped files exactly (byte-identical)
python -m giscore.data.build_chennai_dataset

# expand the demo layer to 5 000 points, same seed
python -m giscore.data.build_chennai_dataset --demo-size 5000 --seed 20260911 \
        --demo-out giscore/data/chennai_pois_demo_5000.json
```

* Curated records are always emitted first and unchanged.
* `--seed` changes only the generated half.
* The benchmark datasets and methodology in `giscore/benchmarks/` are untouched:
  this generator is for the Chennai demo, and the measured tables in
  `docs/BENCHMARK_RESULTS.md` remain valid.

---

## 9. Test coverage (80 tests, `giscore/tests/test_chennai_dataset.py`)

| Area | What is asserted |
| --- | --- |
| Schema validation | every required field; missing field = error; unexpected key = warning |
| Category validation | all 10 taxonomy keys accepted; unknown key rejected; no hard-coded strings |
| Provenance | `source`/`source_type` present on every record; unknown `source_type` normalised to `generated`; curated/generated counts |
| Determinism | rebuild → byte-identical files; reload → identical order and `(x, y)`; different seeds change only generated records |
| Coordinate conversion | `project`/`unproject` round-trip < 1e-9; planar vs geodesic kNN ordering identical; sanity distances (airport↔Central 13–22 km, Tambaram↔Central 22–33 km, Ennore↔Central 15–28 km) |
| Dataset size | 186 curated; 2 000 demo; 67 localities; per-category/per-region counts |
| Chennai bounds | every POI inside `CHENNAI_BOUNDS`; out-of-bounds record rejected |
| Duplicate coordinates | allowed and counted; curated has **0** accidental duplicates; demo has the deliberate clusters; duplicates are all stored in and returned by both trees; kNN can return an entire duplicate group |
| Quad Tree construction | builds from curated and demo data; `check_quadtree_invariants` passes; size == dataset size |
| R-Tree construction | builds from curated and demo data; `check_rtree_invariants` passes; size == dataset size; **M = 8 unchanged** |
| Brute-force agreement | k=5 nearest hospital from Chennai Central, category kNN from Velachery (hospital/school/ev_station/pharmacy), Adyar range query, route filter along GST Road — all four indexes match brute force; `random_verification(trials=12, seed=99)` all-pass; point location; dynamic insert |

Dataset test suite: **80 passed**.

---

## 10. Known findings / limitations

1. **`route_filter` has no tie-break.** The frozen `route_filter.py` sorts
   candidates by distance only, unlike kNN which sorts by
   `(distance, poi_id)`. On a corridor that passes exactly through curated
   locality anchors, several POIs sit at distance 0.0 and their relative order
   depends on traversal order. The result **set** is identical to brute force
   (asserted by test, with an explanatory docstring); the order is not.
   Reported, not patched — the core is frozen. If deterministic route ordering
   is required later, the fix belongs to `route_filter.py` with the
   `(distance, poi_id)` convention already used by kNN.
2. **Coordinates are approximations.** Curated points are locality-level
   (±0.3–1.0 km). Do not use this dataset for routing, emergency dispatch or
   anything requiring survey accuracy.
3. **EV charging entries are the weakest curated data** and carry disclaimers.
4. **Not exhaustive.** 186 curated POIs across 56 localities is a teaching
   sample of a city of ~11 million people, not an inventory.
5. **Generated points are not real places** and must be labelled as such in any
   UI.
6. No data was scraped from any mapping service, and no external spatial library
   (`rtree`, Shapely, GeoPandas, PostGIS) was added to `giscore`.

---

## 11. API integration

Ready. A Django view can obtain a fully validated, indexed engine with two calls:

```python
from giscore.data.ingestion import build_demo_engine  # or build_curated_engine()
engine = build_demo_engine()
```

From there `nearest_neighbor(...)`, `range_query(...)`, `route_filter(...)`,
`point_location(...)` and `dynamic_insert(...)` are available with no further
data plumbing, and `dataset.summary()` is JSON-serialisable for an API status
endpoint.
