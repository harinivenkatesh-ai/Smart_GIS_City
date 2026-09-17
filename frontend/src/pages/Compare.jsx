import { useCallback, useMemo, useRef, useState } from 'react'
import { Badge, Card, ErrorState, LoadingState } from '../components/common'
import SpatialCanvas from '../components/canvas/SpatialCanvas'
import QueryBar from '../components/compare/QueryBar'
import EqualityVerdict from '../components/compare/EqualityVerdict'
import ComparisonTable from '../components/compare/ComparisonTable'
import SharedResults from '../components/compare/SharedResults'
import IndexCards from '../components/compare/IndexCards'
import { useDataset } from '../hooks/useDataset'
import { searchNearest, searchRange } from '../api/endpoints'
import { ApiError } from '../api/client'
import { compareResults } from '../lib/compareEquality'
import { deriveProjection, toXY } from '../lib/projection'
import { HONESTY } from '../lib/display'

/**
 * Compare — ONE query executed against all four indexes.
 *
 * This page exists because the Explorer cannot do what this does: the Explorer
 * runs a query against ONE index at a time. Here a single click fires the
 * identical query at the Quad Tree, the R-Tree, Linear Scan and the 1-D
 * baseline, shows their work counters side by side, and verifies that they
 * returned the same answer.
 *
 * WHAT THIS PAGE DOES NOT DO
 *   - No spatial computation. Every number is a backend field; the only
 *     comparison performed here is over the backend's own result ids
 *     (lib/compareEquality.js).
 *   - No tree structure: that is the Explorer's job, and fetching 377 KB +
 *     100 KB of structure payloads here would duplicate it. `showTrees="none"`
 *     and no /api/structure/* call is ever made.
 *   - No ranking. Elapsed is shown as a single sample and is never turned into
 *     a speedup, a medal or a "best index" label.
 */

const INDEXES = ['quadtree', 'rtree', 'linear', 'oned']

/** The demo query: 5 nearest hospitals to Chennai Central. */
const DEFAULT_PARAMS = {
  mode: 'nearest',
  k: 5,
  category: 'hospital',
  lat: 13.0827,
  lon: 80.2707,
  minLat: 13.02,
  minLon: 80.2,
  maxLat: 13.12,
  maxLon: 80.33,
}

function describeError(err) {
  if (err instanceof ApiError) return `error ${err.status}: ${err.message}`
  return String(err?.message ?? err)
}

export default function Compare() {
  const canvasRef = useRef(null)
  // useDataset already fetches /api/categories once per page load and caches it
  // at module level, so /compare deliberately does not ask for it a second time.
  const { pois, categories, loading: poisLoading } = useDataset()

  const [params, setParams] = useState(DEFAULT_PARAMS)
  const [run, setRun] = useState(null)

  const categoryMap = useMemo(() => {
    const map = new Map()
    for (const category of categories) map.set(category.key, category)
    return map
  }, [categories])

  const projection = useMemo(() => deriveProjection(pois), [pois])

  /* ------------------------------ execution ------------------------------ */

  const execute = useCallback(async () => {
    setRun({ params, byIndex: null, errors: {}, loading: true, error: null })

    // Promise.all keeps the array order, so the table order is always
    // quadtree -> rtree -> linear -> oned. Each request is caught on its own:
    // ONE failing index must not throw away the other three, and it must never
    // be reported as "returned 0 results".
    const settled = await Promise.all(
      INDEXES.map(async (index) => {
        try {
          const payload =
            params.mode === 'nearest'
              ? await searchNearest({
                  latitude: params.lat,
                  longitude: params.lon,
                  k: params.k,
                  category: params.category || null,
                  index,
                  trace: true,
                })
              : await searchRange({
                  minLat: params.minLat,
                  minLon: params.minLon,
                  maxLat: params.maxLat,
                  maxLon: params.maxLon,
                  category: params.category || null,
                  index,
                  trace: true,
                })
          return [index, { response: payload, error: null }]
        } catch (err) {
          return [index, { response: null, error: describeError(err) }]
        }
      }),
    )

    const byIndex = {}
    const errors = {}
    for (const [index, outcome] of settled) {
      if (outcome.response) byIndex[index] = outcome.response
      else errors[index] = outcome.error
    }

    const allFailed = Object.keys(byIndex).length === 0
    setRun({
      params,
      byIndex,
      errors,
      loading: false,
      error: allFailed ? new ApiError(0, 'all-indexes-failed', 'All four index requests failed.') : null,
    })
  }, [params])

  const reset = useCallback(() => {
    setParams(DEFAULT_PARAMS)
    setRun(null)
  }, [])

  /* ------------------------------ derived -------------------------------- */

  const byIndex = run?.byIndex ?? null
  const errors = run?.errors ?? {}
  const comparison = useMemo(
    () => compareResults(byIndex ?? {}, INDEXES),
    [byIndex],
  )

  // All four indexes agree, so one response is enough to draw the results, and
  // using the Quad Tree's keeps the drawing stable while a run is compared.
  const canvasResults = byIndex?.quadtree?.results ?? []

  const queryPoint = useMemo(() => {
    if (run?.params?.mode !== 'nearest') return null
    if (!Number.isFinite(run.params.lat) || !Number.isFinite(run.params.lon)) return null
    const xy = projection ? toXY(projection, run.params.lat, run.params.lon) : null
    return {
      latitude: run.params.lat,
      longitude: run.params.lon,
      x_km: xy?.x_km ?? 0,
      y_km: xy?.y_km ?? 0,
    }
  }, [run, projection])

  const rangeBox = useMemo(() => {
    if (run?.params?.mode !== 'range') return null
    const { minLat, minLon, maxLat, maxLon } = run.params
    if (![minLat, minLon, maxLat, maxLon].every(Number.isFinite)) return null
    if (!projection) return null
    const sw = toXY(projection, minLat, minLon)
    const ne = toXY(projection, maxLat, maxLon)
    if (!sw || !ne) return null
    return {
      minX: Math.min(sw.x_km, ne.x_km),
      maxX: Math.max(sw.x_km, ne.x_km),
      minY: Math.min(sw.y_km, ne.y_km),
      maxY: Math.max(sw.y_km, ne.y_km),
    }
  }, [run, projection])

  const visibleCategories = useMemo(() => new Set(categories.map((c) => c.key)), [categories])
  const stale = Boolean(byIndex) && JSON.stringify(run.params) !== JSON.stringify(params)

  /* -------------------------------- render ------------------------------- */

  return (
    <div>
      <header className="cmp-header">
        <h1 className="section-title">Compare — one query, four indexes</h1>
        <p className="lede cmp-lede">
          The same query is sent to the Quad Tree, the R-Tree, Linear Scan and the 1-D
          baseline. Because every structure answers the same question, the interesting
          difference is not the answer but <strong>how much work each one did</strong> to
          produce it.
        </p>
        <p className="cmp-thesis">
          We are not proving that one index is universally superior. We are showing how
          different spatial indexing strategies perform different amounts of work on the
          same query and the same dataset.
        </p>
      </header>

      <div className="cmp-layout">
        <div className="cmp-layout__side">
          <Card title="Query">
            <QueryBar
              params={params}
              onChange={setParams}
              categories={categories}
              onRun={execute}
              onReset={reset}
              running={Boolean(run?.loading)}
            />
          </Card>
        </div>

        <div className="cmp-layout__main">
          {run?.error ? (
            <Card title="Comparison failed">
              <ErrorState error={run.error} onRetry={execute} />
            </Card>
          ) : null}

          {!run ? (
            <Card title="No query yet">
              <p className="dim" style={{ fontSize: 'var(--text-sm)', margin: 0 }}>
                Choose the query on the left and press <strong>Run on all four indexes</strong>.
                The default is the demo query: 5 nearest hospitals to Chennai Central
                (13.0827, 80.2707).
              </p>
            </Card>
          ) : null}

          {run?.loading ? (
            <LoadingState label="Running the same query across 4 indexes…" />
          ) : null}

          {byIndex ? (
            <>
              <Card title="Do they agree?">
                <EqualityVerdict
                  byIndex={byIndex}
                  indexes={INDEXES}
                  mode={run.params.mode}
                  errors={errors}
                />
              </Card>

              <Card title="Results">
                <SharedResults
                  byIndex={byIndex}
                  indexes={INDEXES}
                  comparison={comparison}
                  mode={run.params.mode}
                />
              </Card>

              <Card
                title="Work and time per index"
                actions={stale ? <Badge tone="warning">Parameters changed — re-run</Badge> : null}
              >
                <ComparisonTable byIndex={byIndex} indexes={INDEXES} loading={stale} />
              </Card>

              <Card
                title="Spatial view"
                actions={
                  <button type="button" className="btn btn--sm" onClick={() => canvasRef.current?.fit()}>
                    Fit to city
                  </button>
                }
              >
                {poisLoading ? (
                  <LoadingState label="Loading the POI layer…" />
                ) : (
                  <>
                    <SpatialCanvas
                      ref={canvasRef}
                      pois={pois}
                      categoryMap={categoryMap}
                      visibleCategories={visibleCategories}
                      results={canvasResults}
                      queryPoint={queryPoint}
                      rangeBox={rangeBox}
                      showTrees="none"
                      mode="pan"
                      onSelectPoi={() => {}}
                    />
                    <p className="canvas-legend__hint">
                      POIs and the query geometry only — no tree overlay here. The Explorer is
                      where the structure itself is drawn.
                    </p>
                  </>
                )}
              </Card>

              <Card title="Why each index behaves differently">
                <IndexCards byIndex={byIndex} />
              </Card>

              <p className="cmp-footnote">{HONESTY.notUniversallyFaster}</p>
              <p className="cmp-footnote">{HONESTY.benchmarkVsSingle}</p>
            </>
          ) : null}
        </div>
      </div>
    </div>
  )
}
