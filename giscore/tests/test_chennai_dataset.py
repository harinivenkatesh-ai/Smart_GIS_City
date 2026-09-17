"""
test_chennai_dataset.py -- tests for the Chennai POI data layer (Phase 2).

Covers the schema, the category taxonomy, provenance, deterministic loading,
coordinate projection, geographic bounds, duplicate-coordinate handling, and
the integration path

        JSON -> validation -> POI -> projection -> QuadTree / RTree -> queries

It also proves the frozen DSA core still agrees with brute force when fed the
real Chennai dataset.

Run:  python -m pytest giscore/tests/test_chennai_dataset.py -v
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from ..data.chennai_seed import CURATED_POIS, LOCALITIES
from ..data.ingestion import (CURATED_DATASET_PATH, DEMO_DATASET_PATH, build_engine,
                              load_chennai_dataset, load_json_document,
                              records_to_pois)
from ..data.poi_model import (CATEGORIES, CATEGORY_KEYS, CHENNAI_BOUNDS, POI,
                              SOURCE_TYPES, category_label)
from ..data.validation import (POIValidationError, validate_file, validate_record,
                               validate_records)
from ..queries.baseline import brute_force_knn, brute_force_range
from ..queries.knn import knn_is_valid
from ..queries.route_filter import route_filter_brute_force
from ..structures.geometry import project, unproject
from .helpers import check_quadtree_invariants, check_rtree_invariants

REQUIRED_TAXONOMY = [
    "hospital", "school", "police_station", "bus_stop", "park",
    "ev_station", "pharmacy", "supermarket", "restaurant", "public_utility",
]


# ======================================================================
# fixtures
# ======================================================================

@pytest.fixture(scope="module")
def curated_dataset():
    return load_chennai_dataset(CURATED_DATASET_PATH)


@pytest.fixture(scope="module")
def demo_dataset():
    return load_chennai_dataset(DEMO_DATASET_PATH)


@pytest.fixture(scope="module")
def demo_engine(demo_dataset):
    return build_engine(demo_dataset)


@pytest.fixture(scope="module")
def curated_engine(curated_dataset):
    return build_engine(curated_dataset)


def valid_record(**overrides) -> dict:
    record = {
        "id": "TST001",
        "name": "Test POI",
        "category": "hospital",
        "latitude": 13.05,
        "longitude": 80.24,
        "locality": "T. Nagar",
        "address": "test address",
        "source": "unit_test",
        "source_type": "curated",
    }
    record.update(overrides)
    return record


# ======================================================================
# 1. schema validation
# ======================================================================

def test_valid_record_has_no_problems():
    assert validate_record(valid_record(), 0) == []


@pytest.mark.parametrize("missing", ["id", "name", "category", "latitude", "longitude"])
def test_missing_required_field_is_an_error(missing):
    record = valid_record()
    del record[missing]
    problems = validate_record(record, 0)
    assert any(level == "error" and missing in message for level, message in problems)


def test_duplicate_ids_are_rejected():
    report = validate_records([valid_record(id="SAME"), valid_record(id="SAME")])
    assert not report.ok
    assert any("duplicate POI id" in message for message in report.errors)


def test_duplicate_coordinates_are_allowed_and_counted():
    report = validate_records([
        valid_record(id="A1"), valid_record(id="A2"), valid_record(id="A3"),
    ])
    assert report.ok, report.errors
    assert report.duplicate_coordinate_groups == 1
    assert report.duplicate_coordinate_pois == 3


@pytest.mark.parametrize("latitude", ["13.05", None, float("nan"), float("inf"), 91.0, -91.0])
def test_malformed_latitude_is_an_error(latitude):
    problems = validate_record(valid_record(latitude=latitude), 0)
    assert any(level == "error" and "latitude" in message for level, message in problems)


@pytest.mark.parametrize("longitude", ["80.2", None, float("nan"), 181.0, -181.0])
def test_malformed_longitude_is_an_error(longitude):
    problems = validate_record(valid_record(longitude=longitude), 0)
    assert any(level == "error" and "longitude" in message for level, message in problems)


def test_coordinate_outside_chennai_is_a_warning_not_an_error():
    problems = validate_record(valid_record(latitude=28.6, longitude=77.2), 0)
    assert not any(level == "error" for level, _ in problems)
    assert any(level == "warning" and "Chennai bounds" in message
               for level, message in problems)


def test_unknown_field_is_a_warning():
    problems = validate_record(valid_record(unexpected_key=1), 0)
    assert any(level == "warning" and "unexpected field" in message
               for level, message in problems)


def test_strict_loader_raises_on_bad_dataset(tmp_path):
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"pois": [valid_record(id="X"), valid_record(id="X")]}),
                   encoding="utf-8")
    with pytest.raises(POIValidationError):
        load_chennai_dataset(bad)


def test_non_strict_loader_reports_but_loads(tmp_path):
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"pois": [valid_record(id="X"), valid_record(id="X")]}),
                   encoding="utf-8")
    dataset = load_chennai_dataset(bad, strict=False)
    assert len(dataset) == 2
    assert not dataset.report.ok


def test_both_shipped_datasets_validate_cleanly():
    for path in (CURATED_DATASET_PATH, DEMO_DATASET_PATH):
        report = validate_file(path)
        assert report.ok, f"{path.name}: {report.errors[:5]}"
        assert report.warnings == [], f"{path.name}: {report.warnings[:5]}"


# ======================================================================
# 2. category validation / centralisation
# ======================================================================

def test_taxonomy_contains_the_required_categories():
    assert set(REQUIRED_TAXONOMY).issubset(set(CATEGORY_KEYS))


def test_every_category_has_a_label_and_colour():
    for key in CATEGORY_KEYS:
        assert CATEGORIES[key]["label"]
        assert CATEGORIES[key]["color"].startswith("#")
        assert category_label(key)


@pytest.mark.parametrize("category", REQUIRED_TAXONOMY)
def test_each_category_is_valid(category):
    assert validate_record(valid_record(category=category), 0) == []


def test_unknown_category_is_rejected():
    problems = validate_record(valid_record(category="spaceship_repair"), 0)
    assert any(level == "error" and "unknown category" in message
               for level, message in problems)


def test_every_dataset_poi_uses_a_known_category(demo_dataset, curated_dataset):
    for dataset in (demo_dataset, curated_dataset):
        for poi in dataset.pois:
            assert poi.category in CATEGORIES, f"{poi.poi_id}: {poi.category}"


def test_every_category_is_present_in_the_demo_dataset(demo_dataset):
    counts = demo_dataset.count_by_category()
    for category in REQUIRED_TAXONOMY:
        assert counts.get(category, 0) >= 8, f"category {category} has too few POIs"


# ======================================================================
# 3. provenance
# ======================================================================

def test_source_type_vocabulary():
    assert set(SOURCE_TYPES) == {"curated", "generated"}


def test_unknown_source_type_is_an_error():
    problems = validate_record(valid_record(source_type="telepathy"), 0)
    assert any(level == "error" and "source_type" in message for level, message in problems)


def test_missing_source_is_an_error():
    record = valid_record()
    del record["source"]
    problems = validate_record(record, 0)
    assert any(level == "error" and "source" in message for level, message in problems)


def test_every_poi_declares_its_provenance(demo_dataset, curated_dataset):
    for dataset in (demo_dataset, curated_dataset):
        for poi in dataset.pois:
            assert poi.source_type in SOURCE_TYPES
            assert poi.source, f"{poi.poi_id} has no source string"


def test_curated_only_dataset_is_entirely_curated(curated_dataset):
    assert len(curated_dataset.generated) == 0
    assert len(curated_dataset.curated) == len(curated_dataset)


def test_generated_pois_are_labelled_as_demo_data(demo_dataset):
    for poi in demo_dataset.generated:
        assert "(demo" in poi.name or "demo" in poi.name.lower()
        assert "not a real facility" in poi.address.lower()


def test_provenance_counts_match_the_metadata(demo_dataset, curated_dataset):
    for dataset in (demo_dataset, curated_dataset):
        assert dataset.metadata["curated_count"] == len(dataset.curated)
        assert dataset.metadata["generated_count"] == len(dataset.generated)


# ======================================================================
# 4. determinism
# ======================================================================

def test_loading_twice_is_identical():
    first = load_chennai_dataset(DEMO_DATASET_PATH)
    second = load_chennai_dataset(DEMO_DATASET_PATH)
    assert [poi.poi_id for poi in first.pois] == [poi.poi_id for poi in second.pois]
    assert [(poi.x, poi.y) for poi in first.pois] == [(poi.x, poi.y) for poi in second.pois]


def test_loading_preserves_file_order():
    metadata, records = load_json_document(DEMO_DATASET_PATH)
    dataset = load_chennai_dataset(DEMO_DATASET_PATH)
    assert [poi.poi_id for poi in dataset.pois] == [record["id"] for record in records]


def test_regeneration_is_byte_identical(tmp_path):
    from ..data.build_chennai_dataset import build

    first = tmp_path / "a"
    second = tmp_path / "b"
    build(demo_size=400, seed=12345,
          curated_path=first / "curated.json", demo_path=first / "demo.json")
    build(demo_size=400, seed=12345,
          curated_path=second / "curated.json", demo_path=second / "demo.json")
    assert (first / "curated.json").read_bytes() == (second / "curated.json").read_bytes()
    assert (first / "demo.json").read_bytes() == (second / "demo.json").read_bytes()


def test_different_seeds_produce_different_datasets(tmp_path):
    from ..data.build_chennai_dataset import build

    first = tmp_path / "a"
    second = tmp_path / "b"
    build(demo_size=400, seed=1, curated_path=first / "c.json", demo_path=first / "d.json")
    build(demo_size=400, seed=2, curated_path=second / "c.json", demo_path=second / "d.json")
    # the generated points must move when the seed changes ...
    assert (first / "d.json").read_bytes() != (second / "d.json").read_bytes()
    # ... while the CURATED records stay identical (only the metadata's seed
    # field differs, because the file documents which run produced it).
    first_meta, first_records = load_json_document(first / "c.json")
    second_meta, second_records = load_json_document(second / "c.json")
    assert first_records == second_records
    assert first_meta["seed"] == 1 and second_meta["seed"] == 2


def test_projection_is_deterministic():
    pois = records_to_pois([valid_record(), valid_record(id="TST002")])
    again = records_to_pois([valid_record(), valid_record(id="TST002")])
    assert [poi.x for poi in pois] == [poi.x for poi in again]
    assert [poi.y for poi in pois] == [poi.y for poi in again]


# ======================================================================
# 5. coordinate conversion
# ======================================================================

def test_projection_round_trip_for_every_poi(demo_dataset):
    for poi in demo_dataset.pois:
        latitude, longitude = unproject(poi.x, poi.y)
        assert latitude == pytest.approx(poi.latitude, abs=1e-9)
        assert longitude == pytest.approx(poi.longitude, abs=1e-9)


def test_known_chennai_distances_are_sane(curated_dataset):
    """Sanity checks in kilometres between well-known places."""
    def find(name_fragment: str) -> POI:
        for poi in curated_dataset.pois:
            if name_fragment.lower() in poi.name.lower():
                return poi
        raise AssertionError(f"not found: {name_fragment}")

    central = find("Chennai Central Railway")
    airport = find("Chennai International Airport")
    tambaram = find("Tambaram Bus Terminus")
    ennore = find("Ennore Police Station")

    # Great-circle reference distances via the haversine helper on the POIs.
    assert 13.0 <= airport.haversine_to(central.latitude, central.longitude) <= 22.0
    assert 22.0 <= tambaram.haversine_to(central.latitude, central.longitude) <= 33.0
    assert 15.0 <= ennore.haversine_to(central.latitude, central.longitude) <= 28.0


def test_planar_and_geodesic_order_agree_on_chennai_data(demo_dataset):
    """kNN on the real dataset must rank the same way haversine does."""
    latitude, longitude = 13.0827, 80.2707          # Chennai city centre
    x, y = project(latitude, longitude)
    planar = [poi.poi_id for poi, _ in brute_force_knn(demo_dataset.pois, x, y, 10)]
    geodesic = [poi.poi_id for poi in sorted(
        demo_dataset.pois, key=lambda poi: poi.haversine_to(latitude, longitude))[:10]]
    assert planar == geodesic


# ======================================================================
# 6. dataset size and coverage
# ======================================================================

def test_curated_dataset_has_a_useful_size(curated_dataset):
    assert len(curated_dataset) >= 150


def test_demo_dataset_size(demo_dataset):
    assert len(demo_dataset) >= 2000
    assert len(demo_dataset) == len(demo_dataset.curated) + len(demo_dataset.generated)


def test_coverage_spans_many_localities_and_regions(demo_dataset):
    assert len(demo_dataset.localities()) >= 40
    regions = demo_dataset.count_by_region()
    for region in ("Central", "North", "South", "West", "IT Corridor"):
        assert regions.get(region, 0) >= 50, f"region {region} is under-covered"


def test_every_curated_locality_is_a_known_locality():
    for _, _, locality_key, _, _, _ in CURATED_POIS:
        assert locality_key in LOCALITIES, f"unknown locality key {locality_key}"


# ======================================================================
# 7. geographic bounds
# ======================================================================

def test_all_pois_inside_chennai_bounds(demo_dataset, curated_dataset):
    for dataset in (demo_dataset, curated_dataset):
        for poi in dataset.pois:
            assert CHENNAI_BOUNDS["min_latitude"] <= poi.latitude <= CHENNAI_BOUNDS["max_latitude"]
            assert CHENNAI_BOUNDS["min_longitude"] <= poi.longitude <= CHENNAI_BOUNDS["max_longitude"]


def test_dataset_is_not_concentrated_in_one_spot(demo_dataset):
    bounds = demo_dataset.bounds()
    assert bounds["max_latitude"] - bounds["min_latitude"] > 0.25   # ~28 km north-south
    assert bounds["max_longitude"] - bounds["min_longitude"] > 0.20  # ~21 km east-west
    assert bounds["max_y_km"] - bounds["min_y_km"] > 25.0


# ======================================================================
# 8. duplicate coordinates
# ======================================================================

def test_dataset_contains_duplicate_coordinates(demo_dataset):
    assert demo_dataset.report.duplicate_coordinate_groups > 0
    assert demo_dataset.report.duplicate_coordinate_pois > 1


def test_curated_dataset_has_no_duplicate_coordinates(curated_dataset):
    """The hand-written records must not collide by accident.

    Several curated entries share a locality (a police station and a bus
    terminus in T. Nagar, for example), so while authoring the seed file the
    later ones were shifted 50-150 m off the exact locality centroid.  The
    duplicate coordinates we *want* to test with are injected deliberately by
    the demo expansion instead.
    """
    assert curated_dataset.report.duplicate_coordinate_groups == 0
    assert curated_dataset.report.duplicate_coordinate_pois == 0


def test_duplicates_are_all_stored_in_both_trees(demo_engine, demo_dataset):
    assert demo_engine.quadtree.size == len(demo_dataset)
    assert demo_engine.rtree.size == len(demo_dataset)
    # Pick one duplicated coordinate and make sure every POI there is returned.
    counts: dict[tuple[float, float], int] = {}
    for poi in demo_dataset.pois:
        counts[(poi.x, poi.y)] = counts.get((poi.x, poi.y), 0) + 1
    x, y = max(counts, key=counts.get)
    expected = counts[(x, y)]
    assert len(demo_engine.quadtree.search(x, y)) >= expected
    found = demo_engine.rtree.range_query(x, y, x, y)
    assert len(found) >= expected


def test_knn_can_return_an_entire_duplicate_group(demo_engine, demo_dataset):
    counts: dict[tuple[float, float], int] = {}
    for poi in demo_dataset.pois:
        counts[(poi.x, poi.y)] = counts.get((poi.x, poi.y), 0) + 1
    x, y = max(counts, key=counts.get)
    size = counts[(x, y)]
    quad = demo_engine.quadtree.knn(x, y, size)
    assert len(quad) == size
    assert all(abs(distance) < 1e-9 for _, distance in quad)


# ======================================================================
# 9/10. tree construction
# ======================================================================

def test_quadtree_and_rtree_build_from_curated_data(curated_dataset):
    engine = build_engine(curated_dataset)
    check_quadtree_invariants(engine.quadtree, expected_size=len(curated_dataset))
    check_rtree_invariants(engine.rtree, expected_size=len(curated_dataset))
    assert engine.stats()["total_pois"] == len(curated_dataset)


def test_quadtree_and_rtree_build_from_demo_data(demo_engine, demo_dataset):
    check_quadtree_invariants(demo_engine.quadtree, expected_size=len(demo_dataset))
    check_rtree_invariants(demo_engine.rtree, expected_size=len(demo_dataset))
    assert demo_engine.quadtree.height() <= demo_engine.quadtree.max_depth + 1
    assert demo_engine.rtree.height() >= 2


def test_engine_keeps_all_four_indexes_in_sync(demo_engine, demo_dataset):
    stats = demo_engine.stats()
    assert stats["total_pois"] == len(demo_dataset)
    for key in ("quadtree", "rtree", "linear", "oned"):
        assert stats[key]["size"] == len(demo_dataset)


# ======================================================================
# 11. brute-force agreement after ingestion
# ======================================================================

def test_nearest_hospitals_match_brute_force(demo_engine, demo_dataset):
    latitude, longitude = 13.0827, 80.2707        # Chennai Central
    x, y = project(latitude, longitude)
    accept = lambda poi: poi.category == "hospital"
    truth = [poi.poi_id for poi, _ in
             brute_force_knn(demo_dataset.pois, x, y, 5, accept)]
    for index in ("quadtree", "rtree", "linear", "oned"):
        result = demo_engine.nearest_neighbor(latitude, longitude, 5,
                                              category="hospital", index=index)
        assert [item["id"] for item in result.items] == truth, f"{index} disagrees"


@pytest.mark.parametrize("category", ["hospital", "school", "ev_station", "pharmacy"])
def test_nearest_for_several_categories(demo_engine, demo_dataset, category):
    latitude, longitude = 12.9815, 80.2180        # Velachery
    x, y = project(latitude, longitude)
    accept = lambda poi, c=category: poi.category == c
    truth = [poi.poi_id for poi, _ in brute_force_knn(demo_dataset.pois, x, y, 7, accept)]
    for index in ("quadtree", "rtree"):
        result = demo_engine.nearest_neighbor(latitude, longitude, 7,
                                              category=category, index=index)
        assert [item["id"] for item in result.items] == truth, f"{index}/{category}"


def test_range_query_over_adyar_matches_brute_force(demo_engine, demo_dataset):
    min_lat, min_lon, max_lat, max_lon = 12.97, 80.23, 13.03, 80.28
    x1, y1 = project(min_lat, min_lon)
    x2, y2 = project(max_lat, max_lon)
    truth = {poi.poi_id for poi in
             brute_force_range(demo_dataset.pois, min(x1, x2), min(y1, y2),
                               max(x1, x2), max(y1, y2))}
    for index in ("quadtree", "rtree", "linear", "oned"):
        result = demo_engine.range_query(min_lat, min_lon, max_lat, max_lon, index=index)
        assert {item["id"] for item in result.items} == truth, f"{index} disagrees"
    assert len(truth) > 0


def test_route_filter_along_gst_road_matches_brute_force(demo_engine, demo_dataset):
    """Result SET must match brute force.

    NOTE (documented finding, not a bug we are allowed to fix here): this
    corridor passes exactly through several curated locality anchors, so many
    POIs end up at distance 0.0 -- a tie.  The frozen `route_filter.py` sorts by
    distance only, so the ORDER among tied POIs depends on the order the
    candidates arrived in (dataset order for brute force, tree order for the
    index).  The set is identical, which is what correctness requires.
    `test_route_filter_order_matches_brute_force_without_ties` below checks the
    order on a corridor that has no ties.
    """
    route = [
        {"lat": 13.0067, "lon": 80.2206},     # Guindy
        {"lat": 12.9675, "lon": 80.1490},     # Pallavaram
        {"lat": 12.9249, "lon": 80.1000},     # Tambaram
    ]
    planar = [project(point["lat"], point["lon"]) for point in route]
    truth = [poi.poi_id for poi in route_filter_brute_force(demo_dataset.pois, planar, 1.5)]
    for index in ("quadtree", "rtree", "linear", "oned"):
        result = demo_engine.route_filter(route, buffer_km=1.5, index=index)
        assert {item["id"] for item in result.items} == set(truth), f"{index} disagrees"
        assert len(result.items) == len(truth), f"{index} returned a different count"
    assert len(truth) > 0


def test_route_filter_order_matches_brute_force_without_ties(
        curated_engine, curated_dataset):
    """On a corridor with no equal distances the ordered result must match exactly.

    This runs on the CURATED dataset on purpose: it contains no duplicate
    coordinates (checked by `test_curated_dataset_has_no_duplicate_coordinates`),
    so every distance to this corridor is distinct and the ordering is fully
    determined.  The frozen `route_filter` sorts by distance alone, so the
    order is only well defined when there are no ties.
    """
    route = [
        {"lat": 13.0521, "lon": 80.1937},
        {"lat": 12.9913, "lon": 80.2511},
        {"lat": 12.9384, "lon": 80.1823},
    ]
    planar = [project(point["lat"], point["lon"]) for point in route]
    truth = [poi.poi_id for poi in
             route_filter_brute_force(curated_dataset.pois, planar, 1.2)]
    assert len(truth) > 5

    for index in ("quadtree", "rtree"):
        result = curated_engine.route_filter(route, buffer_km=1.2, index=index)
        returned = [item["distance_km"] for item in result.items]
        ties = len(returned) - len(set(returned))
        assert ties == 0, f"this corridor unexpectedly produced {ties} tie(s)"
        assert [item["id"] for item in result.items] == truth, f"{index} disagrees"


def test_engine_self_verification_on_chennai_data(demo_engine):
    report = demo_engine.random_verification(trials=12, seed=99)
    assert report["all_pass"] is True, report["failures"]


def test_point_location_on_chennai_data(demo_engine, demo_dataset):
    target = demo_dataset.curated[0]
    result = demo_engine.point_location(target.latitude, target.longitude,
                                        radius_km=0.5, index="quadtree")
    assert target.poi_id in {item["id"] for item in result.items}


def test_dynamic_insert_into_the_chennai_engine(demo_engine):
    before = demo_engine.stats()["total_pois"]
    new_poi = POI(poi_id="NEWTEST001", name="New EV Charging Station (test)",
                  category="ev_station", latitude=13.0100, longitude=80.2400,
                  locality="Test Area", source="unit_test", source_type="generated")
    outcome = demo_engine.dynamic_insert(new_poi)
    assert outcome["inserted"] is True
    assert demo_engine.stats()["total_pois"] == before + 1
    nearest = demo_engine.nearest_neighbor(13.0101, 80.2401, 1,
                                           category="ev_station", index="quadtree")
    assert nearest.items[0]["id"] == "NEWTEST001"


# ======================================================================
# 12. dataset summary / metadata
# ======================================================================

def test_summary_is_complete(demo_dataset):
    summary = demo_dataset.summary()
    for key in ("total", "curated", "generated", "by_category", "by_source_type",
                "by_region", "localities", "bounds", "validation", "projection_origin"):
        assert key in summary
    assert summary["validation"]["ok"] is True
    assert summary["projection_origin"]["latitude"] == pytest.approx(13.0827)


def test_metadata_records_the_seed(demo_dataset):
    assert "seed" in demo_dataset.metadata
    assert demo_dataset.metadata["seed"] == 20260911
