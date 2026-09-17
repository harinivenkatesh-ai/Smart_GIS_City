import { Badge, Stat } from '../common'
import { valueOrNA } from '../../lib/display'

/**
 * TracePanel — what the index actually did, straight from QueryTrace.
 *
 * EVERYTHING here comes from the backend's own trace object:
 *   - the counts (visited / pruned / examined),
 *   - the node IDs, which are the real IDs of the tree nodes the engine holds
 *     (verified against /api/structure/quadtree and /api/structure/rtree),
 *   - the `steps`, which are the engine's own narration of why it stopped.
 *
 * Nothing is reconstructed, ordered by guesswork, or animated beyond the order
 * the backend reported.  When a query type has no trace we say so plainly
 * instead of inventing a traversal.
 */

const MAX_CHIPS = 40

function NodeChips({ ids, tone }) {
  if (!ids || !ids.length) {
    return (
      <p className="dim" style={{ fontSize: 'var(--text-xs)', margin: 0 }}>
        {tone === 'visited'
          ? 'No tree nodes were visited (this method has no tree to walk).'
          : 'No nodes were pruned.'}
      </p>
    )
  }
  const shown = ids.slice(0, MAX_CHIPS)
  return (
    <div className="chip-row">
      {shown.map((id) => (
        <span key={id} className={`chip chip--${tone} mono`}>
          {id}
        </span>
      ))}
      {ids.length > shown.length && (
        <span className="dim" style={{ fontSize: 'var(--text-xs)' }}>
          +{ids.length - shown.length} more
        </span>
      )}
    </div>
  )
}

export default function TracePanel({ result }) {
  const trace = result?.trace

  if (!trace) {
    return (
      <p className="notice notice--muted">
        {result?.query_type === 'route_filter'
          ? 'Trace unavailable for this query type: route filtering is not instrumented by the engine, so no visited or pruned nodes can be shown.'
          : 'Trace unavailable for this query type. Turn on QueryTrace in the controls to record visited and pruned nodes.'}
      </p>
    )
  }

  const visited = trace.visited_nodes ?? []
  const pruned = trace.pruned_nodes ?? []
  const steps = trace.steps ?? []

  // When the backend caps a long trace it STILL reports the exact counts
  // (`nodes_visited` / `nodes_pruned`) while shipping a shorter id list.  Showing
  // `visited.length` here would under-report a truncated query by hundreds of
  // nodes, so the headline numbers are the backend's exact counts and the list
  // length is quoted separately.
  const exactVisited = trace.nodes_visited ?? visited.length
  const exactPruned = trace.nodes_pruned ?? pruned.length
  const capped = Boolean(trace.truncated)

  return (
    <div className="stack stack--tight">
      <div className="row row--between">
        <span className="panel__label">{trace.algorithm}</span>
        <Badge tone={trace.truncated ? 'warning' : 'info'}>{trace.query}</Badge>
      </div>

      <div className="stat-grid">
        <Stat
          label="Nodes visited"
          value={exactVisited}
          hint={capped ? `exact count — ${visited.length} ids listed` : undefined}
        />
        <Stat
          label="Nodes pruned"
          value={exactPruned}
          hint={capped ? `exact count — ${pruned.length} ids listed` : undefined}
        />
        <Stat
          label="Points examined"
          value={(trace.points_examined ?? 0).toLocaleString()}
          hint={
            result.total_points
              ? `${(((trace.points_examined ?? 0) / result.total_points) * 100).toFixed(2)}% of ${result.total_points.toLocaleString()}`
              : undefined
          }
        />
        <Stat
          label="Pruning"
          value={valueOrNA(trace.pruning_ratio, (v) => `${(v * 100).toFixed(1)}%`)}
          hint="pruned ÷ (visited + pruned)"
        />
      </div>

      <div>
        <span className="panel__label">Visited nodes ({visited.length})</span>
        <NodeChips ids={visited} tone="visited" />
      </div>

      <div>
        <span className="panel__label">Pruned nodes ({pruned.length})</span>
        <NodeChips ids={pruned} tone="pruned" />
      </div>

      {trace.truncated && (
        <p className="notice notice--muted">
          The backend capped this trace for transport: {visited.length} of{' '}
          {exactVisited} visited ids and {pruned.length} of {exactPruned} pruned
          ids are listed. The counts above are the exact totals; only the id
          lists are truncated, so playback replays the ids that were shipped.
        </p>
      )}

      {steps.length > 0 && (
        <div>
          <span className="panel__label">Why the search stopped</span>
          <ol className="trace-steps">
            {steps.map((step, index) => (
              <li key={`${index}-${step.slice(0, 24)}`}>{step}</li>
            ))}
          </ol>
        </div>
      )}

      <p className="dim" style={{ fontSize: 'var(--text-xs)', margin: 0 }}>
        These are the engine&apos;s own node identifiers — the same ids returned
        by <code className="mono">/api/structure/{result.index}</code>.
      </p>
    </div>
  )
}
