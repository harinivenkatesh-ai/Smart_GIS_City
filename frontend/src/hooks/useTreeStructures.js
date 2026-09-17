import { useCallback, useState } from 'react'
import { getQuadTreeStructure, getRTreeStructure } from '../api/endpoints'
import { ApiError } from '../api/client'

/**
 * useTreeStructures — the REAL tree geometry, straight from the backend.
 *
 * These payloads are the serialised node objects the engine actually holds:
 *   QuadTree node : { id, parent_id, min_x, min_y, max_x, max_y, depth,
 *                     points, leaf, quadrant }
 *   RTree node    : { id, parent_id, min_x, min_y, max_x, max_y, level,
 *                     entries, leaf, children[] | poi_ids[] }
 *
 * Node ids are the SAME ids QueryTrace reports, which is what lets the canvas
 * highlight exactly the nodes the algorithm touched.
 *
 * The frontend never subdivides, never computes an MBR and never groups a
 * single point: it only projects these rectangles onto the canvas.
 */

// Both payloads are large, so they stay cached until a live insert invalidates them.
const cache = { quadtree: null, rtree: null }

export function invalidateTreeStructures() {
  cache.quadtree = null
  cache.rtree = null
}

export function useTreeStructures() {
  const [quadtree, setQuadtree] = useState(cache.quadtree)
  const [rtree, setRtree] = useState(cache.rtree)
  const [loading, setLoading] = useState(null) // 'quadtree' | 'rtree' | null
  const [error, setError] = useState(null)

  const load = useCallback(async (which) => {
    if (cache[which]) {
      if (which === 'quadtree') setQuadtree(cache.quadtree)
      else setRtree(cache.rtree)
      return
    }
    setLoading(which)
    setError(null)
    try {
      const payload = which === 'quadtree' ? await getQuadTreeStructure() : await getRTreeStructure()
      cache[which] = payload
      if (which === 'quadtree') setQuadtree(payload)
      else setRtree(payload)
    } catch (err) {
      cache[which] = null // never cache a failure
      setError(err instanceof ApiError ? err : new ApiError(0, 'unknown', String(err?.message ?? err)))
    } finally {
      setLoading(null)
    }
  }, [])

  const refresh = useCallback(() => {
    invalidateTreeStructures()
    setQuadtree(null)
    setRtree(null)
    setError(null)
  }, [])

  return { quadtree, rtree, loading, error, load, refresh }
}
