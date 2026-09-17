"""
ingestion.py -- the one way a JSON dataset becomes a queryable system.

    JSON  ->  validation  ->  POI objects  ->  projection  ->  SpatialQueryEngine

The projection step is NOT a separate line of code: it happens inside
POI.__post_init__ (structures/geometry.project), so by the time we hold POI
objects their x/y coordinates in the local Chennai plane already exist.  This
module makes that pipeline explicit and testable.

Nothing in here touches the frozen DSA core: it only *uses* SpatialQueryEngine.

Typical use (this is what the future Django backend will call):

    from giscore.data.ingestion import load_chennai_dataset, build_engine

    dataset = load_chennai_dataset()          # curated + generated demo file
    engine = build_engine(dataset)            # QuadTree + RTree + baselines
    result = engine.nearest_neighbor(13.0827, 80.2707, k=5, category="hospital")

CLI:
    python -m giscore.data.ingestion --dataset giscore/data/chennai_pois.json
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from ..queries.spatial_query_engine import SpatialQueryEngine
from ..structures.geometry import CHENNAI_LAT0, CHENNAI_LON0, project, unproject
from .poi_model import POI, CATEGORIES, CATEGORY_KEYS, SOURCE_TYPES
from .validation import (POIValidationError, ValidationReport, validate_file,
                         validate_records)

DATA_DIR = Path(__file__).resolve().parent

CURATED_DATASET_PATH = DATA_DIR / "chennai_pois.json"
DEMO_DATASET_PATH = DATA_DIR / "chennai_pois_demo.json"


# ======================================================================
# Dataset container
# ======================================================================

@dataclass
class ChennaiDataset:
    """A validated dataset: raw records, POI objects and the validation report."""

    path: Optional[Path]
    metadata: dict
    records: list[dict]
    pois: list[POI]
    report: ValidationReport

    # -- basic facts ----------------------------------------------------

    def __len__(self) -> int:
        return len(self.pois)

    @property
    def curated(self) -> list[POI]:
        return [poi for poi in self.pois if poi.source_type == "curated"]

    @property
    def generated(self) -> list[POI]:
        return [poi for poi in self.pois if poi.source_type == "generated"]

    def by_category(self, category: str) -> list[POI]:
        return [poi for poi in self.pois if poi.category == category]

    def count_by_category(self) -> dict[str, int]:
        counts = {key: 0 for key in CATEGORY_KEYS}
        for poi in self.pois:
            counts[poi.category] = counts.get(poi.category, 0) + 1
        return counts

    def count_by_source_type(self) -> dict[str, int]:
        counts = {key: 0 for key in SOURCE_TYPES}
        for poi in self.pois:
            counts[poi.source_type] = counts.get(poi.source_type, 0) + 1
        return counts

    def count_by_region(self) -> dict[str, int]:
        """Region counts come from the locality -> region map in the seed table."""
        from .chennai_seed import LOCALITIES

        name_to_region = {locality.name: locality.region
                          for locality in LOCALITIES.values()}
        counts: dict[str, int] = {}
        for poi in self.pois:
            region = name_to_region.get(poi.locality, "unmapped")
            counts[region] = counts.get(region, 0) + 1
        return counts

    def localities(self) -> list[str]:
        return sorted({poi.locality for poi in self.pois if poi.locality})

    def bounds(self) -> dict[str, float]:
        if not self.pois:
            return {}
        return {
            "min_latitude": min(poi.latitude for poi in self.pois),
            "max_latitude": max(poi.latitude for poi in self.pois),
            "min_longitude": min(poi.longitude for poi in self.pois),
            "max_longitude": max(poi.longitude for poi in self.pois),
            "min_x_km": min(poi.x for poi in self.pois),
            "max_x_km": max(poi.x for poi in self.pois),
            "min_y_km": min(poi.y for poi in self.pois),
            "max_y_km": max(poi.y for poi in self.pois),
        }

    def summary(self) -> dict:
        return {
            "path": str(self.path) if self.path else None,
            "dataset": self.metadata.get("dataset"),
            "total": len(self.pois),
            "curated": len(self.curated),
            "generated": len(self.generated),
            "by_category": self.count_by_category(),
            "by_source_type": self.count_by_source_type(),
            "by_region": self.count_by_region(),
            "localities": len(self.localities()),
            "bounds": self.bounds(),
            "validation": self.report.to_dict(),
            "projection_origin": {"latitude": CHENNAI_LAT0, "longitude": CHENNAI_LON0},
        }


# ======================================================================
# Loading
# ======================================================================

def load_json_document(path: str | Path) -> tuple[dict, list[dict]]:
    """Read the JSON file.  Accepts {"metadata":..., "pois":[...]} or a bare list."""
    document = json.loads(Path(path).read_text(encoding="utf-8"))
    if isinstance(document, dict) and "pois" in document:
        return document.get("metadata", {}), list(document["pois"])
    if isinstance(document, list):
        return {}, list(document)
    raise POIValidationError(f"{path}: expected a list of POIs or an object with 'pois'")


def records_to_pois(records: list[dict]) -> list[POI]:
    """Convert validated records to POI objects.

    File order is preserved: no sorting, no set iteration -- so the same file
    always yields the same POI order and therefore the same tree shapes.
    (POI.__post_init__ performs the lat/lon -> x/y projection.)
    """
    pois: list[POI] = []
    for record in records:
        pois.append(POI(
            poi_id=str(record["id"]),
            name=record["name"],
            category=record["category"],
            latitude=float(record["latitude"]),
            longitude=float(record["longitude"]),
            address=record.get("address", ""),
            locality=record.get("locality", ""),
            source=record.get("source", "unknown"),
            source_type=record.get("source_type", "curated"),
        ))
    return pois


def load_chennai_dataset(path: Optional[str | Path] = None,
                         strict: bool = True,
                         validate: bool = True) -> ChennaiDataset:
    """JSON -> validation -> POI objects -> projection.  The ingestion pipeline.

    strict=True  : raise POIValidationError if any ERROR is found
    validate=False: skip validation (only for trusted, already-checked data)
    """
    resolved = Path(path) if path else DEMO_DATASET_PATH
    if not resolved.exists():
        raise FileNotFoundError(
            f"dataset not found: {resolved}. Build it with "
            f"`python -m giscore.data.build_chennai_dataset`.")

    metadata, records = load_json_document(resolved)
    report = validate_records(records) if validate else ValidationReport(total=len(records))
    if strict and validate:
        report.raise_if_invalid()

    pois = records_to_pois(records)
    return ChennaiDataset(path=resolved, metadata=metadata, records=records,
                          pois=pois, report=report)


def build_engine(dataset: Optional[ChennaiDataset] = None,
                 path: Optional[str | Path] = None,
                 quad_capacity: int = 4,
                 quad_max_depth: int = 20,
                 rtree_max_entries: int = 8,
                 boundary_margin: float = 5.0,
                 **loader_kwargs) -> SpatialQueryEngine:
    """Ingested POIs -> SpatialQueryEngine (QuadTree + RTree + both baselines).

    The engine builds all four indexes itself; nothing about the algorithms is
    specialised for Chennai data.
    """
    if dataset is None:
        dataset = load_chennai_dataset(path, **loader_kwargs)
    engine = SpatialQueryEngine(
        dataset.pois,
        quad_capacity=quad_capacity,
        quad_max_depth=quad_max_depth,
        rtree_max_entries=rtree_max_entries,
        boundary_margin=boundary_margin,
    )
    return engine


def build_demo_engine(**kwargs) -> SpatialQueryEngine:
    """Convenience: engine built from the demo dataset (curated + generated)."""
    return build_engine(path=DEMO_DATASET_PATH, **kwargs)


def build_curated_engine(**kwargs) -> SpatialQueryEngine:
    """Convenience: engine built from the curated-only dataset."""
    return build_engine(path=CURATED_DATASET_PATH, **kwargs)


# ======================================================================
# CLI
# ======================================================================

def main(argv=None) -> int:  # pragma: no cover - CLI helper
    import argparse

    parser = argparse.ArgumentParser(description="Ingest and inspect a Chennai dataset")
    parser.add_argument("--dataset", default=str(DEMO_DATASET_PATH))
    parser.add_argument("--build-engine", action="store_true",
                        help="also build the spatial indexes and print their stats")
    args = parser.parse_args(argv)

    dataset = load_chennai_dataset(args.dataset)
    print(json.dumps(dataset.summary(), indent=2))
    if args.build_engine:
        engine = build_engine(dataset)
        print("\nengine stats:")
        print(json.dumps(engine.stats(), indent=2))
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
