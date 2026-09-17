/**
 * transform.js — the ONLY place that converts between world and screen space.
 *
 * Every layer on the canvas (POIs, Quad Tree rectangles, R-Tree MBRs, the query
 * point, the route, the range box and the traced regions) asks this module for
 * its coordinates.  That matters: if each layer implemented its own maths, the
 * tree rectangles and the points would drift apart by a pixel or two and the
 * visualisation would be quietly lying about which node contains which POI.
 *
 * WORLD SPACE
 *   The backend projects Chennai lat/lon onto a local plane:
 *       x_km = (lon - lon0) * 111.320 * cos(lat0)     (east is +x)
 *       y_km = (lat - lat0) * 111.320                 (north is +y)
 *   The frontend never reimplements that projection — it uses the x_km / y_km
 *   values the API returns, so the canvas and the trees agree by construction.
 *
 * SCREEN SPACE
 *   Canvas pixels, origin top-left, +y pointing DOWN.  The only difference from
 *   world space is that y is flipped, which is handled in toScreen/toWorld.
 *
 * A "view" is { cx, cy, scale }: the world point at the centre of the canvas and
 * the zoom level in PIXELS PER KILOMETRE.
 */

/** Smallest and largest zoom we allow (pixels per km). */
export const MIN_SCALE = 0.4
export const MAX_SCALE = 4000

export function boundsOf(points, pad = 0.5) {
  if (!points.length) return { minX: -1, minY: -1, maxX: 1, maxY: 1 }
  let minX = Infinity
  let minY = Infinity
  let maxX = -Infinity
  let maxY = -Infinity
  for (const point of points) {
    // x_km / y_km are the projected planar kilometres the backend returns.
    if (point.x_km < minX) minX = point.x_km
    if (point.x_km > maxX) maxX = point.x_km
    if (point.y_km < minY) minY = point.y_km
    if (point.y_km > maxY) maxY = point.y_km
  }
  return { minX: minX - pad, minY: minY - pad, maxX: maxX + pad, maxY: maxY + pad }
}

/**
 * A view that fits `bounds` inside a width x height canvas.
 * Uniform scale (same px/km on both axes) — otherwise the projection would be
 * anisotropic and the Quad Tree squares would render as rectangles.
 */
export function fitView(bounds, width, height, padding = 48) {
  const spanX = Math.max(bounds.maxX - bounds.minX, 0.001)
  const spanY = Math.max(bounds.maxY - bounds.minY, 0.001)
  const usableW = Math.max(width - padding * 2, 10)
  const usableH = Math.max(height - padding * 2, 10)
  const scale = clamp(Math.min(usableW / spanX, usableH / spanY), MIN_SCALE, MAX_SCALE)
  return {
    cx: (bounds.minX + bounds.maxX) / 2,
    cy: (bounds.minY + bounds.maxY) / 2,
    scale,
  }
}

/** World (x_km, y_km) -> canvas pixels. */
export function toScreen(view, width, height, x, y) {
  return [
    (x - view.cx) * view.scale + width / 2,
    height / 2 - (y - view.cy) * view.scale,
  ]
}

/** Canvas pixels -> world (x_km, y_km). */
export function toWorld(view, width, height, sx, sy) {
  return [
    (sx - width / 2) / view.scale + view.cx,
    view.cy - (sy - height / 2) / view.scale,
  ]
}

/**
 * Zoom by `factor`, keeping the world point currently under (sx, sy) fixed.
 * Without this the map slides away from the cursor, which feels broken.
 */
export function zoomAt(view, sx, sy, factor, width, height) {
  const [wx, wy] = toWorld(view, width, height, sx, sy)
  const scale = clamp(view.scale * factor, MIN_SCALE, MAX_SCALE)
  // Solve toScreen(...) = (sx, sy) for the new centre.
  return {
    cx: wx - (sx - width / 2) / scale,
    cy: wy + (sy - height / 2) / scale,
    scale,
  }
}

/** Move the view so that the world point (wx, wy) sits at pixel (sx, sy). */
export function panTo(view, sx, sy, wx, wy, width, height) {
  return {
    scale: view.scale,
    cx: wx - (sx - width / 2) / view.scale,
    cy: wy + (sy - height / 2) / view.scale,
  }
}

export function clamp(value, low, high) {
  return Math.min(high, Math.max(low, value))
}

/** Nice round grid spacing (km) for the current zoom: 1, 2, 5, 10, 25, ... */
export function gridStep(scale) {
  const target = 90 / scale // aim for a line roughly every 90 px
  const steps = [0.05, 0.1, 0.25, 0.5, 1, 2, 5, 10, 25, 50, 100]
  for (const step of steps) if (step >= target) return step
  return 200
}
