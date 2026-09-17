"""Unit tests for the request-validation layer (no HTTP involved).

These are the cheapest way to check that bad input is rejected *before* it can
reach the spatial engine.
"""

from __future__ import annotations

from django.test import SimpleTestCase

from api.errors import ApiError
from api.validation import (bounding_box, index_name, k_value, latlon,
                            optional_category, poi_record, positive_km,
                            read_json_body, route_points)
from giscore.data.poi_model import CHENNAI_BOUNDS


class FakeRequest:
    """The only thing `read_json_body` needs is a `.body` attribute."""

    def __init__(self, body: bytes | str = b"") -> None:
        self.body = body.encode("utf-8") if isinstance(body, str) else body


class ReadJsonBodyTests(SimpleTestCase):

    def test_valid_object(self):
        self.assertEqual(read_json_body(FakeRequest('{"a": 1}')), {"a": 1})

    def test_empty_body_rejected(self):
        with self.assertRaises(ApiError) as ctx:
            read_json_body(FakeRequest(""))
        self.assertEqual(ctx.exception.status, 400)
        self.assertEqual(ctx.exception.code, "empty_body")

    def test_malformed_json_rejected(self):
        with self.assertRaises(ApiError) as ctx:
            read_json_body(FakeRequest('{"a": 1'))
        self.assertEqual(ctx.exception.code, "invalid_json")

    def test_non_object_json_rejected(self):
        with self.assertRaises(ApiError) as ctx:
            read_json_body(FakeRequest("[1, 2, 3]"))
        self.assertEqual(ctx.exception.code, "invalid_json")

    def test_invalid_utf8_rejected(self):
        with self.assertRaises(ApiError) as ctx:
            read_json_body(FakeRequest(b'{"a": "\xff\xfe"}'))
        self.assertEqual(ctx.exception.code, "invalid_json")


class CoordinateTests(SimpleTestCase):

    def test_valid_pair(self):
        self.assertEqual(latlon({"latitude": 13.0827, "longitude": 80.2707}),
                         (13.0827, 80.2707))

    def test_missing_field(self):
        with self.assertRaises(ApiError) as ctx:
            latlon({"latitude": 13.08})
        self.assertEqual(ctx.exception.code, "missing_field")

    def test_non_numeric(self):
        with self.assertRaises(ApiError) as ctx:
            latlon({"latitude": "north", "longitude": 80.27})
        self.assertEqual(ctx.exception.code, "invalid_type")

    def test_nan_rejected(self):
        with self.assertRaises(ApiError) as ctx:
            latlon({"latitude": float("nan"), "longitude": 80.27})
        self.assertEqual(ctx.exception.code, "invalid_value")

    def test_boolean_is_not_a_number(self):
        with self.assertRaises(ApiError) as ctx:
            latlon({"latitude": True, "longitude": 80.27})
        self.assertEqual(ctx.exception.code, "invalid_type")

    def test_outside_earth_range(self):
        with self.assertRaises(ApiError) as ctx:
            latlon({"latitude": 91.0, "longitude": 80.27})
        self.assertEqual(ctx.exception.code, "invalid_coordinate")

    def test_outside_chennai_bounds(self):
        with self.assertRaises(ApiError) as ctx:
            latlon({"latitude": 28.6139, "longitude": 77.2090})     # Delhi
        self.assertEqual(ctx.exception.code, "outside_service_area")

    def test_bounds_edges_accepted(self):
        lat, lon = latlon({"latitude": CHENNAI_BOUNDS["min_latitude"],
                           "longitude": CHENNAI_BOUNDS["min_longitude"]})
        self.assertEqual(lat, CHENNAI_BOUNDS["min_latitude"])
        self.assertEqual(lon, CHENNAI_BOUNDS["min_longitude"])


class KValueTests(SimpleTestCase):

    def test_default_when_absent(self):
        self.assertEqual(k_value({}, default=5, maximum=100), 5)

    def test_default_when_null(self):
        self.assertEqual(k_value({"k": None}, default=5, maximum=100), 5)

    def test_zero_rejected(self):
        with self.assertRaises(ApiError) as ctx:
            k_value({"k": 0}, default=5, maximum=100)
        self.assertEqual(ctx.exception.code, "out_of_range")

    def test_negative_rejected(self):
        with self.assertRaises(ApiError) as ctx:
            k_value({"k": -3}, default=5, maximum=100)
        self.assertEqual(ctx.exception.code, "out_of_range")

    def test_above_maximum_rejected(self):
        with self.assertRaises(ApiError) as ctx:
            k_value({"k": 5000}, default=5, maximum=100)
        self.assertEqual(ctx.exception.code, "out_of_range")

    def test_fraction_rejected(self):
        with self.assertRaises(ApiError) as ctx:
            k_value({"k": 2.5}, default=5, maximum=100)
        self.assertEqual(ctx.exception.code, "invalid_type")

    def test_string_number_rejected(self):
        with self.assertRaises(ApiError) as ctx:
            k_value({"k": "5"}, default=5, maximum=100)
        self.assertEqual(ctx.exception.code, "invalid_type")

    def test_maximum_accepted(self):
        self.assertEqual(k_value({"k": 100}, default=5, maximum=100), 100)


class CategoryAndIndexTests(SimpleTestCase):

    def test_none_and_all_mean_no_filter(self):
        self.assertIsNone(optional_category({}))
        self.assertIsNone(optional_category({"category": None}))
        self.assertIsNone(optional_category({"category": "all"}))

    def test_valid_category(self):
        self.assertEqual(optional_category({"category": "hospital"}), "hospital")

    def test_unknown_category(self):
        with self.assertRaises(ApiError) as ctx:
            optional_category({"category": "spaceship"})
        self.assertEqual(ctx.exception.code, "unknown_category")

    def test_non_string_category(self):
        with self.assertRaises(ApiError) as ctx:
            optional_category({"category": 7})
        self.assertEqual(ctx.exception.code, "invalid_type")

    def test_default_index(self):
        self.assertEqual(index_name({}), "quadtree")

    def test_valid_indexes(self):
        for name in ("quadtree", "rtree", "linear", "oned"):
            self.assertEqual(index_name({"index": name}), name)

    def test_unknown_index(self):
        with self.assertRaises(ApiError) as ctx:
            index_name({"index": "bplustree"})
        self.assertEqual(ctx.exception.code, "unknown_index")

    def test_index_is_case_insensitive(self):
        self.assertEqual(index_name({"index": "RTree"}), "rtree")


class BoundingBoxTests(SimpleTestCase):

    def test_valid_box(self):
        box = bounding_box({"min_lat": 12.97, "min_lon": 80.23,
                            "max_lat": 13.03, "max_lon": 80.28}, max_span_deg=1.0)
        self.assertEqual(box["min_lat"], 12.97)
        self.assertEqual(box["max_lon"], 80.28)

    def test_missing_field(self):
        with self.assertRaises(ApiError) as ctx:
            bounding_box({"min_lat": 12.97, "min_lon": 80.23,
                          "max_lat": 13.03}, max_span_deg=1.0)
        self.assertEqual(ctx.exception.code, "missing_field")

    def test_inverted_box(self):
        with self.assertRaises(ApiError) as ctx:
            bounding_box({"min_lat": 13.03, "min_lon": 80.23,
                          "max_lat": 12.97, "max_lon": 80.28}, max_span_deg=1.0)
        self.assertEqual(ctx.exception.code, "invalid_bbox")

    def test_oversized_box(self):
        # The configured limit (1 degree) is deliberately generous: the whole
        # service area is only ~0.6 x 0.45 degrees, so a city-wide query is
        # legal.  The guard exists for tighter deployments, so it is exercised
        # with an explicit small limit.
        with self.assertRaises(ApiError) as ctx:
            bounding_box({"min_lat": 12.80, "min_lon": 80.00,
                          "max_lat": 13.30, "max_lon": 80.40}, max_span_deg=0.1)
        self.assertEqual(ctx.exception.code, "bbox_too_large")

    def test_city_wide_box_allowed_at_configured_limit(self):
        box = bounding_box({"min_lat": 12.80, "min_lon": 80.00,
                            "max_lat": 13.30, "max_lon": 80.40}, max_span_deg=1.0)
        self.assertEqual(box["max_lat"], 13.30)


class RouteTests(SimpleTestCase):

    def test_valid_route(self):
        points = route_points(
            {"route": [{"lat": 13.0067, "lon": 80.2206},
                       {"lat": 12.9675, "lon": 80.1490}]}, max_points=50)
        self.assertEqual(len(points), 2)
        self.assertEqual(points[0]["lat"], 13.0067)

    def test_long_spelling_accepted(self):
        points = route_points(
            {"route": [{"latitude": 13.0067, "longitude": 80.2206},
                       {"latitude": 12.9675, "longitude": 80.1490}]},
            max_points=50)
        self.assertEqual(len(points), 2)

    def test_single_point_route_rejected(self):
        with self.assertRaises(ApiError) as ctx:
            route_points({"route": [{"lat": 13.0, "lon": 80.2}]}, max_points=50)
        self.assertEqual(ctx.exception.code, "invalid_route")

    def test_too_many_points_rejected(self):
        route = [{"lat": 13.0 + i * 0.001, "lon": 80.2} for i in range(60)]
        with self.assertRaises(ApiError) as ctx:
            route_points({"route": route}, max_points=50)
        self.assertEqual(ctx.exception.code, "invalid_route")

    def test_route_point_without_lon(self):
        with self.assertRaises(ApiError) as ctx:
            route_points({"route": [{"lat": 13.0}, {"lat": 13.1, "lon": 80.2}]},
                         max_points=50)
        self.assertEqual(ctx.exception.code, "invalid_route")

    def test_route_must_be_a_list(self):
        with self.assertRaises(ApiError) as ctx:
            route_points({"route": "Guindy->Tambaram"}, max_points=50)
        self.assertEqual(ctx.exception.code, "invalid_type")


class PositiveKmTests(SimpleTestCase):

    def test_default(self):
        self.assertEqual(positive_km({}, "buffer_km", default=1.0, maximum=25.0), 1.0)

    def test_zero_rejected(self):
        with self.assertRaises(ApiError) as ctx:
            positive_km({"buffer_km": 0}, "buffer_km", default=1.0, maximum=25.0)
        self.assertEqual(ctx.exception.code, "out_of_range")

    def test_negative_rejected(self):
        with self.assertRaises(ApiError) as ctx:
            positive_km({"buffer_km": -2}, "buffer_km", default=1.0, maximum=25.0)
        self.assertEqual(ctx.exception.code, "out_of_range")

    def test_above_maximum_rejected(self):
        with self.assertRaises(ApiError) as ctx:
            positive_km({"buffer_km": 900}, "buffer_km", default=1.0, maximum=25.0)
        self.assertEqual(ctx.exception.code, "out_of_range")


class PoiRecordTests(SimpleTestCase):

    def test_minimal_valid_payload(self):
        record = poi_record({"name": "Test Hospital", "category": "hospital",
                             "latitude": 13.05, "longitude": 80.24})
        self.assertEqual(record["category"], "hospital")
        # provenance is preserved and never upgraded to "curated"
        self.assertEqual(record["source_type"], "generated")
        self.assertEqual(record["source"], "user_api_v1")

    def test_missing_name(self):
        with self.assertRaises(ApiError) as ctx:
            poi_record({"category": "hospital", "latitude": 13.05,
                        "longitude": 80.24})
        self.assertEqual(ctx.exception.code, "missing_field")

    def test_missing_category(self):
        with self.assertRaises(ApiError) as ctx:
            poi_record({"name": "Test", "latitude": 13.05, "longitude": 80.24})
        self.assertEqual(ctx.exception.code, "missing_field")

    def test_unknown_category_rejected(self):
        with self.assertRaises(ApiError) as ctx:
            poi_record({"name": "Test", "category": "spaceship",
                        "latitude": 13.05, "longitude": 80.24})
        self.assertEqual(ctx.exception.code, "unknown_category")

    def test_unknown_source_type_rejected(self):
        with self.assertRaises(ApiError) as ctx:
            poi_record({"name": "Test", "category": "hospital",
                        "latitude": 13.05, "longitude": 80.24,
                        "source_type": "definitely_real"})
        self.assertEqual(ctx.exception.code, "unknown_source_type")

    def test_coordinates_outside_chennai_rejected(self):
        with self.assertRaises(ApiError) as ctx:
            poi_record({"name": "Test", "category": "hospital",
                        "latitude": 28.61, "longitude": 77.20})
        self.assertEqual(ctx.exception.code, "outside_service_area")

    def test_explicit_id_preserved(self):
        record = poi_record({"id": "MYPOI1", "name": "Test",
                             "category": "park", "latitude": 13.05,
                             "longitude": 80.24})
        self.assertEqual(record["id"], "MYPOI1")

    def test_generated_id_used_when_absent(self):
        record = poi_record({"name": "Test", "category": "park",
                             "latitude": 13.05, "longitude": 80.24},
                            generated_id="USR00042")
        self.assertEqual(record["id"], "USR00042")

    def test_optional_fields_default_to_empty_strings(self):
        record = poi_record({"name": "Test", "category": "park",
                             "latitude": 13.05, "longitude": 80.24})
        self.assertEqual(record["locality"], "")
        self.assertEqual(record["address"], "")
