# Frozen DSA core baseline (Phase 1)
# Captured: 2026-09-11T07:58:44+00:00 — verified unchanged at the end of Phase 3A.
# Verify with:  md5sum -c docs/FROZEN_CORE_BASELINE.md   (ignore the comment lines)
# Frozen = every algorithm/structure/benchmark/query file plus the Phase-1 tests.
#
# AMENDED 2026-09-12 (DSA core validation checkpoint, approved by the project owner):
#   giscore/structures/geometry.py and giscore/structures/mbr.py were changed.
#   Reason: the audit found 29 FALSE NEGATIVES in R-Tree range queries -- `contains_point`
#   was EPSILON-tolerant (1 nm) while `intersects` (the PRUNE test) was strict, so a node
#   a nanometre outside the query window was pruned although its POIs would be reported.
#   Fix: the same EPSILON "touching" rule is now applied in Rectangle.intersects,
#   MBR.intersects, Rectangle.min_distance_sq_to_point and MBR.min_distance_sq, so
#   pruning is never stricter than reporting.  4 logic lines + docstrings; NO algorithm
#   change.  All 319 giscore tests and 171 backend tests pass, and every benchmark
#   structural counter (points examined / nodes visited / nodes pruned / results per
#   query) is byte-identical before and after.  The pre-fix numbers are preserved in
#   giscore/benchmarks/results/benchmarks_pre_epsilon_fix_2026-09-11.json.
# 'giscore/data/*' is the Phase-2 layer (allowed to grow); 'giscore/tests/test_chennai_dataset.py' is Phase 2.
2fd2c1072938c29e59d38b6cdb75fb7f  giscore/benchmarks/__init__.py
e9776cd2b60bbc10865aecc71a390852  giscore/benchmarks/benchmark_knn.py
8aa39a78e5937b9c43635bf36b211b79  giscore/benchmarks/benchmark_range.py
6d1df995a3b4ee1bfb267d75259b6b47  giscore/benchmarks/make_tables.py
43fe74126d53d997daf696202d760240  giscore/benchmarks/run_benchmarks.py
6099abe9b027efcce025fe6c178a2418  giscore/queries/__init__.py
b0b98496902a764387ce5798c5dd0d8c  giscore/queries/baseline.py
c1403a5d3d1df74e4029c3198426f63d  giscore/queries/knn.py
d0ef7d888a1e8b140fc3fdc88e8c1d08  giscore/queries/route_filter.py
b43f8d5922227066494ce8109f26c9c2  giscore/queries/spatial_query_engine.py
0329a3e423b9f9bd6387d7c902381c2a  giscore/structures/__init__.py
b099abf92c039064b45ed9cd1a52a901  giscore/structures/candidate.py
a2eb9f0f0290799974666d85e0e837f3  giscore/structures/geometry.py
95136c39b686490983b9ec671c815858  giscore/structures/mbr.py
f392f2df9589f52590d9096d48a1e494  giscore/structures/quadtree.py
fabd8feec821e420f56891943a35e511  giscore/structures/rtree.py
23a1745cff957c71100332e307cc6764  giscore/visualization/__init__.py
3a6966b1da3d31a531af3ff1711ed52d  giscore/visualization/tracer.py
b4f6f576c3906bfa24409c418074dce4  giscore/tests/test_quadtree.py
7989f15bfe9ad458c557db9e997ba049  giscore/tests/test_rtree.py
40886ea603843d887f722def40eb2d98  giscore/tests/test_queries.py
86ec07a0c86e345f7abfc6e6b8c7e349  giscore/tests/test_geometry_projection.py
116ccff9b1ec5ab634a9a20143ef541d  giscore/tests/test_benchmarks.py
2a055ef79ba89837035621ecc1f6465f  giscore/tests/helpers.py
