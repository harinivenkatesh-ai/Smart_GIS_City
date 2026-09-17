/**
 * StructureNotes — the one-paragraph explanation a viva will ask for.
 *
 * The wording here is deliberately careful and matches
 * docs/COMPLEXITY_ANALYSIS.md.  In particular it does NOT say "R-Tree queries
 * are O(log n)": the height is logarithmic in the balanced case, but a query
 * may have to open several branches because sibling MBRs are allowed to
 * overlap.  The measured overlap area on the dashboard is the evidence.
 */

const QUAD_NOTES = [
  'The Quad Tree recursively partitions space into four equal regions. A node holds up to its capacity of points; the moment one more arrives it splits into NW / NE / SW / SE and pushes its points down.',
  'Our implementation: capacity 4, maximum depth 20 (a hard safety net so duplicate coordinates can never recurse forever), and the root square grows by doubling when a new POI falls outside it — it is never rebuilt.',
  'Consequence: the partitions are FIXED by geometry, not by the data. Every region is a perfect subdivision of its parent, and sibling regions never overlap.',
  'Complexity, honestly: a point search costs O(depth), and depth is bounded by max_depth rather than by log n. Pathological clustering can make one branch deep, but it can never exceed the cap. Range queries cost O(V + E) — the nodes that intersect the window plus the points inside them.',
]

const RTREE_NOTES = [
  'The R-Tree groups spatial OBJECTS rather than cutting space: every node stores a Minimum Bounding Rectangle (MBR) that covers everything below it, and insertion descends by choosing the child whose MBR would grow the least.',
  'Our implementation: M = 8, minimum fill 4, Guttman quadratic split (PickSeeds picks the two entries that waste the most space together, then entries are distributed to whichever group needs less enlargement).',
  'Consequence: MBRs OVERLAP. Sibling boxes are free to cover the same area, so a query may have to open several branches at every level. This is the single most important difference from the Quad Tree, and it is visible on the canvas.',
  'Complexity, honestly: the tree is height-balanced, so its HEIGHT grows like O(log n) — but the number of nodes a query visits is not logarithmic, because overlap can force many branches to be opened. The measured overlap area and the visited/pruned counts on this screen are the real evidence; we make no "always O(log n)" claim.',
]

export default function StructureNotes({ which }) {
  const notes = which === 'rtree' ? RTREE_NOTES : which === 'quadtree' ? QUAD_NOTES : null
  if (!notes) return null

  return (
    <div className="structure-notes">
      <span className="panel__label">
        {which === 'rtree' ? 'How the R-Tree organises space' : 'How the Quad Tree organises space'}
      </span>
      <ul>
        {notes.map((note) => (
          <li key={note.slice(0, 32)}>{note}</li>
        ))}
      </ul>
      <p className="dim" style={{ fontSize: 'var(--text-xs)', margin: 0 }}>
        Wording consistent with <code className="mono">docs/COMPLEXITY_ANALYSIS.md</code>.
      </p>
    </div>
  )
}
