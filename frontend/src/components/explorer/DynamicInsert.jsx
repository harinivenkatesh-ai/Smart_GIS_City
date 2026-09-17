import { useState } from 'react'
import { createPoi } from '../../api/endpoints'
import { ApiError } from '../../api/client'
import { isWithinServiceArea, SERVICE_BOUNDS } from '../../lib/bounds'

const EMPTY = { name: '', category: 'park', latitude: '', longitude: '' }

/**
 * DynamicInsert — lets the user add a new POI to the LIVE engine.
 *
 * The component calls POST /api/poi which goes all the way to
 * SpatialQueryEngine.dynamic_insert, updating the Quad Tree, R-Tree,
 * linear and 1-D baselines in place.  No rebuild happens.
 *
 * Props:
 *   onInserted(poi) — called with the backend-confirmed POI object so the
 *                     caller can merge it into the map layer immediately.
 *   onRefresh()     — called to pull fresh category counts from the server.
 */
export default function DynamicInsert({ categories = [], onInserted, onRefresh }) {
  const [form, setForm] = useState(() => ({ ...EMPTY, category: categories[0]?.key ?? EMPTY.category }))
  const [status, setStatus] = useState(null) // null | 'loading' | 'ok' | 'error'
  const [message, setMessage] = useState('')
  const [insertedPoi, setInsertedPoi] = useState(null)

  function set(field, value) {
    setForm((prev) => ({ ...prev, [field]: value }))
    // Clear any previous feedback when the user starts editing again.
    if (status !== 'loading') {
      setStatus(null)
      setMessage('')
      setInsertedPoi(null)
    }
  }

  async function handleSubmit(e) {
    e.preventDefault()

    const lat = parseFloat(form.latitude)
    const lon = parseFloat(form.longitude)

    if (!form.name.trim()) {
      setStatus('error')
      setMessage('POI name is required.')
      return
    }
    if (!Number.isFinite(lat) || !Number.isFinite(lon)) {
      setStatus('error')
      setMessage('Latitude and longitude must be valid numbers.')
      return
    }
    if (!isWithinServiceArea(lat, lon)) {
      setStatus('error')
      setMessage(
        `Coordinates must be within the Chennai service area ` +
        `(${SERVICE_BOUNDS.minLatitude}-${SERVICE_BOUNDS.maxLatitude}, ` +
        `${SERVICE_BOUNDS.minLongitude}-${SERVICE_BOUNDS.maxLongitude}).`,
      )
      return
    }
    if (!categories.some((category) => category.key === form.category)) {
      setStatus('error')
      setMessage('Choose a valid POI category.')
      return
    }

    setStatus('loading')
    setMessage('')
    setInsertedPoi(null)

    try {
      const result = await createPoi({
        name: form.name.trim(),
        category: form.category,
        latitude: lat,
        longitude: lon,
      })

      const poi = result?.poi
      setInsertedPoi(poi)
      setStatus('ok')
      setMessage(
        `"${poi?.name ?? form.name}" added (id: ${poi?.id ?? '?'}) — ` +
        `now in Quad Tree & R-Tree.`,
      )
      setForm(EMPTY)

      // Merge into the canvas layer without a round-trip and then refresh
      // counts/categories so everything stays consistent.
      if (poi) onInserted?.(poi)
      await onRefresh?.()
    } catch (err) {
      setStatus('error')
      setMessage(
        err instanceof ApiError
          ? err.displayMessage
          : String(err?.message ?? 'Unexpected error — check the console.'),
      )
    }
  }

  return (
    <form className="di-form" onSubmit={handleSubmit} noValidate>
      <div className="field">
        <label className="field__label" htmlFor="di-name">
          POI name
        </label>
        <input
          id="di-name"
          className="input"
          type="text"
          placeholder="e.g. Marina Beach Park"
          value={form.name}
          onChange={(e) => set('name', e.target.value)}
          disabled={status === 'loading'}
          required
          maxLength={200}
        />
      </div>

      <div className="field">
        <label className="field__label" htmlFor="di-category">
          Category
        </label>
        <select
          id="di-category"
          className="select"
          value={form.category}
          onChange={(e) => set('category', e.target.value)}
          disabled={status === 'loading'}
        >
          {categories.map((cat) => (
            <option key={cat.key} value={cat.key}>
              {cat.label}
            </option>
          ))}
        </select>
      </div>

      <div className="grid--2">
        <div className="field">
          <label className="field__label" htmlFor="di-lat">
            Latitude
          </label>
          <input
            id="di-lat"
            className="input"
            type="number"
            step="any"
            placeholder="13.0827"
            value={form.latitude}
            onChange={(e) => set('latitude', e.target.value)}
            disabled={status === 'loading'}
            required
          />
        </div>

        <div className="field">
          <label className="field__label" htmlFor="di-lon">
            Longitude
          </label>
          <input
            id="di-lon"
            className="input"
            type="number"
            step="any"
            placeholder="80.2707"
            value={form.longitude}
            onChange={(e) => set('longitude', e.target.value)}
            disabled={status === 'loading'}
            required
          />
        </div>
      </div>

      <button
        id="di-add-point"
        type="submit"
        className="btn btn--primary btn--block"
        disabled={status === 'loading'}
      >
        {status === 'loading' ? (
          <>
            <span className="spinner" />
            Inserting…
          </>
        ) : (
          '＋ Add Point'
        )}
      </button>

      {status === 'ok' && (
        <p className="di-feedback di-feedback--ok" role="status">
          ✓ {message}
        </p>
      )}
      {status === 'error' && (
        <p className="di-feedback di-feedback--error" role="alert">
          ✕ {message}
        </p>
      )}

      {insertedPoi && (
        <div className="di-result">
          <span className="di-result__label">Inserted POI</span>
          <dl className="kv">
            <div>
              <dt>ID</dt>
              <dd className="mono">{insertedPoi.id}</dd>
            </div>
            <div>
              <dt>Category</dt>
              <dd>{insertedPoi.category?.replace(/_/g, ' ')}</dd>
            </div>
            <div>
              <dt>Coords</dt>
              <dd className="mono">
                {insertedPoi.latitude?.toFixed(5)}, {insertedPoi.longitude?.toFixed(5)}
              </dd>
            </div>
          </dl>
        </div>
      )}
    </form>
  )
}
