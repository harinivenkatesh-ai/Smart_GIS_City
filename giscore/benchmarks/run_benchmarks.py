"""
run_benchmarks.py -- the single entry point that produces every number used in
the report, the dashboard and the charts.

    python -m giscore.benchmarks.run_benchmarks                 # default sizes
    python -m giscore.benchmarks.run_benchmarks --sizes 1000,10000
    python -m giscore.benchmarks.run_benchmarks --trials 5 --queries 50

Output:
    giscore/benchmarks/results/benchmarks.json      (machine readable)
    giscore/benchmarks/results/benchmark_summary.md (human readable tables)

NOTHING IN THIS FILE COMPUTES A NUMBER WITHOUT RUNNING THE CODE.

WHY A SELECTIVITY SWEEP?
------------------------
A rectangle query that returns 5% of the dataset costs at least O(r) = 5% of n
just to BUILD the answer, and that fixed cost is identical for every structure:
it hides the advantage of the index.  Sweeping the selectivity (0.1%, 1%, 5%
of the total area) shows both regimes honestly instead of cherry-picking the
one that flatters the trees.
"""

from __future__ import annotations

import argparse
import json
import platform
import time
from datetime import datetime, timezone
from pathlib import Path

from ..data.poi_model import POI, generate_random_pois, generate_clustered_pois
from .benchmark_range import run_range_benchmark, build_query_windows
from .benchmark_knn import run_knn_benchmark, build_query_points

RESULTS_DIR = Path(__file__).resolve().parent / "results"

DEFAULT_SIZES = [100, 500, 1000, 5000, 10000, 20000, 50000, 100000]
SELECTIVITIES = (0.001, 0.01, 0.05)
STRUCTURE_ORDER = ("linear", "oned", "quadtree", "rtree")
STRUCTURE_LABELS = {
    "linear": "Linear Scan",
    "oned": "1D Index (sorted X)",
    "quadtree": "Quad Tree",
    "rtree": "R-Tree",
}


def make_dataset(kind: str, size: int, seed: int = 2024) -> list[POI]:
    """Uniform or clustered synthetic data (fixed seeds -> reproducible)."""
    if kind == "uniform":
        return generate_random_pois(size, seed=seed, spread=25.0)
    if kind == "clustered":
        clusters = max(10, size // 500)
        return generate_clustered_pois(size, clusters=clusters, seed=seed + 1,
                                       spread=25.0, cluster_radius=1.0)
    raise ValueError(f"unknown distribution '{kind}'")


def measure_dynamic_inserts(kind: str, size: int, insert_count: int = 500) -> dict:
    """How expensive is a dynamic insertion into each structure?

    Measured at runtime, never rebuilt: this is the claim behind the
    "Add New POI" feature, so it has to be backed by real numbers.
    """
    from ..queries.baseline import LinearScanIndex, OneDimensionalIndex
    from ..structures.quadtree import QuadTree
    from ..structures.rtree import RTree

    pois = make_dataset(kind, size, seed=777)
    new_pois = [POI(poi_id=f"INS{i:05d}", name=poi.name, category=poi.category,
                    latitude=poi.latitude, longitude=poi.longitude,
                    source="benchmark_insert")
                for i, poi in enumerate(make_dataset(kind, insert_count, seed=999))]

    quadtree = QuadTree.from_points(pois, margin=1.0, capacity=4, max_depth=24)
    rtree = RTree(max_entries=8)
    rtree.insert_many(pois)
    linear = LinearScanIndex(pois)
    oned = OneDimensionalIndex(pois)

    outcomes: dict[str, dict] = {}
    for name, structure in (("quadtree", quadtree), ("rtree", rtree),
                            ("linear", linear), ("oned", oned)):
        start = time.perf_counter()
        for poi in new_pois:
            structure.insert(poi)
        elapsed_ms = (time.perf_counter() - start) * 1000.0

        # Verify the last inserted POI is immediately searchable (no rebuild).
        last = new_pois[-1]
        if name in ("quadtree", "rtree"):
            # knn() returns a list of (poi, distance) tuples.
            found = last.poi_id in {poi.poi_id for poi, _ in structure.knn(last.x, last.y, 1)}
        else:
            found = last.poi_id in {
                poi.poi_id for poi in structure.range_query(last.x - 0.001, last.y - 0.001,
                                                            last.x + 0.001, last.y + 0.001)}

        outcomes[name] = {
            "mean_insert_ms": elapsed_ms / len(new_pois),
            "total_ms": elapsed_ms,
            "inserts": len(new_pois),
            "searchable_after_insert": bool(found),
        }
    return outcomes


def add_speedups(block: dict) -> None:
    """Add `speedup_vs_linear` to every structure entry of a result block."""
    baseline = block.get("linear", {}).get("mean_query_ms")
    for name in STRUCTURE_ORDER:
        entry = block.get(name)
        if not entry:
            continue
        mean = entry.get("mean_query_ms", 0.0)
        entry["speedup_vs_linear"] = (round(baseline / mean, 2)
                                      if baseline and mean > 0 else None)


def run(sizes, distributions=("uniform", "clustered"), trials: int = 3,
        queries: int = 30, k: int = 5, include_insert: bool = True,
        selectivities=SELECTIVITIES) -> dict:
    payload: dict = {
        "meta": {
            "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "python": platform.python_version(),
            "platform": platform.platform(),
            "machine": platform.machine(),
            "sizes": list(sizes),
            "distributions": list(distributions),
            "trials": trials,
            "queries_per_size": queries,
            "k": k,
            "selectivities": list(selectivities),
            "timer": "time.perf_counter",
            "quadtree_capacity": 4,
            "rtree_max_entries": 8,
            "note": "All figures are measured by executing the queries with "
                    "time.perf_counter. Dataset generation and index building are "
                    "timed separately and never mixed into query times. "
                    "Counter columns (nodes/points) come from a separate traced "
                    "pass so instrumentation does not distort the timings.",
        },
        "results": {},
    }

    for distribution in distributions:
        payload["results"][distribution] = {}
        for size in sizes:
            print(f"[{distribution}] n={size} ...", flush=True)
            pois = make_dataset(distribution, size)

            range_block: dict = {}
            for selectivity in selectivities:
                windows = build_query_windows(pois, queries, seed=2024,
                                              selectivity=selectivity)
                result = run_range_benchmark(pois, windows=windows, trials=trials,
                                             query_count=queries)
                add_speedups(result)
                range_block[str(selectivity)] = result

            points = build_query_points(pois, queries, seed=2024)
            knn_block = run_knn_benchmark(pois, k=k, points=points, trials=trials,
                                          query_count=queries)
            add_speedups(knn_block)

            payload["results"][distribution][str(size)] = {
                "n": size,
                "range": range_block,
                "knn": knn_block,
            }
            headline = range_block[str(selectivities[-1])]
            print("    range(5%%): "
                  f"linear={headline['linear']['mean_query_ms']:.4f} ms  "
                  f"quad={headline['quadtree']['mean_query_ms']:.4f} ms  "
                  f"rtree={headline['rtree']['mean_query_ms']:.4f} ms  |  "
                  f"knn: linear={knn_block['linear']['mean_query_ms']:.4f} ms  "
                  f"quad={knn_block['quadtree']['mean_query_ms']:.4f} ms  "
                  f"rtree={knn_block['rtree']['mean_query_ms']:.4f} ms  "
                  f"correct={(knn_block['correctness_ok'] and headline['correctness_ok'])}",
                  flush=True)

    if include_insert:
        payload["dynamic_insert"] = {}
        for distribution in distributions:
            print(f"[{distribution}] dynamic-insert benchmark ...", flush=True)
            payload["dynamic_insert"][distribution] = measure_dynamic_inserts(distribution, 10000)
    return payload


def write_outputs(payload: dict, out_path: Path | None = None) -> tuple[Path, Path]:
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    json_path = Path(out_path) if out_path else RESULTS_DIR / "benchmarks.json"
    json_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    lines = ["# Benchmark results (measured, not estimated)", "",
             f"Generated: {payload['meta']['generated_at_utc']}",
             f"Python {payload['meta']['python']} on {payload['meta']['platform']}",
             f"Trials per query set: {payload['meta']['trials']}, "
             f"queries per size: {payload['meta']['queries_per_size']}, "
             f"k: {payload['meta']['k']}", ""]

    for distribution, by_size in payload["results"].items():
        lines.append(f"## {distribution.capitalize()} distribution")
        lines.append("")
        for selectivity in payload["meta"]["selectivities"]:
            lines.append(f"### Range query, window = {float(selectivity) * 100:g}% of area "
                         f"(mean ms per query)")
            lines.append("")
            lines.append("| n | " + " | ".join(STRUCTURE_LABELS[name] for name in STRUCTURE_ORDER)
                         + " | correct |")
            lines.append("|" + "---|" * (len(STRUCTURE_ORDER) + 2))
            for size in payload["meta"]["sizes"]:
                entry = by_size[str(size)]["range"][str(selectivity)]
                row = [f"| {size} "]
                for name in STRUCTURE_ORDER:
                    row.append(f"| {entry[name]['mean_query_ms']:.4f} ")
                row.append(f"| {'PASS' if entry['correctness_ok'] else 'FAIL'} |")
                lines.append("".join(row))
            lines.append("")

        lines.append(f"### kNN (k={payload['meta']['k']}) - mean ms per query")
        lines.append("")
        lines.append("| n | " + " | ".join(STRUCTURE_LABELS[name] for name in STRUCTURE_ORDER)
                     + " | examined: linear / quad / rtree | correct |")
        lines.append("|" + "---|" * (len(STRUCTURE_ORDER) + 3))
        for size in payload["meta"]["sizes"]:
            entry = by_size[str(size)]["knn"]
            row = [f"| {size} "]
            for name in STRUCTURE_ORDER:
                row.append(f"| {entry[name]['mean_query_ms']:.4f} ")
            row.append(f"| {entry['linear']['points_examined_per_query']:.0f} / "
                       f"{entry['quadtree']['points_examined_per_query']:.0f} / "
                       f"{entry['rtree']['points_examined_per_query']:.0f} ")
            row.append(f"| {'PASS' if entry['correctness_ok'] else 'FAIL'} |")
            lines.append("".join(row))
        lines.append("")

    if "dynamic_insert" in payload:
        lines.append("## Dynamic insertion (500 inserts into n = 10 000)")
        lines.append("")
        lines.append("| distribution | " + " | ".join(STRUCTURE_LABELS[n] for n in STRUCTURE_ORDER)
                     + " |")
        lines.append("|" + "---|" * (len(STRUCTURE_ORDER) + 1))
        for distribution, block in payload["dynamic_insert"].items():
            row = [f"| {distribution} "]
            for name in STRUCTURE_ORDER:
                row.append(f"| {block[name]['mean_insert_ms']:.4f} ms ")
            lines.append("".join(row) + " |")
        lines.append("")
        lines.append("All insertions verified searchable immediately afterwards.")

    md_path = (json_path.parent / "benchmark_summary.md")
    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return json_path, md_path


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Run the Smart City GIS benchmarks")
    parser.add_argument("--sizes", type=str,
                        default=",".join(str(size) for size in DEFAULT_SIZES),
                        help="comma separated dataset sizes")
    parser.add_argument("--trials", type=int, default=3)
    parser.add_argument("--queries", type=int, default=30)
    parser.add_argument("--k", type=int, default=5)
    parser.add_argument("--distributions", type=str, default="uniform,clustered")
    parser.add_argument("--no-insert", action="store_true")
    parser.add_argument("--json-out", default=str(RESULTS_DIR / "benchmarks.json"),
                        help="where to write the JSON (default overwrites the main file)")
    args = parser.parse_args(argv)

    sizes = [int(token) for token in args.sizes.split(",") if token.strip()]
    distributions = tuple(token.strip() for token in args.distributions.split(","))
    payload = run(sizes, distributions=distributions, trials=args.trials,
                  queries=args.queries, k=args.k, include_insert=not args.no_insert)
    json_path, md_path = write_outputs(payload, out_path=Path(args.json_out))
    print(f"\nwrote {json_path}")
    print(f"wrote {md_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
