/**
 * Phase D FINAL browser validation.
 *
 * Drives the real UI through the demo sequence A-F plus the range query, and
 * asserts against the API ground truth written by phaseD_api_groundtruth.py.
 *
 * Run:  node tools/qa/phaseD_final_validate.mjs
 *       (frontend on :5173, backend on :8000, and
 *        python3 tools/qa/phaseD_api_groundtruth.py run first)
 *
 * Exits non-zero on any failed check.
 */
import { chromium } from 'playwright'
import fs from 'fs'
import path from 'path'
import { fileURLToPath } from 'url'

const HERE = path.dirname(fileURLToPath(import.meta.url))
const BASE = process.env.UI_BASE || 'http://localhost:5173'
const SHOT_DIR = path.resolve(HERE, '../../docs/qa')
const GT = JSON.parse(fs.readFileSync(path.join(HERE, 'phaseD_api_groundtruth.json'), 'utf8'))

fs.mkdirSync(SHOT_DIR, { recursive: true })

const PASS = []
const FAIL = []
const NOTES = []

function check(name, ok, detail = '') {
  ;(ok ? PASS : FAIL).push(name)
  console.log(`  [${ok ? 'PASS' : 'FAIL'}] ${name}${detail ? ' :: ' + detail : ''}`)
}
function note(t) {
  NOTES.push(t)
  console.log(`         ${t}`)
}
const norm = (s) => (s || '').replace(/\s+/g, ' ').trim()

const HONESTY =
  'The backend records visited and pruned nodes as separate ordered lists; ' +
  'their exact interleaving is not recorded. Playback therefore follows each list in its recorded order.'

const browser = await chromium.launch()
const context = await browser.newContext({ viewport: { width: 1512, height: 900 } })
const page = await context.newPage()

const consoleErrors = []
page.on('console', (m) => { if (m.type() === 'error') consoleErrors.push(m.text()) })
page.on('pageerror', (e) => consoleErrors.push('pageerror: ' + e.message))

// ------------------------------------------------------------------ helpers --
const litPixels = () => page.evaluate(() => {
  const c = document.querySelector('.canvas-surface')
  if (!c) return -1
  const { data } = c.getContext('2d').getImageData(0, 0, c.width, c.height)
  let n = 0
  for (let i = 0; i < data.length; i += 4) if (data[i] + data[i + 1] + data[i + 2] > 96) n++
  return n
})

async function setRangeValue(sel, value) {
  await page.$eval(sel, (el, v) => {
    const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set
    setter.call(el, String(v))
    el.dispatchEvent(new Event('input', { bubbles: true }))
    el.dispatchEvent(new Event('change', { bubbles: true }))
  }, value)
  await page.waitForTimeout(120)
}

const metricsText = () => page.locator('.stat-grid').first().innerText().then(norm)
const resultNames = () =>
  page.locator('.result__name').allInnerTexts().then((a) => a.map(norm))

async function runQuery() {
  await page.getByRole('button', { name: 'Run query' }).click()
  await page.waitForFunction(
    () => !document.querySelector('button.btn--primary')?.textContent.includes('Running'),
    null, { timeout: 30000 })
  await page.waitForTimeout(400)
}

async function setStructure(label) {
  await page.locator('.segmented').filter({ hasText: 'Quad Tree' })
    .getByRole('button', { name: label, exact: true }).click()
  await page.waitForTimeout(700)
}

const cardByTitle = (title) =>
  page.locator('.card').filter({ has: page.locator('.card__title', { hasText: title }) }).first()

// Sweep a grid of canvas points until the Node inspector shows a real node.
async function hoverUntilNode() {
  const box = await page.locator('.canvas-surface').boundingBox()
  const inspector = await cardByTitle('Node inspector')
  for (let gx = 1; gx <= 12; gx++) {
    for (let gy = 1; gy <= 8; gy++) {
      await page.mouse.move(box.x + (box.width * gx) / 13, box.y + (box.height * gy) / 9)
      await page.waitForTimeout(45)
      const txt = norm(await inspector.innerText())
      if (/^#\d+/.test(txt) || txt.includes('#')) {
        if (!txt.includes('Hover or click a tree node')) return { txt }
      }
    }
  }
  return null
}

// ============================================================== SECTION 0 ====
console.log('='.repeat(78))
console.log('SECTION 0 — load')
console.log('='.repeat(78))
await page.goto(`${BASE}/explorer`, { waitUntil: 'networkidle' })
await page.waitForSelector('.canvas-surface', { timeout: 30000 })
await page.waitForTimeout(1200)
check('Explorer loads with a canvas', true, await page.title())

// ============================================================== SECTION A ====
console.log('\n' + '='.repeat(78))
console.log('A. POIs only')
console.log('='.repeat(78))
await setStructure('POIs')
await page.waitForTimeout(500)
const pixPois = await litPixels()
await page.screenshot({ path: path.join(SHOT_DIR, 'phaseD-final-A-pois.png') })
check('A: POIs render (canvas has drawn content)', pixPois > 5000, `${pixPois} lit px`)
note(`canvas lit pixels, POIs only: ${pixPois}`)

await page.selectOption('#query-mode', 'nearest')
await page.selectOption('#query-category', 'hospital')
await page.selectOption('#query-index', 'quadtree')
await setRangeValue('#query-k', 5)
const lat0 = await page.inputValue('#query-lat')
const lon0 = await page.inputValue('#query-lon')
check('A: query point defaults to Chennai Central', lat0 === '13.0827' && lon0 === '80.2707',
  `${lat0}, ${lon0}`)

// ============================================================== SECTION B ====
console.log('\n' + '='.repeat(78))
console.log('B. Quad Tree — nearest 5 hospitals from Chennai Central')
console.log('='.repeat(78))
await setStructure('Quad Tree')
await page.waitForSelector('#quad-depth', { timeout: 30000 })
await page.waitForTimeout(900)
const pixQuad = await litPixels()
check('B: Quad Tree overlay adds drawn geometry', pixQuad > pixPois * 1.15,
  `${pixPois} -> ${pixQuad} lit px (+${pixQuad - pixPois})`)

const quadMax = await page.getAttribute('#quad-depth', 'max')
check('B: depth slider max comes from the backend', quadMax === '9', `max=${quadMax}`)

const depthCounts = {}
for (const d of [0, 2, 5, 9]) {
  await setRangeValue('#quad-depth', d)
  await page.waitForTimeout(350)
  const label = norm(await page.locator('label[for="quad-depth"]').first().innerText())
  depthCounts[d] = Number((label.match(/\((\d+)\s*nodes\)/i) || [0, -1])[1])
}
note('depth -> nodes shown: ' + JSON.stringify(depthCounts))
const expected = { 0: 1, 2: 21, 5: 337, 9: 1661 }
for (const d of [0, 2, 5, 9]) {
  check(`B: depth ${d} reveals ${expected[d]} real nodes`, depthCounts[d] === expected[d],
    `shown=${depthCounts[d]} expected=${expected[d]}`)
}
check('B: node count grows monotonically with depth',
  depthCounts[0] < depthCounts[2] && depthCounts[2] < depthCounts[5] && depthCounts[5] < depthCounts[9])

await setRangeValue('#quad-depth', 3)
await page.waitForTimeout(300)
const beforeLabels = await litPixels()
await page.locator('.checkbox', { hasText: 'Node labels' }).locator('input').check()
await page.waitForTimeout(400)
const afterLabels = await litPixels()
check('B: node labels toggle changes the render', afterLabels !== beforeLabels,
  `${beforeLabels} -> ${afterLabels} lit px`)
await page.locator('.checkbox', { hasText: 'Counts' }).locator('input').check()
await page.waitForTimeout(400)
const afterCounts = await litPixels()
check('B: point counts toggle changes the render', afterCounts !== afterLabels,
  `${afterLabels} -> ${afterCounts} lit px`)

const hovered = await hoverUntilNode()
check('B: node inspector shows a real node on hover', Boolean(hovered),
  hovered ? norm(hovered.txt).slice(0, 120) : 'no node found under hover grid')
if (hovered) {
  const t = norm(hovered.txt)
  for (const f of ['Depth', 'Quadrant', 'Points', 'Parent', 'Boundary']) {
    check(`B: inspector shows ${f}`, t.toLowerCase().includes(f.toLowerCase()))
  }
  check('B: inspector shows leaf/internal state', /leaf|internal/i.test(t))
  note('inspector: ' + t.slice(0, 200))
}

// Restore the demo point. (A click out at the canvas edge lands OUTSIDE Chennai
// once the view is fit to the tree; the app rejects that with a clean 400.)
await page.mouse.move(20, 20)
await page.fill('#query-lat', '13.0827')
await page.fill('#query-lon', '80.2707')
await page.waitForTimeout(200)
check('B: demo query point restored to Chennai Central',
  (await page.inputValue('#query-lat')) === '13.0827', await page.inputValue('#query-lat'))

await runQuery()
await page.waitForTimeout(600)
const quadMetrics = await metricsText()
note('metrics: ' + quadMetrics)
check('B: nodes visited matches the backend ground truth',
  quadMetrics.includes(String(GT.knn_metrics.quadtree.nodes_visited)),
  `expected ${GT.knn_metrics.quadtree.nodes_visited}`)
check('B: nodes pruned matches the backend ground truth',
  quadMetrics.includes(String(GT.knn_metrics.quadtree.nodes_pruned)),
  `expected ${GT.knn_metrics.quadtree.nodes_pruned}`)
check('B: points examined matches the backend ground truth',
  quadMetrics.includes(String(GT.knn_metrics.quadtree.points_examined)),
  `expected ${GT.knn_metrics.quadtree.points_examined}`)

const quadResults = await resultNames()
check('B: 5 results returned', quadResults.length === 5, `${quadResults.length}`)
note('result poi ids: ' + GT.knn_signatures.quadtree.map((s) => s[0]).join(', '))
check('B: first result is Rajiv Gandhi Government General Hospital',
  quadResults[0].includes('Rajiv Gandhi'), quadResults[0])

const pixAfterQuery = await litPixels()
check('B: query visibly highlights nodes on the canvas', pixAfterQuery !== afterCounts,
  `${afterCounts} -> ${pixAfterQuery} lit px`)

const traceText = norm(await (await cardByTitle('QueryTrace')).innerText())
check('B: QueryTrace panel reports visited nodes', /visited/i.test(traceText))
check('B: QueryTrace panel reports pruned nodes', /pruned/i.test(traceText))
note('trace panel: ' + traceText.slice(0, 260))

// --- playback ------------------------------------------------------------
await page.getByRole('button', { name: /Play Traversal/ }).click()
await page.waitForTimeout(500)
const line1 = norm(await page.locator('.trace-player__line').first().innerText())
await page.getByRole('button', { name: /Pause/ }).click()
await page.waitForTimeout(200)
const line2 = norm(await page.locator('.trace-player__line').first().innerText())
note('playback line 1: ' + line1)
note('playback after pause: ' + line2)
check('B: playback reports a step number', /Step \d+/.test(line1), line1)
check('B: playback reports a node id', /#\d+/.test(line1), line1)
check('B: playback reports visited or pruned', /visited|pruned/i.test(line1))

await page.getByRole('button', { name: /Play Traversal/ }).click()
let sawVisitedEarly = false
let lastLine = null
for (let i = 0; i < 80; i++) {
  await page.waitForTimeout(180)
  const line = norm(await page.locator('.trace-player__line').first().innerText())
  const m = line.match(/#\d+\s+(visited|pruned)/i)
  const kind = m ? m[1].toLowerCase() : null
  if (i < 6 && kind === 'visited') sawVisitedEarly = true
  if (kind) lastLine = line
  if (!(await page.getByRole('button', { name: /Pause/ }).count())) break
}
note('last playback line: ' + (lastLine || 'n/a'))
check('B: playback starts with visited nodes (visited list first)', sawVisitedEarly)
check('B: playback ends in the pruned list', /pruned/i.test(lastLine || ''), lastLine || '')

const playerText = norm(await page.locator('.trace-player').first().innerText())
check('B: TracePlayer carries the EXACT mandated honesty note', playerText.includes(HONESTY),
  playerText.includes(HONESTY) ? 'exact wording present' : 'MISSING -> ' + playerText.slice(-260))

await page.getByRole('button', { name: /Restart/ }).click()
await page.waitForTimeout(300)
check('B: Restart resets the playback',
  /Press play/i.test(norm(await page.locator('.trace-player__line').first().innerText())))
await page.screenshot({ path: path.join(SHOT_DIR, 'phaseD-final-B-quadtree.png') })

// ============================================================== SECTION C ====
console.log('\n' + '='.repeat(78))
console.log('C. R-Tree — SAME QUERY')
console.log('='.repeat(78))
await page.selectOption('#query-index', 'rtree')
await setStructure('R-Tree')
await page.waitForSelector('#rtree-depth', { timeout: 30000 })
await page.waitForTimeout(800)

const rtreeMax = await page.getAttribute('#rtree-depth', 'max')
check('C: R-Tree level slider max comes from the backend', rtreeMax === '4', `max=${rtreeMax}`)
check('C: R-Tree level semantics are NOT the Quad Tree depth range', rtreeMax !== '9',
  `rtree max level ${rtreeMax} vs quadtree max depth 9`)
check('C: Quad Tree slider is hidden when R-Tree is selected',
  (await page.locator('#quad-depth').count()) === 0)

const rtreeCounts = {}
for (const lv of [0, 2, 4]) {
  await setRangeValue('#rtree-depth', lv)
  await page.waitForTimeout(300)
  const label = norm(await page.locator('label[for="rtree-depth"]').first().innerText())
  rtreeCounts[lv] = Number((label.match(/\((\d+)\s*MBRs\)/i) || [0, -1])[1])
}
note('rtree level -> MBRs: ' + JSON.stringify(rtreeCounts))
check('C: R-Tree level 0 is the single root MBR', rtreeCounts[0] === 1, `${rtreeCounts[0]}`)
check('C: R-Tree level 4 reveals all 421 MBRs', rtreeCounts[4] === 421, `${rtreeCounts[4]}`)
check('C: MBR count grows with level',
  rtreeCounts[0] < rtreeCounts[2] && rtreeCounts[2] < rtreeCounts[4])

// The R-Tree must visibly distinguish internal MBRs, leaf MBRs and the root,
// and must show the REAL measured overlap area from the backend stats.
const rtreeCaption = norm(await page.locator('.explorer').innerText())
const cap = rtreeCaption.match(
  /R-Tree:\s*([\d,]+)\s*nodes,\s*([\d,]+)\s*leaves,\s*height\s*(\d+),\s*overlap\s*([\d,.]+)\s*km/i)
check('C: UI reports the real R-Tree node/leaf/height/overlap stats', Boolean(cap),
  cap ? cap[0] : 'caption not found')
if (cap) {
  const [nodes, leaves, height, overlap] = [
    Number(cap[1].replace(/,/g, '')), Number(cap[2].replace(/,/g, '')),
    Number(cap[3]), Number(cap[4].replace(/,/g, '')),
  ]
  const st = GT.rtree_stats
  check('C: displayed node count == backend stats', nodes === st.nodes, `${nodes} vs ${st.nodes}`)
  check('C: displayed leaf count == backend stats', leaves === st.leaves, `${leaves} vs ${st.leaves}`)
  check('C: internal MBRs exist and are distinct from leaves (nodes - leaves)',
    nodes - leaves > 0, `${nodes - leaves} internal MBRs vs ${leaves} leaf MBRs`)
  check('C: displayed height == backend stats', height === st.height, `${height} vs ${st.height}`)
  check('C: displayed overlap area == backend measured overlap (km2)',
    Math.abs(overlap - Number(st.overlap_area_km2.toFixed(1))) < 0.05,
    `${overlap} vs ${st.overlap_area_km2.toFixed(1)}`)
  check('C: the reported overlap is non-zero (MBR overlap is real, not claimed)',
    overlap > 0, `${overlap} km2`)
}
check('C: root MBR is a single box at level 0', rtreeCounts[0] === 1, `${rtreeCounts[0]} MBR at level 0`)
check('C: R-Tree slider max differs from Quad Tree slider max (different height models)',
  rtreeMax !== quadMax, `rtree ${rtreeMax} levels vs quadtree ${quadMax} depths`)

const pixRtree = await litPixels()
check('C: R-Tree overlay draws differently from the Quad Tree', pixRtree !== pixQuad,
  `quad ${pixQuad} vs rtree ${pixRtree} lit px`)

await runQuery()
await page.waitForTimeout(600)
const pixRtreeQuery = await litPixels()
check('C: R-Tree highlights the traced MBRs', pixRtreeQuery !== pixRtree,
  `${pixRtree} -> ${pixRtreeQuery}`)

const rtreeMetrics = await metricsText()
check('C: R-Tree nodes visited matches ground truth',
  rtreeMetrics.includes(String(GT.knn_metrics.rtree.nodes_visited)),
  `expected ${GT.knn_metrics.rtree.nodes_visited}`)
check('C: R-Tree nodes pruned matches ground truth',
  rtreeMetrics.includes(String(GT.knn_metrics.rtree.nodes_pruned)),
  `expected ${GT.knn_metrics.rtree.nodes_pruned}`)
note('rtree metrics: ' + rtreeMetrics)

const rtreeResults = await resultNames()
check('C: SAME QUERY badge is shown after switching index',
  (await page.locator('text=SAME QUERY').count()) > 0)
check('C: R-Tree returns the SAME ordered results as the Quad Tree',
  JSON.stringify(rtreeResults) === JSON.stringify(quadResults),
  rtreeResults.join(' | ').slice(0, 120))

const hoveredR = await hoverUntilNode()
if (hoveredR) {
  const t = norm(hoveredR.txt)
  for (const f of ['Level', 'Entries', 'MBR']) {
    check(`C: inspector shows ${f}`, t.toLowerCase().includes(f.toLowerCase()))
  }
  note('rtree inspector: ' + t.slice(0, 200))
} else {
  check('C: R-Tree node inspector works', false, 'no node found under hover grid')
}
await page.mouse.move(20, 20)
await page.screenshot({ path: path.join(SHOT_DIR, 'phaseD-final-C-rtree.png') })

// ============================================================== SECTION D ====
console.log('\n' + '='.repeat(78))
console.log('D. Compare — Quad Tree vs R-Tree')
console.log('='.repeat(78))
await setStructure('Compare')
await page.waitForTimeout(1000)
const pixCompare = await litPixels()
check('D: Compare draws both structures (more geometry than either alone)',
  pixCompare > pixQuad && pixCompare > pixRtree,
  `compare ${pixCompare} vs quad ${pixQuad} / rtree ${pixRtree}`)
check('D: both depth sliders are available in Compare',
  (await page.locator('#quad-depth').count()) === 1 && (await page.locator('#rtree-depth').count()) === 1)

const pageText = norm(await page.locator('.explorer').innerText())
check('D: compare view explains fixed partitioning vs MBR grouping',
  /partition/i.test(pageText) && /MBR|minimum bounding/i.test(pageText))
check('D: does NOT claim "R-Tree search is O(log n)"',
  !/R-?Tree (search|query)[^.]{0,60}O\(log n\)/i.test(pageText),
  /O\(log n\)/.test(pageText) ? 'O(log n) appears only with the overlap caveat' : 'no bare O(log n) claim')
check('D: explains that overlapping MBRs can force multiple branches', /overlap/i.test(pageText))
note('structure notes: ' + norm(await page.locator('.structure-notes').first().innerText()).slice(0, 320))
await page.screenshot({ path: path.join(SHOT_DIR, 'phaseD-final-D-compare.png') })

// ============================================================== SECTION E ====
console.log('\n' + '='.repeat(78))
console.log('E. Linear Scan — SAME QUERY')
console.log('='.repeat(78))
await page.selectOption('#query-index', 'linear')
await page.waitForTimeout(300)
await runQuery()
await page.waitForTimeout(600)
const linearResults = await resultNames()
const linearMetrics = await metricsText()
check('E: Linear Scan returns the SAME ordered results',
  JSON.stringify(linearResults) === JSON.stringify(quadResults))
check('E: Linear Scan examines all 2000 points', linearMetrics.includes('2,000'),
  linearMetrics.slice(0, 160))
check('E: SAME QUERY badge still shown', (await page.locator('text=SAME QUERY').count()) > 0)
await page.screenshot({ path: path.join(SHOT_DIR, 'phaseD-final-E-linear.png') })

// ============================================================== SECTION F ====
console.log('\n' + '='.repeat(78))
console.log('F. 1-D baseline — SAME QUERY')
console.log('='.repeat(78))
await page.selectOption('#query-index', 'oned')
await page.waitForTimeout(300)
await runQuery()
await page.waitForTimeout(600)
const onedResults = await resultNames()
const onedMetrics = await metricsText()
check('F: 1-D baseline returns the SAME ordered results',
  JSON.stringify(onedResults) === JSON.stringify(quadResults))
check('F: 1-D baseline reports points examined from the backend',
  onedMetrics.includes(String(GT.knn_metrics.oned.points_examined)),
  `expected ${GT.knn_metrics.oned.points_examined}`)
check('F: SAME QUERY badge still shown', (await page.locator('text=SAME QUERY').count()) > 0)
check('ALL FOUR INDEXES agree on the ordered kNN result',
  JSON.stringify(quadResults) === JSON.stringify(rtreeResults) &&
  JSON.stringify(quadResults) === JSON.stringify(linearResults) &&
  JSON.stringify(quadResults) === JSON.stringify(onedResults),
  quadResults.map((n, i) => `${i + 1}.${n.slice(0, 20)}`).join(' '))
await page.screenshot({ path: path.join(SHOT_DIR, 'phaseD-final-F-oned.png') })

// ============================================================== SECTION G ====
console.log('\n' + '='.repeat(78))
console.log('G. Range query visualization')
console.log('='.repeat(78))
await page.selectOption('#query-index', 'quadtree')
await page.selectOption('#query-mode', 'range')
await page.waitForTimeout(400)
// Park the cursor off the canvas: a hover tooltip under the pointer swallows
// the mousedown and the drag never starts.
await page.mouse.move(20, 20)
await page.waitForTimeout(200)
// Frame the city so the drawn window lands inside the service area.
await page.getByRole('button', { name: 'Fit to city' }).click()
await page.waitForTimeout(600)
const cbox = await page.locator('.canvas-surface').boundingBox()
await page.mouse.move(cbox.x + cbox.width * 0.38, cbox.y + cbox.height * 0.36)
await page.mouse.down()
await page.mouse.move(cbox.x + cbox.width * 0.48, cbox.y + cbox.height * 0.48, { steps: 6 })
await page.mouse.move(cbox.x + cbox.width * 0.62, cbox.y + cbox.height * 0.64, { steps: 6 })
await page.mouse.up()
await page.waitForTimeout(600)
const rangeHint = norm(await page.locator('.explorer__col--controls').innerText())
check('G: range window was drawn and reported in km', /≈\s*[\d.]+\s*×\s*[\d.]+\s*km/i.test(rangeHint),
  (rangeHint.match(/≈[^A-Z]{0,24}/) || [''])[0])
check('G: Run query is enabled once a window exists',
  !(await page.getByRole('button', { name: 'Run query' }).isDisabled()))

await runQuery()
await page.waitForTimeout(800)
const rangeMetrics = await metricsText()
const rangeResults = await resultNames()
check('G: range query returns results', rangeResults.length > 0, `${rangeResults.length} results`)
check('G: range query reports points examined from the backend', /[0-9,]{3,}/.test(rangeMetrics),
  rangeMetrics.slice(0, 200))
check('G: range query highlights tree nodes', (await litPixels()) > 1000)

const gTrace = norm(await (await cardByTitle('QueryTrace')).innerText())
check('G: range query trace is displayed (not faked)', /visited/i.test(gTrace), gTrace.slice(0, 160))

// HONESTY: a capped trace must still report the EXACT counts, not the shorter
// id-list length.
const traceStatGrid = norm(await (await cardByTitle('QueryTrace')).locator('.stat-grid').first().innerText())
const num = (t, label) => {
  const m = t.match(new RegExp(label + '\\s+([\\d,]+)', 'i'))
  return m ? Number(m[1].replace(/,/g, '')) : null
}
const traceVisited = num(traceStatGrid, 'Nodes visited')
const metricVisited = num(rangeMetrics, 'Nodes visited')
check('G: trace panel visited count == metrics panel visited count (no under-reporting when capped)',
  traceVisited != null && traceVisited === metricVisited,
  `trace=${traceVisited} metrics=${metricVisited}`)
check('G: capped trace discloses how many ids are listed',
  /listed|capped|truncat/i.test(gTrace), 'disclosure present')
note('range metrics: ' + rangeMetrics.slice(0, 200))
await page.screenshot({ path: path.join(SHOT_DIR, 'phaseD-final-G-range.png') })

// ============================================================== SECTION J ====
console.log('\n' + '='.repeat(78))
console.log('J. TracePanel honesty — exact counts vs capped id lists')
console.log('='.repeat(78))
// Runs against the truncated range query still on screen from section G.
const traceCard = await cardByTitle('QueryTrace')
const jTrace = norm(await traceCard.innerText())
const jStats = norm(await traceCard.locator('.stat-grid').first().innerText())
const jMetrics = await metricsText()

const grab = (t, label) => {
  const m = t.match(new RegExp(label + '\\s+([\\d,]+)', 'i'))
  return m ? Number(m[1].replace(/,/g, '')) : null
}
const tVisited = grab(jStats, 'Nodes visited')
const tPruned = grab(jStats, 'Nodes pruned')
const mVisited = grab(jMetrics, 'Nodes visited')
const mPruned = grab(jMetrics, 'Nodes pruned')

check('J: TracePanel NODES VISITED == MetricsPanel NODES VISITED (both exact)',
  tVisited != null && tVisited === mVisited, `trace=${tVisited} metrics=${mVisited}`)
check('J: TracePanel NODES PRUNED == MetricsPanel NODES PRUNED (both exact)',
  tPruned != null && tPruned === mPruned, `trace=${tPruned} metrics=${mPruned}`)

// How many ids the backend actually shipped.
const listedVisited = Number((jStats.match(/exact count .*? ([\d,]+) ids listed/i) || [0, -1])[1]
  .replace(/,/g, ''))
const listedPruned = Number((jStats.match(/Nodes pruned[\s\S]*?([\d,]+) ids listed/i) || [0, -1])[1]
  .replace(/,/g, ''))
note(`exact=${tVisited} visited / ${tPruned} pruned :: listed=${listedVisited} / ${listedPruned}`)

check('J: the trace really is truncated (exact count > listed ids)',
  listedVisited > 0 && listedVisited < tVisited, `listed ${listedVisited} < exact ${tVisited}`)
check('J: TracePanel separately discloses the capped id-list length',
  /ids listed/i.test(jTrace), 'disclosure present')

// Rendered chips must add up to the capped list, not to the exact count.
const visitedRow = traceCard.locator('.chip-row').first()
const chipCount = await visitedRow.locator('.chip--visited').count()
const moreN = Number((norm(await visitedRow.innerText()).match(/\+(\d+)\s*more/) || [0, 0])[1])
check('J: rendered chips + "+N more" == the capped id-list length (list is visibly incomplete)',
  chipCount + moreN === listedVisited, `${chipCount} chips + ${moreN} more == ${listedVisited}`)

// The player may only replay what the backend shipped.
const playerMeta = norm(await traceCard.locator('.trace-player').first().innerText())
const denom = Number((playerMeta.match(/(\d+)\s*\/\s*(\d+)/) || [0, 0, 0])[2])
check('J: TracePlayer replays ONLY the shipped ids (steps == listed visited + listed pruned)',
  denom === listedVisited + listedPruned, `steps=${denom} vs ${listedVisited}+${listedPruned}`)
check('J: TracePlayer does NOT imply the list is the complete traversal',
  /only the id lists are truncated/i.test(jTrace), 'explicit truncation statement present')
check('J: TracePlayer retains the non-interleaving honesty wording', playerMeta.includes(HONESTY),
  playerMeta.includes(HONESTY) ? 'exact wording present' : 'MISSING')
check('J: no fake timestamps or step times are shown',
  !/\d+\s*ms\s*(into|at step|elapsed)/i.test(playerMeta), 'no fabricated timing')

// ============================================================== SECTION H ====
console.log('\n' + '='.repeat(78))
console.log('H. Responsive layout')
console.log('='.repeat(78))
for (const [w, h, name] of [[1366, 768, '1366'], [1440, 900, '1440'], [1920, 1080, '1920'], [390, 844, '390']]) {
  await page.setViewportSize({ width: w, height: h })
  await page.waitForTimeout(700)
  const overflow = await page.evaluate(() =>
    document.documentElement.scrollWidth - document.documentElement.clientWidth)
  const bb = await page.locator('.canvas-surface').boundingBox()
  check(`H: no horizontal overflow at ${w}x${h}`, overflow <= 1, `overflow=${overflow}px`)
  check(`H: canvas has real size at ${w}x${h}`, bb.width > 200 && bb.height > 150,
    `${Math.round(bb.width)}x${Math.round(bb.height)}`)
  await page.screenshot({ path: path.join(SHOT_DIR, `phaseD-final-${name}.png`) })
}
await page.setViewportSize({ width: 1512, height: 900 })

// ============================================================== SECTION I ====
console.log('\n' + '='.repeat(78))
console.log('I. Console health')
console.log('='.repeat(78))
const realErrors = consoleErrors.filter((e) => !/favicon|404 \(Not Found\)/i.test(e))
check('I: zero console errors across the whole run', realErrors.length === 0,
  realErrors.length ? realErrors.slice(0, 5).join(' || ') : 'clean')

console.log('\n' + '='.repeat(78))
console.log(`RESULT: ${PASS.length} passed, ${FAIL.length} failed`)
for (const f of FAIL) console.log('   - ' + f)
console.log('='.repeat(78))

fs.writeFileSync(path.join(HERE, 'phaseD_final_result.json'),
  JSON.stringify({ passed: PASS, failed: FAIL, notes: NOTES, consoleErrors: realErrors }, null, 2))

await browser.close()
process.exit(FAIL.length ? 1 : 0)
