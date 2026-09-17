/**
 * drawLayers.js — every drawing routine for the GIS canvas.
 *
 * These are plain functions that take a 2D context plus a resolved view; they
 * contain no React and no state.  Keeping them separate means SpatialCanvas.jsx
 * can stay a thin, readable component that only worries about events.
 *
 * HONESTY RULES THAT SHAPE THIS FILE
 *   - POIs are drawn at the x_km / y_km the backend sent.  The frontend never
 *     projects, filters spatially, or computes a distance.
 *   - Tree overlays are drawn from the node rectangles the backend serialised.
 *     If the backend did not send a node, it is not drawn — nothing is invented.
 *   - Trace highlights come from QueryTrace id lists, never from a guess.
 */

import { gridStep, toScreen } from '../../lib/transform'

const FALLBACK_COLOR = '#7dd3fc'

/** Minimal pastel coastal backdrop; all interactive layers are drawn afterward. */
export function drawMapBackground(ctx, { width, height }) {
  const coast = Math.round(width * 0.76)

  ctx.save()
  ctx.fillStyle = '#dff2f5'
  ctx.fillRect(0, 0, width, height)

  ctx.fillStyle = '#edf4e9'
  ctx.beginPath()
  ctx.moveTo(0, 0)
  ctx.lineTo(coast - 18, 0)
  ctx.bezierCurveTo(coast + 12, height * 0.22, coast - 10, height * 0.48, coast + 8, height * 0.7)
  ctx.bezierCurveTo(coast + 22, height * 0.85, coast + 2, height * 0.94, coast - 8, height)
  ctx.lineTo(0, height)
  ctx.closePath()
  ctx.fill()

  ctx.fillStyle = 'rgba(188, 218, 184, 0.28)'
  for (const [x, y, w, h] of [
    [width * 0.12, height * 0.16, width * 0.2, height * 0.16],
    [width * 0.42, height * 0.58, width * 0.18, height * 0.2],
    [width * 0.58, height * 0.1, width * 0.12, height * 0.15],
  ]) {
    ctx.beginPath()
    ctx.ellipse(x + w / 2, y + h / 2, w / 2, h / 2, -0.18, 0, Math.PI * 2)
    ctx.fill()
  }

  ctx.strokeStyle = 'rgba(151, 202, 213, 0.42)'
  ctx.lineWidth = Math.max(2, width * 0.004)
  ctx.beginPath()
  ctx.moveTo(width * 0.68, 0)
  ctx.bezierCurveTo(width * 0.64, height * 0.25, width * 0.72, height * 0.48, width * 0.67, height)
  ctx.stroke()

  ctx.strokeStyle = 'rgba(190, 180, 163, 0.25)'
  ctx.lineWidth = 1
  for (let x = -height; x < width + height; x += Math.max(42, width * 0.09)) {
    ctx.beginPath()
    ctx.moveTo(x, 0)
    ctx.lineTo(x + height * 0.32, height)
    ctx.stroke()
  }
  for (let y = -height; y < height * 1.5; y += Math.max(44, height * 0.13)) {
    ctx.beginPath()
    ctx.moveTo(0, y)
    ctx.lineTo(width, y + width * 0.08)
    ctx.stroke()
  }
  ctx.restore()
}

export function colorFor(categoryMap, key) {
  return categoryMap.get(key)?.color ?? FALLBACK_COLOR
}

/** Background: subtle km grid so the viewer can judge scale. */
export function drawGrid(ctx, view, width, height) {
  const step = gridStep(view.scale)
  const [left, top] = toScreen(view, width, height, 0, 0) // origin marker helper
  void left
  void top

  // Work out the visible world rectangle, then walk it in `step` increments.
  const halfW = width / 2 / view.scale
  const halfH = height / 2 / view.scale
  const minX = Math.floor((view.cx - halfW) / step) * step
  const maxX = view.cx + halfW
  const minY = Math.floor((view.cy - halfH) / step) * step
  const maxY = view.cy + halfH

  ctx.save()
  ctx.strokeStyle = 'rgba(100, 116, 139, 0.13)'
  ctx.lineWidth = 1
  ctx.beginPath()
  for (let x = minX; x <= maxX; x += step) {
    const [sx] = toScreen(view, width, height, x, 0)
    ctx.moveTo(Math.round(sx) + 0.5, 0)
    ctx.lineTo(Math.round(sx) + 0.5, height)
  }
  for (let y = minY; y <= maxY; y += step) {
    const [, sy] = toScreen(view, width, height, 0, y)
    ctx.moveTo(0, Math.round(sy) + 0.5)
    ctx.lineTo(width, Math.round(sy) + 0.5)
  }
  ctx.stroke()
  ctx.restore()
}

/** Scale bar in the corner: "2 km" style, derived from the current zoom. */
export function drawScaleBar(ctx, view, width, height) {
  const step = gridStep(view.scale)
  const barKm = step
  const barPx = barKm * view.scale
  const x = 16
  const y = height - 22
  ctx.save()
  ctx.strokeStyle = 'rgba(30, 41, 59, 0.55)'
  ctx.fillStyle = 'rgba(30, 41, 59, 0.70)'
  ctx.lineWidth = 1.5
  ctx.beginPath()
  ctx.moveTo(x, y - 5)
  ctx.lineTo(x, y)
  ctx.lineTo(x + barPx, y)
  ctx.lineTo(x + barPx, y - 5)
  ctx.stroke()
  ctx.font = '11px ui-monospace, SFMono-Regular, Menlo, monospace'
  ctx.fillText(`${barKm} km`, x + barPx + 8, y + 1)
  ctx.restore()
}

/**
 * The POI cloud.
 * Points are drawn before results so that results always sit on top.
 */
export function drawPois(ctx, { pois, view, width, height, categoryMap, visible, radius = 3 }) {
  for (const poi of pois) {
    if (visible && !visible.has(poi.category)) continue
    const [sx, sy] = toScreen(view, width, height, poi.x_km, poi.y_km)
    if (sx < -8 || sy < -8 || sx > width + 8 || sy > height + 8) continue
    ctx.beginPath()
    ctx.arc(sx, sy, radius, 0, Math.PI * 2)
    ctx.fillStyle = colorFor(categoryMap, poi.category)
    ctx.globalAlpha = poi.user_added ? 1 : 0.62
    ctx.fill()
    ctx.globalAlpha = 1
  }
}

/** Query results: ring + rank number so the ordering is readable at a glance. */
export function drawResults(ctx, { results, view, width, height }) {
  results.forEach((poi, index) => {
    const [sx, sy] = toScreen(view, width, height, poi.x_km, poi.y_km)
    ctx.save()
    ctx.beginPath()
    ctx.arc(sx, sy, 9, 0, Math.PI * 2)
    ctx.strokeStyle = '#059669'
    ctx.lineWidth = 2
    ctx.stroke()

    ctx.beginPath()
    ctx.arc(sx, sy, 4.5, 0, Math.PI * 2)
    ctx.fillStyle = '#059669'
    ctx.fill()

    ctx.font = '600 10px ui-monospace, SFMono-Regular, Menlo, monospace'
    ctx.fillStyle = '#ffffff'
    ctx.textAlign = 'center'
    ctx.textBaseline = 'middle'
    ctx.fillText(String(index + 1), sx, sy - 15)
    ctx.restore()
  })
}

/** The query point (where the user clicked / typed). */
export function drawQueryPoint(ctx, { point, view, width, height, radiusKm }) {
  if (!point) return
  const [sx, sy] = toScreen(view, width, height, point.x_km, point.y_km)
  ctx.save()
  if (radiusKm > 0) {
    ctx.beginPath()
    ctx.arc(sx, sy, radiusKm * view.scale, 0, Math.PI * 2)
    ctx.fillStyle = 'rgba(8, 145, 178, 0.07)'
    ctx.fill()
    ctx.setLineDash([5, 4])
    ctx.strokeStyle = 'rgba(8, 145, 178, 0.50)'
    ctx.lineWidth = 1.2
    ctx.stroke()
    ctx.setLineDash([])
  }
  // Crosshair so the exact origin is unambiguous.
  ctx.strokeStyle = '#0891b2'
  ctx.lineWidth = 1.5
  ctx.beginPath()
  ctx.moveTo(sx - 9, sy)
  ctx.lineTo(sx + 9, sy)
  ctx.moveTo(sx, sy - 9)
  ctx.lineTo(sx, sy + 9)
  ctx.stroke()
  ctx.beginPath()
  ctx.arc(sx, sy, 4, 0, Math.PI * 2)
  ctx.fillStyle = '#0891b2'
  ctx.fill()
  ctx.restore()
}

/** Range-query rectangle, in world (x_km / y_km) coordinates. */
export function drawRangeBox(ctx, { box, view, width, height }) {
  if (!box) return
  const [x1, y1] = toScreen(view, width, height, box.minX, box.maxY)
  const [x2, y2] = toScreen(view, width, height, box.maxX, box.minY)
  ctx.save()
  ctx.fillStyle = 'rgba(251, 191, 36, 0.07)'
  ctx.fillRect(x1, y1, x2 - x1, y2 - y1)
  ctx.setLineDash([6, 4])
  ctx.strokeStyle = 'rgba(251, 191, 36, 0.75)'
  ctx.lineWidth = 1.4
  ctx.strokeRect(x1, y1, x2 - x1, y2 - y1)
  ctx.restore()
}

/** The box currently being dragged out (thin, no fill). */
export function drawDraftBox(ctx, { draft, view, width, height }) {
  if (!draft) return
  const [x1, y1] = toScreen(view, width, height, draft.minX, draft.maxY)
  const [x2, y2] = toScreen(view, width, height, draft.maxX, draft.minY)
  ctx.save()
  ctx.setLineDash([4, 3])
  ctx.strokeStyle = 'rgba(251, 191, 36, 0.9)'
  ctx.lineWidth = 1
  ctx.strokeRect(x1, y1, x2 - x1, y2 - y1)
  ctx.restore()
}

/** Route polyline + buffer corridor. */
export function drawRoute(ctx, { route, view, width, height, bufferKm }) {
  if (!route || route.length < 2) return
  const points = route.map((point) => toScreen(view, width, height, point.x_km, point.y_km))
  ctx.save()

  if (bufferKm > 0) {
    // The corridor is drawn as a thick translucent line: it is a visualisation
    // of "within bufferKm of the route", NOT the exact corridor polygon the
    // backend tests (that one includes the rounded caps around each vertex).
    ctx.beginPath()
    ctx.moveTo(points[0][0], points[0][1])
    for (let i = 1; i < points.length; i += 1) ctx.lineTo(points[i][0], points[i][1])
    ctx.lineCap = 'round'
    ctx.lineJoin = 'round'
    ctx.strokeStyle = 'rgba(5, 150, 105, 0.14)'
    ctx.lineWidth = Math.max(bufferKm * 2 * view.scale, 2)
    ctx.stroke()
  }

  ctx.beginPath()
  ctx.moveTo(points[0][0], points[0][1])
  for (let i = 1; i < points.length; i += 1) ctx.lineTo(points[i][0], points[i][1])
  ctx.strokeStyle = '#059669'
  ctx.lineWidth = 2
  ctx.setLineDash([7, 5])
  ctx.stroke()
  ctx.setLineDash([])

  points.forEach(([sx, sy], index) => {
    ctx.beginPath()
    ctx.arc(sx, sy, 4, 0, Math.PI * 2)
    ctx.fillStyle = '#059669'
    ctx.fill()
    ctx.font = '600 10px ui-monospace, SFMono-Regular, Menlo, monospace'
    ctx.fillStyle = '#0f172a'
    ctx.textAlign = 'center'
    ctx.fillText(String(index + 1), sx, sy - 9)
  })
  ctx.restore()
}

/**
 * Tree overlay: the REAL Quad Tree partitions or the REAL R-Tree MBRs.
 *
 * `nodes` is exactly what the backend serialised — the frontend never
 * subdivides anything and never computes an MBR.  `visited` / `pruned` are the
 * id sets from QueryTrace, so a node is highlighted if and only if the engine
 * recorded that id.
 *
 * `revealed` (a Set) supports trace playback: a node is only highlighted once
 * the playback has reached it.  Nodes not yet revealed are drawn normally, so
 * the animation can never show a highlight the backend did not produce.
 *
 * Visual language
 *   Quad Tree : crisp right-angled partitions, cyan; leaves brighter than
 *               internal nodes (space is cut into fixed quadrants).
 *   R-Tree    : freely positioned, overlapping MBRs, violet; internal MBRs are
 *               thin, leaf MBRs brighter (objects are grouped, not space).
 *   visited   : filled + bright outline  (the algorithm opened it)
 *   pruned    : very faint               (the algorithm refused to open it)
 */
const QUAD_COLOR = 'rgba(2, 132, 199, '
const RTREE_COLOR = 'rgba(124, 58, 237, '

export function drawTreeLayer(ctx, {
  nodes,
  view,
  width,
  height,
  style = 'quadtree',
  visited = null,
  pruned = null,
  revealed = null,
  currentId = null,
  hoveredId = null,
  showLabels = false,
  showCounts = false,
  dim = false,
}) {
  if (!nodes || !nodes.length) return
  const base = style === 'rtree' ? RTREE_COLOR : QUAD_COLOR
  const alpha = dim ? 0.55 : 1

  ctx.save()
  ctx.lineCap = 'butt'

  for (const node of nodes) {
    const [x1, y1] = toScreen(view, width, height, node.min_x, node.max_y)
    const [x2, y2] = toScreen(view, width, height, node.max_x, node.min_y)
    const w = x2 - x1
    const h = y2 - y1
    // Anything that collapsed to sub-pixel size would only add a grey haze.
    if (w < 1.5 || h < 1.5) continue
    if (x2 < -2 || y2 < -2 || x1 > width + 2 || y1 > height + 2) continue

    const isRevealed = !revealed || revealed.has(node.id)
    const isVisited = visited?.has(node.id) && isRevealed
    const isPruned = pruned?.has(node.id) && isRevealed
    const isCurrent = node.id === currentId
    const isHovered = node.id === hoveredId

    if (isVisited) {
      // The regions the algorithm actually opened: filled, bright outline.
      ctx.fillStyle = `rgba(2, 132, 199, ${0.15 * alpha})`
      ctx.fillRect(x1, y1, w, h)
      ctx.strokeStyle = `rgba(2, 132, 199, ${0.85 * alpha})`
      ctx.lineWidth = isCurrent ? 2.6 : 1.6
    } else if (isPruned) {
      // Refused to open: kept visible but pushed into the background.
      ctx.fillStyle = `rgba(100, 116, 139, ${0.06 * alpha})`
      ctx.fillRect(x1, y1, w, h)
      ctx.strokeStyle = `rgba(100, 116, 139, ${0.30 * alpha})`
      ctx.lineWidth = 1
    } else {
      // Untouched by this query: the plain structure.
      ctx.strokeStyle = `${base}${node.leaf ? 0.5 : 0.3})`
      ctx.lineWidth = node.leaf ? 1.1 : 0.8
    }

    if (isCurrent) {
      ctx.fillStyle = 'rgba(217, 119, 6, 0.18)'
      ctx.fillRect(x1, y1, w, h)
      ctx.strokeStyle = '#d97706'
      ctx.lineWidth = 2.6
    }
    ctx.strokeRect(x1, y1, w, h)

    if (isHovered) {
      ctx.strokeStyle = '#0f172a'
      ctx.lineWidth = 2
      ctx.strokeRect(x1 - 1, y1 - 1, w + 2, h + 2)
    }

    // Labels are opt-in: at full depth 1 246 leaves would be unreadable.
    if (showLabels && (w > 34 || h > 20)) {
      const text = showCounts
        ? `#${node.id}${node.points != null ? ` · ${node.points}` : node.entries != null ? ` · ${node.entries}` : ''}`
        : `#${node.id}`
      ctx.font = '10px ui-monospace, SFMono-Regular, Menlo, monospace'
      ctx.fillStyle = isVisited || isPruned ? 'rgba(15, 23, 42, 0.90)' : 'rgba(100, 116, 139, 0.75)'
      ctx.textAlign = 'left'
      ctx.textBaseline = 'top'
      ctx.fillText(text, x1 + 3, y1 + 3)
    }
  }
  ctx.restore()
}

/** Hover ring around the POI under the cursor. */
export function drawHover(ctx, { poi, view, width, height }) {
  if (!poi) return
  const [sx, sy] = toScreen(view, width, height, poi.x_km, poi.y_km)
  ctx.save()
  ctx.beginPath()
  ctx.arc(sx, sy, 7, 0, Math.PI * 2)
  ctx.strokeStyle = 'rgba(15, 23, 42, 0.75)'
  ctx.lineWidth = 1.5
  ctx.stroke()
  ctx.restore()
}
