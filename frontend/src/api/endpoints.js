/**
 * Every backend endpoint the frontend is allowed to use, in one file.
 *
 * Nothing here invents data or computes anything spatial: the backend owns the
 * Quad Tree, the R-Tree and every query answer.  This file is only a typed-ish
 * list of calls so components stay readable.
 */

import { api } from './client'

/* ------------------------------- meta ---------------------------------- */

export const getHealth = () => api.get('/api/health')
export const getDataset = () => api.get('/api/dataset')
export const getCategories = () => api.get('/api/categories')

/* --------------------------- map / structure ---------------------------- */

/** Compact POI layer for the canvas. Filters are optional. */
export const getPois = ({ category, sourceType, limit } = {}) => {
  const params = new URLSearchParams()
  if (category) params.set('category', category)
  if (sourceType) params.set('source_type', sourceType)
  if (limit) params.set('limit', String(limit))
  const query = params.toString()
  return api.get(`/api/pois${query ? `?${query}` : ''}`)
}

/** The REAL Quad Tree: node rectangles with the same ids QueryTrace reports. */
export const getQuadTreeStructure = (maxDepth) =>
  api.get(`/api/structure/quadtree${maxDepth != null ? `?max_depth=${maxDepth}` : ''}`)

/** The REAL R-Tree: node MBRs with the same ids QueryTrace reports. */
export const getRTreeStructure = (maxLevel) =>
  api.get(`/api/structure/rtree${maxLevel != null ? `?max_level=${maxLevel}` : ''}`)

/* ------------------------------- queries -------------------------------- */

export const searchNearest = ({ latitude, longitude, k, category, index, trace }) =>
  api.post('/api/search/nearest', {
    latitude,
    longitude,
    k,
    category: category || null,
    index,
    trace: Boolean(trace),
  })

export const searchRange = ({ minLat, minLon, maxLat, maxLon, category, index, trace }) =>
  api.post('/api/search/range', {
    min_lat: minLat,
    min_lon: minLon,
    max_lat: maxLat,
    max_lon: maxLon,
    category: category || null,
    index,
    trace: Boolean(trace),
  })

export const searchPoint = ({ latitude, longitude, radiusKm, category, index }) =>
  api.post('/api/search/point', {
    latitude,
    longitude,
    radius_km: radiusKm,
    category: category || null,
    index,
  })

export const searchRoute = ({ route, bufferKm, category, index }) =>
  api.post('/api/search/route', {
    route,
    buffer_km: bufferKm,
    category: category || null,
    index,
  })

/* --------------------------- POI insertion ------------------------------ */

export const createPoi = (poi) => api.post('/api/poi', poi)
export const getPoi = (id) => api.get(`/api/poi/${encodeURIComponent(id)}`)

/* --------------------------- diagnostics -------------------------------- */

/** One traced query (knn or range) — GET with query parameters. */
export const getQueryTrace = ({ latitude, longitude, k = 5, category, index, type = 'knn', radiusKm }) => {
  const params = new URLSearchParams({
    lat: String(latitude),
    lon: String(longitude),
    type,
    index,
  })
  if (type === 'range') params.set('radius_km', String(radiusKm ?? 2))
  else params.set('k', String(k))
  if (category) params.set('category', category)
  return api.get(`/api/query/trace?${params.toString()}`)
}

