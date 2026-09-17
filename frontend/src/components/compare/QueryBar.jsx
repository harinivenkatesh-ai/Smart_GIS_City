import { Field } from '../common'

/**
 * QueryBar — the /compare query form.
 *
 * Deliberately NOT a reused copy of the Explorer's QueryControls: that component
 * also owns category visibility, the trace checkbox and route waypoints, all of
 * which are meaningless here. Bending it into a second shape would add props and
 * branches for no shared behaviour, so /compare has a small form of its own.
 *
 * Modes are limited to kNN and RANGE on purpose: point/radius and route
 * filtering return no QueryTrace, so their comparison columns would be empty.
 *
 * It performs no spatial work: it collects numbers and hands them to the page.
 */
export default function QueryBar({
  params,
  onChange,
  categories = [],
  onRun,
  onReset,
  running = false,
}) {
  const set = (patch) => onChange({ ...params, ...patch })
  const numeric = (value) => {
    const parsed = Number(value)
    return Number.isFinite(parsed) ? parsed : ''
  }

  const canRun = params.mode === 'nearest'
    ? Number.isFinite(params.lat) && Number.isFinite(params.lon)
    : [params.minLat, params.minLon, params.maxLat, params.maxLon].every(Number.isFinite)

  return (
    <div className="stack">
      <div className="cmp-form">
        <Field label="Query type" htmlFor="cmp-mode">
          <select
            id="cmp-mode"
            className="input"
            value={params.mode}
            onChange={(event) => set({ mode: event.target.value })}
          >
            <option value="nearest">Nearest neighbour (kNN)</option>
            <option value="range">Range query (rectangle)</option>
          </select>
          <span className="field__hint">
            Route filtering and point/radius are excluded here: the engine
            attaches no QueryTrace to them, so there would be no counters to
            compare.
          </span>
        </Field>

        <Field label="Category" htmlFor="cmp-category">
          <select
            id="cmp-category"
            className="input"
            value={params.category}
            onChange={(event) => set({ category: event.target.value })}
          >
            <option value="">All categories</option>
            {categories.map((option) => (
              <option key={option.key} value={option.key}>
                {option.label} ({option.count})
              </option>
            ))}
          </select>
        </Field>

        {params.mode === 'nearest' ? (
          <>
            <Field label="k (results)" htmlFor="cmp-k">
              <input
                id="cmp-k"
                className="input"
                type="number"
                min="1"
                max="50"
                value={params.k}
                onChange={(event) => set({ k: numeric(event.target.value) })}
              />
            </Field>
            <Field label="Query latitude" htmlFor="cmp-lat">
              <input
                id="cmp-lat"
                className="input"
                type="number"
                step="0.0001"
                value={params.lat}
                onChange={(event) => set({ lat: numeric(event.target.value) })}
              />
            </Field>
            <Field label="Query longitude" htmlFor="cmp-lon">
              <input
                id="cmp-lon"
                className="input"
                type="number"
                step="0.0001"
                value={params.lon}
                onChange={(event) => set({ lon: numeric(event.target.value) })}
              />
            </Field>
          </>
        ) : (
          <>
            <Field label="South-west latitude" htmlFor="cmp-minlat">
              <input
                id="cmp-minlat"
                className="input"
                type="number"
                step="0.0001"
                value={params.minLat}
                onChange={(event) => set({ minLat: numeric(event.target.value) })}
              />
            </Field>
            <Field label="South-west longitude" htmlFor="cmp-minlon">
              <input
                id="cmp-minlon"
                className="input"
                type="number"
                step="0.0001"
                value={params.minLon}
                onChange={(event) => set({ minLon: numeric(event.target.value) })}
              />
            </Field>
            <Field label="North-east latitude" htmlFor="cmp-maxlat">
              <input
                id="cmp-maxlat"
                className="input"
                type="number"
                step="0.0001"
                value={params.maxLat}
                onChange={(event) => set({ maxLat: numeric(event.target.value) })}
              />
            </Field>
            <Field label="North-east longitude" htmlFor="cmp-maxlon">
              <input
                id="cmp-maxlon"
                className="input"
                type="number"
                step="0.0001"
                value={params.maxLon}
                onChange={(event) => set({ maxLon: numeric(event.target.value) })}
              />
            </Field>
          </>
        )}
      </div>

      <div className="row">
        <button
          type="button"
          className="btn btn--primary"
          onClick={onRun}
          disabled={!canRun || running}
        >
          {running ? 'Running…' : 'Run on all four indexes'}
        </button>
        <button type="button" className="btn btn--sm" onClick={onReset} disabled={running}>
          Reset
        </button>
      </div>
      {!canRun ? (
        <p className="dim" style={{ fontSize: 'var(--text-xs)', margin: 0 }}>
          Enter valid coordinates to enable the comparison.
        </p>
      ) : null}
    </div>
  )
}
