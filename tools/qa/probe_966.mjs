/** Diagnostic: what overflows /compare at 966px (between the 1000px and 760px breakpoints)? */
import { chromium } from 'playwright'

const browser = await chromium.launch()
for (const width of [966, 1000, 1001, 1024]) {
  const page = await browser.newPage()
  await page.setViewportSize({ width, height: 900 })
  await page.goto('http://localhost:5173/compare', { waitUntil: 'networkidle' })
  await page.getByRole('button', { name: /Run on all four indexes/ }).click()
  await page.waitForTimeout(2500)
  const info = await page.evaluate(() => {
    const vw = document.documentElement.clientWidth
    const out = []
    document.querySelectorAll('*').forEach((el) => {
      const r = el.getBoundingClientRect()
      if (r.right > vw + 1 || r.width > vw + 1) {
        const cs = getComputedStyle(el)
        out.push({
          tag: el.tagName.toLowerCase(),
          cls: (el.className || '').toString().slice(0, 34),
          w: Math.round(r.width),
          right: Math.round(r.right),
          minW: cs.minWidth,
          ovx: cs.overflowX,
          parent: `${el.parentElement?.tagName.toLowerCase()}.${(el.parentElement?.className || '').toString().split(' ')[0]}=${Math.round(el.parentElement.getBoundingClientRect().width)}`,
        })
      }
    })
    return { vw, scrollW: document.documentElement.scrollWidth, offenders: out.slice(0, 10), n: out.length }
  })
  console.log(`\n=== ${width}px — scrollWidth ${info.scrollW} (${info.n} offenders) ===`)
  for (const o of info.offenders) console.log(' ', JSON.stringify(o))
  await page.close()
}
await browser.close()
