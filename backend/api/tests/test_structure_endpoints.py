"""Tests for the three read-only additions:

    GET /api/structure/quadtree   -- real Quad Tree cells
    GET /api/structure/rtree      -- real R-Tree MBRs
    GET /api/pois                 -- compact POI layer for the map

The most important test here is `test_trace_ids_are_subsets_of_the_structure`:
the whole DSA visualisation depends on `QueryTrace` node ids being the same ids
these endpoints return.  If that ever drifts, the frontend would highlight
nothing -- so it is asserted, not assumed.

These endpoints only WALK the frozen structures; nothing is rebuilt and no
algorithm is modified.
"""

from __future__ import annotations

import json

from django.test import SimpleTestCase, Client

from api import services
from api.services import engine_manager

CENTRAL_LAT, CENTRAL_LON = 13.0827, 80.2707
INSERT_LAT, INSERT_LON = 12.7900, 80.0500


def body(response) -> dict:
    return json.loads(response.content.decode("utf-8"))


def _min_distance_km(cell: dict, x: float, y: float) -> float:
    """Distance from a point to a cell rectangle -- the same measure the engine
    uses (`Rectangle.min_distance_sq_to_point`), recomputed here in km."""
    dx = max(cell["min_x"] - x, 0.0, x - cell["max_x"])
    dy = max(cell["min_y"] - y, 0.0, y - cell["max_y"])
    return (dx * dx + dy * dy) ** 0.5


class StructureTestCase(SimpleTestCase):

    def setUp(self) -> None:
        self.client = Client()
        services.warm_up()


class QuadTreeStructureTests(StructureTestCase):

    def test_endpoint_returns_the_real_tree(self):
        response = self.client.get("/api/structure/quadtree")
        self.assertEqual(response.status_code, 200)
        payload = body(response)
        self.assertEqual(payload["structure"], "quadtree")
        self.assertEqual(payload["label"], "Quad Tree")
        self.assertIn("x_km", payload["coordinate_system"])
        self.assertGreater(payload["returned_nodes"], 0)
        self.assertEqual(payload["returned_nodes"], len(payload["nodes"]))

    def test_node_shape_has_everything_the_frontend_needs(self):
        node = body(self.client.get("/api/structure/quadtree"))["nodes"][0]
        for key in ("id", "parent_id", "min_x", "min_y", "max_x", "max_y",
                    "depth", "points", "leaf", "quadrant"):
            self.assertIn(key, node)

    def test_node_ids_are_unique_and_the_root_is_identifiable(self):
        payload = body(self.client.get("/api/structure/quadtree"))
        ids = [node["id"] for node in payload["nodes"]]
        self.assertEqual(len(ids), len(set(ids)), "node ids must be unique")
        roots = [node for node in payload["nodes"] if node["parent_id"] is None]
        self.assertEqual(len(roots), 1)
        self.assertEqual(roots[0]["depth"], 0)
        self.assertEqual(roots[0]["points"], payload["stats"]["size"])
        self.assertTrue(roots[0]["leaf"] is False or payload["stats"]["size"] <= 4)

    def test_bounds_are_consistent_with_the_poi_layer(self):
        tree = body(self.client.get("/api/structure/quadtree"))
        pois = body(self.client.get("/api/pois"))
        root = tree["root"]
        for poi in pois["pois"]:
            self.assertTrue(root["min_x"] - 0.01 <= poi["x_km"] <= root["max_x"] + 0.01,
                            f"{poi['id']} outside the Quad Tree root")
            self.assertTrue(root["min_y"] - 0.01 <= poi["y_km"] <= root["max_y"] + 0.01)

    def test_all_nodes_lie_inside_their_parent(self):
        payload = body(self.client.get("/api/structure/quadtree"))
        by_id = {node["id"]: node for node in payload["nodes"]}
        checked = 0
        for node in payload["nodes"]:
            parent = by_id.get(node["parent_id"]) if node["parent_id"] else None
            if parent is None:
                continue
            self.assertGreaterEqual(node["min_x"], parent["min_x"] - 0.001)
            self.assertGreaterEqual(node["min_y"], parent["min_y"] - 0.001)
            self.assertLessEqual(node["max_x"], parent["max_x"] + 0.001)
            self.assertLessEqual(node["max_y"], parent["max_y"] + 0.001)
            checked += 1
        self.assertGreater(checked, 0)

    def test_max_depth_filter_reduces_the_payload(self):
        full = body(self.client.get("/api/structure/quadtree"))
        shallow = body(self.client.get("/api/structure/quadtree?max_depth=2"))
        self.assertLess(shallow["returned_nodes"], full["returned_nodes"])
        self.assertEqual(shallow["max_depth_filter"], 2)
        self.assertTrue(all(node["depth"] <= 2 for node in shallow["nodes"]))

    def test_invalid_max_depth_is_rejected(self):
        for value in ("abc", "-1", "99"):
            response = self.client.get(f"/api/structure/quadtree?max_depth={value}")
            self.assertEqual(response.status_code, 400, f"max_depth={value}")
            self.assertIn(body(response)["error"]["code"],
                          {"invalid_type", "out_of_range"})

    def test_stats_match_the_engine(self):
        payload = body(self.client.get("/api/structure/quadtree"))
        engine_stats = engine_manager.engine.quadtree.stats()
        self.assertEqual(payload["stats"]["nodes"], engine_stats["nodes"])
        self.assertEqual(payload["stats"]["capacity"], engine_stats["capacity"])
        self.assertEqual(payload["stats"]["max_depth"], engine_stats["max_depth"])
        self.assertEqual(payload["total_nodes"], engine_stats["nodes"])


class RTreeStructureTests(StructureTestCase):

    def test_endpoint_returns_the_real_tree(self):
        response = self.client.get("/api/structure/rtree")
        self.assertEqual(response.status_code, 200)
        payload = body(response)
        self.assertEqual(payload["structure"], "rtree")
        self.assertEqual(payload["label"], "R-Tree")
        self.assertGreater(payload["returned_nodes"], 0)
        self.assertEqual(payload["returned_nodes"], len(payload["nodes"]))
        self.assertEqual(payload["parameters"]["max_entries"], 8)   # frozen M

    def test_node_shape(self):
        payload = body(self.client.get("/api/structure/rtree"))
        internal = next(node for node in payload["nodes"] if not node["leaf"])
        leaf = next(node for node in payload["nodes"] if node["leaf"])
        for node in (internal, leaf):
            for key in ("id", "parent_id", "min_x", "min_y", "max_x", "max_y",
                        "level", "entries", "leaf"):
                self.assertIn(key, node)
        self.assertIn("children", internal)
        self.assertIn("poi_ids", leaf)
        self.assertTrue(all(isinstance(pid, str) for pid in leaf["poi_ids"]))

    def test_levels_form_a_tree_from_the_root(self):
        payload = body(self.client.get("/api/structure/rtree"))
        by_id = {node["id"]: node for node in payload["nodes"]}
        roots = [node for node in payload["nodes"] if node["parent_id"] is None]
        self.assertEqual(len(roots), 1)
        self.assertEqual(roots[0]["level"], 0)
        for node in payload["nodes"]:
            if node["parent_id"] is None:
                continue
            self.assertEqual(node["level"], by_id[node["parent_id"]]["level"] + 1)
        self.assertEqual(max(node["level"] for node in payload["nodes"]),
                         payload["height"] - 1)

    def test_leaf_poi_ids_cover_every_poi_exactly_once(self):
        tree = body(self.client.get("/api/structure/rtree"))
        collected = []
        for node in tree["nodes"]:
            if node["leaf"]:
                collected.extend(node["poi_ids"])
        engine_pois = engine_manager.engine.pois
        self.assertEqual(len(collected), len(set(collected)),
                         "a POI must live in exactly one leaf")
        self.assertEqual(sorted(collected),
                         sorted(poi.poi_id for poi in engine_pois))

    def test_children_reference_real_nodes(self):
        payload = body(self.client.get("/api/structure/rtree"))
        ids = {node["id"] for node in payload["nodes"]}
        for node in payload["nodes"]:
            for child in node.get("children", []):
                self.assertIn(child, ids)

    def test_max_level_filter(self):
        full = body(self.client.get("/api/structure/rtree"))
        shallow = body(self.client.get("/api/structure/rtree?max_level=1"))
        self.assertLess(shallow["returned_nodes"], full["returned_nodes"])
        self.assertTrue(all(node["level"] <= 1 for node in shallow["nodes"]))

    def test_invalid_max_level_is_rejected(self):
        response = self.client.get("/api/structure/rtree?max_level=abc")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(body(response)["error"]["code"], "invalid_type")


class TraceCorrespondenceTests(StructureTestCase):
    """The guarantee the DSA visualisation rests on."""

    def test_trace_ids_are_subsets_of_the_structure(self):
        tree = body(self.client.get("/api/structure/quadtree"))
        node_ids = {node["id"] for node in tree["nodes"]}
        response = self.client.get("/api/query/trace",
                                   {"lat": CENTRAL_LAT, "lon": CENTRAL_LON,
                                    "k": 5, "index": "quadtree"})
        self.assertEqual(response.status_code, 200)
        trace = body(response)["trace"]
        self.assertGreater(len(trace["visited_nodes"]), 0)
        for node_id in trace["visited_nodes"] + trace["pruned_nodes"]:
            self.assertIn(node_id, node_ids,
                          f"trace node {node_id} is not a real Quad Tree node")

    def test_rtree_trace_ids_are_subsets_of_the_structure(self):
        tree = body(self.client.get("/api/structure/rtree"))
        node_ids = {node["id"] for node in tree["nodes"]}
        response = self.client.get("/api/query/trace",
                                   {"lat": CENTRAL_LAT, "lon": CENTRAL_LON,
                                    "k": 5, "index": "rtree"})
        trace = body(response)["trace"]
        self.assertGreater(len(trace["visited_nodes"]), 0)
        for node_id in trace["visited_nodes"] + trace["pruned_nodes"]:
            self.assertIn(node_id, node_ids,
                          f"trace node {node_id} is not a real R-Tree node")

    def test_visited_and_pruned_never_overlap(self):
        for index in ("quadtree", "rtree"):
            response = self.client.get("/api/query/trace",
                                       {"lat": CENTRAL_LAT, "lon": CENTRAL_LON,
                                        "k": 5, "index": index})
            trace = body(response)["trace"]
            self.assertEqual(len(set(trace["visited_nodes"])
                                 & set(trace["pruned_nodes"])), 0, index)

    def test_visited_leaves_lie_inside_the_search_radius(self):
        """Branch-and-bound invariant: a leaf is only opened if it CAN win.

        A node is opened when its rectangle is no farther than the current k-th
        best answer, so in the end every visited leaf must be within the final
        k-th best distance of the query point.  This is the difference between
        a real visualisation and a decorative one: the highlighted cells are
        provably the ones that could have contained an answer.

        NOTE: a visited leaf does NOT have to *contain* the query point -- the
        nearest 5 hospitals can sit in the neighbouring cell.  Containment is
        the wrong invariant; "within the search radius" is the right one.
        """
        tree = body(self.client.get("/api/structure/quadtree"))
        by_id = {node["id"]: node for node in tree["nodes"]}
        trace = body(self.client.get("/api/query/trace",
                                     {"lat": CENTRAL_LAT, "lon": CENTRAL_LON,
                                      "k": 5, "index": "quadtree"}))["trace"]
        radius = max(result["distance_km"] for result in
                     body(self.client.get("/api/query/trace",
                                          {"lat": CENTRAL_LAT, "lon": CENTRAL_LON,
                                           "k": 5, "index": "quadtree"}))["results"])
        visited_leaves = [by_id[node_id] for node_id in trace["visited_nodes"]
                          if by_id[node_id]["leaf"]]
        self.assertGreater(len(visited_leaves), 0)
        for cell in visited_leaves:
            self.assertLessEqual(_min_distance_km(cell, 0.0, 0.0), radius + 1e-6,
                                 f"visited leaf {cell['id']} is outside the "
                                 f"search radius {radius:.3f} km")

    def test_pruned_nodes_lie_outside_the_search_radius(self):
        """The mirror invariant: a pruned node could NOT have improved the answer."""
        tree = body(self.client.get("/api/structure/quadtree"))
        by_id = {node["id"]: node for node in tree["nodes"]}
        response = body(self.client.get("/api/query/trace",
                                        {"lat": CENTRAL_LAT, "lon": CENTRAL_LON,
                                         "k": 5, "index": "quadtree"}))
        trace = response["trace"]
        radius = max(result["distance_km"] for result in response["results"])
        self.assertGreater(len(trace["pruned_nodes"]), 0)
        for node_id in trace["pruned_nodes"]:
            cell = by_id[node_id]
            self.assertGreaterEqual(_min_distance_km(cell, 0.0, 0.0), radius - 1e-6,
                                    f"pruned node {node_id} was within the search radius")

    def test_the_cell_containing_the_query_point_is_visited(self):
        """The one cell that must always be opened: the one holding the query."""
        tree = body(self.client.get("/api/structure/quadtree"))
        trace = body(self.client.get("/api/query/trace",
                                     {"lat": CENTRAL_LAT, "lon": CENTRAL_LON,
                                      "k": 5, "index": "quadtree"}))["trace"]
        containers = [node["id"] for node in tree["nodes"]
                      if node["leaf"] and node["min_x"] <= 0.0 <= node["max_x"]
                      and node["min_y"] <= 0.0 <= node["max_y"]]
        self.assertEqual(len(containers), 1)
        self.assertIn(containers[0], trace["visited_nodes"])

    def test_linear_index_reports_no_nodes(self):
        """The baseline must honestly show zero pruning and a full scan."""
        response = self.client.get("/api/query/trace",
                                   {"lat": CENTRAL_LAT, "lon": CENTRAL_LON,
                                    "k": 5, "index": "linear"})
        trace = body(response)["trace"]
        self.assertEqual(trace["nodes_visited"], 0)
        self.assertEqual(trace["nodes_pruned"], 0)
        # every live POI is examined -- including POIs inserted by earlier tests
        self.assertEqual(trace["points_examined"], len(engine_manager.engine.pois))


class PoiListTests(StructureTestCase):

    def test_returns_every_live_poi(self):
        payload = body(self.client.get("/api/pois"))
        self.assertEqual(response_status_ok := payload["total"], len(engine_manager.engine.pois))
        self.assertEqual(payload["count"], payload["total"])
        self.assertEqual(payload["returned"], payload["total"])
        self.assertTrue(response_status_ok)

    def test_compact_shape(self):
        poi = body(self.client.get("/api/pois"))["pois"][0]
        for key in ("id", "name", "category", "latitude", "longitude",
                    "locality", "source", "source_type", "user_added",
                    "x_km", "y_km"):
            self.assertIn(key, poi)
        # colours/labels are NOT duplicated here -- they come from /api/categories
        self.assertNotIn("color", poi)

    def test_category_filter(self):
        payload = body(self.client.get("/api/pois?category=hospital"))
        self.assertGreater(payload["count"], 0)
        self.assertLess(payload["count"], payload["total"])
        self.assertTrue(all(poi["category"] == "hospital" for poi in payload["pois"]))

    def test_source_type_filter(self):
        payload = body(self.client.get("/api/pois?source_type=curated"))
        self.assertEqual(payload["count"], 186)
        self.assertTrue(all(poi["source_type"] == "curated" for poi in payload["pois"]))

    def test_limit(self):
        payload = body(self.client.get("/api/pois?limit=25"))
        self.assertEqual(payload["returned"], 25)
        self.assertEqual(payload["limit"], 25)

    def test_filters_combine(self):
        payload = body(self.client.get("/api/pois?category=park&source_type=curated"))
        self.assertGreater(payload["count"], 0)
        for poi in payload["pois"]:
            self.assertEqual(poi["category"], "park")
            self.assertEqual(poi["source_type"], "curated")

    def test_unknown_category_is_rejected(self):
        response = self.client.get("/api/pois?category=spaceship")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(body(response)["error"]["code"], "unknown_category")

    def test_unknown_source_type_is_rejected(self):
        response = self.client.get("/api/pois?source_type=definitely_real")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(body(response)["error"]["code"], "unknown_source_type")

    def test_invalid_limit_is_rejected(self):
        for value in ("0", "-5", "999999", "abc"):
            response = self.client.get(f"/api/pois?limit={value}")
            self.assertEqual(response.status_code, 400, f"limit={value}")
            self.assertIn(body(response)["error"]["code"],
                          {"invalid_type", "out_of_range"})

    def test_inserted_poi_appears_in_the_listing(self):
        before = body(self.client.get("/api/pois"))["total"]
        response = self.client.post("/api/poi",
                                    data=json.dumps({
                                        "id": "STRUCTEST001",
                                        "name": "Structure Test POI",
                                        "category": "park",
                                        "latitude": INSERT_LAT,
                                        "longitude": INSERT_LON}),
                                    content_type="application/json")
        self.assertEqual(response.status_code, 201)
        payload = body(self.client.get("/api/pois"))
        self.assertEqual(payload["total"], before + 1)
        inserted = next(poi for poi in payload["pois"] if poi["id"] == "STRUCTEST001")
        self.assertTrue(inserted["user_added"])
        self.assertEqual(inserted["source_type"], "generated")

    def test_inserted_poi_is_reachable_from_the_tree_leaf(self):
        self.client.post("/api/poi",
                         data=json.dumps({"id": "STRUCTEST002",
                                          "name": "Structure Test POI 2",
                                          "category": "park",
                                          "latitude": INSERT_LAT,
                                          "longitude": INSERT_LON}),
                         content_type="application/json")
        tree = body(self.client.get("/api/structure/rtree"))
        leaf_ids = []
        for node in tree["nodes"]:
            if node["leaf"]:
                leaf_ids.extend(node["poi_ids"])
        self.assertIn("STRUCTEST002", leaf_ids)

    def test_payload_is_json_safe(self):
        body(self.client.get("/api/pois"))        # parsing already proves it
        body(self.client.get("/api/structure/quadtree"))
        body(self.client.get("/api/structure/rtree"))
