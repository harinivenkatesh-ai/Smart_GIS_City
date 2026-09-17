import { Badge } from '../common'
import { compareResults, verdictWord, VERDICT } from '../../lib/compareEquality'

/**
 * EqualityVerdict — the answer to "do the four indexes agree?"
 *
 * The decision itself lives in lib/compareEquality.js (pure, testable, and
 * exercised directly by the QA harness with a deliberately mismatched input).
 * This component only renders it.
 *
 * Accessibility: the verdict is carried by the WORD (IDENTICAL / DIFFERENT /
 * INCOMPLETE), never by colour alone, and the badge is inside a live region so
 * a screen reader announces the outcome of the run.
 */
export default function EqualityVerdict({ byIndex, indexes, mode, errors = {} }) {
  const comparison = compareResults(byIndex, indexes)
  const { verdict, missing, differing, counts, available, allEmpty } = comparison

  const toneOf = {
    [VERDICT.IDENTICAL]: 'success',
    [VERDICT.SAME_SET]: 'warning',
    [VERDICT.DIFFERENT]: 'danger',
    [VERDICT.INCOMPLETE]: 'danger',
  }[verdict]

  return (
    <div className="cmp-verdict" aria-live="polite">
      <div className="row cmp-row cmp-row--between">
        <div className="row cmp-row">
          <span className="cmp-label">Result equality check</span>
          <Badge tone={toneOf}>{verdictWord(verdict)}</Badge>
        </div>
        <span className="mono dim" style={{ fontSize: 'var(--text-xs)' }}>
          {available.length ? `${counts[available[0]]} result${counts[available[0]] === 1 ? '' : 's'} per index` : 'no responses'}
        </span>
      </div>

      <p className="cmp-verdict__body">
        {verdict === VERDICT.IDENTICAL ? (
          <>
            All four indexes returned the <strong>same {counts[available[0]]} results in the
            same order</strong>. This is the correctness property the screen exists to
            demonstrate: pruning changes how much work an index does, never what the
            answer is.
          </>
        ) : verdict === VERDICT.SAME_SET ? (
          <>
            All four indexes returned the <strong>same {counts[available[0]]} results</strong>,
            but in a different order
            {mode === 'range'
              ? ' — a range query promises a set of POIs, not a sequence, so this is expected rather than wrong.'
              : ' — worth investigating, because kNN results are ordered deterministically by (distance, poi_id).'}
            {differing.length ? ` Order differs from the first index: ${differing.join(', ')}.` : ''}
          </>
        ) : verdict === VERDICT.DIFFERENT ? (
          <>
            The indexes returned <strong>different result sets</strong>
            {` (counts: ${available.map((k) => `${k} ${counts[k]}`).join(', ')})`}. Differing:{' '}
            {differing.join(', ')}. That would be a correctness defect — the benchmark
            suite checks indexed results against brute force on every row for exactly
            this reason.
          </>
        ) : (
          <>
            Equality <strong>cannot be claimed</strong>: {missing.length} of {indexes.length}{' '}
            index requests did not return a response ({missing.join(', ')}). A missing
            response is not an empty result, so no verdict is shown for this run.
          </>
        )}
      </p>

      {missing.length ? (
        <ul className="cmp-verdict__errors">
          {missing.map((key) => (
            <li key={key}>
              <strong>{key}</strong>
              {errors[key] ? ` — ${errors[key]}` : ' — unavailable'}
            </li>
          ))}
        </ul>
      ) : null}

      {allEmpty && !missing.length ? (
        <p className="cmp-verdict__body">
          Every index returned zero results, so there is nothing to compare — try a wider
          rectangle or a different category.
        </p>
      ) : null}

      <p className="cmp-method">
        Compared using the <strong>backend&apos;s own result <code>id</code> lists, in the
        order the backend returned them</strong>. No distance is recomputed, nothing is
        re-sorted, de-duplicated or re-ranked: the frontend only reads the ids.
      </p>
    </div>
  )
}
