"""HTTP tests: every endpoint, exercised the way the frontend will.

Run with:  python manage.py test api -v 2

These deliberately do NOT duplicate the 175 frozen DSA tests: the algorithms
are already proven there.  What is proven here is that the HTTP boundary
validates input, reuses the engine, and returns correct, deterministic results.
"""

from __future__ import annotations

import json

from django.test import SimpleTestCase, Client

from api import services
from api.services import engine_manager
from giscore.data.poi_model import CATEGORY_KEYS
from giscore.queries.baseline import brute_force_knn
from giscore.structures.geometry import project

CENTRAL_LAT, CENTRAL_LON = 13.0827, 80.2707
ADYAR_BOX = {"min_lat": 12.97, "min_lon": 80.23,
             "max_lat": 13.03, "max_lon": 80.28}
ROUTE = [{"lat": 13.0067, "lon": 80.2206},
         {"lat": 12.9675, "lon": 80.1490},
         {"lat": 12.9249, "lon": 80.1000}]

# Far corner of the service area; keeps test POIs away from query points.
INSERT_LAT, INSERT_LON = 12.7900, 80.0500

COUNTER = {"value": 0}


def unique_id(prefix: str = "APITEST") -> str:
    COUNTER["value"] += 1
    return f"{prefix}{COUNTER['value']:03d}"


def unique_location() -> tuple[float, float]:
    """A distinct coordinate for every inserted test POI.

    Two test POIs at the SAME coordinate are legal (duplicate coordinates are
    allowed by design), but they would tie in a k=1 query and the winner is then
    decided by (distance, poi_id) -- which is correct, just not what the test
    wants to assert.  Separate coordinates keep the assertion about insertion.
    """
    COUNTER["value"] += 1
    return INSERT_LAT + COUNTER["value"] * 0.001, INSERT_LON + COUNTER["value"] * 0.001


def post_json(client: Client, url: str, payload) -> tuple[int, dict]:
    """POST a payload (dict -> JSON, str -> raw text) and return (status, body)."""
    body = payload if isinstance(payload, str) else json.dumps(payload)
    response = client.post(url, data=body, content_type="application/json")
    return response.status_code, _body(response)


def _body(response) -> dict:
    try:
        return json.loads(response.content.decode("utf-8"))
    except json.JSONDecodeError:
        return {}


class EndpointTestCase(SimpleTestCase):
    """Shared client + a guarantee that the engine is warm before each test."""

    def setUp(self) -> None:
        self.client = Client()
        services.warm_up()


# ======================================================================
# meta endpoints
# ======================================================================

class HealthEndpointTests(EndpointTestCase):

    def test_health_reports_ok(self):
        response = self.client.get("/api/health")
        self.assertEqual(response.status_code, 200)
        body = _body(response)
        self.assertEqual(body["status"], "ok")
        self.assertTrue(body["engine"]["loaded"])
        self.assertGreater(body["engine"]["total_pois"], 0)
        self.assertEqual(body["index_sizes"]["quadtree"],
                         body["engine"]["total_pois"])

    def test_health_lists_available_datasets_and_indexes(self):
        body = _body(self.client.get("/api/health"))
        self.assertIn("demo", body["config"]["available_datasets"])
        self.assertIn("curated", body["config"]["available_datasets"])
        for index in ("quadtree", "rtree", "linear", "oned"):
            self.assertIn(index, body["config"]["indexes"])

    def test_root_index_lists_endpoints(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn("endpoints", _body(response))


class DatasetEndpointTests(EndpointTestCase):

    def test_dataset_matches_the_validated_file(self):
        body = _body(self.client.get("/api/dataset"))
        self.assertEqual(response_status(self.client, "/api/dataset"), 200)
        self.assertEqual(body["dataset"], "demo")
        self.assertEqual(body["total"], 2000)
        self.assertEqual(body["curated"], 186)
        self.assertEqual(body["generated"], 1814)
        self.assertEqual(body["validation"]["ok"], True)

    def test_category_counts_sum_to_total(self):
        body = _body(self.client.get("/api/dataset"))
        self.assertEqual(sum(body["by_category"].values()), body["total"])

    def test_bounds_are_inside_chennai(self):
        body = _body(self.client.get("/api/dataset"))
        bounds = body["bounds"]
        self.assertGreaterEqual(bounds["min_latitude"], 12.75)
        self.assertLessEqual(bounds["max_latitude"], 13.35)

    def test_dataset_post_not_allowed(self):
        self.assertEqual(self.client.post("/api/dataset").status_code, 405)


class CategoriesEndpointTests(EndpointTestCase):

    def test_returns_the_central_taxonomy(self):
        body = _body(self.client.get("/api/categories"))
        self.assertEqual(response_status(self.client, "/api/categories"), 200)
        self.assertEqual(body["count"], 10)
        keys = [item["key"] for item in body["categories"]]
        self.assertEqual(sorted(keys), sorted(CATEGORY_KEYS))
        for item in body["categories"]:
            self.assertIn("label", item)
            self.assertIn("color", item)

    def test_counts_match_the_dataset(self):
        categories = _body(self.client.get("/api/categories"))["categories"]
        dataset = _body(self.client.get("/api/dataset"))
        for item in categories:
            self.assertEqual(item["count"],
                             dataset["by_category"][item["key"]])


def response_status(client: Client, url: str) -> int:
    return client.get(url).status_code


# ======================================================================
# search endpoints
# ======================================================================

class NearestSearchTests(EndpointTestCase):

    def test_basic_nearest_search(self):
        status, body = post_json(self.client, "/api/search/nearest",
                                 {"latitude": CENTRAL_LAT,
                                  "longitude": CENTRAL_LON, "k": 5})
        self.assertEqual(status, 200)
        self.assertEqual(body["count"], 5)
        self.assertEqual(len(body["results"]), 5)
        self.assertEqual(body["query"]["k"], 5)
        self.assertEqual(body["index"], "quadtree")      # default index
        distances = [item["distance_km"] for item in body["results"]]
        self.assertEqual(distances, sorted(distances))

    def test_result_shape_is_frontend_ready(self):
        _, body = post_json(self.client, "/api/search/nearest",
                            {"latitude": CENTRAL_LAT, "longitude": CENTRAL_LON,
                             "k": 1})
        item = body["results"][0]
        for key in ("id", "name", "category", "category_label", "latitude",
                    "longitude", "locality", "address", "source", "source_type",
                    "distance_km"):
            self.assertIn(key, item)

    def test_category_filtered_nearest_search(self):
        status, body = post_json(self.client, "/api/search/nearest",
                                 {"latitude": CENTRAL_LAT,
                                  "longitude": CENTRAL_LON, "k": 5,
                                  "category": "hospital", "index": "rtree"})
        self.assertEqual(status, 200)
        self.assertEqual(body["index"], "rtree")
        self.assertTrue(body["results"])
        for item in body["results"]:
            self.assertEqual(item["category"], "hospital")

    def test_every_index_is_selectable(self):
        for index in ("quadtree", "rtree", "linear", "oned"):
            status, body = post_json(self.client, "/api/search/nearest",
                                     {"latitude": CENTRAL_LAT,
                                      "longitude": CENTRAL_LON, "k": 3,
                                      "index": index})
            self.assertEqual(status, 200)
            self.assertEqual(body["index"], index)
            self.assertEqual(body["count"], 3)

    def test_matches_brute_force_reference(self):
        _, body = post_json(self.client, "/api/search/nearest",
                            {"latitude": CENTRAL_LAT, "longitude": CENTRAL_LON,
                             "k": 5, "category": "hospital"})
        x, y = project(CENTRAL_LAT, CENTRAL_LON)
        accept = lambda poi: poi.category == "hospital"      # noqa: E731
        truth = [poi.poi_id for poi, _ in
                 brute_force_knn(engine_manager.engine.pois, x, y, 5, accept)]
        self.assertEqual([item["id"] for item in body["results"]], truth)

    def test_trace_can_be_requested(self):
        status, body = post_json(self.client, "/api/search/nearest",
                                 {"latitude": CENTRAL_LAT,
                                  "longitude": CENTRAL_LON, "k": 5,
                                  "trace": True})
        self.assertEqual(status, 200)
        self.assertIn("trace", body)
        self.assertIsInstance(body["trace"]["nodes_visited"], int)

    def test_get_not_allowed(self):
        self.assertEqual(self.client.get("/api/search/nearest").status_code, 405)


class RangeSearchTests(EndpointTestCase):

    def test_range_search_returns_points_inside_the_box(self):
        status, body = post_json(self.client, "/api/search/range", ADYAR_BOX)
        self.assertEqual(status, 200)
        self.assertGreater(body["count"], 0)
        for item in body["results"]:
            self.assertTrue(ADYAR_BOX["min_lat"] <= item["latitude"]
                            <= ADYAR_BOX["max_lat"])
            self.assertTrue(ADYAR_BOX["min_lon"] <= item["longitude"]
                            <= ADYAR_BOX["max_lon"])

    def test_range_search_with_category_filter(self):
        _, body = post_json(self.client, "/api/search/range",
                            {**ADYAR_BOX, "category": "park"})
        for item in body["results"]:
            self.assertEqual(item["category"], "park")

    def test_missing_max_lat(self):
        status, body = post_json(self.client, "/api/search/range",
                                 {"min_lat": 12.97, "min_lon": 80.23,
                                  "max_lon": 80.28})
        self.assertEqual(status, 400)
        self.assertEqual(body["error"]["code"], "missing_field")

    def test_inverted_box(self):
        status, body = post_json(self.client, "/api/search/range",
                                 {"min_lat": 13.03, "min_lon": 80.23,
                                  "max_lat": 12.97, "max_lon": 80.28})
        self.assertEqual(status, 400)
        self.assertEqual(body["error"]["code"], "invalid_bbox")


class RouteSearchTests(EndpointTestCase):

    def test_route_search(self):
        status, body = post_json(self.client, "/api/search/route",
                                 {"route": ROUTE, "buffer_km": 1.5})
        self.assertEqual(status, 200)
        self.assertGreater(body["count"], 0)
        for item in body["results"]:
            self.assertLessEqual(item["distance_km"], 1.5 + 1e-6)
        self.assertEqual(body["extra"]["buffer_km"], 1.5)

    def test_route_with_category_filter(self):
        _, body = post_json(self.client, "/api/search/route",
                            {"route": ROUTE, "buffer_km": 2.0,
                             "category": "bus_stop", "index": "rtree"})
        for item in body["results"]:
            self.assertEqual(item["category"], "bus_stop")

    def test_single_point_route_rejected(self):
        status, body = post_json(self.client, "/api/search/route",
                                 {"route": [{"lat": 13.0, "lon": 80.2}]})
        self.assertEqual(status, 400)
        self.assertEqual(body["error"]["code"], "invalid_route")

    def test_route_outside_chennai_rejected(self):
        status, body = post_json(self.client, "/api/search/route",
                                 {"route": [{"lat": 28.61, "lon": 77.20},
                                            {"lat": 28.70, "lon": 77.30}]})
        self.assertEqual(status, 400)
        self.assertEqual(body["error"]["code"], "outside_service_area")


class PointSearchTests(EndpointTestCase):

    def test_point_lookup(self):
        status, body = post_json(self.client, "/api/search/point",
                                 {"latitude": CENTRAL_LAT,
                                  "longitude": CENTRAL_LON, "radius_km": 1.0})
        self.assertEqual(status, 200)
        self.assertGreater(body["count"], 0)
        for item in body["results"]:
            self.assertLessEqual(item["distance_km"], 1.0 * (2 ** 0.5) + 1e-6)

    def test_default_radius_is_used_when_absent(self):
        status, body = post_json(self.client, "/api/search/point",
                                 {"latitude": CENTRAL_LAT,
                                  "longitude": CENTRAL_LON})
        self.assertEqual(status, 200)
        self.assertEqual(body["query"]["radius_km"], 0.3)


# ======================================================================
# POI endpoints
# ======================================================================

class PoiEndpointTests(EndpointTestCase):

    def test_create_then_read_back(self):
        poi_id = unique_id()
        payload = {"id": poi_id, "name": "API Test EV Hub",
                   "category": "ev_charging" if False else "ev_station",
                   "latitude": INSERT_LAT, "longitude": INSERT_LON,
                   "locality": "Test Corner", "address": "created by API test"}
        status, body = post_json(self.client, "/api/poi", payload)
        self.assertEqual(status, 201)
        self.assertTrue(body["inserted"])
        self.assertEqual(body["poi"]["id"], poi_id)
        self.assertEqual(body["poi"]["source_type"], "generated")
        self.assertTrue(body["poi"]["user_added"])

        response = self.client.get(f"/api/poi/{poi_id}")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(_body(response)["poi"]["name"], "API Test EV Hub")

    def test_created_poi_is_immediately_searchable(self):
        poi_id = unique_id("SEARCH")
        lat, lon = unique_location()
        post_json(self.client, "/api/poi",
                  {"id": poi_id, "name": "Immediately Findable Park",
                   "category": "park", "latitude": lat, "longitude": lon})
        # k = 1 from the exact same coordinate must be the new POI
        for index in ("quadtree", "rtree"):
            _, body = post_json(self.client, "/api/search/nearest",
                                {"latitude": lat, "longitude": lon,
                                 "k": 1, "category": "park", "index": index})
            self.assertEqual(body["results"][0]["id"], poi_id,
                             f"{index} did not find the inserted POI")

    def test_auto_generated_id(self):
        status, body = post_json(self.client, "/api/poi",
                                 {"name": "Auto Id POI", "category": "park",
                                  "latitude": INSERT_LAT,
                                  "longitude": INSERT_LON})
        self.assertEqual(status, 201)
        self.assertTrue(body["poi"]["id"].startswith("USR"))

    def test_duplicate_id_returns_409(self):
        poi_id = unique_id("DUP")
        payload = {"id": poi_id, "name": "First", "category": "park",
                   "latitude": INSERT_LAT, "longitude": INSERT_LON}
        self.assertEqual(post_json(self.client, "/api/poi", payload)[0], 201)
        status, body = post_json(self.client, "/api/poi",
                                 {**payload, "name": "Second"})
        self.assertEqual(status, 409)
        self.assertEqual(body["error"]["code"], "duplicate_poi_id")

    def test_unknown_poi_id_returns_404(self):
        response = self.client.get("/api/poi/NO_SUCH_POI")
        self.assertEqual(response.status_code, 404)
        self.assertEqual(_body(response)["error"]["code"], "poi_not_found")

    def test_invalid_poi_payload(self):
        status, body = post_json(self.client, "/api/poi",
                                 {"name": "No category",
                                  "latitude": INSERT_LAT,
                                  "longitude": INSERT_LON})
        self.assertEqual(status, 400)
        self.assertEqual(body["error"]["code"], "missing_field")

    def test_poi_outside_chennai_rejected(self):
        status, body = post_json(self.client, "/api/poi",
                                 {"name": "Delhi POI", "category": "park",
                                  "latitude": 28.61, "longitude": 77.20})
        self.assertEqual(status, 400)
        self.assertEqual(body["error"]["code"], "outside_service_area")


# ======================================================================
# validation / error handling
# ======================================================================

class ValidationErrorTests(EndpointTestCase):

    def test_invalid_latitude_range(self):
        status, body = post_json(self.client, "/api/search/nearest",
                                 {"latitude": 91.0, "longitude": 80.27})
        self.assertEqual(status, 400)
        self.assertEqual(body["error"]["code"], "invalid_coordinate")

    def test_non_numeric_latitude(self):
        status, body = post_json(self.client, "/api/search/nearest",
                                 {"latitude": "north", "longitude": 80.27})
        self.assertEqual(status, 400)
        self.assertEqual(body["error"]["code"], "invalid_type")

    def test_coordinates_outside_chennai(self):
        status, body = post_json(self.client, "/api/search/nearest",
                                 {"latitude": 28.6139, "longitude": 77.2090})
        self.assertEqual(status, 400)
        self.assertEqual(body["error"]["code"], "outside_service_area")

    def test_missing_latitude(self):
        status, body = post_json(self.client, "/api/search/nearest",
                                 {"longitude": 80.27})
        self.assertEqual(status, 400)
        self.assertEqual(body["error"]["code"], "missing_field")
        self.assertIn("latitude", body["error"]["details"])

    def test_invalid_category(self):
        status, body = post_json(self.client, "/api/search/nearest",
                                 {"latitude": CENTRAL_LAT,
                                  "longitude": CENTRAL_LON,
                                  "category": "spaceship"})
        self.assertEqual(status, 400)
        self.assertEqual(body["error"]["code"], "unknown_category")

    def test_invalid_index(self):
        status, body = post_json(self.client, "/api/search/nearest",
                                 {"latitude": CENTRAL_LAT,
                                  "longitude": CENTRAL_LON,
                                  "index": "bplustree"})
        self.assertEqual(status, 400)
        self.assertEqual(body["error"]["code"], "unknown_index")

    def test_invalid_k_values(self):
        for k in (0, -1, 5000, 2.5, "five"):
            status, body = post_json(self.client, "/api/search/nearest",
                                     {"latitude": CENTRAL_LAT,
                                      "longitude": CENTRAL_LON, "k": k})
            self.assertEqual(status, 400, f"k={k!r} should be rejected")
            self.assertIn(body["error"]["code"],
                          {"out_of_range", "invalid_type"})

    def test_invalid_radius(self):
        status, body = post_json(self.client, "/api/search/point",
                                 {"latitude": CENTRAL_LAT,
                                  "longitude": CENTRAL_LON, "radius_km": -5})
        self.assertEqual(status, 400)
        self.assertEqual(body["error"]["code"], "out_of_range")

    def test_invalid_buffer(self):
        status, body = post_json(self.client, "/api/search/route",
                                 {"route": ROUTE, "buffer_km": 0})
        self.assertEqual(status, 400)
        self.assertEqual(body["error"]["code"], "out_of_range")

    def test_malformed_json(self):
        status, body = post_json(self.client, "/api/search/nearest",
                                 '{"latitude": 13.08, "longitude":')
        self.assertEqual(status, 400)
        self.assertEqual(body["error"]["code"], "invalid_json")

    def test_empty_body(self):
        response = self.client.post("/api/search/nearest", data="",
                                    content_type="application/json")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(_body(response)["error"]["code"], "empty_body")

    def test_json_array_instead_of_object(self):
        status, body = post_json(self.client, "/api/search/nearest",
                                 "[13.08, 80.27]")
        self.assertEqual(status, 400)
        self.assertEqual(body["error"]["code"], "invalid_json")

    def test_error_envelope_has_no_traceback(self):
        _, body = post_json(self.client, "/api/search/nearest",
                            {"latitude": 999, "longitude": 80.27})
        self.assertNotIn("Traceback", json.dumps(body))
        self.assertEqual(set(body.keys()), {"error"})


# ======================================================================
# determinism / engine reuse / cross-cutting
# ======================================================================

class DeterminismAndReuseTests(EndpointTestCase):

    def test_identical_requests_return_identical_results(self):
        payload = {"latitude": CENTRAL_LAT, "longitude": CENTRAL_LON, "k": 10,
                   "category": "hospital", "index": "rtree"}
        first_body = post_json(self.client, "/api/search/nearest", payload)[1]
        second_body = post_json(self.client, "/api/search/nearest", payload)[1]
        self.assertEqual([item["id"] for item in first_body["results"]],
                         [item["id"] for item in second_body["results"]])
        self.assertEqual([item["distance_km"] for item in first_body["results"]],
                         [item["distance_km"] for item in second_body["results"]])

    def test_engine_is_reused_across_http_requests(self):
        before = _body(self.client.get("/api/health"))["engine"]
        quadtree_id = id(engine_manager.engine.quadtree)

        for _ in range(10):
            post_json(self.client, "/api/search/nearest",
                      {"latitude": CENTRAL_LAT, "longitude": CENTRAL_LON, "k": 3})
        self.client.get("/api/dataset")
        self.client.get("/api/categories")

        after = _body(self.client.get("/api/health"))["engine"]
        self.assertEqual(after["loads"], before["loads"])
        self.assertEqual(after["loads"], 1,
                         "the engine was rebuilt during request handling")
        self.assertEqual(after["rebuilds"], 0)
        self.assertEqual(id(engine_manager.engine.quadtree), quadtree_id)

    def test_insert_does_not_rebuild_the_engine(self):
        before = _body(self.client.get("/api/health"))["engine"]
        lat, lon = unique_location()
        post_json(self.client, "/api/poi",
                  {"id": unique_id("REUSE"), "name": "Reuse Test",
                   "category": "park", "latitude": lat, "longitude": lon})
        after = _body(self.client.get("/api/health"))["engine"]
        self.assertEqual(after["loads"], before["loads"])
        self.assertEqual(after["rebuilds"], 0)
        self.assertEqual(after["total_pois"], before["total_pois"] + 1)
        self.assertEqual(after["inserts"], before["inserts"] + 1)


class BenchmarkEndpointTests(EndpointTestCase):

    def test_summary_is_served(self):
        response = self.client.get("/api/benchmark/summary")
        self.assertEqual(response.status_code, 200)
        body = _body(response)
        self.assertIn("generated_at_utc", body)
        self.assertIn("knn", body)
        self.assertIn("range", body)
        self.assertIn("method", body)

    def test_summary_is_not_recomputed_per_request(self):
        first = self.client.get("/api/benchmark/summary")
        second = self.client.get("/api/benchmark/summary")
        self.assertEqual(json.loads(first.content.decode()),
                         json.loads(second.content.decode()))

    def test_summary_reports_quadtree_capacity_and_rtree_m(self):
        body = _body(self.client.get("/api/benchmark/summary"))
        # the frozen parameters must be visible, not altered
        self.assertEqual(body["method"]["quadtree_capacity"], 4)
        self.assertEqual(body["method"]["rtree_max_entries"], 8)


class TraceEndpointTests(EndpointTestCase):

    def test_traced_knn_query(self):
        response = self.client.get("/api/query/trace",
                                   {"lat": CENTRAL_LAT, "lon": CENTRAL_LON,
                                    "k": 5, "index": "rtree"})
        self.assertEqual(response.status_code, 200)
        body = _body(response)
        self.assertIn("trace", body)
        trace = body["trace"]
        self.assertIsInstance(trace["nodes_visited"], int)
        self.assertIsInstance(trace["nodes_pruned"], int)
        self.assertIsInstance(trace["points_examined"], int)
        self.assertGreaterEqual(trace["pruning_ratio"], 0.0)

    def test_traced_range_query(self):
        response = self.client.get("/api/query/trace",
                                   {"lat": CENTRAL_LAT, "lon": CENTRAL_LON,
                                    "type": "range", "radius_km": 1.0,
                                    "index": "quadtree"})
        self.assertEqual(response.status_code, 200)
        self.assertIn("trace", _body(response))

    def test_unknown_trace_type(self):
        response = self.client.get("/api/query/trace",
                                   {"lat": CENTRAL_LAT, "lon": CENTRAL_LON,
                                    "type": "floodfill"})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(_body(response)["error"]["code"], "unknown_trace_type")

    def test_trace_payload_is_json_safe(self):
        body = _body(self.client.get("/api/query/trace",
                                     {"lat": CENTRAL_LAT, "lon": CENTRAL_LON,
                                      "k": 3}))
        json.dumps(body)         # would raise on a leaked Python object
        for node_id in body["trace"]["visited_nodes"]:
            self.assertIsInstance(node_id, int)


class CorsTests(EndpointTestCase):

    def test_allowed_origin_gets_headers(self):
        response = self.client.get("/api/health",
                                   HTTP_ORIGIN="http://localhost:5173")
        self.assertEqual(response["Access-Control-Allow-Origin"],
                         "http://localhost:5173")

    def test_preflight_is_answered(self):
        response = self.client.options("/api/search/nearest",
                                       HTTP_ORIGIN="http://localhost:5173",
                                       HTTP_ACCESS_CONTROL_REQUEST_METHOD="POST")
        self.assertEqual(response.status_code, 204)
        self.assertEqual(response["Access-Control-Allow-Methods"],
                         "GET, POST, OPTIONS")

    def test_unknown_origin_gets_no_header(self):
        response = self.client.get("/api/health",
                                   HTTP_ORIGIN="https://evil.example.com")
        self.assertNotIn("Access-Control-Allow-Origin", response)
