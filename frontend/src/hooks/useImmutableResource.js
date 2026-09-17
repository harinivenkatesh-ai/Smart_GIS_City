import { useCallback, useEffect, useState } from 'react'
import { ApiError } from '../api/client'

/**
 * useImmutableResource — React binding for `createImmutableCache`.
 *
 * Semantics match the hooks the Explorer already relies on:
 *   - a cached value is rendered immediately, with no loading flash;
 *   - two mounts (including StrictMode's double-invoke) share one request;
 *   - a failed request is never cached, so `reload()` can retry.
 *
 * @param {ReturnType<import('../lib/immutableCache').createImmutableCache>} cache
 */
export function useImmutableResource(cache, options = {}) {
  const { immediate = true } = options

  const [data, setData] = useState(() => cache.peek() ?? null)
  const [loading, setLoading] = useState(() => immediate && !cache.hasValue())
  const [error, setError] = useState(null)

  const load = useCallback(async () => {
    // A value already in cache: adopt it without a spinner.
    if (cache.hasValue()) {
      setData(cache.peek())
      setLoading(false)
      return cache.peek()
    }
    setLoading(true)
    setError(null)
    try {
      const result = await cache.get()
      setData(result)
      return result
    } catch (err) {
      setError(
        err instanceof ApiError ? err : new ApiError(0, 'unknown', String(err?.message ?? err)),
      )
      return null
    } finally {
      setLoading(false)
    }
  }, [cache])

  useEffect(() => {
    if (immediate) load()
  }, [immediate, load])

  /** Re-fetch from the server and replace the cached value. */
  const refresh = useCallback(async () => {
    cache.invalidate()
    return load()
  }, [cache, load])

  return { data, loading, error, reload: load, refresh }
}
