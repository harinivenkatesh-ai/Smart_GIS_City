/**
 * Phase D render measurement.
 *
 * Measures how much geometry each structure overlay actually draws, with no
 * query highlight applied, so the numbers describe the STRUCTURES and not the
 * traced query.  Then re-measures with a traced query applied.
 */
import { chromium } from 'playwright'

const BASE = process.env.UI_BASE || 'http://localhost:5173'
const browser = await chromium.launch()
const page = await (await browser.newContext({ viewport: { width: 1512, height: 900 } })).newPage()

const lit = () => page.evaluate(() => {
  const c = document.querySelector('.canvas-surface')
  const { data } = c.getContext('2d').getImageData(0, 0, c.width, c.height)
  let n = 0
  for (let i = 0; i < data.length; i += 4) if (data[i] + data[i + 1] + data[i + 2] > 96) n++
  return n
})

async function setStructure(label) {
  await page.locator('.segmented').filter({ hasText: 'Quad Tree' })
    .getByRole('button', { name: label, exact: true }).click()
  await page.waitForTimeout(1200)
}

await page.goto(`${BASE}/explorer`, { waitUntil: 'networkidle' })
await page.waitForSelector('.canvas-surface')
await page.waitForTimeout(1500)

console.log('STRUCTURE-ONLY (no query run)')
const base = {}
for (const label of ['POIs', 'Quad Tree', 'R-Tree', 'Compare']) {
  await setStructure(label)
  base[label] = await lit()
  console.log(`  ${label.padEnd(10)} ${base[label]}`)
}

// Now run the traced demo query on the Quad Tree and re-measure.
await setStructure('Quad Tree')
await page.selectOption('#query-category', 'hospital')
await page.getByRole('button', { name: 'Run query' }).click()
await page.waitForTimeout(1200)
const quadQueried = await lit()
console.log('\nWITH TRACED QUERY HIGHLIGHT')
console.log(`  Quad Tree + query   ${quadQueried}   (delta ${quadQueried - base['Quad Tree']})`)

await page.selectOption('#query-index', 'rtree')
await setStructure('R-Tree')
await page.getByRole('button', { name: 'Run query' }).click()
await page.waitForTimeout(1200)
const rtreeQueried = await lit()
console.log(`  R-Tree   + query    ${rtreeQueried}   (delta ${rtreeQueried - base['R-Tree']})`)

console.log('\nSUMMARY')
console.log(`  POIs only                 ${base.POIs}`)
console.log(`  Quad Tree overlay         ${base['Quad Tree']}  (+${base['Quad Tree'] - base.POIs})`)
console.log(`  R-Tree overlay            ${base['R-Tree']}  (+${base['R-Tree'] - base.POIs})`)
console.log(`  Compare (both)            ${base.Compare}  (+${base.Compare - base.POIs})`)

await browser.close()
