/**
 * bounds.js — the Chennai service area the backend validates against.
 *
 * These numbers mirror `backend/api/validation.py`.  They are duplicated here
 * for ONE reason only: to give the user an immediate, friendly message when they
 * click outside the area, instead of a round trip that ends in an HTTP 400.
 *
 * The backend stays authoritative — it re-checks every request, and if the two
 * ever disagree the backend's answer wins (its error is displayed as-is).
 */

export const SERVICE_BOUNDS = {
  minLatitude: 12.75,
  maxLatitude: 13.35,
  minLongitude: 79.95,
  maxLongitude: 80.4,
}

export function isWithinServiceArea(latitude, longitude) {
  return (
    Number.isFinite(latitude) &&
    Number.isFinite(longitude) &&
    latitude >= SERVICE_BOUNDS.minLatitude &&
    latitude <= SERVICE_BOUNDS.maxLatitude &&
    longitude >= SERVICE_BOUNDS.minLongitude &&
    longitude <= SERVICE_BOUNDS.maxLongitude
  )
}

/**
 * A readable explanation of why a point cannot be queried, in the same shape the
 * ApiError class uses so the existing error panel can render it unchanged.
 */
export function outOfAreaError(what) {
  const { minLatitude, maxLatitude, minLongitude, maxLongitude } = SERVICE_BOUNDS
  return {
    code: 'outside_service_area',
    status: 400,
    message:
      `${what} lies outside the Chennai service area ` +
      `(latitude ${minLatitude}–${maxLatitude}, longitude ${minLongitude}–${maxLongitude}). ` +
      'Click inside the city, or type coordinates within those bounds.',
    details: [],
  }
}
