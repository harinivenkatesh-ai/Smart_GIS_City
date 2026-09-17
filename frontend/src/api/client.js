/**
 * The ONE place that talks HTTP.
 *
 * Rules for this project:
 *   - components never call fetch() directly, they call functions in endpoints.js
 *   - the base URL comes from VITE_API_BASE_URL and is empty by default, so the
 *     app uses relative "/api/..." URLs (Vite proxies them to Django in dev)
 *   - the backend error envelope {error:{code,message,details}} becomes an
 *     ApiError so screens can show a clean message instead of a stack trace
 */

const BASE_URL = (import.meta.env?.VITE_API_BASE_URL ?? '').replace(/\/+$/, '')

export class ApiError extends Error {
  constructor(status, code, message, details = []) {
    super(message || `Request failed (${status})`)
    this.name = 'ApiError'
    this.status = status
    this.code = code || 'unknown_error'
    this.details = details
  }

  /** Human-readable one-liner for the UI. */
  get displayMessage() {
    return this.message
  }
}

async function request(path, { method = 'GET', body, signal } = {}) {
  const url = `${BASE_URL}${path}`
  let response
  try {
    response = await fetch(url, {
      method,
      headers: body ? { 'Content-Type': 'application/json' } : undefined,
      body: body ? JSON.stringify(body) : undefined,
      signal,
    })
  } catch (error) {
    if (error?.name === 'AbortError') throw error
    // Network level failure: Django is not running, wrong port, CORS, ...
    throw new ApiError(
      0,
      'network_error',
      'Cannot reach the GIS backend. Is Django running on port 8000?',
    )
  }

  const text = await response.text()
  let payload = null
  if (text) {
    try {
      payload = JSON.parse(text)
    } catch {
      // Not JSON: never show raw HTML/tracebacks to a user.
      throw new ApiError(
        response.status,
        'invalid_response',
        `The backend returned a non-JSON response (HTTP ${response.status}).`,
      )
    }
  }

  if (!response.ok) {
    const error = payload?.error ?? {}
    // Two very different failures reach this branch:
    //   * the backend answered with its own JSON error envelope -> show it,
    //   * something in front of it failed (e.g. the Vite dev proxy returning a
    //     bare 500 because Django is not running) -> say so, rather than
    //     printing a bare status code the user cannot act on.
    const message =
      error.message ||
      (response.status >= 500
        ? `The GIS backend could not complete this request (HTTP ${response.status}). It may be down or still starting.`
        : `Request failed (${response.status})`)
    throw new ApiError(
      response.status,
      error.code || (response.status >= 500 ? 'backend_unavailable' : 'unknown_error'),
      message,
      error.details ?? [],
    )
  }
  return payload
}

export const api = {
  get: (path, options) => request(path, { ...options, method: 'GET' }),
  post: (path, body, options) => request(path, { ...options, method: 'POST', body }),
}
