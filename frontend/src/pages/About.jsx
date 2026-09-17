import { Badge, Card, ErrorState, LoadingState, ProvenanceBadge } from '../components/common'
import { useImmutableResource } from '../hooks/useImmutableResource'
import { categoriesResource, datasetResource } from '../api/resources'
import { formatCount } from '../lib/display'

/**
 * About — the project, the data and its limits.
 *
 * Provenance is the point of this page: the dataset mixes hand-written Chennai
 * anchors with a deterministic synthetic expansion, and a demo that blurred
 * that line would be dishonest. Counts and bounds come from GET /api/dataset
 * and GET /api/categories; the wording follows docs/CHENNAI_DATASET.md.
 */

const QUERY_TYPES = [
  { name: 'Nearest neighbour (kNN)', detail: 'k closest POIs to a point, optionally filtered by category.' },
  { name: 'Range query', detail: 'every POI inside a latitude/longitude rectangle.' },
  { name: 'Point / radius', detail: 'every POI within a radius of a point.' },
  { name: 'Route filter', detail: 'every POI inside a corridor buffer along a multi-point route.' },
]

export default function About() {
  const { data: dataset, loading, error, reload } = useImmutableResource(datasetResource)
  const { data: categoriesData } = useImmutableResource(categoriesResource)

  // /api/dataset returns the summary at the TOP level (its `dataset` field is
  // just the dataset's name, e.g. "demo") — do not confuse the two.
  const info = dataset ?? null
  const meta = info?.metadata ?? null
  const byCategory = info?.by_category ?? {}
  const categories = categoriesData?.categories ?? []

  return (
    <div>
      <header className="abt-header">
        <h1 className="section-title">About this project</h1>
        <p className="lede abt-lede">
          A spatial search engine over a Chennai POI dataset, built as a data-structures
          assignment: the Quad Tree, the R-Tree, the linear scan baseline and a 1-D index are
          all implemented from scratch in Python, then compared against each other and against
          brute force.
        </p>
      </header>

      <Card title="Problem statement">
        <p className="abt-para">
          A city service answering &ldquo;which hospitals are nearest to here?&rdquo; or
          &ldquo;what lies inside this area?&rdquo; cannot afford to test every record in its
          database for every question. Spatial indexing exists to make those questions
          answerable without a full scan — and the interesting engineering question is not
          whether an index helps, but <strong>when</strong> it helps and how much work it
          actually avoids.
        </p>
      </Card>

      <Card title="Why spatial indexing matters">
        <ul className="abt-list">
          <li>
            A linear scan is O(n) per question, always. It is correct and simple, and it is
            the baseline every other structure here is measured against.
          </li>
          <li>
            A spatial index stores <em>where</em> data is, not only what it is, so a query can
            exclude whole regions without looking at their contents.
          </li>
          <li>
            That exclusion is not free: every structure adds build cost, memory and per-node
            tests. When a query must return a large fraction of the dataset, the pruning stops
            paying for itself — which the benchmark page shows with measured numbers.
          </li>
        </ul>
      </Card>

      <Card title="DSA contribution">
        <ul className="abt-list">
          <li><strong>Quad Tree</strong> — recursive fixed partitioning of space, implemented with explicit node ids so a query trace can report exactly which nodes it opened and skipped.</li>
          <li><strong>R-Tree</strong> — Guttman&apos;s structure with least-enlargement descent and quadratic splitting (M = 8, minimum fill 4), also instrumented node by node.</li>
          <li><strong>Linear Scan</strong> — the brute-force ground truth used to verify every indexed answer.</li>
          <li><strong>1-D baseline</strong> — a single-column index (sorted by x, binary-searched), included to show what a non-spatial index can and cannot do.</li>
          <li><strong>QueryTrace</strong> — every query records the nodes visited, the nodes pruned and the points examined, so the visualisations show real traversal data rather than an illustration.</li>
          <li><strong>Benchmarks</strong> — uniform and clustered distributions, eight dataset sizes, three range selectivities, with correctness re-verified against brute force on every row.</li>
        </ul>
      </Card>

      <Card title="Architecture">
        <p className="abt-para">
          One direction of dependency, so the algorithm layer can be read (and examined)
          without touching the web layer:
        </p>
        <p className="abt-flow mono">
          React frontend → Django REST layer → SpatialQueryEngine → QuadTree / RTree /
          baselines → Chennai POI dataset
        </p>
        <ul className="abt-list">
          <li>The frontend performs no spatial computation: it renders what the API returns.</li>
          <li><code>giscore/</code> holds the structures and queries and imports nothing from Django or HTTP.</li>
          <li>The engine is built once at startup and reused for every request.</li>
        </ul>
      </Card>

      <Card title="Dataset & provenance">
        {loading && !info ? <LoadingState label="Loading dataset provenance…" /> : null}
        {error ? <ErrorState error={error} onRetry={reload} /> : null}
        {info ? (
          <>
            <dl className="abt-facts">
              <div><dt>Records</dt><dd className="mono">{formatCount(info.total ?? 0)}</dd></div>
              <div><dt>Curated</dt><dd className="mono">{formatCount(info.curated ?? 0)}</dd></div>
              <div><dt>Generated</dt><dd className="mono">{formatCount(info.generated ?? 0)}</dd></div>
              <div><dt>Localities</dt><dd className="mono">{formatCount(info.localities ?? 0)}</dd></div>
              <div><dt>Categories</dt><dd className="mono">{Object.keys(byCategory).length}</dd></div>
              <div><dt>Generator seed</dt><dd className="mono">{meta?.seed ?? 'N/A'}</dd></div>
              <div><dt>Schema version</dt><dd className="mono">{meta?.schema_version ?? 'N/A'}</dd></div>
            </dl>

            <h3 className="abt-subtitle">Curated vs synthetic</h3>
            <p className="abt-para">
              <ProvenanceBadge sourceType="curated" /> records are hand-written Chennai
              anchors — real, named places with approximate coordinates.{' '}
              <ProvenanceBadge sourceType="generated" /> records are produced by the
              deterministic generator in <code>giscore/data/build_chennai_dataset.py</code>{' '}
              (seed {meta?.seed ?? 'N/A'}) to give the map and the benchmarks enough points to
              be meaningful. Every record carries its <code>source_type</code> and the UI
              shows it, so the two are never confused.
            </p>
            <p className="abt-para">
              The dataset is a <strong>demonstration</strong> dataset. It is not an exhaustive
              inventory of Chennai&apos;s amenities and it has not been field-verified; it is
              complete and internally consistent, and that is the claim being made.
            </p>

            <h3 className="abt-subtitle">Categories</h3>
            <ul className="abt-chips">
              {Object.entries(byCategory).map(([key, count]) => {
                const label = categories.find((c) => c.key === key)?.label ?? key
                return (
                  <li key={key}>
                    <Badge>{label}</Badge>
                    <span className="mono dim">{formatCount(count)}</span>
                  </li>
                )
              })}
            </ul>

            <h3 className="abt-subtitle">Geographic bounds</h3>
            <p className="abt-para mono dim">
              lat {info.bounds?.min_latitude?.toFixed(4)} … {info.bounds?.max_latitude?.toFixed(4)} ·
              lon {info.bounds?.min_longitude?.toFixed(4)} … {info.bounds?.max_longitude?.toFixed(4)}
            </p>
          </>
        ) : null}
      </Card>

      <Card title="Query types">
        <ul className="abt-list">
          {QUERY_TYPES.map((q) => (
            <li key={q.name}><strong>{q.name}</strong> — {q.detail}</li>
          ))}
        </ul>
      </Card>

      <Card title="Academic honesty & limitations">
        <ul className="abt-list">
          <li>
            <strong>Planar, not geodesic.</strong> Distances are computed on a local planar
            projection, not as great-circle distances. The measured error of that projection is
            recorded in <code>docs/measured_projection_accuracy.json</code> and is far below
            city scale.
          </li>
          <li>
            <strong>Timings are ours.</strong> They were measured on one machine with{' '}
            <code>time.perf_counter</code>; no comparison is made against PostGIS, the{' '}
            <code>rtree</code> C library or any other external index.
          </li>
          <li>
            <strong>No universal winner.</strong> The measured results show spatial indexes
            winning strongly on selective queries and losing that advantage at high
            selectivity. No page in this application names a single best index.
          </li>
          <li>
            <strong>Single-query timings are single samples.</strong> The elapsed values on the
            Compare page are one sample each; the benchmark page reports means over repeated
            trials. They are not interchangeable.
          </li>
          <li>
            <strong>No external spatial library is used.</strong> The structures are
            implemented in this repository so they can be read and examined; libraries are used
            only for serving, visualisation and data handling.
          </li>
        </ul>
      </Card>

      <Card title="Technology stack">
        <dl className="abt-facts">
          <div><dt>Algorithms & data</dt><dd>Python 3 (no third-party spatial library)</dd></div>
          <div><dt>API</dt><dd>Django, dependency-free JSON views and CORS middleware</dd></div>
          <div><dt>Frontend</dt><dd>React + Vite, plain CSS, HTML Canvas</dd></div>
          <div><dt>Visualisation</dt><dd>Canvas rendering of real tree geometry and real query traces</dd></div>
          <div><dt>Data</dt><dd>Chennai POI dataset (curated anchors + deterministic generator)</dd></div>
        </dl>
      </Card>
    </div>
  )
}
