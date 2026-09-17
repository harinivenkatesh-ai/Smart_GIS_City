/**
 * immutableCache — one in-flight promise per never-changing GET.
 *
 * WHY THIS EXISTS
 *   Some responses cannot change while the server process is alive: the
 *   precomputed benchmark tables and the dataset summary.  Pages that show them
 *   remount on every navigation, and React 18 StrictMode runs effects twice in
 *   development, so a naive `useApi` would fire the same GET several times.
 *
 *   This is the same pattern `useDataset` and `useTreeStructures` already use
 *   (module-level promise + "never cache a failure"), factored out so Phase E
 *   pages do not grow a third copy of it.
 *
 * WHAT IT DELIBERATELY IS NOT
 *   It is not a state-management library, not a request library and not a
 *   generic HTTP cache.  It has no invalidation policy, no TTL and no
 *   normalisation: the caller decides when to call `invalidate()`.
 *
 * @module lib/immutableCache
 */

/**
 * @param {() => Promise<any>} fetcher
 * @param {{ name?: string }} [options]
 */
export function createImmutableCache(fetcher, options = {}) {
  const name = options.name ?? 'resource'

  let promise = null // the in-flight (or settled) GET
  let value /** the resolved value, kept for synchronous `peek()` */
  let settled = false

  return {
    name,

    /** Last resolved value, or undefined if never fetched. Synchronous. */
    peek() {
      return settled ? value : undefined
    },

    /** True once a value is available (lets a hook skip its loading state). */
    hasValue() {
      return settled
    },

    /**
     * Fetch at most once. Concurrent callers share the SAME promise, so two
     * components mounting together cause exactly one network request.
     */
    get() {
      if (promise) return promise
      promise = Promise.resolve()
        .then(() => fetcher())
        .then((result) => {
          value = result
          settled = true
          return result
        })
        .catch((error) => {
          // Never cache a failure: the next caller must be able to retry.
          promise = null
          throw error
        })
      return promise
    },

    /** Drop the cached value so the next `get()` hits the network again. */
    invalidate() {
      promise = null
      value = undefined
      settled = false
    },
  }
}
