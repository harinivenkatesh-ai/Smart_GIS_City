import { Badge, EmptyState, ProvenanceBadge } from '../common'

/**
 * ResultsPanel — the RIGHT column.
 *
 * Shows exactly what the backend returned, in the backend's order (which is the
 * documented (distance, poi_id) order for kNN).  Provenance is always stated:
 * CURATED means a real, publicly known Chennai place with approximate
 * coordinates; GENERATED means synthetic demo data.  We never blur that line.
 */
export default function ResultsPanel({
  results,
  queryType,
  indexLabel,
  count,
  categoryMap,
  selectedId,
  onSelect,
  hasRun = false,
}) {
  if (!results.length) {
    // Two very different situations, and the UI must not blur them:
    //   (a) no query has run yet, (b) a query ran and genuinely matched nothing.
    return hasRun ? (
      <EmptyState
        title="No POIs matched this query"
        hint="The query executed successfully and returned zero results. Widen the radius or the window, clear the category filter, or move the query point."
      />
    ) : (
      <EmptyState
        title="No results yet"
        hint="Run a query and every matching POI will appear here, in the order the index returned them."
      />
    )
  }

  return (
    <div className="stack">
      <div className="row row--between">
        <span className="dim" style={{ fontSize: 'var(--text-sm)' }}>
          {count} result{count === 1 ? '' : 's'}
        </span>
        <Badge tone="info" title="The structure that answered this query">
          {indexLabel}
        </Badge>
      </div>

      <ol className="result-list">
        {results.map((poi, position) => {
          const category = categoryMap.get(poi.category)
          const isSelected = poi.id === selectedId
          return (
            <li key={poi.id}>
              <button
                type="button"
                className={`result ${isSelected ? 'result--selected' : ''}`}
                onClick={() => onSelect?.(poi)}
                aria-pressed={isSelected}
              >
                <span className="result__rank mono">{poi.rank ?? position + 1}</span>
                <span className="result__body">
                  <span className="result__name">{poi.name}</span>
                  <span className="result__meta">
                    <span
                      className="swatch"
                      style={{ background: category?.color ?? '#7dd3fc' }}
                      aria-hidden="true"
                    />
                    {category?.label ?? poi.category}
                    {poi.locality ? ` · ${poi.locality}` : ''}
                  </span>
                  <span className="result__coords mono dim">
                    {poi.latitude.toFixed(4)}, {poi.longitude.toFixed(4)}
                    {poi.distance_km != null ? ` · ${poi.distance_km.toFixed(3)} km` : ''}
                  </span>
                </span>
                <span className="result__flags">
                  <ProvenanceBadge sourceType={poi.source_type} />
                  {poi.user_added && <Badge tone="accent">NEW</Badge>}
                </span>
              </button>
            </li>
          )
        })}
      </ol>

      <p className="dim" style={{ fontSize: 'var(--text-xs)', margin: 0 }}>
        {queryType === 'nearest_neighbor'
          ? 'Order is by distance, with ties broken by POI id — the rule every structure in this project shares.'
          : 'Range and route results are unordered: they are every POI inside the region.'}
      </p>
    </div>
  )
}
