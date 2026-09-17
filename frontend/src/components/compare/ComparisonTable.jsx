import { Badge } from '../common'
import {
  HONESTY,
  formatCount,
  formatMs,
  formatPercent,
  formatShare,
  indexColor,
  isTreeless,
  valueOrNA,
} from '../../lib/display'

/**
 * ComparisonTable — the four indexes side by side, one row each.
 *
 * RULES ENCODED HERE
 *   1. Rows stay in the fixed order quadtree -> rtree -> linear -> oned. They
 *      are never sorted by speed: sorting four one-sample timings would turn
 *      noise into a ranking, which is the one claim this project refuses to
 *      make.
 *   2. A metric the backend did not report renders as N/A, never as 0. Linear
 *      Scan and the 1-D baseline have no tree, so their visited / pruned /
 *      ratio cells read N/A (see lib/display.js#isTreeless for the exact rule
 *      and why the API's 0 is shown as N/A here).
 *   3. Elapsed is present but visually separated and labelled as one sample.
 *      No speedup, no ratio, no ranking is ever derived from it.
 *
 * Every displayed number is a backend field. The only arithmetic on the page is
 * "examined as a share of the dataset", a percentage of a number the API sent.
 */

const MAX_IDS_IN_CELL = 6

function resultIdsCell(response) {
  const results = response?.results ?? []
  const ids = results.map((r) => r.id)
  const shown = ids.slice(0, MAX_IDS_IN_CELL).join(' ')
  const more = ids.length - MAX_IDS_IN_CELL
  return ids.length ? (more > 0 ? `${shown} … +${more}` : shown) : 'none'
}

export default function ComparisonTable({ byIndex, indexes, loading = false }) {
  if (!byIndex) return null

  return (
    <div className="cmp-table-wrap">
      <table className="cmp-table">
        <caption className="sr-only">
          Work counters and timings reported by each index for the same query
        </caption>
        <thead>
          <tr>
            <th scope="col">Index</th>
            <th scope="col">Result count</th>
            <th scope="col">Result ids</th>
            <th scope="col">Points examined</th>
            <th scope="col">Nodes visited</th>
            <th scope="col">Nodes pruned</th>
            <th scope="col">Pruning ratio</th>
            <th scope="col" className="cmp-table__timing">
              Elapsed
            </th>
          </tr>
        </thead>
        <tbody>
          {indexes.map((key) => {
            const response = byIndex[key]

            // A failed request is reported as unavailable — never as an index
            // that "returned nothing", which would be a fabricated result.
            if (!response) {
              return (
                <tr key={key}>
                  <th scope="row">
                    <span className="cmp-swatch" style={{ background: indexColor(key) }} aria-hidden="true" />
                    {key}
                  </th>
                  <td data-label="Result count" className="mono">
                    <span className="cmp-cell-value" data-metric="count">
                      N/A
                    </span>
                  </td>
                  <td data-label="Status" colSpan={5}>
                    <Badge tone="danger">unavailable — request failed</Badge>
                  </td>
                  <td data-label="Elapsed" className="mono cmp-table__timing">
                    <span className="cmp-cell-value" data-metric="elapsed_ms">
                      N/A
                    </span>
                  </td>
                </tr>
              )
            }

            const treeless = isTreeless(response)
            const note = treeless ? 'no tree to open — the API reports 0' : null

            return (
              <tr key={key} className={loading ? 'is-stale' : undefined}>
                <th scope="row">
                  <span className="cmp-swatch" style={{ background: indexColor(key) }} aria-hidden="true" />
                  {response.index_label ?? key}
                </th>
                <td data-label="Result count" className="mono">
                  <span className="cmp-cell-value" data-metric="count">
                    {formatCount(response.count ?? response.results?.length)}
                  </span>
                </td>
                <td data-label="Result ids" className="mono cmp-table__ids">
                  <span className="cmp-cell-value" data-metric="result_ids">
                    {resultIdsCell(response)}
                  </span>
                </td>
                <td data-label="Points examined" className="mono">
                  <span className="cmp-cell-value" data-metric="points_examined">
                    {formatCount(response.points_examined)}
                  </span>
                  {response.points_examined != null && response.total_points ? (
                    <span className="cmp-cell-note">
                      {formatShare(response.points_examined, response.total_points)}
                    </span>
                  ) : null}
                </td>
                <td data-label="Nodes visited" className="mono">
                  <span className="cmp-cell-value" data-metric="nodes_visited">
                    {treeless ? 'N/A' : valueOrNA(response.nodes_visited)}
                  </span>
                  {note ? <span className="cmp-cell-note">{note}</span> : null}
                </td>
                <td data-label="Nodes pruned" className="mono">
                  <span className="cmp-cell-value" data-metric="nodes_pruned">
                    {treeless ? 'N/A' : valueOrNA(response.nodes_pruned)}
                  </span>
                  {note ? <span className="cmp-cell-note">{note}</span> : null}
                </td>
                <td data-label="Pruning ratio" className="mono">
                  <span className="cmp-cell-value" data-metric="pruning_ratio">
                    {treeless ? 'N/A' : formatPercent(response.pruning_ratio)}
                  </span>
                </td>
                <td data-label="Elapsed" className="mono cmp-table__timing">
                  <span className="cmp-cell-value" data-metric="elapsed_ms">
                    {formatMs(response.elapsed_ms)}
                  </span>
                </td>
              </tr>
            )
          })}
        </tbody>
      </table>

      <div className="cmp-notes">
        <p className="cmp-note">
          <Badge tone="info">Deterministic columns</Badge> Points examined, nodes visited,
          nodes pruned and pruning ratio are work counters: repeated runs reproduce them
          exactly. {HONESTY.counters}.
        </p>
        <p className="cmp-note">
          <Badge tone="warning">Run-dependent column</Badge> Elapsed is {HONESTY.elapsed}. No
          speedup or ranking is derived from it. {HONESTY.benchmarkVsSingle}
        </p>
        <p className="cmp-note">{HONESTY.naRule}</p>
        <p className="cmp-note">{HONESTY.noRanking}</p>
      </div>
    </div>
  )
}
