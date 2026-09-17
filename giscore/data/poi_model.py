"""
poi_model.py -- the Point Of Interest record, i.e. the DATA the trees store.

A POI is one real-world place: a hospital, a bus stop, an EV charger...
Every POI stores BOTH representations of its location:

    latitude / longitude : what humans and maps use (degrees)
    x / y                : what the trees use (kilometres in a local plane)

The x/y pair is computed once, at construction time, so that the query
algorithms never pay for trigonometry.  See geometry.project() for why.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field

from ..structures.geometry import project, unproject, haversine_km, distance


# ---------------------------------------------------------------------------
# Category catalogue
# ---------------------------------------------------------------------------
# One place to define the categories the whole system talks about.  The
# frontend reads the same table through the /api/meta endpoint, so colours and
# labels can never drift out of sync between Python and JavaScript.

CATEGORIES: dict[str, dict] = {
    "hospital":          {"label": "Hospital",                     "color": "#ff4d6d", "icon": "H"},
    "school":            {"label": "School",                       "color": "#4dabf7", "icon": "S"},
    "police_station":    {"label": "Police Station",               "color": "#748ffc", "icon": "P"},
    "bus_stop":          {"label": "Bus Stop",                     "color": "#f59f00", "icon": "B"},
    "park":              {"label": "Park",                         "color": "#51cf66", "icon": "K"},
    "ev_station":        {"label": "EV Charging Station",          "color": "#22d3ee", "icon": "E"},
    "supermarket":       {"label": "Supermarket / Dept. Store",    "color": "#e599f7", "icon": "M"},
    "pharmacy":          {"label": "Pharmacy",                     "color": "#ff922b", "icon": "X"},
    "restaurant":        {"label": "Restaurant",                   "color": "#ffd43b", "icon": "R"},
    "public_utility":    {"label": "Public Utility",               "color": "#94a3b8", "icon": "U"},
}

DEFAULT_CATEGORY = "public_utility"

CATEGORY_KEYS = list(CATEGORIES.keys())

# ---------------------------------------------------------------------------
# PROVENANCE -- every POI must say where it came from.
# ---------------------------------------------------------------------------
#   "curated"   : a real, publicly known Chennai place.  The coordinates are
#                 LOCALITY-LEVEL APPROXIMATIONS (typically +/- 0.3-1.0 km),
#                 written down by the team from public knowledge.  They are NOT
#                 survey data and NOT scraped from any service.
#   "generated" : synthetic demo data produced by our own generator, placed near
#                 a real locality anchor.  It is NOT a real-world fact and must
#                 never be presented as one.
#
# The separate `source` string records WHICH dataset/revision produced the
# record, e.g. "curated_manual_v1" or "generated_demo_v1_seed20260911".
SOURCE_TYPES: dict[str, str] = {
    "curated": "Real, publicly known place; approximate locality-level coordinates.",
    "generated": "Synthetic demo data; not a real-world location.",
}

DEFAULT_SOURCE_TYPE = "curated"

CHENNAI_BOUNDS = {
    "min_latitude": 12.75, "max_latitude": 13.35,
    "min_longitude": 79.95, "max_longitude": 80.40,
}


def category_label(key: str) -> str:
    return CATEGORIES.get(key, CATEGORIES[DEFAULT_CATEGORY])["label"]


def category_color(key: str) -> str:
    return CATEGORIES.get(key, CATEGORIES[DEFAULT_CATEGORY])["color"]


# ---------------------------------------------------------------------------
# POI
# ---------------------------------------------------------------------------

@dataclass
class POI:
    """One spatial record.

    `x` and `y` are derived (projected) coordinates in kilometres; they are
    filled in automatically from latitude/longitude unless supplied.
    """

    poi_id: str
    name: str
    category: str
    latitude: float
    longitude: float
    address: str = ""
    locality: str = ""
    source: str = "chennai_dataset"     # provenance: which dataset/revision
    source_type: str = DEFAULT_SOURCE_TYPE   # "curated" or "generated"
    user_added: bool = False            # True for POIs added live from the website
    x: float = field(init=False)
    y: float = field(init=False)

    def __post_init__(self) -> None:
        # Project once, here, so every later distance computation is plain
        # Pythagoras instead of repeated trigonometry.
        self.x, self.y = project(self.latitude, self.longitude)
        if self.category not in CATEGORIES:
            self.category = DEFAULT_CATEGORY
        # Unknown provenance labels are forced to the SAFE value ("generated"),
        # so a record can never masquerade as real-world data by accident.
        # The validator (giscore/data/validation.py) reports this as an error.
        if self.source_type not in SOURCE_TYPES:
            self.source_type = "generated"

    # -- distance helpers ---------------------------------------------------

    def distance_to_point(self, x: float, y: float) -> float:
        """Planar distance in km from this POI to a planar point."""
        return distance(self.x, self.y, x, y)

    def distance_to_poi(self, other: "POI") -> float:
        return distance(self.x, self.y, other.x, other.y)

    def haversine_to(self, latitude: float, longitude: float) -> float:
        """True great-circle distance in km (used by tests / validation only)."""
        return haversine_km(self.latitude, self.longitude, latitude, longitude)

    # -- (de)serialisation --------------------------------------------------

    def to_dict(self, include_xy: bool = True) -> dict:
        data = {
            "id": self.poi_id,
            "name": self.name,
            "category": self.category,
            "category_label": category_label(self.category),
            "color": category_color(self.category),
            "latitude": round(self.latitude, 6),
            "longitude": round(self.longitude, 6),
            "address": self.address,
            "locality": self.locality,
            "source": self.source,
            "source_type": self.source_type,
            "user_added": self.user_added,
        }
        if include_xy:
            data["x"] = round(self.x, 6)
            data["y"] = round(self.y, 6)
        return data

    @staticmethod
    def from_dict(data: dict) -> "POI":
        return POI(
            poi_id=str(data["id"]),
            name=data.get("name", "Unnamed POI"),
            category=data.get("category", DEFAULT_CATEGORY),
            latitude=float(data["latitude"]),
            longitude=float(data["longitude"]),
            address=data.get("address", ""),
            locality=data.get("locality", ""),
            source=data.get("source", "chennai_dataset"),
            source_type=data.get("source_type", DEFAULT_SOURCE_TYPE),
            user_added=bool(data.get("user_added", False)),
        )

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"POI({self.poi_id}, {self.name!r}, {self.category})"


# ---------------------------------------------------------------------------
# Loading / saving
# ---------------------------------------------------------------------------

def load_pois_from_json(path: str) -> list[POI]:
    """Read a JSON list of POI dicts from disk."""
    with open(path, "r", encoding="utf-8") as handle:
        raw = json.load(handle)
    # Accept either a bare list or {"pois": [...]} with metadata.
    records = raw["pois"] if isinstance(raw, dict) and "pois" in raw else raw
    return [POI.from_dict(record) for record in records]


def save_pois_to_json(path: str, pois: list[POI]) -> None:
    with open(path, "w", encoding="utf-8") as handle:
        json.dump([poi.to_dict(include_xy=False) for poi in pois], handle, indent=2)


# ---------------------------------------------------------------------------
# Synthetic dataset generation (used for BENCHMARKS, not for the Chennai map)
# ---------------------------------------------------------------------------

def generate_random_pois(count: int, seed: int = 42, spread: float = 25.0) -> list[POI]:
    """Create `count` random POIs inside a square of side 2*spread km.

    Why random uniform points?  Benchmarks must be reproducible and honest, so
    we use a fixed seed.  A separate generator (see below) produces *clustered*
    data, because uniform data is the easy case for both trees and we want the
    report to discuss the hard case too.
    """
    import random

    rng = random.Random(seed)
    keys = CATEGORY_KEYS
    pois: list[POI] = []
    for index in range(count):
        x = rng.uniform(-spread, spread)
        y = rng.uniform(-spread, spread)
        lat, lon = unproject(x, y)
        category = keys[index % len(keys)]
        pois.append(POI(
            poi_id=f"SYN{index:06d}",
            name=f"Synthetic {category_label(category)} #{index}",
            category=category,
            latitude=lat,
            longitude=lon,
            locality="synthetic",
            source=f"synthetic_uniform_seed{seed}",
        ))
    return pois


def generate_clustered_pois(count: int, clusters: int = 20, seed: int = 7,
                            spread: float = 25.0, cluster_radius: float = 1.5) -> list[POI]:
    """Create `count` POIs grouped into tight clusters.

    Why?  Clustering is the realistic (and punishing) case for spatial trees:
    it creates deep Quad Tree chains and heavily overlapping R-Tree MBRs.
    Discussed in the report's "Limitations" section.
    """
    import random

    rng = random.Random(seed)
    centres = [(rng.uniform(-spread, spread), rng.uniform(-spread, spread))
               for _ in range(clusters)]
    keys = CATEGORY_KEYS
    pois: list[POI] = []
    for index in range(count):
        cx, cy = centres[index % clusters]
        x = cx + rng.gauss(0.0, cluster_radius)
        y = cy + rng.gauss(0.0, cluster_radius)
        x = max(-spread, min(spread, x))
        y = max(-spread, min(spread, y))
        lat, lon = unproject(x, y)
        category = keys[index % len(keys)]
        pois.append(POI(
            poi_id=f"CLU{index:06d}",
            name=f"Clustered {category_label(category)} #{index}",
            category=category,
            latitude=lat,
            longitude=lon,
            locality="synthetic-cluster",
            source=f"synthetic_clustered_seed{seed}",
        ))
    return pois


def make_grid_pois(side: int, spacing: float = 1.0) -> list[POI]:
    """A perfectly regular grid -- the pathological worst case for Quad Tree
    subdivision when capacity is small (many points land exactly on the
    subdivision lines).  Used by the edge-case tests."""
    pois: list[POI] = []
    half = (side - 1) * spacing / 2.0
    index = 0
    for i in range(side):
        for j in range(side):
            x = -half + i * spacing
            y = -half + j * spacing
            lat, lon = unproject(x, y)
            pois.append(POI(
                poi_id=f"GRD{index:05d}",
                name=f"Grid point {i},{j}",
                category=CATEGORY_KEYS[index % len(CATEGORY_KEYS)],
                latitude=lat,
                longitude=lon,
                locality="grid",
                source="synthetic_grid",
            ))
            index += 1
    return pois
