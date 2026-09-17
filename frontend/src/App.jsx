import { Routes, Route, Navigate } from 'react-router-dom'
import AppShell from './components/layout/AppShell'
import Overview from './pages/Overview'
import Explorer from './pages/Explorer'
import Compare from './pages/Compare'
import About from './pages/About'

/**
 * Route map.  GIS Explorer is the primary destination: it is the screen a
 * presenter opens to demonstrate the spatial data structures.
 */
export default function App() {
  return (
    <AppShell>
      <Routes>
        <Route path="/" element={<Overview />} />
        <Route path="/explorer" element={<Explorer />} />
        <Route path="/compare" element={<Compare />} />
        <Route path="/about" element={<About />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </AppShell>
  )
}
