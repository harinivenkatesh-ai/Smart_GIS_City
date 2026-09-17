"""API routes.

Every route below is implemented with the existing, frozen engine -- nothing
here needs a new spatial capability.
"""

from __future__ import annotations

from django.urls import path

from . import views

urlpatterns = [
    # meta
    path("", views.service_index, name="index"),
    path("api/health", views.health, name="health"),
    path("api/dataset", views.dataset_summary, name="dataset"),
    path("api/categories", views.categories, name="categories"),

    # search
    path("api/search/nearest", views.search_nearest, name="search-nearest"),
    path("api/search/range", views.search_range, name="search-range"),
    path("api/search/route", views.search_route, name="search-route"),
    path("api/search/point", views.search_point, name="search-point"),

    # POIs
    path("api/poi", views.create_poi, name="poi-create"),
    path("api/poi/<str:poi_id>", views.poi_detail, name="poi-detail"),

    # structure geometry / map layer (read-only, for DSA visualisation)
    path("api/pois", views.poi_list, name="poi-list"),
    path("api/structure/quadtree", views.structure_quadtree, name="structure-quadtree"),
    path("api/structure/rtree", views.structure_rtree, name="structure-rtree"),

    # optional / diagnostics
    path("api/benchmark/summary", views.benchmark_summary, name="benchmark-summary"),
    path("api/query/trace", views.query_trace, name="query-trace"),
]
