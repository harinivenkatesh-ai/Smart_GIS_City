/**
 * LayerPanel — what is visible on the canvas and which structure is drawn.
 *
 * Category visibility is a DISPLAY filter only.  It never changes a query: the
 * backend still searches the full dataset and the results panel still reports
 * exactly what matched.  (Filtering the query itself is the job of the category
 * selector in the controls.)
 */
export default function LayerPanel({
  categories,
  visible,
  onToggleCategory,
  onShowAll,
  onHideAll,
}) {
  const allOn = categories.length > 0 && categories.every((c) => visible.has(c.key))

  return (
    <div className="stack">
      <div className="row row--between">
        <span className="panel__label">Categories</span>
        <div className="row">
          <button
            type="button"
            className="btn btn--sm"
            onClick={() => (allOn ? onHideAll() : onShowAll())}
          >
            {allOn ? 'Hide all' : 'Show all'}
          </button>
        </div>
      </div>

      <ul className="layer-list">
        {categories.map((category) => {
          const checked = visible.has(category.key)
          return (
            <li key={category.key}>
              <label className="checkbox checkbox--layer">
                <input
                  type="checkbox"
                  checked={checked}
                  onChange={() => onToggleCategory(category.key)}
                />
                <span
                  className="swatch"
                  style={{ background: category.color }}
                  aria-hidden="true"
                />
                <span className="layer-list__label">{category.label}</span>
                <span className="mono dim" style={{ fontSize: 'var(--text-xs)' }}>
                  {category.count}
                </span>
              </label>
            </li>
          )
        })}
      </ul>

      <p className="dim" style={{ fontSize: 'var(--text-xs)', margin: 0 }}>
        Visibility is display-only: the backend still searches every POI, and the
        results panel still reports exactly what matched. Use the category
        selector in the Query card to filter the query itself.
      </p>
    </div>
  )
}
