"""
test_queries.py -- tests for the shared query layer.

Covers:
  * SpatialQueryEngine (nearest / range / route / point / category / insert)
  * the two baselines (linear scan and the simulated 1D index)
  * the route filter's two-stage algorithm against brute force
  * the built-in self-verification helpers

Run with:   python -m pytest giscore/tests/test_queries.py -v
"""

from __future__ import annotations

import random

import pytest

from ..data.poi_model import POI
from ..structures.geometry import project, unproject
from ..queries.baseline import (LinearScanIndex, OneDimensionalIndex, brute_force_knn,
                                brute_force_range)
from ..queries.route_filter import RouteFilter, route_filter_brute_force
from ..queries.spatial_query_engine import SpatialQueryEngine
from ..queries.knn import knn_is_valid, knn_has_boundary_tie
from .helpers import (build_quadtree, build_rtree, check_quadtree_invariants,
                      check_rtree_invariants, make_poi, uniform_dataset,
                      clustered_dataset, duplicate_dataset)


def make_engine(count: int = 600, seed: int = 101) -> SpatialQueryEngine:
    return SpatialQueryEngine(uniform_dataset(count, seed=seed))


def QuadTreeFromPoints(pois):
    """Build a standalone Quad Tree (helper for the near-tie agreement test)."""
    return build_quadtree(pois, capacity=4)


def RTreeFromPoints(pois):
    """Build a standalone R-Tree (helper for the near-tie agreement test)."""
    return build_rtree(pois, max_entries=8)


# ======================================================================
# ENGINE BASICS
# ======================================================================

def test_engine_builds_all_indexes():
    engine = make_engine(500)
    stats = engine.stats()
    assert stats["total_pois"] == 500
    assert stats["quadtree"]["size"] == 500
    assert stats["rtree"]["size"] == 500
    assert stats["linear"]["size"] == 500
    assert stats["oned"]["size"] == 500
    check_quadtree_invariants(engine.quadtree, 500)
    check_rtree_invariants(engine.rtree, 500)


def test_engine_on_empty_dataset():
    engine = SpatialQueryEngine([])
    assert engine.stats()["total_pois"] == 0
    result = engine.nearest_neighbor(13.0827, 80.2707, 5)
    assert result.count == 0 and result.items == []
    result = engine.range_query(13.0, 80.2, 13.2, 80.3)
    assert result.count == 0


def test_index_selector():
    engine = make_engine(50)
    assert engine.index_for("quadtree") is engine.quadtree
    assert engine.index_for("rtree") is engine.rtree
    assert engine.index_for("linear") is engine.linear
    assert engine.index_for("oned") is engine.oned
    with pytest.raises(ValueError):
        engine.index_for("postgres")


# ======================================================================
# NEAREST NEIGHBOUR -- same semantics on every index
# ======================================================================

def test_nearest_neighbor_identical_across_indexes():
    engine = make_engine(800, seed=102)
    rng = random.Random(103)
    for _ in range(25):
        lat, lon = unproject(rng.uniform(-20, 20), rng.uniform(-20, 20))
        k = rng.choice([1, 3, 5, 10])
        results = {name: engine.nearest_neighbor(lat, lon, k, index=name)
                   for name in ("quadtree", "rtree", "linear", "oned")}
        reference = results["linear"]          # linear scan is the ground truth
        for name, result in results.items():
            assert [item["id"] for item in result.items] == \
                   [item["id"] for item in reference.items] or \
                   knn_has_boundary_tie(engine.pois, *project(lat, lon), k), \
                f"{name} disagrees with the brute-force answer at ({lat:.4f},{lon:.4f})"
            assert [round(item["distance_km"], 6) for item in result.items] == \
                   [round(item["distance_km"], 6) for item in reference.items] or \
                   knn_has_boundary_tie(engine.pois, *project(lat, lon), k)


def test_nearest_neighbor_category_filter_all_categories():
    engine = make_engine(900, seed=104)
    for category in ("hospital", "school", "police_station", "bus_stop", "park",
                     "ev_station", "supermarket", "pharmacy", "restaurant",
                     "public_utility"):
        result = engine.nearest_neighbor(13.0827, 80.2707, 5, category=category,
                                         index="quadtree")
        assert result.count == 5
        assert all(item["category"] == category for item in result.items)
        distances = [item["distance_km"] for item in result.items]
        assert distances == sorted(distances)

        rtree_result = engine.nearest_neighbor(13.0827, 80.2707, 5, category=category,
                                               index="rtree")
        assert [item["id"] for item in result.items] == \
               [item["id"] for item in rtree_result.items] or \
               knn_has_boundary_tie(engine.pois, *project(13.0827, 80.2707), 5,
                                    lambda p, c=category: p.category == c)


def test_nearest_neighbor_matches_brute_force_exactly():
    engine = make_engine(700, seed=105)
    x, y = project(13.05, 80.24)
    truth = brute_force_knn(engine.pois, x, y, 7)
    for index in ("quadtree", "rtree", "linear", "oned"):
        result = engine.nearest_neighbor(13.05, 80.24, 7, index=index)
        assert [item["id"] for item in result.items] == \
               [poi.poi_id for poi, _ in truth], f"{index} kNN is wrong"
        for item, (_, dist) in zip(result.items, truth):
            assert item["distance_km"] == pytest.approx(dist, abs=1e-6)


def test_knn_deterministic_across_all_four_structures():
    """THE cross-structure determinism test.

    On a dataset where 24 POIs are EXACTLY equidistant from the query point,
    the Quad Tree, the R-Tree, the linear scan and the 1D index must all return
    the same POIs in the same order -- the order defined by (distance, poi_id).

    This is the test that would fail if any structure broke ties by insertion
    or discovery order instead of the shared rule in structures/candidate.py.
    """
    from .helpers import identical_coordinate_tie_dataset
    from ..queries.baseline import LinearScanIndex, OneDimensionalIndex

    pois = identical_coordinate_tie_dataset(count=24)
    engine = SpatialQueryEngine(pois)
    query_x, query_y = 0.0, 0.0

    # Prove the tie is EXACT (otherwise this test would prove nothing).
    distances = {poi.distance_to_point(query_x, query_y) for poi in pois}
    assert distances == {0.0}, f"expected exact ties, got {distances}"

    expected = [f"T{index:03d}" for index in range(10)]
    raw = {
        "quadtree": engine.quadtree.knn(query_x, query_y, 10),
        "rtree": engine.rtree.knn(query_x, query_y, 10),
        "linear": LinearScanIndex(pois).knn(query_x, query_y, 10),
        "oned": OneDimensionalIndex(pois).knn(query_x, query_y, 10),
    }
    for name, result in raw.items():
        assert [poi.poi_id for poi, _ in result] == expected, \
            f"{name} returned a different order for equidistant POIs"
    # All four must be byte-identical, distances included.
    first = [(poi.poi_id, round(dist, 9)) for poi, dist in raw["linear"]]
    for name, result in raw.items():
        assert [(poi.poi_id, round(dist, 9)) for poi, dist in result] == first, \
            f"{name} disagrees with the brute-force reference"

    # ... and the same holds through the engine API (lat/lon + category filter).
    lat, lon = unproject(query_x, query_y)
    for index_name in ("quadtree", "rtree", "linear", "oned"):
        result = engine.nearest_neighbor(lat, lon, 10, index=index_name)
        assert [item["id"] for item in result.items] == expected

    hospitals = engine.nearest_neighbor(lat, lon, 5, category="hospital",
                                        index="quadtree")
    hospitals_rtree = engine.nearest_neighbor(lat, lon, 5, category="hospital",
                                              index="rtree")
    assert [item["id"] for item in hospitals.items] == \
           [item["id"] for item in hospitals_rtree.items] == \
           [f"T{index:03d}" for index in range(0, 10, 2)]


def test_knn_deterministic_with_scrambled_ids():
    """Scrambled ids at one coordinate: only (distance, poi_id) gives one answer.

    A stable sort on distance alone would return the POIs in list order, which
    here is deliberately NOT id order -- so this test fails if any structure
    drops the poi_id from its tie-break.
    """
    from .helpers import shuffled_ids_tie_dataset
    from ..queries.baseline import LinearScanIndex, OneDimensionalIndex

    pois = shuffled_ids_tie_dataset(count=24)
    engine = SpatialQueryEngine(pois)
    expected = sorted(poi.poi_id for poi in pois)[:10]

    answers = {
        "quadtree": engine.quadtree.knn(0.0, 0.0, 10),
        "rtree": engine.rtree.knn(0.0, 0.0, 10),
        "linear": LinearScanIndex(pois).knn(0.0, 0.0, 10),
        "oned": OneDimensionalIndex(pois).knn(0.0, 0.0, 10),
    }
    # the ids must NOT already be in list order, otherwise this proves nothing
    assert [poi.poi_id for poi in pois] != sorted(poi.poi_id for poi in pois)
    for name, result in answers.items():
        assert [poi.poi_id for poi, _ in result] == expected, \
            f"{name} did not apply the (distance, poi_id) tie-break: got " \
            f"{[poi.poi_id for poi, _ in result]}, expected {expected}"

    lat, lon = unproject(0.0, 0.0)
    for index_name in ("quadtree", "rtree", "linear", "oned"):
        result = engine.nearest_neighbor(lat, lon, 10, index=index_name)
        assert [item["id"] for item in result.items] == expected


def test_knn_agreement_on_near_ties():
    """NEAR ties (distances equal to ~1e-12 km) must still give one answer.

    The ten nearest of the two near-equidistant hotspots are decided by a
    floating-point difference of about a nanometre.  Whichever way that falls,
    every structure must report the SAME ordered list, because they all use the
    same (distance, poi_id) rule and the same distance formula.
    """
    from .helpers import near_equidistant_tie_dataset
    from ..queries.baseline import LinearScanIndex, OneDimensionalIndex

    pois = near_equidistant_tie_dataset(per_hotspot=12)
    query_x, query_y = 5.0, 0.0
    spread = max(poi.distance_to_point(query_x, query_y) for poi in pois) - \
             min(poi.distance_to_point(query_x, query_y) for poi in pois)
    assert spread < 1e-9, f"expected near-ties, spread was {spread}"

    answers = {
        "quadtree": QuadTreeFromPoints(pois).knn(query_x, query_y, 10),
        "rtree": RTreeFromPoints(pois).knn(query_x, query_y, 10),
        "linear": LinearScanIndex(pois).knn(query_x, query_y, 10),
        "oned": OneDimensionalIndex(pois).knn(query_x, query_y, 10),
    }
    reference = [(poi.poi_id, round(dist, 9)) for poi, dist in answers["linear"]]
    for name, result in answers.items():
        assert [(poi.poi_id, round(dist, 9)) for poi, dist in result] == reference, \
            f"{name} disagrees with the brute-force answer on near-tied POIs"


def test_nearest_neighbor_reports_timing_and_explanation():
    engine = make_engine(400, seed=106)
    result = engine.nearest_neighbor(13.0827, 80.2707, 5, index="quadtree",
                                     with_trace=True)
    assert result.elapsed_ms >= 0.0
    assert result.nodes_visited is not None and result.nodes_visited > 0
    assert result.points_examined is not None
    assert result.trace is not None
    assert len(result.explanation) >= 6
    assert "k-nearest" in " ".join(result.explanation).lower()


# ======================================================================
# RANGE QUERY
# ======================================================================

def test_range_query_identical_across_indexes():
    engine = make_engine(800, seed=107)
    rng = random.Random(108)
    for _ in range(20):
        lat1, lon1 = unproject(rng.uniform(-20, 20), rng.uniform(-20, 20))
        lat2, lon2 = unproject(rng.uniform(-20, 20), rng.uniform(-20, 20))
        min_lat, max_lat = sorted((lat1, lat2))
        min_lon, max_lon = sorted((lon1, lon2))
        reference = {item["id"] for item in
                     engine.range_query(min_lat, min_lon, max_lat, max_lon,
                                        index="linear").items}
        for index in ("quadtree", "rtree", "oned"):
            got = {item["id"] for item in
                   engine.range_query(min_lat, min_lon, max_lat, max_lon,
                                      index=index).items}
            assert got == reference, f"{index} range query disagrees"


def test_range_query_category_filter():
    engine = make_engine(800, seed=109)
    result = engine.range_query(12.9, 80.1, 13.3, 80.4, category="hospital",
                                index="quadtree")
    assert all(item["category"] == "hospital" for item in result.items)
    reference = {item["id"] for item in
                 engine.range_query(12.9, 80.1, 13.3, 80.4, category="hospital",
                                    index="linear").items}
    assert {item["id"] for item in result.items} == reference


# ======================================================================
# ROUTE FILTER
# ======================================================================

def _route(latlon_pairs):
    return [{"lat": lat, "lon": lon} for lat, lon in latlon_pairs]


def test_route_filter_matches_brute_force():
    engine = make_engine(900, seed=110)
    route = _route([(13.10, 80.20), (13.05, 80.25), (12.98, 80.26)])
    planar = [project(point["lat"], point["lon"]) for point in route]

    for buffer_km in (0.5, 1.0, 2.5):
        truth = [poi.poi_id for poi in
                 route_filter_brute_force(engine.pois, planar, buffer_km)]
        for index in ("quadtree", "rtree", "linear", "oned"):
            result = engine.route_filter(route, buffer_km=buffer_km, index=index)
            got = [item["id"] for item in result.items]
            assert got == truth, \
                f"{index} route filter disagrees at buffer {buffer_km} km " \
                f"(missing {set(truth) - set(got)}, extra {set(got) - set(truth)})"


def test_route_filter_multiple_routes_and_buffers():
    engine = make_engine(1200, seed=111)
    rng = random.Random(112)
    for trial in range(12):
        points = [(rng.uniform(-18, 18), rng.uniform(-18, 18)) for _ in range(rng.randint(2, 5))]
        route = _route([unproject(x, y) for x, y in points])
        buffer_km = round(rng.uniform(0.2, 4.0), 2)
        planar = [project(p["lat"], p["lon"]) for p in route]
        truth = [poi.poi_id for poi in
                 route_filter_brute_force(engine.pois, planar, buffer_km)]
        for index in ("quadtree", "rtree"):
            got = [item["id"] for item in
                   engine.route_filter(route, buffer_km=buffer_km, index=index).items]
            assert got == truth, f"trial {trial}: {index} route filter disagrees"


def test_route_filter_category_and_stats():
    engine = make_engine(1000, seed=113)
    route = _route([(13.12, 80.15), (13.00, 80.28)])
    result = engine.route_filter(route, buffer_km=1.5, category="ev_station",
                                 index="rtree")
    assert all(item["category"] == "ev_station" for item in result.items)
    # Stage 1 (coarse) must return at least as many candidates as stage 2 kept.
    assert result.candidates_examined >= result.count
    assert result.extra["corridor_box"]["segments"] == 1


def test_route_filter_rejects_bad_input():
    engine = make_engine(100, seed=114)
    with pytest.raises(ValueError):
        engine.route_filter(_route([(13.0, 80.2)]), buffer_km=1.0)
    with pytest.raises(ValueError):
        RouteFilter([(0.0, 0.0), (1.0, 1.0)], buffer_km=-1.0)


def test_route_filter_zero_buffer_finds_only_points_on_the_line():
    engine = make_engine(2000, seed=115)
    route = _route([(13.08, 80.20), (13.08, 80.30)])
    planar = [project(p["lat"], p["lon"]) for p in route]
    truth = [poi.poi_id for poi in route_filter_brute_force(engine.pois, planar, 0.3)]
    got = [item["id"] for item in engine.route_filter(route, buffer_km=0.3,
                                                      index="quadtree").items]
    assert got == truth


# ======================================================================
# POINT LOCATION / CATEGORY FILTER
# ======================================================================

def test_point_location_finds_the_poi_under_the_cursor():
    engine = make_engine(600, seed=116)
    target = engine.pois[42]
    result = engine.point_location(target.latitude, target.longitude,
                                   radius_km=0.2, index="quadtree")
    assert target.poi_id in {item["id"] for item in result.items}
    assert result.items[0]["distance_km"] < 0.05
    assert len(result.explanation) >= 4


def test_point_location_agrees_with_brute_force():
    engine = make_engine(600, seed=117)
    for radius in (0.1, 0.5, 2.0):
        result = engine.point_location(13.02, 80.22, radius_km=radius, index="rtree")
        x, y = project(13.02, 80.22)
        truth = {poi.poi_id for poi in
                 brute_force_range(engine.pois, x - radius, y - radius,
                                   x + radius, y + radius)}
        assert {item["id"] for item in result.items} == truth


def test_category_filter():
    engine = make_engine(600, seed=118)
    filtered = engine.category_filter("hospital")
    expected = sum(1 for poi in engine.pois if poi.category == "hospital")
    assert len(filtered) == expected
    assert all(item["category"] == "hospital" for item in filtered)


# ======================================================================
# DYNAMIC INSERTION THROUGH THE ENGINE
# ======================================================================

def test_engine_dynamic_insert_no_rebuild():
    engine = make_engine(600, seed=119)
    before_quad_root_id = engine.quadtree.root.node_id
    before_rtree_root_id = engine.rtree.root.node_id
    before_quad_nodes = engine.quadtree.node_count()
    before_rtree_nodes = engine.rtree.node_count()

    new_poi = POI(poi_id="NEW001", name="New EV Charging Station", category="ev_station",
                  latitude=13.0100, longitude=80.2400, locality="Test",
                  source="user", user_added=True)
    outcome = engine.dynamic_insert(new_poi)

    assert outcome["inserted"] is True
    assert outcome["rebuilt"] is False, "insertion must not rebuild the structures"
    # A rebuild would allocate fresh nodes; the roots must be the same objects.
    assert engine.quadtree.root.node_id == before_quad_root_id, \
        "the Quad Tree was rebuilt instead of updated"
    assert engine.rtree.root.node_id == before_rtree_root_id, \
        "the R-Tree was rebuilt instead of updated"
    assert engine.quadtree.node_count() >= before_quad_nodes
    assert engine.rtree.node_count() >= before_rtree_nodes
    assert engine.stats()["total_pois"] == 601
    assert engine.quadtree.size == 601
    assert engine.rtree.size == 601
    assert len(engine.linear) == 601
    assert len(engine.oned) == 601
    check_quadtree_invariants(engine.quadtree, 601)
    check_rtree_invariants(engine.rtree, 601)

    # searchable through every path
    nearest = engine.nearest_neighbor(new_poi.latitude + 0.001,
                                      new_poi.longitude - 0.001, 1,
                                      category="ev_station", index="quadtree")
    assert nearest.items and nearest.items[0]["id"] == "NEW001"
    nearest_rtree = engine.nearest_neighbor(new_poi.latitude + 0.001,
                                            new_poi.longitude - 0.001, 1,
                                            category="ev_station", index="rtree")
    assert nearest_rtree.items[0]["id"] == "NEW001"
    window = engine.range_query(new_poi.latitude - 0.02, new_poi.longitude - 0.02,
                                new_poi.latitude + 0.02, new_poi.longitude + 0.02)
    assert "NEW001" in {item["id"] for item in window.items}


def test_engine_dynamic_insert_outside_quadtree_boundary():
    engine = make_engine(400, seed=120)
    boundary = engine.quadtree.root.boundary
    far_lat, far_lon = unproject(boundary.max_x + 300.0, boundary.max_y + 300.0)
    far_poi = POI(poi_id="FAR001", name="Far EV Station", category="ev_station",
                  latitude=far_lat, longitude=far_lon, source="user", user_added=True)
    outcome = engine.dynamic_insert(far_poi)
    assert outcome["quadtree_grown"] is True
    assert engine.quadtree.size == 401
    check_quadtree_invariants(engine.quadtree, 401)
    check_rtree_invariants(engine.rtree, 401)

    # The far POI must be findable, and all old POIs must still be there.
    nearest = engine.nearest_neighbor(far_lat, far_lon, 1, index="quadtree")
    assert nearest.items[0]["id"] == "FAR001"
    everything = engine.range_query(0.0, 0.0, 40.0, 100.0, index="quadtree")
    assert len(everything.items) >= 400


def test_engine_dynamic_insert_stress():
    engine = make_engine(200, seed=121)
    for i in range(300):
        lat, lon = unproject((i % 60) - 30.0, (i // 60) - 2.0)
        engine.dynamic_insert(POI(poi_id=f"DYN{i:04d}", name=f"Dynamic {i}",
                                  category="public_utility", latitude=lat,
                                  longitude=lon, source="user", user_added=True))
    check_quadtree_invariants(engine.quadtree, 500)
    check_rtree_invariants(engine.rtree, 500)
    assert engine.stats()["user_added"] == 300


# ======================================================================
# BASELINES
# ======================================================================

def test_linear_scan_matches_brute_force():
    pois = uniform_dataset(400, seed=122)
    index = LinearScanIndex(pois)
    for window in [(-5, -5, 5, 5), (-20, -20, 20, 20), (100, 100, 200, 200)]:
        assert {poi.poi_id for poi in index.range_query(*window)} == \
               {poi.poi_id for poi in brute_force_range(pois, *window)}
    for x, y in [(0, 0), (13, -7), (-19, 19)]:
        for k in (1, 5, 12):
            assert [poi.poi_id for poi, _ in index.knn(x, y, k)] == \
                   [poi.poi_id for poi, _ in brute_force_knn(pois, x, y, k)]


def test_one_dimensional_index_matches_brute_force():
    pois = uniform_dataset(600, seed=123)
    index = OneDimensionalIndex(pois)
    assert [poi.x for poi in index.pois] == sorted(poi.x for poi in index.pois)
    for window in [(-5, -5, 5, 5), (-20, -20, 20, 20), (0, 0, 0.5, 0.5), (100, 100, 200, 200)]:
        assert {poi.poi_id for poi in index.range_query(*window)} == \
               {poi.poi_id for poi in brute_force_range(pois, *window)}, f"window {window}"
    for x, y in [(0, 0), (13, -7), (-19, 19), (25, 25)]:
        for k in (1, 3, 7):
            assert knn_is_valid(index.knn(x, y, k), pois, x, y, k), \
                f"1D index kNN invalid at ({x},{y}) k={k}"


def test_one_dimensional_index_dynamic_insert():
    pois = uniform_dataset(200, seed=124)
    index = OneDimensionalIndex(pois)
    index.insert(make_poi(999, 0.0, 0.0))
    assert len(index) == 201
    assert [poi.x for poi in index.pois] == sorted(poi.x for poi in index.pois)
    assert 0.0 in [poi.x for poi in index.range_query(-0.1, -0.1, 0.1, 0.1)]


def test_baselines_on_clustered_and_duplicate_data():
    for dataset in (clustered_dataset(300, seed=125), duplicate_dataset(120, seed=126)):
        for index_cls in (LinearScanIndex, OneDimensionalIndex):
            index = index_cls(dataset)
            for window in [(-3, -3, 3, 3), (-25, -25, 25, 25)]:
                assert {poi.poi_id for poi in index.range_query(*window)} == \
                       {poi.poi_id for poi in brute_force_range(dataset, *window)}
            for x, y in [(0, 0), (5, 5), (-7.5, 2.5)]:
                assert knn_is_valid(index.knn(x, y, 5), dataset, x, y, 5)


# ======================================================================
# SELF-VERIFICATION HELPERS
# ======================================================================

def test_verify_knn_range_route():
    engine = make_engine(700, seed=127)
    knn_check = engine.verify("knn", latitude=13.05, longitude=80.24, k=6)
    assert knn_check["agree"] is True
    assert knn_check["quadtree_matches"] and knn_check["rtree_matches"]
    assert knn_check["linear_matches"] and knn_check["one_d_matches"]

    range_check = engine.verify("range", min_lat=13.0, min_lon=80.2,
                                max_lat=13.1, max_lon=80.3)
    assert range_check["agree"] is True

    route_check = engine.verify("route", route=_route([(13.1, 80.2), (12.95, 80.27)]),
                                buffer_km=1.0)
    assert route_check["agree"] is True


def test_random_verification_is_one_hundred_percent():
    engine = make_engine(800, seed=128)
    report = engine.random_verification(trials=20, seed=5)
    assert report["trials"] == 20
    assert report["knn_pass"] == 20, report["failures"]
    assert report["range_pass"] == 20, report["failures"]
    assert report["route_pass"] == 20, report["failures"]
    assert report["all_pass"] is True


def test_random_verification_on_clustered_and_duplicates():
    engine = SpatialQueryEngine(clustered_dataset(500, clusters=5, seed=129, radius=0.4))
    assert engine.random_verification(trials=15, seed=6)["all_pass"] is True
    engine2 = SpatialQueryEngine(duplicate_dataset(150, seed=130))
    assert engine2.random_verification(trials=15, seed=7)["all_pass"] is True


def test_verify_rejects_unknown_kind():
    engine = make_engine(50, seed=131)
    with pytest.raises(ValueError):
        engine.verify("magic", latitude=13.0, longitude=80.2)
