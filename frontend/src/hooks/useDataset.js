import { useCallback, useEffect, useState } from 'react'
import { getCategories, getPois } from '../api/endpoints'
import { ApiError } from '../api/client'

/**
 * The POI layer and the taxonomy.
 *
 * Both are fetched ONCE per page load and cached at module level, because:
 *   - /api/pois returns ~2 000 records (≈560 KB); refetching it on every
 *     navigation would be wasteful and would make the canvas flash empty;
 *   - the taxonomy (colours, labels, counts) must come from the API, never
 *     from a hardcoded list in the frontend (the brief forbids duplicating
 *     the dataset or the category table in client code).
 *
 * `refresh()` is exposed so Phase F (dynamic insertion) can pull the new POI
 * back from the server and invalidate the cache.
 */

let cache = null // { pois, categories } — module level, survives navigation

function loadAll() {
  if (!cache) {
    cache = Promise.all([getPois(), getCategories()]).then(([pois, categories]) => ({
      pois: pois?.pois ?? [],
      categories: categories?.categories ?? [],
    }))
  }
  return cache
}

export function invalidateDataset() {
  cache = null
}

export function useDataset() {
  const [pois, setPois] = useState(cache?.__pois ?? [])
  const [categories, setCategories] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)

  const load = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const data = await loadAll()
      setPois(data.pois)
      setCategories(data.categories)
    } catch (err) {
      invalidateDataset() // never cache a failure
      setError(err instanceof ApiError ? err : new ApiError(0, 'unknown', String(err?.message ?? err)))
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    load()
  }, [load])

  /** Pull fresh data from the server (used after inserting a POI). */
  const refresh = useCallback(async () => {
    invalidateDataset()
    await load()
  }, [load])

  /** Merge a single POI into the local layer without a round trip. */
  const addLocalPoi = useCallback((poi) => {
    if (!poi) return
    setPois((current) => (current.some((p) => p.id === poi.id) ? current : [...current, poi]))
  }, [])

  return { pois, categories, loading, error, refresh, addLocalPoi }
}

/** category key -> { label, color, count } for fast lookup while drawing. */
export function indexCategories(categories) {
  const map = new Map()
  for (const category of categories) map.set(category.key, category)
  return map
}
