"""Service-layer tests: engine lifecycle, reuse, insertion, correctness.

These run without HTTP to prove the service layer is framework-independent --
the same functions the views call are exercised directly here.

The most important test in this file is `test_engine_is_built_once_and_reused`:
it is the executable form of the Phase 3A performance rule "do not rebuild the
trees on every request".
"""

from __future__ import annotations

import json
from time import perf_counter

from django.test import SimpleTestCase

from api import services
from api.errors import ApiError
from api.services import engine_manager
from giscore.data.poi_model import POI
from giscore.queries.baseline import brute_force_knn, brute_force_range
from giscore.structures.geometry import project

# A quiet corner of the service area (far from the query points used below), so
# POIs inserted by these tests cannot disturb a distance comparison.
INSERT_LAT, INSERT_LON = 12.7900, 80.0500

CENTRAL_LAT, CENTRAL_LON = 13.0827, 80.2707        # Chennai Central
ADYAR_BOX = {"min_lat": 12.97, "min_lon": 80.23,
             "max_lat": 13.03, "max_lon": 80.28}


class EngineLifecycleTests(SimpleTestCase):
    """The process must own exactly one engine, built once."""

    def test_warm_up_loaded_the_engine(self):
        services.warm_up()
        info = engine_manager.info()
        self.assertTrue(info["loaded"])
        self.assertEqual(info["dataset"], "demo")
        self.assertGreater(info["total_pois"], 0)

    def test_engine_is_built_once_and_reused(self):
        """loads stays 1 and rebuilds stays 0 no matter how much we query."""
        services.warm_up()
        first = engine_manager.engine
        first_quadtree = first.quadtree
        first_rtree = first.rtree
        loads_before = engine_manager.info()["loads"]

        for _ in range(25):
            services.search_nearest(latitude=CENTRAL_LAT, longitude=CENTRAL_LON,
                                    k=5, category="hospital", index="quadtree")
            services.search_range(box=dict(ADYAR_BOX), category=None, index="rtree")
            self.assertIs(engine_manager.engine, first)

        info = engine_manager.info()
        self.assertEqual(info["loads"], loads_before)
        self.assertEqual(info["loads"], 1)
        self.assertEqual(info["rebuilds"], 0)
        self.assertIs(engine_manager.engine.quadtree, first_quadtree)
        self.assertIs(engine_manager.engine.rtree, first_rtree)

    def test_first_query_is_fast_because_startup_paid_the_cost(self):
        services.warm_up()
        start = perf_counter()
        services.search_nearest(latitude=CENTRAL_LAT, longitude=CENTRAL_LON,
                                k=5, category=None, index="quadtree")
        elapsed_ms = (perf_counter() - start) * 1000
        # Building the trees takes tens of milliseconds; a single query must not.
        self.assertLess(elapsed_ms, 50.0,
                        f"query took {elapsed_ms:.1f} ms -- looks like a rebuild")

    def test_every_index_reports_the_same_size(self):
        services.warm_up()
        total = len(engine_manager.engine.pois)
        stats = engine_manager.engine.stats()
        for name in ("quadtree", "rtree", "linear", "oned"):
            self.assertEqual(stats[name].get("size"), total, f"{name} size mismatch")

    def test_reset_reloads_deterministically(self):
        services.warm_up()
        before = [poi.poi_id for poi in engine_manager.engine.pois]
        engine_manager.reset()
        after = [poi.poi_id for poi in engine_manager.engine.pois]
        self.assertEqual(before, after)          # same file order, every time
        self.assertEqual(engine_manager.info()["loads"], 1)

    def test_curated_dataset_can_be_selected(self):
        engine_manager.reset("curated")
        try:
            info = engine_manager.info()
            self.assertEqual(info["dataset"], "curated")
            self.assertEqual(info["total_pois"], 186)
            self.assertEqual(info["total_pois"], len(engine_manager.engine.pois))
        finally:
            engine_manager.reset("demo")         # leave the default in place


class InsertionTests(SimpleTestCase):

    def _unique_id(self, tag: str) -> str:
        return f"SVCTEST_{tag}"

    def test_insert_is_immediately_searchable(self):
        services.warm_up()
        poi_id = self._unique_id("NEAREST")
        payload = {"id": poi_id, "name": "Service Test Charging Hub",
                   "category": "ev_station", "latitude": INSERT_LAT,
                   "longitude": INSERT_LON, "locality": "Test Corner",
                   "address": "created by the backend test suite"}
        services.create_poi(payload)

        # 1. findable by id
        self.assertIsNotNone(engine_manager.by_id(poi_id))
        # 2. findable by a spatial query on every index
        for index in ("quadtree", "rtree", "linear", "oned"):
            result = services.search_nearest(latitude=INSERT_LAT,
                                             longitude=INSERT_LON, k=1,
                                             category="ev_station", index=index)
            self.assertEqual(result["results"][0]["id"], poi_id,
                             f"{index} did not return the inserted POI")
        # 3. provenance is preserved
        poi = engine_manager.by_id(poi_id)
        self.assertEqual(poi.source_type, "generated")
        self.assertTrue(poi.user_added)

    def test_insert_does_not_rebuild_the_trees(self):
        services.warm_up()
        quadtree = engine_manager.engine.quadtree
        rtree = engine_manager.engine.rtree
        before_rebuilds = engine_manager.info()["rebuilds"]

        services.create_poi({"id": self._unique_id("NOREBUILD"),
                             "name": "Service Test Park", "category": "park",
                             "latitude": INSERT_LAT, "longitude": INSERT_LON})

        self.assertIs(engine_manager.engine.quadtree, quadtree)
        self.assertIs(engine_manager.engine.rtree, rtree)
        self.assertEqual(engine_manager.info()["rebuilds"], before_rebuilds)

    def test_duplicate_id_is_rejected(self):
        services.warm_up()
        poi_id = self._unique_id("DUPLICATE")
        services.create_poi({"id": poi_id, "name": "First", "category": "park",
                             "latitude": INSERT_LAT, "longitude": INSERT_LON})
        with self.assertRaises(ApiError) as ctx:
            services.create_poi({"id": poi_id, "name": "Second",
                                 "category": "park", "latitude": INSERT_LAT,
                                 "longitude": INSERT_LON})
        self.assertEqual(ctx.exception.status, 409)
        self.assertEqual(ctx.exception.code, "duplicate_poi_id")

    def test_inserted_poi_appears_in_dataset_counts(self):
        services.warm_up()
        before = services.dataset_summary()["total"]
        services.create_poi({"id": self._unique_id("COUNTS"),
                             "name": "Service Test Pharmacy",
                             "category": "pharmacy",
                             "latitude": INSERT_LAT, "longitude": INSERT_LON})
        after = services.dataset_summary()["total"]
        self.assertEqual(after, before + 1)

    def test_auto_generated_id_is_unique_and_prefixed(self):
        services.warm_up()
        outcome = services.create_poi({"name": "Auto Id POI", "category": "park",
                                       "latitude": INSERT_LAT,
                                       "longitude": INSERT_LON})
        poi_id = outcome["poi"]["id"]
        self.assertTrue(poi_id.startswith("USR"), poi_id)
        # a second auto id must not collide with the first
        second = services.create_poi({"name": "Second Auto Id POI",
                                      "category": "park",
                                      "latitude": INSERT_LAT,
                                      "longitude": INSERT_LON})
        self.assertNotEqual(second["poi"]["id"], poi_id)

    def test_get_unknown_poi_raises_404(self):
        services.warm_up()
        with self.assertRaises(ApiError) as ctx:
            services.get_poi("DOES_NOT_EXIST")
        self.assertEqual(ctx.exception.status, 404)
        self.assertEqual(ctx.exception.code, "poi_not_found")


class CorrectnessAgainstBruteForceTests(SimpleTestCase):
    """The API must agree with the reference implementation, structurally.

    Note: brute force is run over `engine.pois` (the LIVE collection), not over
    the file records, because POIs inserted through the API are part of the
    ground truth the indexes are expected to reproduce.
    """

    def _live_pois(self):
        return engine_manager.engine.pois

    def test_nearest_matches_brute_force_on_all_indexes(self):
        services.warm_up()
        x, y = project(CENTRAL_LAT, CENTRAL_LON)
        for k, category in ((5, "hospital"), (1, None), (10, "school"),
                            (7, "bus_stop")):
            accept = (lambda poi, c=category: poi.category == c) if category else None
            truth = [poi.poi_id for poi, _ in
                     brute_force_knn(self._live_pois(), x, y, k, accept)]
            for index in ("quadtree", "rtree", "linear", "oned"):
                result = services.search_nearest(latitude=CENTRAL_LAT,
                                                 longitude=CENTRAL_LON, k=k,
                                                 category=category, index=index)
                self.assertEqual([item["id"] for item in result["results"]],
                                 truth,
                                 f"{index} disagrees with brute force (k={k}, "
                                 f"category={category})")

    def test_nearest_distances_are_non_decreasing(self):
        services.warm_up()
        result = services.search_nearest(latitude=CENTRAL_LAT,
                                         longitude=CENTRAL_LON, k=12,
                                         category="hospital", index="rtree")
        distances = [item["distance_km"] for item in result["results"]]
        self.assertEqual(distances, sorted(distances))
        self.assertEqual(len(distances), 12)

    def test_range_matches_brute_force(self):
        services.warm_up()
        x1, y1 = project(ADYAR_BOX["min_lat"], ADYAR_BOX["min_lon"])
        x2, y2 = project(ADYAR_BOX["max_lat"], ADYAR_BOX["max_lon"])
        truth = {poi.poi_id for poi in brute_force_range(
            self._live_pois(), min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2))}
        for index in ("quadtree", "rtree", "linear", "oned"):
            result = services.search_range(box=dict(ADYAR_BOX), category=None,
                                           index=index)
            self.assertEqual({item["id"] for item in result["results"]}, truth,
                             f"{index} range query disagrees with brute force")
        self.assertGreater(len(truth), 0)

    def test_route_filter_returns_a_subset_of_the_corridor(self):
        services.warm_up()
        route = [{"lat": 13.0067, "lon": 80.2206},      # Guindy
                 {"lat": 12.9675, "lon": 80.1490},      # Pallavaram
                 {"lat": 12.9249, "lon": 80.1000}]      # Tambaram
        result = services.search_route(route=route, buffer_km=1.5,
                                       category=None, index="quadtree")
        self.assertGreater(result["count"], 0)
        for item in result["results"]:
            self.assertLessEqual(item["distance_km"], 1.5 + 1e-6)

    def test_point_location_finds_the_target(self):
        services.warm_up()
        target = engine_manager.engine.pois[0]
        result = services.search_point(latitude=target.latitude,
                                       longitude=target.longitude,
                                       radius_km=0.5, category=None,
                                       index="quadtree")
        self.assertIn(target.poi_id, {item["id"] for item in result["results"]})


class DeterminismTests(SimpleTestCase):

    def test_identical_requests_produce_identical_payloads(self):
        services.warm_up()
        first = services.search_nearest(latitude=CENTRAL_LAT,
                                        longitude=CENTRAL_LON, k=8,
                                        category="hospital", index="rtree")
        second = services.search_nearest(latitude=CENTRAL_LAT,
                                         longitude=CENTRAL_LON, k=8,
                                         category="hospital", index="rtree")
        # elapsed_ms differs by definition, everything else must be identical
        first.pop("elapsed_ms")
        second.pop("elapsed_ms")
        self.assertEqual(json.dumps(first, sort_keys=True),
                         json.dumps(second, sort_keys=True))

    def test_all_indexes_agree_on_the_same_query(self):
        services.warm_up()
        answers = []
        for index in ("quadtree", "rtree", "linear", "oned"):
            result = services.search_nearest(latitude=CENTRAL_LAT,
                                             longitude=CENTRAL_LON, k=6,
                                             category="hospital", index=index)
            answers.append([item["id"] for item in result["results"]])
        self.assertTrue(all(answer == answers[0] for answer in answers),
                        f"indexes disagree: {answers}")


class SerialisationSafetyTests(SimpleTestCase):
    """Nothing internal may leak into an API payload."""

    def test_query_payload_is_json_serialisable(self):
        services.warm_up()
        payload = services.search_nearest(latitude=CENTRAL_LAT,
                                          longitude=CENTRAL_LON, k=3,
                                          category="hospital", index="quadtree",
                                          with_trace=True)
        json.dumps(payload)          # raises if any Python object leaked in

    def test_trace_is_capped_and_numeric(self):
        services.warm_up()
        payload = services.search_nearest(latitude=CENTRAL_LAT,
                                          longitude=CENTRAL_LON, k=3,
                                          category=None, index="quadtree",
                                          with_trace=True)
        trace = payload["trace"]
        self.assertIsInstance(trace["nodes_visited"], int)
        self.assertIsInstance(trace["nodes_pruned"], int)
        self.assertIsInstance(trace["points_examined"], int)
        self.assertLessEqual(len(trace["visited_nodes"]), 500)
        self.assertLessEqual(len(trace["pruned_nodes"]), 500)
        for node_id in trace["visited_nodes"] + trace["pruned_nodes"]:
            self.assertIsInstance(node_id, int)

    def test_poi_payload_contains_no_private_fields(self):
        services.warm_up()
        poi = engine_manager.engine.pois[0]
        from api.serializers import poi_json
        data = poi_json(poi)
        for key, value in data.items():
            self.assertFalse(key.startswith("_"))
            self.assertNotIsInstance(value, POI)
        self.assertIn("source_type", data)


class BenchmarkSummaryTests(SimpleTestCase):

    def test_summary_comes_from_the_precomputed_file(self):
        services.reset_benchmark_cache()
        start = perf_counter()
        summary = services.benchmark_summary()
        elapsed_ms = (perf_counter() - start) * 1000
        self.assertIn("method", summary)
        self.assertIn("knn", summary)
        self.assertIn("generated_at_utc", summary)
        # reading a file must never take as long as running the suite (minutes)
        self.assertLess(elapsed_ms, 1000.0,
                        f"benchmark summary took {elapsed_ms:.0f} ms")

    def test_summary_is_cached_not_recomputed(self):
        services.reset_benchmark_cache()
        first = services.benchmark_summary()
        second = services.benchmark_summary()
        self.assertIs(first, second)          # same object -> no re-parse

    def test_summary_contains_measured_speedups(self):
        summary = services.benchmark_summary()
        rows = summary["knn"]["uniform"]
        self.assertTrue(rows)
        largest = max(rows, key=lambda row: row["n"])
        self.assertGreaterEqual(largest["n"], 1000)
        self.assertIn("quadtree_ms", largest)
        self.assertIn("rtree_ms", largest)
        self.assertIn("linear_ms", largest)
