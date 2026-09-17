/**
 * The Phase E resource caches, in one place.
 *
 * Only responses that genuinely cannot change while the server process is
 * alive belong here:
 *   - the benchmark tables are precomputed into benchmarks.json and the API
 *     never re-runs the suite (see the `note` field of the response);
 *   - the dataset summary changes only when a POI is inserted, and the
 *     insertion flow calls `datasetResource.invalidate()`.
 *
 * Anything that CAN change (query results, tree structure after an insert)
 * must keep using plain calls or the existing hooks.
 */

import { createImmutableCache } from '../lib/immutableCache'
import { getCategories, getDataset } from './endpoints'

/** Dataset counts and provenance (~4 KB). Invalidated after a POI insert. */
export const datasetResource = createImmutableCache(getDataset, { name: 'dataset' })

/**
 * The category taxonomy (colours, labels, counts). Immutable for the lifetime
 * of the server process, and required by any screen that filters by category.
 */
export const categoriesResource = createImmutableCache(getCategories, {
  name: 'categories',
})
