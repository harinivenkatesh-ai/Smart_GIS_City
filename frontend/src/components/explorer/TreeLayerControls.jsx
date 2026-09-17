import { Field } from '../common'

/**
 * TreeLayerControls — which structure is drawn, and how deep.
 *
 * The two structures have DIFFERENT height models, so they get two separate
 * sliders with two separate labels rather than a fake "common depth":
 *   Quad Tree : depth 0 = the root square, +1 per subdivision (0…9 here)
 *   R-Tree    : level 0 = the root MBR, deeper levels are internal then leaf
 *               MBRs (0…4 here)
 *
 * Depth filtering is a RENDER decision: it asks the backend payload for the
 * nodes it already has and hides the deeper ones.  The frontend never
 * subdivides anything.
 */

const SELECTOR = [
  { key: 'none', label: 'POIs' },
  { key: 'quadtree', label: 'Quad Tree' },
  { key: 'rtree', label: 'R-Tree' },
  { key: 'both', label: 'Compare' },
]

export default function TreeLayerControls({
  showTrees,
  onShowTreesChange,
  quadDepth,
  onQuadDepthChange,
  quadMaxDepth = 0,
  quadNodesAtDepth = 0,
  rtreeDepth,
  onRtreeDepthChange,
  rtreeMaxDepth = 0,
  rtreeNodesAtDepth = 0,
  showLabels,
  onShowLabelsChange,
  showCounts,
  onShowCountsChange,
  onFitTree,
  quadStats,
  rtreeStats,
  loading,
}) {
  const showQuad = showTrees === 'quadtree' || showTrees === 'both'
  const showRtree = showTrees === 'rtree' || showTrees === 'both'

  return (
    <div className="stack stack--tight">
      <div className="segmented" role="group" aria-label="Structure overlay">
        {SELECTOR.map((option) => (
          <button
            key={option.key}
            type="button"
            className={`segmented__item ${showTrees === option.key ? 'is-active' : ''}`}
            onClick={() => onShowTreesChange(option.key)}
            aria-pressed={showTrees === option.key}
          >
            {option.label}
          </button>
        ))}
      </div>

      {showTrees === 'none' && (
        <p className="dim" style={{ fontSize: 'var(--text-xs)', margin: 0 }}>
          Only POIs and query geometry are drawn. Choose a structure to see the
          real node rectangles the engine built.
        </p>
      )}

      {showQuad && (
        <Field label={`Quad Tree depth — ${quadDepth} (${quadNodesAtDepth} nodes)`} htmlFor="quad-depth">
          <input
            id="quad-depth"
            type="range"
            min="0"
            max={String(Math.max(quadMaxDepth, 0))}
            step="1"
            value={quadDepth}
            onChange={(event) => onQuadDepthChange(Number(event.target.value))}
          />
          <span className="field__hint">
            Depth 0 is the root square; each step subdivides every region into
            four. Capacity {quadStats?.capacity ?? 4}, max depth{' '}
            {quadStats?.max_depth ?? '—'}.
          </span>
        </Field>
      )}

      {showRtree && (
        <Field label={`R-Tree level — ${rtreeDepth} (${rtreeNodesAtDepth} MBRs)`} htmlFor="rtree-depth">
          <input
            id="rtree-depth"
            type="range"
            min="0"
            max={String(Math.max(rtreeMaxDepth, 0))}
            step="1"
            value={rtreeDepth}
            onChange={(event) => onRtreeDepthChange(Number(event.target.value))}
          />
          <span className="field__hint">
            Level 0 is the root MBR; the deepest level holds the leaves. M ={' '}
            {rtreeStats?.max_entries ?? 8}, min fill {rtreeStats?.min_entries ?? 4}.
          </span>
        </Field>
      )}

      {showTrees !== 'none' && (
        <>
          <div className="row row--wrap">
            <label className="checkbox">
              <input
                type="checkbox"
                checked={showLabels}
                onChange={(event) => onShowLabelsChange(event.target.checked)}
              />
              <span>Node labels</span>
            </label>
            <label className="checkbox">
              <input
                type="checkbox"
                checked={showCounts}
                onChange={(event) => onShowCountsChange(event.target.checked)}
              />
              <span>Counts</span>
            </label>
            <button type="button" className="btn btn--sm" onClick={onFitTree}>
              Fit tree
            </button>
          </div>

          <p className="dim" style={{ fontSize: 'var(--text-xs)', margin: 0 }}>
            {loading
              ? 'Loading tree geometry…'
              : showTrees === 'both'
                ? 'Quad Tree partitions (cyan) vs R-Tree MBRs (violet) — same data, two ways of organising it.'
                : showTrees === 'quadtree'
                  ? `Quad Tree: ${quadStats?.nodes ?? '—'} nodes, ${quadStats?.leaves ?? '—'} leaves, height ${quadStats?.height ?? '—'}.`
                  : `R-Tree: ${rtreeStats?.nodes ?? '—'} nodes, ${rtreeStats?.leaves ?? '—'} leaves, height ${rtreeStats?.height ?? '—'}, overlap ${rtreeStats?.overlap_area_km2?.toFixed(1) ?? '—'} km².`}
          </p>
        </>
      )}
    </div>
  )
}
