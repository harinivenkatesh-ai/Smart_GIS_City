"""
validation.py -- schema and sanity checks for POI records.

Everything that enters the system from a JSON file goes through here first:

    JSON  ->  validate_records()  ->  POI objects  ->  projection  ->  engine

WHAT IS AN ERROR AND WHAT IS A WARNING
--------------------------------------
ERROR (the dataset is rejected in strict mode):
    * missing required field (id, name, category, latitude, longitude)
    * duplicate POI id
    * non-numeric, NaN or infinite coordinate
    * latitude/longitude outside the legal global range
    * unknown category
    * unknown or missing source_type / source   (provenance is mandatory: we
      must never be unable to say whether a POI is real or synthetic)

WARNING (the dataset loads, but we tell you):
    * a POI outside the documented Chennai bounding box (the dataset is meant
      to be Chennai, so this usually means a typo)
    * unexpected extra keys

EXPLICITLY ALLOWED (not an error, not a warning):
    * DUPLICATE COORDINATES.  Several real POIs can share one address (a mall
      with a pharmacy, a supermarket and a charger), and the whole point of the
      duplicate-coordinate tests in the DSA core is that the trees must cope
      with it.  Duplicate coordinates are COUNTED and reported, never rejected.

Run standalone:  python -m giscore.data.validation giscore/data/chennai_pois.json
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Optional

from .poi_model import (CATEGORIES, CATEGORY_KEYS, CHENNAI_BOUNDS, SOURCE_TYPES,
                        DEFAULT_SOURCE_TYPE)

REQUIRED_FIELDS = ("id", "name", "category", "latitude", "longitude")
KNOWN_FIELDS = set(REQUIRED_FIELDS) | {
    "locality", "address", "source", "source_type", "user_added",
}

ERROR = "error"
WARNING = "warning"


class POIValidationError(ValueError):
    """Raised when a dataset fails validation in strict mode."""


@dataclass
class ValidationReport:
    """Result of validating a list of records."""

    total: int = 0
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    duplicate_coordinate_groups: int = 0
    duplicate_coordinate_pois: int = 0
    categories: dict[str, int] = field(default_factory=dict)
    source_types: dict[str, int] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return not self.errors

    def raise_if_invalid(self) -> "ValidationReport":
        if not self.ok:
            details = "\n".join(f"  - {message}" for message in self.errors[:20])
            raise POIValidationError(
                f"POI dataset failed validation with {len(self.errors)} error(s):\n{details}")
        return self

    def to_dict(self) -> dict:
        return {
            "total": self.total,
            "ok": self.ok,
            "error_count": len(self.errors),
            "warning_count": len(self.warnings),
            "errors": self.errors[:50],
            "warnings": self.warnings[:50],
            "duplicate_coordinate_groups": self.duplicate_coordinate_groups,
            "duplicate_coordinate_pois": self.duplicate_coordinate_pois,
            "categories": self.categories,
            "source_types": self.source_types,
        }

    def __str__(self) -> str:  # pragma: no cover - convenience
        return (f"ValidationReport(total={self.total}, errors={len(self.errors)}, "
                f"warnings={len(self.warnings)}, "
                f"duplicate_coordinate_groups={self.duplicate_coordinate_groups})")


# ======================================================================
# single record
# ======================================================================

def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def validate_record(record: dict, index: Optional[int] = None) -> list[tuple[str, str]]:
    """Validate ONE record.  Returns a list of (level, message) tuples."""
    problems: list[tuple[str, str]] = []
    where = f"record #{index}" if index is not None else "record"

    if not isinstance(record, dict):
        return [(ERROR, f"{where}: expected a JSON object, got {type(record).__name__}")]

    # ---- required fields ---------------------------------------------
    for key in REQUIRED_FIELDS:
        if key not in record or record[key] is None or record[key] == "":
            problems.append((ERROR, f"{where}: missing required field '{key}'"))

    # ---- unexpected keys ----------------------------------------------
    for key in record:
        if key not in KNOWN_FIELDS:
            problems.append((WARNING, f"{where}: unexpected field '{key}' (ignored)"))

    # ---- coordinates ---------------------------------------------------
    latitude = record.get("latitude")
    longitude = record.get("longitude")
    for label, value in (("latitude", latitude), ("longitude", longitude)):
        if value is None:
            continue
        if not _is_number(value):
            problems.append((ERROR, f"{where}: {label} must be a number, got "
                                    f"{type(value).__name__}"))
        elif not math.isfinite(float(value)):
            problems.append((ERROR, f"{where}: {label} is not finite (NaN/inf)"))

    if _is_number(latitude) and math.isfinite(float(latitude)):
        if not -90.0 <= float(latitude) <= 90.0:
            problems.append((ERROR, f"{where}: latitude {latitude} outside [-90, 90]"))
        elif not (CHENNAI_BOUNDS["min_latitude"] <= float(latitude)
                  <= CHENNAI_BOUNDS["max_latitude"]):
            problems.append((WARNING, f"{where}: latitude {latitude} outside the "
                                      f"documented Chennai bounds "
                                      f"[{CHENNAI_BOUNDS['min_latitude']}, "
                                      f"{CHENNAI_BOUNDS['max_latitude']}]"))

    if _is_number(longitude) and math.isfinite(float(longitude)):
        if not -180.0 <= float(longitude) <= 180.0:
            problems.append((ERROR, f"{where}: longitude {longitude} outside [-180, 180]"))
        elif not (CHENNAI_BOUNDS["min_longitude"] <= float(longitude)
                  <= CHENNAI_BOUNDS["max_longitude"]):
            problems.append((WARNING, f"{where}: longitude {longitude} outside the "
                                      f"documented Chennai bounds "
                                      f"[{CHENNAI_BOUNDS['min_longitude']}, "
                                      f"{CHENNAI_BOUNDS['max_longitude']}]"))

    # ---- category ------------------------------------------------------
    category = record.get("category")
    if category is not None and category not in CATEGORIES:
        problems.append((ERROR, f"{where}: unknown category '{category}' "
                                f"(valid: {', '.join(CATEGORY_KEYS)})"))

    # ---- provenance ------------------------------------------------------
    source_type = record.get("source_type", DEFAULT_SOURCE_TYPE)
    if source_type not in SOURCE_TYPES:
        problems.append((ERROR, f"{where}: unknown source_type '{source_type}' "
                                f"(valid: {', '.join(sorted(SOURCE_TYPES))})"))
    if not record.get("source"):
        problems.append((ERROR, f"{where}: missing 'source' (which dataset/revision "
                                "produced this record?)"))

    return problems


# ======================================================================
# whole dataset
# ======================================================================

def validate_records(records: Iterable[dict]) -> ValidationReport:
    """Validate every record plus the cross-record rules."""
    records = list(records)
    report = ValidationReport(total=len(records))

    seen_ids: dict[str, int] = {}
    coordinate_counts: dict[tuple[float, float], int] = {}

    for index, record in enumerate(records):
        for level, message in validate_record(record, index):
            if level == ERROR:
                report.errors.append(message)
            else:
                report.warnings.append(message)

        if not isinstance(record, dict):
            continue

        poi_id = record.get("id")
        if poi_id is not None:
            if poi_id in seen_ids:
                report.errors.append(
                    f"record #{index}: duplicate POI id '{poi_id}' "
                    f"(first seen at record #{seen_ids[poi_id]})")
            else:
                seen_ids[poi_id] = index

        # Duplicate COORDINATES are allowed -- we only count them.
        latitude = record.get("latitude")
        longitude = record.get("longitude")
        if _is_number(latitude) and _is_number(longitude):
            coordinate_counts[(float(latitude), float(longitude))] = \
                coordinate_counts.get((float(latitude), float(longitude)), 0) + 1

        category = record.get("category")
        if category in CATEGORIES:
            report.categories[category] = report.categories.get(category, 0) + 1
        source_type = record.get("source_type", DEFAULT_SOURCE_TYPE)
        report.source_types[source_type] = report.source_types.get(source_type, 0) + 1

    duplicate_groups = {key: count for key, count in coordinate_counts.items() if count > 1}
    report.duplicate_coordinate_groups = len(duplicate_groups)
    report.duplicate_coordinate_pois = sum(duplicate_groups.values())
    return report


def validate_file(path: str | Path) -> ValidationReport:
    """Load a JSON dataset file and validate it."""
    document = json.loads(Path(path).read_text(encoding="utf-8"))
    records = document["pois"] if isinstance(document, dict) and "pois" in document else document
    return validate_records(records)


def main(argv=None) -> int:  # pragma: no cover - CLI helper
    import argparse

    parser = argparse.ArgumentParser(description="Validate a POI JSON dataset")
    parser.add_argument("path", nargs="?", default="giscore/data/chennai_pois_demo.json")
    args = parser.parse_args(argv)

    report = validate_file(args.path)
    print(json.dumps(report.to_dict(), indent=2))
    if not report.ok:
        print(f"\nFAILED: {len(report.errors)} error(s)")
        return 1
    print(f"\nOK: {report.total} records, {len(report.warnings)} warning(s), "
          f"{report.duplicate_coordinate_groups} duplicate-coordinate group(s)")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
