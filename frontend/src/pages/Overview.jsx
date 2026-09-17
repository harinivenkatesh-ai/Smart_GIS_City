import { Link } from 'react-router-dom'
import { useApi } from '../hooks/useApi'
import { getDataset, getCategories, getHealth } from '../api/endpoints'
import { Card, Stat, Badge, LoadingState, ErrorState } from '../components/common'

/**
 * Landing / overview.
 *
 * Everything on this screen is read from the live API: nothing is hard-coded,
 * so the numbers can never drift away from the dataset the backend actually has
 * loaded. The point of the page is to say, in two seconds:
 * "this is a spatial data structures project, here is the data, go explore it."
 */

const QUERY_TYPES = [
  { name: 'Nearest neighbour', detail: 'k closest POIs to a point, optionally of one category.' },
  { name: 'Range query', detail: 'every POI inside a lat/lon rectangle.' },
  { name: 'Point / radius', detail: 'everything within a radius of a coordinate.' },
  { name: 'Route filter', detail: 'POIs inside a corridor around a polyline.' },
  { name: 'Dynamic insertion', detail: 'add a POI at runtime — searchable immediately.' },
  { name: 'Query tracing', detail: 'see which nodes were visited and which were pruned.' },
]

export default function Overview() {
  const dataset = useApi(getDataset, [])
  const categories = useApi(getCategories, [])
  const health = useApi(getHealth, [])

  const summary = dataset.data
  const engine = summary?.engine ?? health.data?.engine

  return (
    <div>
      <section className="hero">
        <div className="hero__eyebrow">
          <Badge>DSA capstone project</Badge>
          <Badge>Chennai, India</Badge>
        </div>

        <h1 className="hero__title">
          Smart City GIS — dynamic spatial search with <em>Quad Trees</em> and <em>R-Trees</em>
        </h1>

        <p className="lede hero__lede">
          Two spatial indexes, written from scratch in Python, answer nearest-neighbour,
          range, radius and corridor queries over a Chennai points-of-interest dataset. Every
          answer is checked against a brute-force reference, and every query can show you the
          nodes it visited — and, more importantly, the ones it refused to open.
        </p>

        <div className="hero__actions">
          <Link to="/explorer" className="btn btn--primary">
            Open GIS Explorer
          </Link>
        </div>

        {/* Live numbers — straight from /api/dataset */}
        {dataset.loading && <LoadingState label="Loading dataset summary…" />}
        {dataset.error && <ErrorState error={dataset.error} onRetry={dataset.reload} />}
        {summary && (
          <div className="grid grid--stats">
            <Card>
              <Stat label="POIs indexed" value={summary.total.toLocaleString()} hint="in the active engine" />
            </Card>
            <Card>
              <Stat label="Curated" value={summary.curated.toLocaleString()} hint="real, publicly known places" />
            </Card>
            <Card>
              <Stat label="Generated" value={summary.generated.toLocaleString()} hint="synthetic demo records" />
            </Card>
            <Card>
              <Stat
                label="Categories"
                value={categories.data?.count ?? '—'}
                hint="hospital, school, police, …"
              />
            </Card>
            <Card>
              <Stat label="Localities" value={summary.localities ?? '—'} hint="recognisable Chennai areas" />
            </Card>
            <Card>
              <Stat
                label="Engine rebuilds"
                value={engine?.rebuilds ?? '—'}
                hint={`loads: ${engine?.loads ?? '—'} · built once at startup`}
              />
            </Card>
          </div>
        )}
      </section>

      <section style={{ marginTop: 'var(--space-6)' }}>
        <h2 className="section-title">Four structures, one dataset</h2>
        <p className="lede" style={{ marginBottom: 'var(--space-4)' }}>
          The same query is answered four ways so the cost of <em>not</em> indexing is visible
          rather than assumed.
        </p>
        <div className="structure-grid">
          <StructureCard
            name="Quad Tree"
            color="var(--quadtree)"
            desc="Recursive partitioning of 2-D space into four quadrants; a node is split when it exceeds its capacity."
          />
          <StructureCard
            name="R-Tree"
            color="var(--rtree)"
            desc="Hierarchical minimum bounding rectangles (M = 8). Balanced height, but query cost depends on MBR overlap."
          />
          <StructureCard
            name="Linear Scan"
            color="var(--linear)"
            desc="The honest baseline: examines every POI, prunes nothing. O(n) per query, always."
          />
          <StructureCard
            name="1-D Baseline"
            color="var(--oned)"
            desc="Sorted by x only, then a binary search window. Shows why one dimension is not enough."
          />
        </div>
      </section>

      <section style={{ marginTop: 'var(--space-6)' }}>
        <h2 className="section-title">What you can ask</h2>
        <div className="grid grid--cards" style={{ marginTop: 'var(--space-4)' }}>
          {QUERY_TYPES.map((item) => (
            <Card key={item.name}>
              <h3 style={{ fontSize: 'var(--text-md)', marginBottom: 4 }}>{item.name}</h3>
              <p className="dim" style={{ fontSize: 'var(--text-sm)' }}>{item.detail}</p>
            </Card>
          ))}
        </div>
      </section>

      {categories.data && (
        <section style={{ marginTop: 'var(--space-6)' }}>
          <h2 className="section-title">Categories in the dataset</h2>
          <div className="row" style={{ flexWrap: 'wrap', gap: 'var(--space-2)', marginTop: 'var(--space-3)' }}>
            {categories.data.categories.map((category) => (
              <span key={category.key} className="badge" title={`${category.count} POIs`}>
                <span
                  aria-hidden="true"
                  style={{
                    width: 8,
                    height: 8,
                    borderRadius: '50%',
                    background: category.color,
                    display: 'inline-block',
                  }}
                />
                {category.label}
                <span className="mono dim">{category.count}</span>
              </span>
            ))}
          </div>
        </section>
      )}

      <section style={{ marginTop: 'var(--space-6)' }}>
        <Card title="Provenance">
          <p className="dim" style={{ fontSize: 'var(--text-sm)' }}>
            <Badge tone="curated">CURATED</Badge> records are publicly known Chennai places with
            approximate, locality-level coordinates (±0.3–1.0&nbsp;km) — they are not survey data
            and were not scraped from any mapping service.{' '}
            <Badge tone="generated">GENERATED</Badge> records are synthetic points produced by the
            demo generator so the map and the indexes can be exercised at scale; they are not real
            places. The dataset is a teaching sample of the city, not an authoritative GIS
            inventory.
          </p>
        </Card>
      </section>
    </div>
  )
}

function StructureCard({ name, color, desc }) {
  return (
    <div className="structure-card" style={{ '--accent-line': color }}>
      <div className="structure-card__name">{name}</div>
      <div className="structure-card__desc">{desc}</div>
    </div>
  )
}
