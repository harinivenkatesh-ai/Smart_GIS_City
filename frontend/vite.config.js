import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// The frontend NEVER talks to a hard-coded host: it calls relative "/api/...".
//   * in development this Vite dev server proxies /api to Django on :8000,
//   * in production Django serves the built files, so /api is same-origin.
// That means no CORS problems and no API URL to configure for a demo.
// Set VITE_API_BASE_URL only if Django runs somewhere else entirely.
export default defineConfig({
  plugins: [react()],
  server: {
    host: true,            // reachable from the sandbox preview
    port: 5173,
    strictPort: true,
    allowedHosts: true,    // allow *.e2b.app and any tunnelled host
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:8000',
        changeOrigin: true,
      },
    },
  },
  preview: {
    host: true,
    port: 5173,
  },
  build: {
    outDir: 'dist',
    sourcemap: false,
  },
})
