import { Badge } from '../common'

/**
 * NodeInspector — the facts about one real tree node.
 *
 * Every field shown here is copied from the backend payload (or from the
 * QueryTrace id lists).  Nothing is derived: "visited" means the engine's trace
 * contains this node id, not that the frontend thinks it ought to have been.
 */
export default function NodeInspector({ selection, trace, hasTrace }) {
  if (!selection) {
    return (
      <p className="dim" style={{ fontSize: 'var(--text-sm)', margin: 0 }}>
        Hover or click a tree node to inspect it: its real id, depth, bounds,
        contents and whether this query touched it.
      </p>
    )
  }

  const { node, style } = selection
  const isQuad = style === 'quadtree'
  const visited = trace?.visited_nodes?.includes(node.id) ?? false
  const pruned = trace?.pruned_nodes?.includes(node.id) ?? false
  const order = visited
    ? trace.visited_nodes.indexOf(node.id) + 1
    : pruned
      ? trace.pruned_nodes.indexOf(node.id) + 1
      : null

  return (
    <div className="stack stack--tight">
      <div className="row row--between">
        <span className="mono" style={{ fontSize: 'var(--text-md)' }}>
          #{node.id}
        </span>
        <div className="row">
          <Badge tone={isQuad ? 'info' : 'accent'}>{isQuad ? 'Quad Tree' : 'R-Tree'}</Badge>
          <Badge>{node.leaf ? 'leaf' : 'internal'}</Badge>
        </div>
      </div>

      <dl className="kv">
        <div>
          <dt>{isQuad ? 'Depth' : 'Level'}</dt>
          <dd className="mono">{isQuad ? node.depth : node.level}</dd>
        </div>
        <div>
          <dt>{isQuad ? 'Quadrant' : 'Entries'}</dt>
          <dd className="mono">{isQuad ? node.quadrant : node.entries}</dd>
        </div>
        <div>
          <dt>{isQuad ? 'Points' : 'Members'}</dt>
          <dd className="mono">
            {isQuad ? node.points : node.poi_ids ? node.poi_ids.length : node.entries}
          </dd>
        </div>
        <div>
          <dt>Parent</dt>
          <dd className="mono">{node.parent_id ?? '— (root)'}</dd>
        </div>
      </dl>

      <div>
        <span className="panel__label">{isQuad ? 'Boundary (km)' : 'MBR (km)'}</span>
        <p className="mono dim" style={{ fontSize: 'var(--text-xs)', margin: '4px 0 0' }}>
          x [{node.min_x.toFixed(3)}, {node.max_x.toFixed(3)}]
          <br />
          y [{node.min_y.toFixed(3)}, {node.max_y.toFixed(3)}]
          <br />
          {((node.max_x - node.min_x) * (node.max_y - node.min_y)).toFixed(4)} km²
        </p>
      </div>

      <div>
        <span className="panel__label">In this query</span>
        <div className="row row--wrap" style={{ marginTop: 4 }}>
          {!hasTrace && <Badge>no trace</Badge>}
          {hasTrace && visited && <Badge tone="success">visited #{order}</Badge>}
          {hasTrace && pruned && <Badge tone="muted">pruned #{order}</Badge>}
          {hasTrace && !visited && !pruned && <Badge tone="muted">untouched</Badge>}
        </div>
      </div>
    </div>
  )
}
