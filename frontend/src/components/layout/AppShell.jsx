import { NavLink } from 'react-router-dom'
import { useEffect, useState } from 'react'
import { getHealth } from '../../api/endpoints'

const NAV = [
  { to: '/', label: 'Overview', end: true },
  { to: '/explorer', label: 'GIS Explorer' },
  { to: '/compare', label: 'Compare' },
  { to: '/about', label: 'About' },
]

/**
 * Application frame: brand, navigation and a live engine indicator.
 *
 * The indicator is not decoration — it shows the real EngineManager state
 * (loaded / POI count / insert count), which is exactly what proves the backend
 * reuses one set of indexes instead of rebuilding them per request.
 */
export default function AppShell({ children }) {
  const health = useHealth()

  return (
    <div className="app-shell">
      <header className="app-header">
        <div className="app-header__inner container">
          <NavLink to="/" className="brand">
            <span className="brand__mark" aria-hidden="true">
              <svg width="22" height="22" viewBox="0 0 24 24" fill="none">
                <rect x="2.5" y="2.5" width="19" height="19" rx="4" stroke="currentColor" strokeWidth="1.6" />
                <path d="M12 2.5v19M2.5 12h19" stroke="currentColor" strokeWidth="1.1" opacity="0.55" />
                <circle cx="8" cy="8" r="1.6" fill="currentColor" />
                <circle cx="16" cy="15" r="1.6" fill="currentColor" />
              </svg>
            </span>
            <span className="brand__text">
              <strong>Smart City GIS</strong>
              <span className="brand__sub">Quad Trees &amp; R-Trees</span>
            </span>
          </NavLink>

          <nav className="app-nav" aria-label="Main navigation">
            {NAV.map((item) => (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.end}
                className={({ isActive }) => `app-nav__link${isActive ? ' is-active' : ''}`}
              >
                {item.label}
              </NavLink>
            ))}
          </nav>

          <EnginePill health={health} />
        </div>
      </header>

      <main className="app-main">{children}</main>

      <footer className="app-footer">
        <div className="container app-footer__inner">
          <span className="dim">
            Spatial search over a Chennai POI dataset · Quad Tree, R-Tree, linear scan and a
            1-D baseline, all implemented from scratch in Python.
          </span>
          <span className="dim mono" style={{ fontSize: 'var(--text-xs)' }}>
            {health?.engine?.total_pois ? `${health.engine.total_pois} POIs indexed` : 'index offline'}
          </span>
        </div>
      </footer>
    </div>
  )
}

function EnginePill({ health }) {
  if (health === null) {
    return <span className="engine-pill" title="Checking the backend">…</span>
  }
  if (health === false) {
    return (
      <span className="engine-pill engine-pill--down" title="Django API is not responding">
        backend offline
      </span>
    )
  }
  return (
    <span
      className="engine-pill"
      title={`Engine loads: ${health.engine.loads} · rebuilds: ${health.engine.rebuilds} · inserts: ${health.engine.inserts}`}
    >
      <span className="engine-pill__dot" aria-hidden="true" />
      engine live · <span className="mono">{health.engine.total_pois}</span> POIs
    </span>
  )
}

/** Polls /api/health once on mount and then every 30 s. */
function useHealth() {
  const [health, setHealth] = useState(null)

  useEffect(() => {
    let cancelled = false
    const load = async () => {
      try {
        const data = await getHealth()
        if (!cancelled) setHealth(data)
      } catch {
        if (!cancelled) setHealth(false)
      }
    }
    load()
    const id = setInterval(load, 30000)
    return () => {
      cancelled = true
      clearInterval(id)
    }
  }, [])

  return health
}