/**
 * Small presentational building blocks.
 * Every screen is assembled from these, so the visual language stays consistent
 * and no component grows past a couple of hundred lines.
 */

export function Card({ title, actions, children, className = '', ...rest }) {
  return (
    <section className={`card ${className}`} {...rest}>
      {(title || actions) && (
        <header className="row row--between" style={{ marginBottom: 'var(--space-3)' }}>
          {title && <h2 className="card__title" style={{ margin: 0 }}>{title}</h2>}
          {actions}
        </header>
      )}
      {children}
    </section>
  )
}

export function Stat({ label, value, hint, mono = true }) {
  return (
    <div className="stat">
      <span className="stat__label">{label}</span>
      <span className={mono ? 'stat__value mono' : 'stat__value'}>{value}</span>
      {hint && <span className="stat__hint">{hint}</span>}
    </div>
  )
}

export function Badge({ children, tone = 'default', title }) {
  const toneClass = tone === 'default' ? '' : `badge--${tone}`
  return (
    <span className={`badge ${toneClass}`} title={title}>
      {children}
    </span>
  )
}

/** Provenance must never be ambiguous: curated = real place, generated = synthetic. */
export function ProvenanceBadge({ sourceType }) {
  if (sourceType === 'curated') {
    return (
      <Badge tone="curated" title="Curated Chennai POI record, approximate coordinates">
        CURATED
      </Badge>
    )
  }
  return (
    <Badge tone="generated" title="Synthetic record produced by the demo generator">
      GENERATED
    </Badge>
  )
}

export function Spinner({ label }) {
  return (
    <span className="row" style={{ gap: 'var(--space-2)' }}>
      <span className="spinner" aria-hidden="true" />
      {label && <span className="dim">{label}</span>}
    </span>
  )
}

export function LoadingState({ label = 'Loading…' }) {
  return (
    <div className="state" role="status" aria-live="polite">
      <Spinner />
      <span className="dim">{label}</span>
    </div>
  )
}

export function EmptyState({ title, hint, action }) {
  return (
    <div className="state">
      <span className="state__title">{title}</span>
      {hint && <span className="dim" style={{ maxWidth: '52ch' }}>{hint}</span>}
      {action}
    </div>
  )
}

/**
 * Error state.  Shows the backend's own message (code + text) and never a
 * Python traceback: the API only ever returns JSON envelopes.
 */
export function ErrorState({ error, onRetry }) {
  const isNetwork = error?.code === 'network_error'
  return (
    <div className="state state--error" role="alert">
      <span className="state__title">{isNetwork ? 'Backend unreachable' : 'Request failed'}</span>
      <span className="dim" style={{ maxWidth: '62ch' }}>{error?.message}</span>
      {error?.code && !isNetwork && (
        <span className="mono dim" style={{ fontSize: 'var(--text-xs)' }}>
          code: {error.code}
          {error.status ? ` · HTTP ${error.status}` : ''}
        </span>
      )}
      {onRetry && (
        <button type="button" className="btn btn--sm" onClick={onRetry}>
          Retry
        </button>
      )}
    </div>
  )
}

export function Field({ label, hint, htmlFor, children }) {
  return (
    <div className="field">
      {label && (
        <label className="field__label" htmlFor={htmlFor}>
          {label}
        </label>
      )}
      {children}
      {hint && <span className="field__hint">{hint}</span>}
    </div>
  )
}
