import { chromium } from 'playwright'
const b = await chromium.launch()
const p = await (await b.newContext({viewport:{width:1512,height:950}})).newPage()
await p.goto('http://localhost:5173/compare', {waitUntil:'networkidle'})
await p.waitForTimeout(1000)
await p.getByRole('button', {name:/Run on all four indexes/}).click()
await p.waitForTimeout(3500)
for (const w of [1366, 390]) {
  await p.setViewportSize({ width: w, height: 900 })
  await p.waitForTimeout(1200)
  const info = await p.evaluate(() => {
    const vw = document.documentElement.clientWidth
    const out = []
    document.querySelectorAll('*').forEach(el => {
      const r = el.getBoundingClientRect()
      if (r.right > vw + 1 && r.width > 40) {
        out.push({ tag: el.tagName, cls: (el.className||'').toString().slice(0,44),
                   right: Math.round(r.right), w: Math.round(r.width) })
      }
    })
    return { vw, scrollW: document.documentElement.scrollWidth, n: out.length, offenders: out.slice(0,6) }
  })
  console.log(w, JSON.stringify(info, null, 1))
}
await b.close()
