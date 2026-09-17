/**
 * Diagnostic: why does /compare overflow the page only when the viewport SHRINKS?
 *
 * Loads at 1512, runs the query, shrinks to 1366, then reports:
 *   - every element wider than the viewport (deepest first)
 *   - for each: its width, whether it kept its pre-shrink width, min-width,
 *     overflow-x, and a short ancestor chain so the pinning element is visible.
 */
import { chromium } from 'playwright'

const browser = await chromium.launch()
const context = await browser.newContext({ viewport: { width: 1512, height: 950 } })
const page = await context.newPage()

await page.goto('http://localhost:5173/compare', { waitUntil: 'networkidle' })
await page.waitForTimeout(800)
await page.getByRole('button', { name: /Run on all four indexes/ }).click()
await page.waitForTimeout(3000)

const before = await page.evaluate(() =>
  [...document.querySelectorAll('*')].map((el) => Math.round(el.getBoundingClientRect().width)),
)

await page.setViewportSize({ width: 1366, height: 950 })
await page.waitForTimeout(1500)

const report = await page.evaluate((beforeWidths) => {
  const vw = document.documentElement.clientWidth
  const all = [...document.querySelectorAll('*')]
  const out = []
  all.forEach((el, i) => {
    const r = el.getBoundingClientRect()
    const cs = getComputedStyle(el)
    if (r.width > vw + 1 || r.right > vw + 1) {
      const chain = []
      let p = el.parentElement
      let d = 0
      while (p && d < 4) {
        chain.push(`${p.tagName.toLowerCase()}.${(p.className || '').toString().split(' ')[0]}=${Math.round(p.getBoundingClientRect().width)}`)
        p = p.parentElement
        d += 1
      }
      out.push({
        tag: el.tagName.toLowerCase(),
        cls: (el.className || '').toString().slice(0, 40),
        w: Math.round(r.width),
        right: Math.round(r.right),
        prevW: beforeWidths[i],
        stuck: beforeWidths[i] === Math.round(r.width) && Math.round(r.width) > vw,
        minW: cs.minWidth,
        ovx: cs.overflowX,
        inlineW: el.getAttribute('style') || '',
        parent: chain.join(' < '),
      })
    }
  })
  return {
    vw,
    scrollW: document.documentElement.scrollWidth,
    bodyScrollW: document.body.scrollWidth,
    total: out.length,
    stuck: out.filter((o) => o.stuck),
    sample: out.slice(0, 8),
  }
}, before)

console.log('viewport', report.vw, 'scrollWidth', report.scrollW, 'bodyScrollWidth', report.bodyScrollW)
console.log('offenders', report.total, 'stuck(pre-shrink width)', report.stuck.length)
console.log('\n-- STUCK ELEMENTS --')
for (const o of report.stuck) console.log(JSON.stringify(o))
console.log('\n-- FIRST OFFENDERS --')
for (const o of report.sample) console.log(JSON.stringify(o))

await browser.close()
