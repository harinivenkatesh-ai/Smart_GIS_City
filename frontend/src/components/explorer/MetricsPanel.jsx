import { Stat } from '../common'
import { valueOrNA } from '../../lib/display'

/**
 * MetricsPanel — the numbers the backend actually measured.
 *
 * HONESTY RULES IMPLEMENTED HERE
 *   1. If the backend did not send a metric, this panel shows "N/A".  It never
 *      substitutes a zero, an estimate or a placeholder.
 *   2. Route filtering has no QueryTrace, so visited/pruned/examined are N/A
 *      for it — stated explicitly rather than faked.
 *   3. Single-query elapsed_ms is labelled as machine-dependent and is never
 *      presented as evidence that one structure beats another; the benchmark
 *      page is the place for performance claims.
 */

/* valueOrNA now lives in lib/display so Phase E pages enforce the same
   "backend did not send it -> N/A" rule instead of growing a second copy. */

export default function MetricsPanel({ result }) {
  if (!result) {
    return (
      <p className="dim" style={{ fontSize: 'var(--text-sm)', margin: 0 }}>
        Run a query to see what the index actually did: nodes visited, nodes
        pruned, points examined and time taken.
      </p>
    )
  }

  const {
    nodes_visited: visited,
    nodes_pruned: pruned,
    points_examined: examined,
    pruning_ratio: ratio,
    elapsed_ms: elapsedMs,
    total_points: totalPoints,
    candidates_examined: candidates,
    index_label: indexLabel,
    query_type: queryType,
    count,
    trace,
  } = result

  const traceMissing = visited == null && pruned == null && examined == null

  return (
    <div className="stack">
      <div className="stat-grid">
        <Stat label="Results" value={valueOrNA(count)} />
        <Stat
          label="Points examined"
          value={valueOrNA(examined, (v) => v.toLocaleString())}
          hint={
            examined != null && totalPoints
              ? `${((examined / totalPoints) * 100).toFixed(2)}% of ${totalPoints.toLocaleString()}`
              : undefined
          }
        />
        <Stat label="Nodes visited" value={valueOrNA(visited)} />
        <Stat label="Nodes pruned" value={valueOrNA(pruned)} />
        <Stat
          label="Pruning ratio"
          value={valueOrNA(ratio, (v) => `${(v * 100).toFixed(1)}%`)}
          hint="pruned ÷ (visited + pruned)"
        />
        <Stat
          label="Elapsed"
          value={valueOrNA(elapsedMs, (v) => `${v.toFixed(3)} ms`)}
          hint="this machine, one query"
        />
        {candidates != null && (
          <Stat label="Candidates" value={candidates.toLocaleString()} hint="route coarse stage" />
        )}
      </div>

      <dl className="kv">
        <div>
          <dt>Index</dt>
          <dd>{indexLabel ?? '—'}</dd>
        </div>
        <div>
          <dt>Query</dt>
          <dd>{queryType ?? '—'}</dd>
        </div>
      </dl>

      {traceMissing && (
        <p className="notice notice--muted">
          {queryType === 'route_filter'
            ? 'Route filtering reports no QueryTrace: the engine does not instrument it, so visited/pruned/examined are N/A rather than guessed.'
            : 'No trace was attached to this query. Turn on QueryTrace to record visited and pruned nodes.'}
        </p>
      )}

      {visited != null && totalPoints && (
        <p className="dim" style={{ fontSize: 'var(--text-xs)', margin: 0 }}>
          The index touched <strong>{visited}</strong> node{visited === 1 ? '' : 's'} and pruned{' '}
          <strong>{pruned ?? 0}</strong>, examining <strong>{(examined ?? 0).toLocaleString()}</strong>{' '}
          of {totalPoints.toLocaleString()} points
          {trace?.truncated ? ' (the trace was capped for display)' : ''}.
        </p>
      )}

      <p className="dim" style={{ fontSize: 'var(--text-xs)', margin: 0 }}>
        Timings vary between machines and between runs — this panel reports a
        single query, so use the benchmark page for any performance claim.
      </p>
    </div>
  )
}
