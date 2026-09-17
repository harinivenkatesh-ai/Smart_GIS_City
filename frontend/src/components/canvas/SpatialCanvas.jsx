import { forwardRef, useCallback, useEffect, useImperativeHandle, useMemo, useRef, useState } from 'react'
import { boundsOf, fitView, panTo, toScreen, toWorld, zoomAt } from '../../lib/transform'
import {
  drawDraftBox,
  drawGrid,
  drawMapBackground,
  drawHover,
  drawPois,
  drawQueryPoint,
  drawRangeBox,
  drawResults,
  drawRoute,
  drawScaleBar,
  drawTreeLayer,
} from './drawLayers'

/**
 * SpatialCanvas — the single rendering surface for the whole GIS view.
 *
 * What it draws: POIs, the REAL Quad Tree partitions and/or the REAL R-Tree
 * MBRs (each filtered by its own depth control), the query geometry and the
 * QueryTrace highlights.
 *
 * What it deliberately does NOT do: it never decides which POIs match a query,
 * never computes a distance, never subdivides a region and never computes an
 * MBR.  Everything it draws arrived from the API; the only maths here is
 * world <-> screen, which is explicitly allowed.
 *
 * Interaction modes
 *   pan         drag moves the map
 *   pick-point  a click (without dragging) sets the query point
 *   draw-range  drag draws a range-query rectangle in world coordinates
 *   draw-route  click appends a waypoint to the route
 */
const SpatialCanvas = forwardRef(function SpatialCanvas(
  {
    pois,
    categoryMap,
    visibleCategories,
    results = [],
    queryPoint = null,
    radiusKm = 0,
    rangeBox = null,
    route = [],
    bufferKm = 0,
    showTrees = 'none', // 'none' | 'quadtree' | 'rtree' | 'both'
    quadNodes = [],
    rtreeNodes = [],
    visitedIds = null,
    prunedIds = null,
    revealedIds = null,
    currentTraceId = null,
    showLabels = false,
    showCounts = false,
    treeBounds = null,
    mode = 'pan',
    onPickPoint,
    onRangeBox,
    onRoutePoint,
    onSelectPoi,
    onHoverNode,
    onSelectNode,
    summary,
  },
  ref,
) {
  const containerRef = useRef(null)
  const canvasRef = useRef(null)
  const [size, setSize] = useState({ width: 0, height: 0 })
  const [view, setView] = useState(null)
  const [hover, setHover] = useState(null)      // hovered POI
  const [hoverNode, setHoverNode] = useState(null) // { node, style }
  const [draft, setDraft] = useState(null)
  const dragRef = useRef(null)

  const visiblePois = useMemo(
    () => (visibleCategories ? pois.filter((p) => visibleCategories.has(p.category)) : pois),
    [pois, visibleCategories],
  )

  /* ------------------------------ sizing -------------------------------- */

  useEffect(() => {
    const element = containerRef.current
    if (!element) return undefined
    const observer = new ResizeObserver((entries) => {
      const rect = entries[0].contentRect
      setSize({ width: Math.max(rect.width, 1), height: Math.max(rect.height, 1) })
    })
    observer.observe(element)
    return () => observer.disconnect()
  }, [])

  /* --------------------- initial fit + imperative API -------------------- */

  const fit = useCallback(
    (bounds) => {
      if (!size.width) return
      const target = bounds ?? (pois.length ? boundsOf(pois) : null)
      if (!target) return
      setView(fitView(target, size.width, size.height))
    },
    [pois, size.width, size.height],
  )

  useEffect(() => {
    if (!view && pois.length && size.width) fit()
  }, [view, pois.length, size.width, fit])

  useImperativeHandle(ref, () => ({
    fit: (bounds) => fit(bounds),
    fitTree: () => (treeBounds ? fit(treeBounds) : fit()),
    zoomBy(factor) {
      setView((current) =>
        current ? zoomAt(current, size.width / 2, size.height / 2, factor, size.width, size.height) : current,
      )
    },
  }))

  /* ------------------------------ drawing -------------------------------- */

  useEffect(() => {
    const canvas = canvasRef.current
    if (!canvas || !view || !size.width) return
    const dpr = window.devicePixelRatio || 1
    canvas.width = Math.floor(size.width * dpr)
    canvas.height = Math.floor(size.height * dpr)
    canvas.style.width = `${size.width}px`
    canvas.style.height = `${size.height}px`
    const ctx = canvas.getContext('2d')
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
    ctx.clearRect(0, 0, size.width, size.height)

    const frame = { view, width: size.width, height: size.height }
    const trace = {
      visited: visitedIds,
      pruned: prunedIds,
      revealed: revealedIds,
      currentId: currentTraceId,
      hoveredId: hoverNode?.node?.id ?? null,
      showLabels,
      showCounts,
    }

    drawMapBackground(ctx, frame)
    drawGrid(ctx, frame.view, frame.width, frame.height)
    // Compare mode draws both structures; each keeps its own colour so the
    // structural difference (fixed partition vs overlapping grouping) is plain.
    if (showTrees === 'quadtree' || showTrees === 'both') {
      drawTreeLayer(ctx, { ...frame, ...trace, nodes: quadNodes, style: 'quadtree', dim: showTrees === 'both' })
    }
    if (showTrees === 'rtree' || showTrees === 'both') {
      drawTreeLayer(ctx, { ...frame, ...trace, nodes: rtreeNodes, style: 'rtree', dim: showTrees === 'both' })
    }
    drawRangeBox(ctx, { ...frame, box: rangeBox })
    drawDraftBox(ctx, { ...frame, draft })
    drawRoute(ctx, { ...frame, route, bufferKm })
    drawPois(ctx, { ...frame, pois: visiblePois, categoryMap })
    drawResults(ctx, { ...frame, results })
    drawQueryPoint(ctx, { ...frame, point: queryPoint, radiusKm })
    drawHover(ctx, { ...frame, poi: hover })
    drawScaleBar(ctx, frame.view, frame.width, frame.height)
  }, [
    view, size, visiblePois, categoryMap, results, queryPoint, radiusKm, rangeBox, draft,
    route, bufferKm, showTrees, quadNodes, rtreeNodes, visitedIds, prunedIds,
    revealedIds, currentTraceId, hoverNode, showLabels, showCounts, hover,
  ])

  /* --------------------------- hit testing -------------------------------- */

  const localPoint = (event) => {
    const rect = canvasRef.current.getBoundingClientRect()
    return [event.clientX - rect.left, event.clientY - rect.top]
  }

  const findPoiNear = useCallback(
    (sx, sy) => {
      let best = null
      let bestDist = 11 * 11
      for (const poi of visiblePois) {
        const [px, py] = toScreen(view, size.width, size.height, poi.x_km, poi.y_km)
        const dx = px - sx
        const dy = py - sy
        const d2 = dx * dx + dy * dy
        if (d2 < bestDist) {
          bestDist = d2
          best = poi
        }
      }
      return best
    },
    [visiblePois, view, size.width, size.height],
  )

  /**
   * Deepest tree node containing the cursor.  "Deepest" = smallest area, which
   * is the node the user is most likely pointing at when boxes are nested.
   */
  const findNodeAt = useCallback(
    (sx, sy) => {
      if (showTrees === 'none' || !view) return null
      const [wx, wy] = toWorld(view, size.width, size.height, sx, sy)
      let best = null
      let bestArea = Infinity
      const consider = (nodes, style) => {
        if (!nodes) return
        for (const node of nodes) {
          if (wx < node.min_x || wx > node.max_x || wy < node.min_y || wy > node.max_y) continue
          const area = (node.max_x - node.min_x) * (node.max_y - node.min_y)
          if (area < bestArea) {
            bestArea = area
            best = { node, style }
          }
        }
      }
      if (showTrees === 'quadtree' || showTrees === 'both') consider(quadNodes, 'quadtree')
      if (showTrees === 'rtree' || showTrees === 'both') consider(rtreeNodes, 'rtree')
      return best
    },
    [showTrees, quadNodes, rtreeNodes, view, size.width, size.height],
  )

  /* ------------------------------ events --------------------------------- */

  const handleMouseDown = (event) => {
    const [sx, sy] = localPoint(event)
    dragRef.current = { startX: sx, startY: sy, startView: view, moved: false, mode }
  }

  const handleMouseMove = (event) => {
    const [sx, sy] = localPoint(event)
    const drag = dragRef.current

    if (drag && view) {
      const dx = sx - drag.startX
      const dy = sy - drag.startY
      if (Math.abs(dx) > 3 || Math.abs(dy) > 3) drag.moved = true

      if (drag.mode === 'draw-range') {
        const [wx1, wy1] = toWorld(view, size.width, size.height, drag.startX, drag.startY)
        const [wx2, wy2] = toWorld(view, size.width, size.height, sx, sy)
        setDraft({
          minX: Math.min(wx1, wx2),
          minY: Math.min(wy1, wy2),
          maxX: Math.max(wx1, wx2),
          maxY: Math.max(wy1, wy2),
        })
      } else if (drag.moved && drag.mode !== 'draw-route') {
        const [wx, wy] = toWorld(drag.startView, size.width, size.height, drag.startX, drag.startY)
        setView(panTo(drag.startView, sx, sy, wx, wy, size.width, size.height))
      }
    }

    const poi = view ? findPoiNear(sx, sy) : null
    setHover(poi)
    const node = findNodeAt(sx, sy)
    setHoverNode(node)
    onHoverNode?.(node)
  }

  const handleMouseUp = (event) => {
    const [sx, sy] = localPoint(event)
    const drag = dragRef.current
    dragRef.current = null
    if (!drag || !view) return
    const [wx, wy] = toWorld(view, size.width, size.height, sx, sy)

    if (drag.mode === 'draw-range') {
      setDraft(null)
      const [wx1, wy1] = toWorld(view, size.width, size.height, drag.startX, drag.startY)
      const box = {
        minX: Math.min(wx1, wx),
        minY: Math.min(wy1, wy),
        maxX: Math.max(wx1, wx),
        maxY: Math.max(wy1, wy),
      }
      if (drag.moved) onRangeBox?.(box)
      return
    }
    if (drag.moved) return // it was a pan, not a click

    if (drag.mode === 'pick-point') onPickPoint?.({ x_km: wx, y_km: wy })
    if (drag.mode === 'draw-route') onRoutePoint?.({ x_km: wx, y_km: wy })
  }

  const handleMouseLeave = () => {
    setHover(null)
    setHoverNode(null)
    onHoverNode?.(null)
    dragRef.current = null
    setDraft(null)
  }

  const handleClick = () => {
    // A click selects the tree node under the cursor (for the inspector) and,
    // if a POI was also under it, the POI as well.
    if (hoverNode) onSelectNode?.(hoverNode)
    if (hover) onSelectPoi?.(hover)
  }

  const handleWheel = (event) => {
    if (!view) return
    event.preventDefault()
    const [sx, sy] = localPoint(event)
    setView((current) => zoomAt(current, sx, sy, event.deltaY < 0 ? 1.15 : 1 / 1.15, size.width, size.height))
  }

  /* ------------------------------- render -------------------------------- */

  const cursor =
    mode === 'draw-range' || mode === 'draw-route' ? 'crosshair' : mode === 'pick-point' ? 'copy' : 'grab'

  return (
    <div className="canvas-shell" ref={containerRef}>
      <canvas
        ref={canvasRef}
        className="canvas-surface"
        style={{ cursor }}
        role="img"
        aria-label={
          summary ||
          'Map of Chennai points of interest on a local planar grid, in kilometres.'
        }
        onMouseDown={handleMouseDown}
        onMouseMove={handleMouseMove}
        onMouseUp={handleMouseUp}
        onMouseLeave={handleMouseLeave}
        onClick={handleClick}
        onWheel={handleWheel}
      />

      {hover && (
        <div
          className="canvas-tooltip"
          style={{
            left: Math.min(toScreen(view, size.width, size.height, hover.x_km, hover.y_km)[0] + 12, size.width - 210),
            top: toScreen(view, size.width, size.height, hover.x_km, hover.y_km)[1] + 12,
          }}
        >
          <strong>{hover.name}</strong>
          <span className="dim">{categoryMap.get(hover.category)?.label ?? hover.category}</span>
          <span className="mono dim" style={{ fontSize: 'var(--text-xs)' }}>
            {hover.latitude.toFixed(4)}, {hover.longitude.toFixed(4)}
          </span>
        </div>
      )}

      {/* Textual fallback: screen readers and anyone who cannot use the canvas
          still get the full picture of what the query returned. */}
      <p className="sr-only" aria-live="polite">
        {summary}
      </p>
    </div>
  )
})

export default SpatialCanvas
