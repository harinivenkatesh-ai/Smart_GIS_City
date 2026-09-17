import { chromium } from 'playwright'
const b = await chromium.launch()
for (const w of [390, 966]) {
  for (const route of ['/', '/explorer', '/compare', '/benchmarks', '/algorithms', '/about']) {
    const p = await b.newPage()
    await p.setViewportSize({ width: w, height: 844 })
    await p.goto(`http://localhost:5173${route}`, { waitUntil: 'networkidle' })
    await p.waitForTimeout(route === '/explorer' ? 2200 : 900)
    const o = await p.evaluate(() => ({ sw: document.documentElement.scrollWidth, cw: document.documentElement.clientWidth }))
    console.log(`${w}px ${route.padEnd(12)} scrollWidth=${o.sw} client=${o.cw} ${o.sw <= o.cw + 1 ? 'OK' : 'OVERFLOW ' + (o.sw - o.cw)}`)
    await p.close()
  }
}
await b.close()
