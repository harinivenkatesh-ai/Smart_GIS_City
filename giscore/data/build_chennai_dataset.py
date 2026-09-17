"""
build_chennai_dataset.py -- turn the curated seed table into JSON datasets.

It writes two files:

    giscore/data/chennai_pois.json        CURATED ONLY
        Real, publicly known Chennai places.  Small, honest, good for showing
        that the system works on real-world-shaped data.

    giscore/data/chennai_pois_demo.json   CURATED + GENERATED
        The curated set plus synthetic POIs scattered around the same locality
        anchors, so the map looks like a real city and the UI has something to
        search.  Every synthetic record has source_type = "generated" and says
        so in its name and description.

DETERMINISM
-----------
No timestamps, no uncontrolled randomness, no set/dict iteration over
unordered data:
    * the curated table is literal data in chennai_seed.py;
    * synthetic points come from random.Random(SEED) with a FIXED seed;
    * localities and categories are iterated in sorted order.
Running this script twice therefore produces byte-identical files, which the
test suite verifies.

SCOPE OF THE SYNTHETIC EXPANSION
--------------------------------
This generator exists ONLY for the Chennai demo dataset.  It does NOT replace
and does NOT touch the algorithm benchmarking generators in
poi_model.py (generate_random_pois / generate_clustered_pois) that the measured
benchmarks are based on.

Usage:
    python -m giscore.data.build_chennai_dataset
    python -m giscore.data.build_chennai_dataset --demo-size 5000 --seed 20260911
"""

from __future__ import annotations

import argparse
import json
import math
import random
from pathlib import Path
from typing import Optional

from ..structures.geometry import KM_PER_DEG_LAT, km_per_deg_lon, project, unproject
from .chennai_seed import CURATED_POIS, LOCALITIES, curated_category_prefixes
from .poi_model import CATEGORIES, CATEGORY_KEYS, CHENNAI_BOUNDS

DATA_DIR = Path(__file__).resolve().parent

DEFAULT_SEED = 20260911
DEFAULT_DEMO_SIZE = 2000
CURATED_SOURCE = "curated_manual_v1"

# Names used for synthetic POIs: deliberately generic so that nobody mistakes
# them for a real branch of a real chain.
GENERATED_NAME_TEMPLATES: dict[str, list[str]] = {
    "hospital": ["Community Clinic", "Family Health Centre", "Neighbourhood Hospital"],
    "school": ["Matriculation School", "Primary School", "Higher Secondary School"],
    "police_station": ["Police Outpost", "Traffic Police Post", "Police Booth"],
    "bus_stop": ["Bus Stop", "Bus Shelter", "MTC Bus Stop"],
    "park": ["Neighbourhood Park", "Corporation Park", "Playground"],
    "ev_station": ["EV Charging Point", "EV Fast Charger", "EV Charging Bay"],
    "pharmacy": ["Medical Store", "Pharmacy", "Chemist"],
    "supermarket": ["Provision Store", "Supermarket", "Department Store"],
    "restaurant": ["Mess and Restaurant", "Family Restaurant", "Cafe"],
    "public_utility": ["Public Facility", "Utility Office", "Service Centre"],
}

# Extra safety margin so generated points stay inside the documented bounds.
_JITTER_SIGMA_KM = 1.1          # spread of generated points around an anchor
_MAX_JITTER_KM = 3.0            # hard cut-off: a generated POI stays plausible
_CO_LOCATED_CLUSTERS = 10       # groups sharing EXACTLY the same coordinate
_CO_LOCATED_SIZE = 3


# ======================================================================
# Curated records
# ======================================================================

def build_curated_records() -> list[dict]:
    """Convert the seed table into schema-conformant records.

    Order is the literal order of CURATED_POIS (already grouped by category),
    and ids are assigned from that order -- so the output is deterministic.
    """
    prefixes = curated_category_prefixes()
    counters: dict[str, int] = {}
    records: list[dict] = []

    for name, category, locality_key, latitude, longitude, description in CURATED_POIS:
        if category not in CATEGORIES:
            raise ValueError(f"unknown category '{category}' for {name!r}")
        if locality_key not in LOCALITIES:
            raise ValueError(f"unknown locality '{locality_key}' for {name!r}")
        counters[category] = counters.get(category, 0) + 1
        poi_id = f"{prefixes[category]}{counters[category]:03d}"
        records.append({
            "id": poi_id,
            "name": name,
            "category": category,
            "latitude": round(float(latitude), 6),
            "longitude": round(float(longitude), 6),
            "locality": LOCALITIES[locality_key].name,
            "address": description,
            "source": CURATED_SOURCE,
            "source_type": "curated",
        })
    return records


# ======================================================================
# Generated (synthetic) records
# ======================================================================

def _jitter_point(rng: random.Random, latitude: float, longitude: float) -> tuple[float, float]:
    """Move a point by a bounded Gaussian offset, expressed in kilometres."""
    while True:
        dx_km = rng.gauss(0.0, _JITTER_SIGMA_KM)
        dy_km = rng.gauss(0.0, _JITTER_SIGMA_KM)
        if math.hypot(dx_km, dy_km) <= _MAX_JITTER_KM:
            break
    # Convert kilometres back to degrees at this latitude.
    new_lat = latitude + dy_km / KM_PER_DEG_LAT
    new_lon = longitude + dx_km / km_per_deg_lon(latitude)
    # Clamp to the documented Chennai bounding box.
    new_lat = min(max(new_lat, CHENNAI_BOUNDS["min_latitude"]), CHENNAI_BOUNDS["max_latitude"])
    new_lon = min(max(new_lon, CHENNAI_BOUNDS["min_longitude"]), CHENNAI_BOUNDS["max_longitude"])
    return round(new_lat, 6), round(new_lon, 6)


def build_generated_records(count: int, seed: int = DEFAULT_SEED,
                            start_index: int = 1) -> list[dict]:
    """Create `count` synthetic POIs spread over every locality anchor.

    Deterministic: fixed seed, sorted locality order, round-robin categories.
    """
    if count <= 0:
        return []

    rng = random.Random(seed)
    locality_keys = sorted(LOCALITIES.keys())          # sorted => deterministic
    records: list[dict] = []
    source = f"generated_demo_v1_seed{seed}"

    # (1) co-located groups: several POIs at EXACTLY the same coordinate, which
    #     is realistic (a mall with a pharmacy, a store and a charger) and
    #     exercises duplicate-coordinate handling end to end.
    generated = 0
    for cluster_index in range(min(_CO_LOCATED_CLUSTERS, max(0, count // _CO_LOCATED_SIZE))):
        anchor_key = locality_keys[cluster_index * 7 % len(locality_keys)]
        anchor = LOCALITIES[anchor_key]
        for offset in range(_CO_LOCATED_SIZE):
            if generated >= count:
                break
            category = CATEGORY_KEYS[(cluster_index * 3 + offset) % len(CATEGORY_KEYS)]
            templates = GENERATED_NAME_TEMPLATES[category]
            template = templates[(cluster_index + offset) % len(templates)]
            records.append({
                "id": f"GEN{start_index + generated:05d}",
                "name": f"{template} (demo {cluster_index + 1}.{offset + 1}) - {anchor.name}",
                "category": category,
                "latitude": round(anchor.latitude, 6),
                "longitude": round(anchor.longitude, 6),
                "locality": anchor.name,
                "address": ("Synthetic demo POI co-located with other demo POIs at the "
                            "same coordinate. Not a real facility."),
                "source": source,
                "source_type": "generated",
            })
            generated += 1

    # (2) the rest: jittered around locality anchors, round-robin over
    #     localities AND categories so the coverage stays even.
    index = 0
    while generated < count:
        anchor = LOCALITIES[locality_keys[index % len(locality_keys)]]
        category = CATEGORY_KEYS[(index // len(locality_keys)) % len(CATEGORY_KEYS)]
        templates = GENERATED_NAME_TEMPLATES[category]
        template = templates[index % len(templates)]
        latitude, longitude = _jitter_point(rng, anchor.latitude, anchor.longitude)
        records.append({
            "id": f"GEN{start_index + generated:05d}",
            "name": f"{template} (demo) - {anchor.name}",
            "category": category,
            "latitude": latitude,
            "longitude": longitude,
            "locality": anchor.name,
            "address": ("Synthetic demo POI generated near this locality anchor. "
                        "Not a real facility."),
            "source": source,
            "source_type": "generated",
        })
        generated += 1
        index += 1

    return records


# ======================================================================
# Dataset assembly
# ======================================================================

def summarise(records: list[dict]) -> dict:
    """Counts by category / provenance / region, plus the bounding box."""
    by_category: dict[str, int] = {}
    by_source_type: dict[str, int] = {}
    by_region: dict[str, int] = {}
    localities: set[str] = set()

    name_to_region = {locality.name: locality.region for locality in LOCALITIES.values()}
    for record in records:
        by_category[record["category"]] = by_category.get(record["category"], 0) + 1
        by_source_type[record["source_type"]] = by_source_type.get(record["source_type"], 0) + 1
        region = name_to_region.get(record.get("locality", ""), "unknown")
        by_region[region] = by_region.get(region, 0) + 1
        localities.add(record.get("locality", ""))

    latitudes = [record["latitude"] for record in records]
    longitudes = [record["longitude"] for record in records]
    return {
        "total": len(records),
        "by_category": dict(sorted(by_category.items())),
        "by_source_type": dict(sorted(by_source_type.items())),
        "by_region": dict(sorted(by_region.items())),
        "localities": len(localities),
        "bounds": {
            "min_latitude": min(latitudes), "max_latitude": max(latitudes),
            "min_longitude": min(longitudes), "max_longitude": max(longitudes),
        },
    }


def build_dataset_docs(records: list[dict], *, name: str, description: str,
                       seed: int) -> dict:
    """Wrap records in the on-disk JSON structure (metadata + pois)."""
    curated = sum(1 for record in records if record["source_type"] == "curated")
    generated = sum(1 for record in records if record["source_type"] == "generated")
    return {
        "metadata": {
            "dataset": name,
            "description": description,
            "schema_version": "1.0",
            "generator": "giscore.data.build_chennai_dataset",
            "seed": seed,
            "curated_count": curated,
            "generated_count": generated,
            "summary": summarise(records),
            "provenance_note": (
                "source_type='curated' entries are real, publicly known Chennai "
                "places with approximate locality-level coordinates (+/- 0.3-1.0 km); "
                "they are not survey data. source_type='generated' entries are "
                "synthetic demo data and are not real-world facts."),
            "coordinate_note": (
                "latitude/longitude in degrees (WGS84-like). The application "
                "projects them to a local planar x/y in kilometres centred on "
                "Chennai (see giscore/structures/geometry.py)."),
        },
        "pois": records,
    }


def write_json(path: Path, document: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(document, indent=2, ensure_ascii=False) + "\n",
                    encoding="utf-8")


def build(demo_size: int = DEFAULT_DEMO_SIZE, seed: int = DEFAULT_SEED,
          curated_path: Optional[Path] = None,
          demo_path: Optional[Path] = None) -> tuple[dict, dict]:
    """Build both datasets and write them to disk. Returns the two documents."""
    curated_records = build_curated_records()
    curated_doc = build_dataset_docs(
        curated_records, name="chennai_pois_curated",
        description="Curated real-world Chennai landmarks only (approximate "
                    "locality-level coordinates).",
        seed=seed)
    write_json(curated_path or (DATA_DIR / "chennai_pois.json"), curated_doc)

    generated_count = max(0, demo_size - len(curated_records))
    generated_records = build_generated_records(
        generated_count, seed=seed, start_index=1)
    demo_records = curated_records + generated_records
    demo_doc = build_dataset_docs(
        demo_records, name="chennai_pois_demo",
        description="Curated landmarks plus a synthetic expansion for UI "
                    "demonstration and integration testing.",
        seed=seed)
    write_json(demo_path or (DATA_DIR / "chennai_pois_demo.json"), demo_doc)
    return curated_doc, demo_doc


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Build the Chennai POI datasets")
    parser.add_argument("--demo-size", type=int, default=DEFAULT_DEMO_SIZE,
                        help="total POIs in the demo dataset (curated + generated)")
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--curated-out", default=str(DATA_DIR / "chennai_pois.json"))
    parser.add_argument("--demo-out", default=str(DATA_DIR / "chennai_pois_demo.json"))
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args(argv)

    curated_doc, demo_doc = build(
        demo_size=args.demo_size, seed=args.seed,
        curated_path=Path(args.curated_out), demo_path=Path(args.demo_out))

    if not args.quiet:
        for document, path in ((curated_doc, args.curated_out), (demo_doc, args.demo_out)):
            summary = document["metadata"]["summary"]
            print(f"\nwrote {path}")
            print(f"  total={summary['total']}  "
                  f"curated={document['metadata']['curated_count']}  "
                  f"generated={document['metadata']['generated_count']}  "
                  f"localities={summary['localities']}")
            print(f"  by category: {summary['by_category']}")
            print(f"  by region:   {summary['by_region']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
