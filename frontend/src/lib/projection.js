/**
 * projection.js — converting between canvas (x_km, y_km) and API (lat, lon).
 *
 * WHY THIS FILE EXISTS
 *   The canvas works in the backend's projected kilometres; the query endpoints
 *   take latitude/longitude.  So when the user clicks the map to set a query
 *   point, we have to go backwards from x_km/y_km to degrees.
 *
 * WHY THE CONSTANTS ARE NOT HARDCODED
 *   giscore/structures/geometry.py projects with
 *       y = (lat - lat0) * KM_PER_DEG_LAT
 *       x = (lon - lon0) * KM_PER_DEG_LAT * cos(lat0)
 *   Copying lat0/lon0/111.320 into the frontend would be a second source of
 *   truth that could silently drift from the backend.  But every POI the API
 *   returns carries BOTH its lat/lon and its projected x_km/y_km — and the
 *   projection is exactly linear — so we can recover the constants from the
 *   data itself.  If the backend ever moves the origin, this still lines up.
 *
 * This is NOT a second projection system: it is the backend's own projection,
 * inverted, with the parameters measured from the backend's own output.
 */

/**
 * Recover { lat0, lon0, kmPerDegLat, kmPerDegLon } from POIs that carry both
 * coordinate systems.  Uses the two most extreme points on each axis, which is
 * the most numerically stable pair available.
 */
export function deriveProjection(pois) {
  if (!pois || pois.length < 2) return null

  let loY = pois[0]
  let hiY = pois[0]
  let loX = pois[0]
  let hiX = pois[0]
  for (const poi of pois) {
    if (poi.y_km < loY.y_km) loY = poi
    if (poi.y_km > hiY.y_km) hiY = poi
    if (poi.x_km < loX.x_km) loX = poi
    if (poi.x_km > hiX.x_km) hiX = poi
  }

  const dLat = hiY.latitude - loY.latitude
  const dY = hiY.y_km - loY.y_km
  const dLon = hiX.longitude - loX.longitude
  const dX = hiX.x_km - loX.x_km
  if (Math.abs(dLat) < 1e-12 || Math.abs(dY) < 1e-12) return null
  if (Math.abs(dLon) < 1e-12 || Math.abs(dX) < 1e-12) return null

  const kmPerDegLat = dY / dLat
  const kmPerDegLon = dX / dLon
  return {
    lat0: loY.latitude - loY.y_km / kmPerDegLat,
    lon0: loX.longitude - loX.x_km / kmPerDegLon,
    kmPerDegLat,
    kmPerDegLon,
  }
}

/** Canvas kilometres -> degrees (what the query endpoints expect). */
export function toLatLon(projection, x, y) {
  if (!projection) return null
  return {
    latitude: y / projection.kmPerDegLat + projection.lat0,
    longitude: x / projection.kmPerDegLon + projection.lon0,
  }
}

/** Degrees -> canvas kilometres (for anything the API returns without x/y). */
export function toXY(projection, latitude, longitude) {
  if (!projection) return null
  return {
    x_km: (longitude - projection.lon0) * projection.kmPerDegLon,
    y_km: (latitude - projection.lat0) * projection.kmPerDegLat,
  }
}

/**
 * Sanity check: re-project a sample of POIs and measure the worst disagreement
 * with the coordinates the backend actually reports.  A correct derivation
 * reproduces them to well under a metre; anything larger means the canvas and
 * the trees are looking at different coordinate systems, which would make every
 * visual claim on the screen wrong.
 */
export function projectionErrorMetres(projection, pois, sample = 200) {
  if (!projection || !pois?.length) return null
  const step = Math.max(1, Math.floor(pois.length / sample))
  let worst = 0
  for (let i = 0; i < pois.length; i += step) {
    const poi = pois[i]
    const back = toLatLon(projection, poi.x_km, poi.y_km)
    if (!back) return null
    const dLat = (back.latitude - poi.latitude) * projection.kmPerDegLat
    const dLon = (back.longitude - poi.longitude) * projection.kmPerDegLon
    worst = Math.max(worst, Math.hypot(dLat, dLon))
  }
  return worst * 1000 // km -> metres
}
