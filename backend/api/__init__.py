"""HTTP API layer for the Smart City GIS engine (Phase 3A).

Dependency direction (never reversed):

    api.views  ->  api.services  ->  giscore.data.ingestion  ->  SpatialQueryEngine
                                                             ->  QuadTree / RTree / baselines

`giscore` never imports Django, HTTP or anything from this package.
"""

API_VERSION = "1.0.0"
