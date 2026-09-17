import { Badge, EmptyState } from '../common'
import { indexColor, valueOrNA } from '../../lib/display'
import { VERDICT } from '../../lib/compareEquality'

/**
 * The confirmation mark printed next to each index.
 *
 * Three different things must not be collapsed into one symbol:
 *   '='  this index returned the SAME ID SEQUENCE as the reference index
 *   '≈'  it returned the SAME ID SET but in a different order — the members
 *        agree, the sequence does not (ordinary for a range query)
 *   '≠'  the result SET differs
 *
 * Printing '=' for the middle case would be false: the backend order is part of
 * the answer for kNN, and the verdict above already says the orders differ.
 */
export const MARK = { SAME_SEQUENCE: '=', SAME_SET: '≈', DIFFERENT: '≠' }

const SEP = '\u0000'

function sequenceOf(results) {
  return results.map((r) => r.id).join(SEP)
}

/** Sorted copy, used ONLY to test set membership — never to display an order. */
function setKeyOf(results) {
  return results.map((r) => r.id).sort().join(SEP)
}

/**
 * SharedResults — the actual result rows, straight from the API.
 *
 * Nothing here is hard-coded: names, categories, distances and ids are the
 * backend's own fields, printed as received.
 *
 * Two shapes:
 *   - the indexes agree  -> ONE shared, ranked list (the answer), followed by a
 *     short per-index confirmation so the reader can see all four reported it.
 *   - they disagree      -> one list per index, so the divergence is visible
 *     instead of being averaged away.
 *
 * `rank` comes from the backend for kNN. Range queries carry no rank and no
 * distance (the API returns null for both), so the position in the list is used
 * and the distance cell says N/A rather than inventing one.
 */

const MAX_IDS_SHOWN = 12

function formatDistance(km) {
  return valueOrNA(km, (v) => `${Number(v).toFixed(3)} km`)
}

function ResultRow({ result, position }) {
  return (
    <li className="cmp-result">
      <span className="cmp-result__rank mono">{result.rank ?? position}</span>
      <span className="cmp-result__main">
        <span className="cmp-result__name">{result.name ?? '—'}</span>
        <span className="cmp-result__meta">
          {result.category_label ?? result.category ?? '—'}
        </span>
      </span>
      <span className="cmp-result__dist mono">{formatDistance(result.distance_km)}</span>
      <span className="cmp-result__id mono">{result.id}</span>
    </li>
  )
}

function idSequence(results) {
  const ids = results.map((r) => r.id)
  const head = ids.slice(0, MAX_IDS_SHOWN).join(' ')
  return ids.length > MAX_IDS_SHOWN ? `${head} … +${ids.length - MAX_IDS_SHOWN} more` : head
}

export default function SharedResults({ byIndex, indexes, comparison, mode }) {
  const { verdict, available, referenceIds, allEmpty } = comparison

  if (allEmpty) {
    return (
      <EmptyState
        title="No results matched this query."
        hint="All four indexes returned zero POIs. Widen the rectangle, raise k, or pick another category."
      />
    )
  }

  const agree = verdict === VERDICT.IDENTICAL || verdict === VERDICT.SAME_SET
  const reference = available[0]

  // One mark per index, decided in this order: identical sequence -> same set
  // -> different set. The reference index is the yardstick, so it is '=' by
  // definition. compareEquality.js is not touched: this is only about which
  // symbol honestly describes an already-computed comparison.
  const referenceResults = byIndex[reference]?.results ?? []
  const referenceSequence = sequenceOf(referenceResults)
  const referenceSet = setKeyOf(referenceResults)

  const markFor = (key) => {
    if (key === reference) return { mark: MARK.SAME_SEQUENCE, why: 'reference index' }
    const results = byIndex[key]?.results ?? []
    if (sequenceOf(results) === referenceSequence) {
      return { mark: MARK.SAME_SEQUENCE, why: 'same ID sequence as the reference index' }
    }
    if (setKeyOf(results) === referenceSet) {
      return { mark: MARK.SAME_SET, why: 'same ID set, different order' }
    }
    return { mark: MARK.DIFFERENT, why: 'different result set' }
  }

  return (
    <div className="cmp-results">
      {agree ? (
        <section className="cmp-results__shared">
          <header className="cmp-results__head">
            <span className="cmp-label">Shared answer</span>
            <Badge tone={verdict === VERDICT.IDENTICAL ? 'success' : 'warning'}>
              {verdict === VERDICT.IDENTICAL
                ? `all ${available.length} indexes, same order`
                : 'same set, order differs'}
            </Badge>
          </header>
          <ol className="cmp-result-list">
            {byIndex[reference].results.map((result, i) => (
              <ResultRow key={result.id} result={result} position={i + 1} />
            ))}
          </ol>
          <p className="cmp-note">
            Shown from the {byIndex[reference].index_label ?? reference} response. The other
            indexes returned the same ids
            {verdict === VERDICT.IDENTICAL ? ' in the same order' : ' in a different order'}.
            {mode === 'range'
              ? ' A range query has no distance and no rank, so the distance column reads N/A and the order is the order the API returned.'
              : ''}
          </p>
        </section>
      ) : null}

      <section className="cmp-results__per">
        <header className="cmp-results__head">
          <span className="cmp-label">
            {agree ? 'Per-index confirmation' : 'Per-index results'}
          </span>
        </header>
        <ul className="cmp-confirm">
          {indexes.map((key) => {
            const response = byIndex[key]
            if (!response) {
              return (
                <li className="cmp-confirm__row cmp-confirm__row--missing" key={key}>
                  <span className="cmp-swatch" style={{ background: indexColor(key) }} aria-hidden="true" />
                  <span className="cmp-confirm__label">{key}</span>
                  <span className="cmp-confirm__ids mono">unavailable — request failed</span>
                </li>
              )
            }
            const results = response.results ?? []
            const { mark, why } = markFor(key)
            return (
              <li className="cmp-confirm__row" key={key}>
                <span className="cmp-swatch" style={{ background: indexColor(key) }} aria-hidden="true" />
                <span className="cmp-confirm__label">{response.index_label ?? key}</span>
                <span
                  className={`cmp-confirm__mark cmp-confirm__mark--${
                    mark === MARK.SAME_SEQUENCE ? 'same' : mark === MARK.SAME_SET ? 'set' : 'differs'
                  }`}
                  title={why}
                  data-mark={mark}
                >
                  {mark}
                  <span className="sr-only"> {why}</span>
                </span>
                <span className="cmp-confirm__ids mono">
                  {results.length ? idSequence(results) : 'no results'}
                </span>
                <span className="cmp-confirm__count mono dim">{results.length} ids</span>
              </li>
            )
          })}
        </ul>
        <p className="cmp-note">
          The mark is never colour-only and each symbol means one thing:
          <span className="mono"> {MARK.SAME_SEQUENCE} </span> this index returned the same ID
          sequence as the first index;
          <span className="mono"> {MARK.SAME_SET} </span> it returned the same ID set but in a
          different order;
          <span className="mono"> {MARK.DIFFERENT} </span> the result set itself differs.
        </p>
      </section>

      {!agree && verdict !== VERDICT.INCOMPLETE ? (
        <section className="cmp-results__per">
          <header className="cmp-results__head">
            <span className="cmp-label">Result lists, index by index</span>
          </header>
          {available.map((key) => (
            <div className="cmp-results__block" key={key}>
              <span className="cmp-confirm__label">{byIndex[key].index_label ?? key}</span>
              <ol className="cmp-result-list">
                {(byIndex[key].results ?? []).map((result, i) => (
                  <ResultRow key={result.id} result={result} position={i + 1} />
                ))}
              </ol>
            </div>
          ))}
        </section>
      ) : null}

      {referenceIds.length > MAX_IDS_SHOWN ? (
        <p className="cmp-note">
          Only the first {MAX_IDS_SHOWN} ids of {referenceIds.length} are printed per index;
          the equality check above used the complete lists.
        </p>
      ) : null}
    </div>
  )
}
