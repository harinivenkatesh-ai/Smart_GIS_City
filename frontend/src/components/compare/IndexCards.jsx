import { COMPARE_NOTES } from '../../content/compareNotes'
import { formatCount, indexColor, isTreeless } from '../../lib/display'

/**
 * IndexCards — "why does this index behave differently?"
 *
 * Static, explanatory copy only (content/compareNotes.js). The single line of
 * live data at the bottom of each card is repeated from the response above it
 * so the explanation is read next to the number it explains — and it obeys the
 * same N/A rule the table does.
 */
export default function IndexCards({ byIndex }) {
  return (
    <div className="cmp-cards">
      {COMPARE_NOTES.map((note) => {
        const response = byIndex?.[note.key]
        const treeless = isTreeless(response)
        return (
          <article className="cmp-card" key={note.key}>
            <header className="cmp-card__head">
              <span className="cmp-swatch" style={{ background: indexColor(note.key) }} aria-hidden="true" />
              <h3 className="cmp-card__title">{note.title}</h3>
            </header>
            <p className="cmp-card__summary">{note.summary}</p>
            <ul className="cmp-card__list">
              {note.readThis.map((line) => (
                <li key={line.slice(0, 24)}>{line}</li>
              ))}
            </ul>
            {response ? (
              <p className="cmp-card__observed mono">
                this query: {formatCount(response.points_examined)} points examined
                {treeless
                  ? ', nodes visited N/A, nodes pruned N/A'
                  : `, ${formatCount(response.nodes_visited)} visited / ${formatCount(
                      response.nodes_pruned,
                    )} pruned`}
              </p>
            ) : null}
          </article>
        )
      })}
    </div>
  )
}
