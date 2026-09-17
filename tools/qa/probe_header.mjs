import { chromium } from 'playwright'
const b = await chromium.launch()
for (const w of [1920, 1440, 1100, 966, 900, 800, 620, 480, 390]) {
  const p = await b.newPage()
  await p.setViewportSize({ width: w, height: 900 })
  await p.goto('http://localhost:5173/compare', { waitUntil: 'networkidle' })
  await p.getByRole('button', { name: /Run on all four indexes/ }).click()
  await p.waitForTimeout(2200)
  const o = await p.evaluate(() => ({
    sw: document.documentElement.scrollWidth,
    cw: document.documentElement.clientWidth,
    nav: Math.round(document.querySelector('.app-nav')?.getBoundingClientRect().width || 0),
    pill: Math.round(document.querySelector('.engine-pill')?.getBoundingClientRect().width || 0),
    navScroll: document.querySelector('.app-nav') ? document.querySelector('.app-nav').scrollWidth > document.querySelector('.app-nav').clientWidth + 1 : null,
  }))
  console.log(`${w}px -> scrollWidth ${o.sw}/${o.cw} ${o.sw <= o.cw + 1 ? 'OK' : 'OVERFLOW'} (nav ${o.nav}, pill ${o.pill}, nav scrolls: ${o.navScroll})`)
  await p.close()
}
await b.close()
