import { useEffect, useMemo, useRef, useState } from 'react'

/**
 * TracePlayer — replays the backend's QueryTrace, in the backend's order.
 *
 * WHAT IS REPLAYED
 *   QueryTrace records two append-only lists: `visited_nodes` (opened, in the
 *   order the algorithm opened them) and `pruned_nodes` (skipped, in the order
 *   it skipped them).  Playback walks the visited list first, then the pruned
 *   list, one node per step.
 *
 * WHAT IS NOT CLAIMED
 *   The tracer does not timestamp events, so the exact interleaving of a visit
 *   and a prune is NOT recoverable — we never interleave the two lists, because
 *   doing so would invent an order the backend never recorded.  The UI says so
 *   explicitly.
 */

const STEP_MS = 90

export default function TracePlayer({ trace, onStep, onReset, enabled }) {
  const [index, setIndex] = useState(-1)
  const [playing, setPlaying] = useState(false)
  const timer = useRef(null)

  const sequence = useMemo(() => {
    if (!trace) return []
    const visited = (trace.visited_nodes ?? []).map((id) => ({ id, kind: 'visited' }))
    const pruned = (trace.pruned_nodes ?? []).map((id) => ({ id, kind: 'pruned' }))
    return [...visited, ...pruned]
  }, [trace])

  // Any new trace restarts the playback.
  useEffect(() => {
    setIndex(-1)
    setPlaying(false)
  }, [trace])

  useEffect(() => {
    if (!playing || !sequence.length) return undefined
    timer.current = window.setInterval(() => {
      setIndex((current) => {
        const next = current + 1
        if (next >= sequence.length) {
          setPlaying(false)
          return current
        }
        return next
      })
    }, STEP_MS)
    return () => window.clearInterval(timer.current)
  }, [playing, sequence.length])

  useEffect(() => {
    onStep?.(index, sequence)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [index, sequence])

  const current = index >= 0 ? sequence[index] : null
  const visitedSoFar = current ? sequence.slice(0, index + 1).filter((s) => s.kind === 'visited').length : 0
  const prunedSoFar = current ? sequence.slice(0, index + 1).filter((s) => s.kind === 'pruned').length : 0

  if (!enabled || !trace) return null

  return (
    <div className="trace-player">
      <div className="row row--wrap">
        <button
          type="button"
          className="btn btn--sm btn--primary"
          onClick={() => (playing ? setPlaying(false) : setPlaying(true))}
          disabled={!sequence.length || index >= sequence.length - 1}
        >
          {playing ? '⏸ Pause' : '▶ Play Traversal'}
        </button>
        <button
          type="button"
          className="btn btn--sm"
          onClick={() => {
            setPlaying(false)
            setIndex(-1)
            onReset?.()
          }}
        >
          ↻ Restart
        </button>
        <span className="mono dim" style={{ fontSize: 'var(--text-xs)' }}>
          {index + 1}/{sequence.length}
        </span>
      </div>

      {current ? (
        <p className="trace-player__line">
          Step {index + 1} →{' '}
          <span className={current.kind === 'visited' ? 'chip chip--visited mono' : 'chip chip--pruned mono'}>
            #{current.id}
          </span>{' '}
          <strong>{current.kind}</strong>{' '}
          <span className="dim">
            ({visitedSoFar} visited, {prunedSoFar} pruned so far)
          </span>
        </p>
      ) : (
        <p className="trace-player__line dim">
          Press play to walk the trace from the first node the algorithm opened.
        </p>
      )}

      <p className="dim" style={{ fontSize: 'var(--text-xs)', margin: 0 }}>
        The backend records visited and pruned nodes as separate ordered lists;
        their exact interleaving is not recorded. Playback therefore follows each
        list in its recorded order.
      </p>
    </div>
  )
}
