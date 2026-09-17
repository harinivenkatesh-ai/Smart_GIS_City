import { chromium } from 'playwright'
const b = await chromium.launch()
const p = await (await b.newContext({viewport:{width:1366,height:768}})).newPage()
await p.goto('http://localhost:5173/compare', {waitUntil:'networkidle'})
await p.waitForTimeout(1000)
await p.getByRole('button', {name:/Run on all four indexes/}).click()
await p.waitForTimeout(3500)
const info = await p.evaluate(() => {
  const vw = document.documentElement.clientWidth
  const out = []
  document.querySelectorAll('*').forEach(el => {
    const r = el.getBoundingClientRect()
    if (r.right > vw + 1 && r.width > 50) {
      out.push({ tag: el.tagName, cls: (el.className||'').toString().slice(0,50), right: Math.round(r.right), w: Math.round(r.width) })
    }
  })
  return { vw, scrollW: document.documentElement.scrollWidth, offenders: out.slice(0, 12) }
})
console.log(JSON.stringify(info, null, 2))
await b.close()
