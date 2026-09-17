/**
 * compareEquality — do the four indexes agree?
 *
 * This is the whole of the comparison logic, kept pure so it can be reasoned
 * about (and tested) on its own.
 *
 * WHAT IT COMPARES
 *   The backend's own result `id` lists, in the order the backend returned
 *   them. Nothing else.
 *
 * WHAT IT DELIBERATELY DOES NOT DO
 *   - recompute a distance
 *   - sort, filter, de-duplicate or re-rank a result list
 *   - look at coordinates
 *   - decide which index is "better"
 *
 * Sorting is used in exactly one place: to test whether the four lists are the
 * same SET. That check never changes what is displayed — a result is shown in
 * the order the backend returned it, always. It exists because a range query
 * promises a set, not a sequence, so "same members, different order" is a
 * different (and weaker) finding than "different members", and the page says
 * so out loud instead of blurring the two.
 *
 * @module lib/compareEquality
 */

/** The three verdicts, as single words the UI can style and a test can assert. */
export const VERDICT = {
  IDENTICAL: 'identical',
  SAME_SET: 'same-set',
  DIFFERENT: 'different',
  INCOMPLETE: 'incomplete',
}

/** Join separator: cannot occur inside a POI id, so no id list can collide. */
const SEP = '\u0000'

function idList(response) {
  return (response?.results ?? []).map((result) => result.id)
}

function join(ids) {
  return ids.join(SEP)
}

/**
 * Compare one query's four responses.
 *
 * @param {Object} byIndex  index key -> backend response (a missing/failed
 *                          index is simply absent or null)
 * @param {string[]} indexes the fixed index order, e.g.
 *                          ['quadtree','rtree','linear','oned']
 * @returns {{
 *   verdict: string, missing: string[], available: string[],
 *   identicalOrder: boolean, identicalSet: boolean, differing: string[],
 *   counts: Object, referenceIds: string[], allEmpty: boolean
 * }}
 */
export function compareResults(byIndex, indexes) {
  const available = indexes.filter((key) => byIndex?.[key])
  const missing = indexes.filter((key) => !byIndex?.[key])

  // A failed index is not "an index that returned nothing": say so instead of
  // quietly comparing three results and calling them identical.
  if (missing.length || available.length < 2) {
    return {
      verdict: VERDICT.INCOMPLETE,
      missing,
      available,
      identicalOrder: false,
      identicalSet: false,
      differing: [],
      counts: Object.fromEntries(available.map((k) => [k, idList(byIndex[k]).length])),
      referenceIds: available.length ? idList(byIndex[available[0]]) : [],
      allEmpty: available.length ? available.every((k) => idList(byIndex[k]).length === 0) : false,
    }
  }

  const lists = available.map((key) => idList(byIndex[key]))
  const joined = lists.map(join)
  const reference = joined[0]

  const identicalOrder = new Set(joined).size === 1
  // Set equality only: sorting here never affects what the page renders.
  const identicalSet = new Set(lists.map((ids) => join([...ids].sort()))).size === 1
  const differing = available.filter((key, i) => joined[i] !== reference)

  return {
    verdict: identicalOrder ? VERDICT.IDENTICAL : identicalSet ? VERDICT.SAME_SET : VERDICT.DIFFERENT,
    missing,
    available,
    identicalOrder,
    identicalSet,
    differing,
    counts: Object.fromEntries(available.map((k, i) => [k, lists[i].length])),
    referenceIds: lists[0],
    allEmpty: lists.every((ids) => ids.length === 0),
  }
}

/** Short verdict word for badges: IDENTICAL / DIFFERENT / INCOMPLETE. */
export function verdictWord(verdict) {
  if (verdict === VERDICT.IDENTICAL) return 'IDENTICAL'
  if (verdict === VERDICT.SAME_SET) return 'DIFFERENT — same set, different order'
  if (verdict === VERDICT.INCOMPLETE) return 'INCOMPLETE'
  return 'DIFFERENT RESULT SETS'
}
