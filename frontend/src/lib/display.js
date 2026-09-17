/**
 * Shared display rules for Phase E.
 *
 * Two rules run through the whole application and are enforced here so every
 * page behaves identically:
 *
 *   1. A metric the backend did not send is rendered as "N/A" — never as 0,
 *      never as an estimate.  (Linear Scan and the 1-D baseline have no tree,
 *      so their visited/pruned/ratio are genuinely absent, not zero.)
 *   2. A single query's elapsed_ms is one sample on one machine.  It is always
 *      labelled as run-dependent and is never turned into a speedup, a ranking
 *      or a performance claim.  Measured claims live on the benchmark page and
 *      come from the precomputed benchmark tables.
 *
 * No benchmark number is stored in this file.  Nothing here computes anything
 * spatial.
 *
 * @module lib/display
 */

/** Render a backend metric, or "N/A" when the backend did not provide it. */
export function valueOrNA(value, format = (v) => v) {
  return value == null ? 'N/A' : format(value)
}

/** "0.328 ms". Returns "N/A" for a missing value. */
export function formatMs(ms, digits = 3) {
  return valueOrNA(ms, (v) => `${Number(v).toFixed(digits)} ms`)
}

/** "1,474" — thousands separated, "N/A" when absent. */
export function formatCount(value) {
  return valueOrNA(value, (v) => Number(v).toLocaleString())
}

/** 0.4375 -> "43.8%". Returns "N/A" for a missing value. */
export function formatPercent(fraction, digits = 1) {
  return valueOrNA(fraction, (v) => `${(Number(v) * 100).toFixed(digits)}%`)
}

/** "x of y (z%)" helper for counters, N/A-safe. */
export function formatShare(part, total, digits = 2) {
  if (part == null || !total) return 'N/A'
  return `${Number(part).toLocaleString()} of ${Number(total).toLocaleString()} (${(
    (part / total) *
    100
  ).toFixed(digits)}%)`
}

/**
 * Identity colours shared by charts, legends and badges.
 * These mirror the --quadtree / --rtree / --linear / --oned design tokens in
 * tokens.css so the Explorer, the compare table and the benchmark charts all
 * use one colour per index.  Index *labels* are NOT duplicated here — they
 * always come from the API (`index_labels`) so they cannot drift.
 */
export const INDEX_COLORS = {
  quadtree: '#38bdf8',
  rtree: '#a78bfa',
  linear: '#fb923c',
  oned: '#94a3b8',
}

/** Colour used when an index key is unknown. */
export const FALLBACK_COLOR = '#7dd3fc'

export function indexColor(key) {
  return INDEX_COLORS[key] ?? FALLBACK_COLOR
}

/**
 * Does this response describe a method that has a TREE at all?
 *
 * Linear Scan and the 1-D baseline have no nodes, so the API reports
 * nodes_visited = 0, nodes_pruned = 0 and pruning_ratio = null. Those zeros are
 * literally true ("it opened no nodes") but they are not comparable with a Quad
 * Tree's 63: they are the absence of a structure, not a measurement of one.
 * The honest cell is therefore N/A, and the page says why next to it.
 *
 * A method is treated as tree-less only when the API sends that whole
 * signature — so a tree that genuinely visited and pruned nothing on some query
 * would still be reported as 0, not silently converted to N/A.
 */
export function isTreeless(response) {
  if (!response) return false
  return (
    response.nodes_visited === 0 &&
    response.nodes_pruned === 0 &&
    (response.pruning_ratio === null || response.pruning_ratio === undefined)
  )
}

/**
 * Canonical honesty strings.  Kept as constants so the same sentence appears
 * everywhere and cannot be paraphrased into something stronger by accident.
 */
export const HONESTY = {
  /** Caption for any single-query elapsed_ms. */
  elapsed: 'single query on this machine, one sample — not a benchmark',

  /** Caption for single-query structural counters. */
  counters: 'deterministic work counters — visited / pruned / points examined',

  /** The benchmark-vs-single-query distinction. */
  benchmarkVsSingle:
    'Benchmark numbers are the mean of 3 trials x 30 queries per configuration, measured in a separate run. A single query in the Explorer is one sample and is not comparable.',

  /** Why some cells say N/A. */
  naRule:
    'N/A means the backend did not report this metric — it is not zero and not an estimate. Tree-less methods (Linear Scan, 1-D baseline) have no nodes to visit or prune: the API sends 0 for those two counters and null for the pruning ratio, and they are displayed as N/A because "0 nodes visited" reads like a measurement of tree work that never happened.',

  /** The selectivity finding, stated as a finding rather than a caveat. */
  notUniversallyFaster:
    'Spatial indexes are not universally faster. As selectivity rises (a query returning a larger fraction of the dataset) both trees approach, and can fall below, linear-scan performance.',

  /** Why no ranking is shown. */
  noRanking:
    'No single index wins every workload. The tables show measured work and time per configuration so the trade-off is visible instead of reduced to a winner.',
}
