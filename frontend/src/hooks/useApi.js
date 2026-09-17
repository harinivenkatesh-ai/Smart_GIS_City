import { useCallback, useEffect, useRef, useState } from 'react'
import { ApiError } from '../api/client'

/**
 * Minimal data-fetching hook: { data, loading, error, reload }.
 *
 * No Redux, no react-query — the app has a handful of endpoints and this keeps
 * the code readable for a second-year student.
 */
export function useApi(fetcher, deps = [], { immediate = true } = {}) {
  const [data, setData] = useState(null)
  const [loading, setLoading] = useState(Boolean(immediate))
  const [error, setError] = useState(null)
  const mounted = useRef(true)
  const fetcherRef = useRef(fetcher)

  useEffect(() => {
    fetcherRef.current = fetcher
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps)

  const run = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const result = await fetcherRef.current()
      if (mounted.current) setData(result)
      return result
    } catch (err) {
      if (mounted.current) {
        setError(err instanceof ApiError ? err : new ApiError(0, 'unknown', String(err?.message ?? err)))
      }
      return null
    } finally {
      if (mounted.current) setLoading(false)
    }
  }, [])

  useEffect(() => {
    mounted.current = true
    if (immediate) run()
    return () => {
      mounted.current = false
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [immediate, run])

  return { data, loading, error, reload: run, setData }
}
