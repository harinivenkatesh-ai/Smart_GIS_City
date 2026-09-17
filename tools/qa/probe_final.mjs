import { chromium } from 'playwright'
const ROUTES = ['/', '/explorer', '/compare', '/benchmarks', '/algorithms', '/about']
const b = await chromium.launch()
const ctx = await b.newContext({ viewport: { width: 1440, height: 950 } })
for (const route of ROUTES) {
  const p = await ctx.newPage()
  const errs = []
  p.on('console', (m) => m.type() === 'error' && errs.push(m.text()))
  p.on('pageerror', (e) => errs.push(String(e)))
  await p.goto(`http://localhost:5173${route}`, { waitUntil: 'networkidle' })
  await p.waitForTimeout(1200)
  const info = await p.evaluate(() => ({
    h1: document.querySelector('h1')?.innerText?.trim(),
    chars: document.body.innerText.length,
    sw: document.documentElement.scrollWidth,
    cw: document.documentElement.clientWidth,
  }))
  console.log(`${route.padEnd(12)} h1="${info.h1}" chars=${info.chars} overflow=${info.sw - info.cw} errors=${errs.length} ${errs.slice(0,2).join(' | ')}`)
  await p.close()
}
await b.close()
