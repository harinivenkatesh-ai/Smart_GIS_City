"""
test_geometry_projection.py -- CORRDINATE SYSTEM AUDIT.

Why this file exists
--------------------
The dataset stores real Chennai latitude/longitude, but the Quad Tree and the
R-Tree work on a flat (x, y) plane in kilometres.  If that conversion were
wrong, every "nearest hospital" answer would be wrong, so it is audited here
with MEASURED numbers instead of claims:

  1. project()/unproject() must round-trip.
  2. The scale factors must match the real size of a degree at Chennai's
     latitude (verified against the haversine formula).
  3. The planar distance error against haversine is MEASURED over many
     Chennai-scale point pairs and written to
     docs/measured_projection_accuracy.json -- the report quotes that file,
     not a guess.
  4. The ORDERING of nearest neighbours must match haversine ordering
     (this is what actually matters for kNN); the agreement rate is measured.

Run with:   python -m pytest giscore/tests/test_geometry_projection.py -v -s
"""

from __future__ import annotations

import json
import math
import random
from pathlib import Path

import pytest

from ..structures.geometry import (CHENNAI_LAT0, CHENNAI_LON0, KM_PER_DEG_LAT,
                                   distance, haversine_km, km_per_deg_lon,
                                   project, unproject, point_to_segment_distance_sq)
from ..data.poi_model import POI
from ..queries.baseline import brute_force_knn

DOCS_DIR = Path(__file__).resolve().parents[2] / "docs"


# ======================================================================
# 1. Round trip and scales
# ======================================================================

def test_project_unproject_round_trip():
    rng = random.Random(201)
    for _ in range(500):
        lat = rng.uniform(12.8, 13.3)
        lon = rng.uniform(80.0, 80.4)
        x, y = project(lat, lon)
        lat2, lon2 = unproject(x, y)
        assert abs(lat - lat2) < 1e-9
        assert abs(lon - lon2) < 1e-9


def test_origin_is_chennai_city_centre():
    x, y = project(CHENNAI_LAT0, CHENNAI_LON0)
    assert abs(x) < 1e-9 and abs(y) < 1e-9


def test_one_degree_of_latitude_is_about_111_km():
    planar = distance(*project(13.0, 80.2), *project(14.0, 80.2))
    true_km = haversine_km(13.0, 80.2, 14.0, 80.2)
    assert planar == pytest.approx(KM_PER_DEG_LAT, abs=0.5)
    assert abs(planar - true_km) / true_km < 0.005, \
        f"planar {planar:.3f} km vs haversine {true_km:.3f} km"


def test_one_degree_of_longitude_shrinks_with_cosine_of_latitude():
    """At Chennai's latitude a degree of longitude is shorter than a degree
    of latitude -- the projection must account for that."""
    expected = KM_PER_DEG_LAT * math.cos(math.radians(CHENNAI_LAT0))
    assert km_per_deg_lon(CHENNAI_LAT0) == pytest.approx(expected, rel=1e-12)
    assert expected < KM_PER_DEG_LAT

    planar = distance(*project(13.0, 80.0), *project(13.0, 81.0))
    true_km = haversine_km(13.0, 80.0, 13.0, 81.0)
    assert abs(planar - true_km) / true_km < 0.005


# ======================================================================
# 2. MEASURED accuracy over Chennai-scale point pairs
# ======================================================================

def test_measured_planar_vs_haversine_error_is_small():
    """Measure (not assume) how wrong the fast planar distance is."""
    rng = random.Random(202)
    errors = []
    for _ in range(5000):
        lat1 = rng.uniform(12.80, 13.35)
        lon1 = rng.uniform(80.00, 80.40)
        # Pairs up to ~60 km apart (the whole city plus surroundings).
        lat2 = lat1 + rng.uniform(-0.5, 0.5)
        lon2 = lon1 + rng.uniform(-0.5, 0.5)
        true_km = haversine_km(lat1, lon1, lat2, lon2)
        if true_km < 0.01:                       # skip degenerate pairs
            continue
        planar = distance(*project(lat1, lon1), *project(lat2, lon2))
        errors.append(abs(planar - true_km) / true_km)

    measurements = {
        "pairs_measured": len(errors),
        "max_relative_error": max(errors),
        "mean_relative_error": sum(errors) / len(errors),
        "max_relative_error_percent": 100.0 * max(errors),
        "mean_relative_error_percent": 100.0 * (sum(errors) / len(errors)),
        "note": "Measured over random pairs inside the Chennai bounding box "
                "(lat 12.80-13.35, lon 80.00-80.40), up to ~60 km apart.",
    }
    DOCS_DIR.mkdir(parents=True, exist_ok=True)
    (DOCS_DIR / "measured_projection_accuracy.json").write_text(
        json.dumps(measurements, indent=2), encoding="utf-8")

    print("\nMEASURED planar-vs-haversine error:", measurements)
    assert measurements["max_relative_error"] < 0.005, \
        "planar distance differs from haversine by more than 0.5% at city scale"


def test_measured_knn_ordering_matches_haversine():
    """The thing that actually matters: does the planar metric rank POIs the
    same way haversine does?  Measured, then asserted."""
    rng = random.Random(203)
    pois: list[POI] = []
    for i in range(800):
        lat = rng.uniform(12.85, 13.30)
        lon = rng.uniform(80.05, 80.35)
        pois.append(POI(poi_id=f"CH{i:04d}", name=f"Chennai POI {i}",
                        category="hospital", latitude=lat, longitude=lon))

    trials = 300
    identical = 0
    for _ in range(trials):
        lat = rng.uniform(12.85, 13.30)
        lon = rng.uniform(80.05, 80.35)
        planar_result = brute_force_knn(pois, *project(lat, lon), 10)
        haversine_result = sorted(
            ((poi.haversine_to(lat, lon), poi.poi_id) for poi in pois),
            key=lambda item: item[0])[:10]
        if [poi.poi_id for poi, _ in planar_result] == [pid for _, pid in haversine_result]:
            identical += 1

    agreement = identical / trials
    print(f"\nMEASURED kNN ordering agreement (planar vs haversine): "
          f"{identical}/{trials} = {100 * agreement:.2f}%")
    assert identical == trials, \
        "planar and haversine rankings disagree -- the projection is unsafe for kNN"


# ======================================================================
# 3. Geometry helpers used by the route filter
# ======================================================================

def test_point_to_segment_distance_cases():
    # Perpendicular foot falls inside the segment: distance is the height.
    assert point_to_segment_distance_sq(1.0, 2.0, 0.0, 0.0, 2.0, 0.0) == pytest.approx(4.0)
    # Foot falls before A: closest point is A.
    assert point_to_segment_distance_sq(-3.0, 0.0, 0.0, 0.0, 2.0, 0.0) == pytest.approx(9.0)
    # Foot falls after B: closest point is B.
    assert point_to_segment_distance_sq(5.0, 0.0, 0.0, 0.0, 2.0, 0.0) == pytest.approx(9.0)
    # Degenerate segment (a point).
    assert point_to_segment_distance_sq(3.0, 4.0, 0.0, 0.0, 0.0, 0.0) == pytest.approx(25.0)
    # Diagonal segment, point on the line: zero.
    assert point_to_segment_distance_sq(1.0, 1.0, 0.0, 0.0, 2.0, 2.0) == pytest.approx(0.0)


def test_point_to_segment_matches_haversine_free_reference():
    """Cross-check the segment distance with an independent brute sampling."""
    ax, ay, bx, by = 0.0, 0.0, 10.0, 4.0
    px, py = 3.0, 7.0
    exact = math.sqrt(point_to_segment_distance_sq(px, py, ax, ay, bx, by))
    sampled = min(math.hypot(px - (ax + t * (bx - ax)), py - (ay + t * (by - ay)))
                  for t in [i / 20000 for i in range(20001)])
    assert abs(exact - sampled) < 1e-3
