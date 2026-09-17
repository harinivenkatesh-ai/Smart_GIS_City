import { Field } from '../common'

/**
 * QueryControls — the LEFT column of the explorer.
 *
 * Every value here is an INPUT to a backend query.  Nothing is computed
 * locally: the index, the category taxonomy and the answers all come from the
 * API, and the category list is rendered from /api/categories rather than
 * hardcoded (the brief forbids duplicating the taxonomy in the frontend).
 */

export const QUERY_MODES = [
  { key: 'nearest', label: 'Nearest neighbour', hint: 'k nearest POIs to a point' },
  { key: 'range', label: 'Range query', hint: 'every POI inside a rectangle' },
  { key: 'point', label: 'Point / radius', hint: 'every POI within r km' },
  { key: 'route', label: 'Route filter', hint: 'POIs near a drawn corridor' },
]

export const INDEXES = [
  { key: 'quadtree', label: 'Quad Tree' },
  { key: 'rtree', label: 'R-Tree' },
  { key: 'linear', label: 'Linear Scan' },
  { key: 'oned', label: '1-D Baseline' },
]

const MODE_INSTRUCTION = {
  nearest: 'Click the map to place the query point, or type coordinates.',
  range: 'Drag a rectangle on the map to set the query window.',
  point: 'Click the map to place the centre, then choose a radius.',
  route: 'Click the map to add waypoints (2–50), then run the filter.',
}

export default function QueryControls({
  mode,
  onModeChange,
  index,
  onIndexChange,
  category,
  onCategoryChange,
  categories,
  k,
  onKChange,
  radiusKm,
  onRadiusChange,
  bufferKm,
  onBufferKmChange,
  queryPoint,
  onQueryPointChange,
  rangeBox,
  route,
  onClearRoute,
  withTrace,
  onTraceChange,
  onRun,
  onReset,
  running,
  disabled,
}) {
  const canRun = {
    nearest: Boolean(queryPoint),
    point: Boolean(queryPoint),
    range: Boolean(rangeBox),
    route: route.length >= 2,
  }[mode]

  return (
    <div className="stack">
      <Field label="Query type" htmlFor="query-mode">
        <select
          id="query-mode"
          className="input"
          value={mode}
          onChange={(event) => onModeChange(event.target.value)}
        >
          {QUERY_MODES.map((option) => (
            <option key={option.key} value={option.key}>
              {option.label}
            </option>
          ))}
        </select>
        <span className="field__hint">{MODE_INSTRUCTION[mode]}</span>
      </Field>

      <Field label="Spatial index" htmlFor="query-index">
        <select
          id="query-index"
          className="input"
          value={index}
          onChange={(event) => onIndexChange(event.target.value)}
        >
          {INDEXES.map((option) => (
            <option key={option.key} value={option.key}>
              {option.label}
            </option>
          ))}
        </select>
      </Field>

      <Field label="Category" htmlFor="query-category">
        <select
          id="query-category"
          className="input"
          value={category}
          onChange={(event) => onCategoryChange(event.target.value)}
        >
          <option value="">All categories</option>
          {categories.map((option) => (
            <option key={option.key} value={option.key}>
              {option.label} ({option.count})
            </option>
          ))}
        </select>
      </Field>

      {(mode === 'nearest' || mode === 'point') && (
        <>
          <div className="grid grid--2">
            <Field label="Latitude" htmlFor="query-lat">
              <input
                id="query-lat"
                className="input mono"
                type="number"
                step="0.0001"
                value={queryPoint ? queryPoint.latitude.toFixed(4) : ''}
                placeholder="13.0827"
                onChange={(event) =>
                  onQueryPointChange({
                    latitude: Number(event.target.value),
                    longitude: queryPoint?.longitude ?? 80.2707,
                  })
                }
              />
            </Field>
            <Field label="Longitude" htmlFor="query-lon">
              <input
                id="query-lon"
                className="input mono"
                type="number"
                step="0.0001"
                value={queryPoint ? queryPoint.longitude.toFixed(4) : ''}
                placeholder="80.2707"
                onChange={(event) =>
                  onQueryPointChange({
                    latitude: queryPoint?.latitude ?? 13.0827,
                    longitude: Number(event.target.value),
                  })
                }
              />
            </Field>
          </div>

          {mode === 'nearest' && (
            <Field label={`k (neighbours): ${k}`} htmlFor="query-k">
              <input
                id="query-k"
                type="range"
                min="1"
                max="50"
                value={k}
                onChange={(event) => onKChange(Number(event.target.value))}
              />
            </Field>
          )}

          {mode === 'point' && (
            <Field label={`Radius: ${radiusKm.toFixed(2)} km`} htmlFor="query-radius">
              <input
                id="query-radius"
                type="range"
                min="0.1"
                max="10"
                step="0.1"
                value={radiusKm}
                onChange={(event) => onRadiusChange(Number(event.target.value))}
              />
            </Field>
          )}
        </>
      )}

      {mode === 'range' && (
        <Field label="Query window">
          <p className="dim" style={{ margin: 0, fontSize: 'var(--text-sm)' }}>
            {rangeBox ? (
              <span className="mono">
                x [{rangeBox.minX.toFixed(2)}, {rangeBox.maxX.toFixed(2)}] km
                <br />
                y [{rangeBox.minY.toFixed(2)}, {rangeBox.maxY.toFixed(2)}] km
                <br />
                ≈ {(rangeBox.maxX - rangeBox.minX).toFixed(2)} ×{' '}
                {(rangeBox.maxY - rangeBox.minY).toFixed(2)} km
              </span>
            ) : (
              'No window yet — drag one on the map.'
            )}
          </p>
        </Field>
      )}

      {mode === 'route' && (
        <>
          <Field label={`Corridor buffer: ${bufferKm.toFixed(2)} km`} htmlFor="query-buffer">
            <input
              id="query-buffer"
              type="range"
              min="0.05"
              max="5"
              step="0.05"
              value={bufferKm}
              onChange={(event) => onBufferKmChange(Number(event.target.value))}
            />
          </Field>
          <Field label={`Waypoints: ${route.length}`}>
            <div className="row row--wrap">
              <button type="button" className="btn btn--sm" onClick={onClearRoute} disabled={!route.length}>
                Clear route
              </button>
              <span className="dim" style={{ fontSize: 'var(--text-xs)' }}>
                {route.length < 2 ? 'Add at least 2 points' : `${route.length} points, ${route.length - 1} segments`}
              </span>
            </div>
          </Field>
        </>
      )}

      <Field label="Instrumentation">
        <label className="checkbox">
          <input
            type="checkbox"
            checked={withTrace}
            onChange={(event) => onTraceChange(event.target.checked)}
          />
          <span>
            Attach <code className="mono">QueryTrace</code>
          </span>
        </label>
        <span className="field__hint">
          Records visited / pruned nodes and points examined. Not available for
          route filtering — the backend reports no trace there.
        </span>
      </Field>

      <div className="row">
        <button type="button" className="btn btn--primary" onClick={onRun} disabled={!canRun || running || disabled}>
          {running ? 'Running…' : 'Run query'}
        </button>
        <button type="button" className="btn btn--sm" onClick={onReset}>
          Reset
        </button>
      </div>
      {!canRun && (
        <p className="dim" style={{ fontSize: 'var(--text-xs)', margin: 0 }}>
          {mode === 'route'
            ? 'Add at least two waypoints to enable the route filter.'
            : mode === 'range'
              ? 'Drag a rectangle on the map to enable the range query.'
              : 'Place a query point by clicking the map.'}
        </p>
      )}
    </div>
  )
}
