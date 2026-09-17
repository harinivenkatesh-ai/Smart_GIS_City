/**
 * Per-index notes for the /compare page.
 *
 * These explain HOW TO READ the counters for each index — not which one is
 * "best". No numbers live here: every figure on the page comes from the API at
 * run time, so these notes cannot drift away from the measurements.
 *
 * The terminology matches the implementation in giscore/structures:
 *   - QuadTree  : fixed four-way partition, no sibling overlap.
 *   - RTree     : least-enlargement descent, Guttman's quadratic split, M=8.
 *   - LinearScan: brute force over every record.
 *   - OneD      : sorted by x, binary-searched.
 *
 * No claim here is of the form "always O(log n)" or "always faster": the
 * benchmark tables are what support (or refuse) performance claims, and they
 * show trees losing to Linear Scan at high selectivity.
 *
 * @module content/compareNotes
 */

export const COMPARE_NOTES = [
  {
    key: 'quadtree',
    title: 'Quad Tree',
    summary:
      'Recursively partitions space into four regions. The partition is fixed — it depends on where the boundaries are, not on where the points are.',
    readThis: [
      'Every node splits its rectangle into four equal quadrants, so space is cut the same way whether points are clustered or spread out.',
      'Nodes visited = the regions it had to open on the way down.',
      'Nodes pruned = regions it could prove cannot contain a better answer: the distance from the query point to the region is already worse than the k-th best found so far.',
      'Sibling quadrants never overlap, so a point has exactly one path to a leaf — there is no MBR overlap to force a second branch.',
      'The cost of that simplicity: a dense cluster produces a deep subtree, because splitting stops only when a bucket is small enough.',
    ],
  },
  {
    key: 'rtree',
    title: 'R-Tree',
    summary:
      'Groups objects, not space: each node stores a Minimum Bounding Rectangle (MBR) covering everything below it.',
    readThis: [
      'Insertion descends by least enlargement — the child whose MBR has to grow least takes the new entry, which keeps boxes tight.',
      'An overflowing node is split with Guttman’s quadratic split: the two seeds are the pair of entries that would waste the most area in one box, the rest are assigned by least enlargement.',
      'MBRs may overlap. When they do, a query cannot rule a branch out just because one branch was taken, so several branches can have to be explored.',
      'Its height is balanced and grows logarithmically, but the work per query is not: with enough overlap, query cost can approach O(n).',
      'Read its nodes visited next to the Quad Tree’s — overlap shows up directly as extra opened nodes.',
    ],
  },
  {
    key: 'linear',
    title: 'Linear Scan',
    summary: 'No index at all — every record is tested against the query.',
    readThis: [
      'Points examined is the whole dataset (or the whole matching category); that is the yardstick the others are measured against.',
      'It performs no spatial pruning, so there is no subtree it can skip.',
      'Nodes visited and nodes pruned are shown as N/A: there is no tree to open. The API sends 0 for both and null for the pruning ratio, and 0 here is not a measurement of pruning.',
      'It is also the correctness reference: the benchmark suite checks every indexed result against brute force.',
    ],
  },
  {
    key: 'oned',
    title: '1-D baseline',
    summary: 'A real single-column index: the records are sorted by x and binary-searched.',
    readThis: [
      'Binary search narrows the candidate range in the x dimension, so fewer records are examined than a full scan — but only in x.',
      'The y dimension is still tested record by record, so a query window that is wide in x degenerates towards a full scan.',
      'Like Linear Scan it has no tree, so visited and pruned are shown as N/A and the pruning ratio is N/A.',
      'It is the honest answer to "do we even need a spatial index?" — it is what a plain database index would give you.',
    ],
  },
]
