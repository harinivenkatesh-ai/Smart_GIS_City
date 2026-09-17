/**
 * Phase E2 — /compare validation.
 *
 * Run:  node tools/qa/phaseE_e2_compare_validate.mjs
 *       (backend on :8000, Vite dev server on :5173)
 *
 * This suite inspects REAL behaviour: it records every /api request the page
 * makes, reads its bodies, re-issues the same query to the backend itself and
 * compares the rendered cells against the backend's own numbers, drives the
 * equality logic with a deliberately mismatched input, and forces single-index
 * failures through route interception to check the partial-failure path.
 *
 * The 24 required checks are named [1]..[24] in the output.
 */
import { chromium } from 'playwright'
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const HERE = path.dirname(fileURLToPath(import.meta.url))
const ROOT = path.resolve(HERE, '..', '..')
const DOCS_QA = path.join(ROOT, 'docs', 'qa')
const SHOTS = DOCS_QA

const WEB = 'http://localhost:5173'
const API = 'http://localhost:8000'
const INDEXES = ['quadtree', 'rtree', 'linear', 'oned']

const results = []
let section = ''
function head(name) {
  section = name
  console.log(`\n── ${name} ${'─'.repeat(Math.max(0, 62 - name.length))}`)
}
function check(name, ok, detail = '') {
  results.push({ section, name, ok: Boolean(ok), detail })
  console.log(`  ${ok ? 'PASS' : 'FAIL'}  ${name}${detail ? `  — ${detail}` : ''}`)
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms))

/** Split rendered text into sentences so a check can judge each one. */
function sentences(text) {
  return text
    .split(/\n+|(?<=[.!?—])\s+/)
    .map((s) => s.trim())
    .filter(Boolean)
}

/** A sentence that raises a claim only to refuse it is not a claim. */
const NEGATED = /\bno\b|\bnot\b|\bnever\b|instead of|rather than|refus|without|cannot|neither/i
const num = (v) => Number(v)
const usCount = (v) => Number(v).toLocaleString('en-US')
const pct = (v) => `${(Number(v) * 100).toFixed(1)}%`
const ms3 = (v) => `${Number(v).toFixed(3)} ms`

/* ------------------------------------------------------------------ utils */

function attach(page, state) {
  page.on('request', (req) => {
    const url = req.url()
    if (url.includes('/api/')) {
      let body = null
      try {
        body = JSON.parse(req.postData() || 'null')
      } catch {
        body = null
      }
      state.requests.push({ url, method: req.method(), body })
    }
  })
  page.on('response', async (res) => {
    if (res.url().includes('/api/search/')) {
      try {
        state.responses.push({ url: res.url(), body: await res.json() })
      } catch {
        /* ignore bodies that cannot be parsed */
      }
    }
  })
  page.on('console', (msg) => {
    if (msg.type() === 'error') state.consoleErrors.push(msg.text())
  })
  page.on('pageerror', (err) => state.pageErrors.push(String(err)))
}

function newState() {
  return { requests: [], responses: [], consoleErrors: [], pageErrors: [] }
}

const searchReqs = (s) => s.requests.filter((r) => r.url.includes('/api/search/') && r.method === 'POST')

async function backendQuery(mode, extra) {
  const url = mode === 'nearest' ? `${API}/api/search/nearest` : `${API}/api/search/range`
  const payload =
    mode === 'nearest'
      ? { latitude: 13.0827, longitude: 80.2707, k: 5, category: 'hospital', trace: true, ...extra }
      : {
          min_lat: 13.02,
          min_lon: 80.2,
          max_lat: 13.12,
          max_lon: 80.33,
          category: 'hospital',
          trace: true,
          ...extra,
        }
  const res = await fetch(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })
  if (!res.ok) throw new Error(`backend ${url} -> ${res.status}`)
  return res.json()
}

/** Read the per-index confirmation marks, keyed by the index label. */
async function readMarks(page) {
  return page.evaluate(() =>
    Object.fromEntries(
      [...document.querySelectorAll('.cmp-confirm__row')].map((row) => [
        row.querySelector('.cmp-confirm__label')?.innerText.trim(),
        row.querySelector('.cmp-confirm__mark')?.getAttribute('data-mark'),
      ]),
    ),
  )
}

/**
 * The mark each index SHOULD carry, decided from a live backend response:
 *   '=' same id sequence as the reference index (the first available one)
 *   '≈' same id set, different order
 *   '≠' different result set
 */
function expectedMarks(byIndexResponse, order) {
  const available = order.filter((k) => byIndexResponse[k])
  const reference = available[0]
  const seq = (k) => (byIndexResponse[k].results ?? []).map((r) => r.id).join('\u0000')
  const set = (k) => (byIndexResponse[k].results ?? []).map((r) => r.id).sort().join('\u0000')
  const out = {}
  for (const key of available) {
    if (key === reference) out[key] = '='
    else if (seq(key) === seq(reference)) out[key] = '='
    else if (set(key) === set(reference)) out[key] = '\u2248'
    else out[key] = '\u2260'
  }
  return out
}

async function readRow(page, label) {
  return page.evaluate((labelText) => {
    const rows = [...document.querySelectorAll('.cmp-table tbody tr')]
    const row = rows.find((tr) =>
      (tr.querySelector('th')?.innerText || '').trim().toLowerCase().includes(labelText.trim().toLowerCase()),
    )
    if (!row) return null
    const cells = { __label: (row.querySelector('th')?.innerText || '').trim() }
    row.querySelectorAll('[data-metric]').forEach((el) => {
      cells[el.getAttribute('data-metric')] = el.innerText.trim()
    })
    return cells
  }, label)
}

async function overflow(page) {
  return page.evaluate(() => ({
    scrollWidth: document.documentElement.scrollWidth,
    clientWidth: document.documentElement.clientWidth,
  }))
}

async function runAndWait(page, state, timeout = 15000) {
  const before = searchReqs(state).length
  await page.getByRole('button', { name: /Run on all four indexes/ }).click()
  const deadline = Date.now() + timeout
  while (Date.now() < deadline) {
    if (searchReqs(state).length >= before + 4 && (await page.locator('.cmp-table').count())) {
      await page.waitForSelector('.cmp-verdict', { timeout: 5000 }).catch(() => {})
      await sleep(400)
      return
    }
    await sleep(150)
  }
}

/* ------------------------------------------------------------------- main */

const browser = await chromium.launch()
const context = await browser.newContext({ viewport: { width: 1440, height: 950 } })
const page = await context.newPage()

/* ========================================================== A. load/defaults */
head('A. Load, controls, defaults')

const state = newState()
attach(page, state)
await page.goto(`${WEB}/compare`, { waitUntil: 'networkidle' })
await page.waitForSelector('.cmp-layout', { timeout: 15000 })

check(
  '[1] /compare loads',
  (await page.locator('h1').innerText()).includes('Compare') &&
    (await page.locator('.cmp-layout').count()) === 1,
  await page.locator('h1').innerText(),
)

const controls = await page.evaluate(() => {
  const ids = ['cmp-mode', 'cmp-category', 'cmp-k', 'cmp-lat', 'cmp-lon']
  const present = Object.fromEntries(ids.map((id) => [id, Boolean(document.getElementById(id))]))
  return { present, run: Boolean([...document.querySelectorAll('button')].find((b) => /Run on all four indexes/.test(b.textContent))) }
})
check(
  '[2] query controls exist',
  Object.values(controls.present).every(Boolean) && controls.run,
  JSON.stringify(controls.present),
)

const defaults = await page.evaluate(() => ({
  mode: document.getElementById('cmp-mode')?.value,
  k: document.getElementById('cmp-k')?.value,
  lat: document.getElementById('cmp-lat')?.value,
  lon: document.getElementById('cmp-lon')?.value,
  category: document.getElementById('cmp-category')?.value,
}))
check(
  '[6] default demo query is the canonical one',
  num(defaults.lat) === 13.0827 &&
    num(defaults.lon) === 80.2707 &&
    num(defaults.k) === 5 &&
    defaults.category === 'hospital' &&
    defaults.mode === 'nearest',
  JSON.stringify(defaults),
)

/* ================================================== B. one click, four calls */
head('B. One Run action -> four index executions')

const apiBefore = searchReqs(state).length
check('[3a] no query is fired before Run is pressed', apiBefore === 0, `search requests = ${apiBefore}`)

await runAndWait(page, state)
const four = searchReqs(state)
check('[3] one Run triggers exactly four search requests', four.length === 4, `${four.length} requests`)

const sentIndexes = four.map((r) => r.body?.index)
check(
  '[4] the four indexes are quadtree, rtree, linear, oned (in that order)',
  JSON.stringify(sentIndexes) === JSON.stringify(INDEXES),
  JSON.stringify(sentIndexes),
)

check(
  '[5] every request sends trace: true',
  four.every((r) => r.body?.trace === true),
  JSON.stringify(four.map((r) => r.body?.trace)),
)

check(
  '[4b] requests go to /api/search/nearest for the kNN demo query',
  four.every((r) => r.url.endsWith('/api/search/nearest')),
  four.map((r) => r.url.split('/api/')[1]).join(', '),
)

const structureCalls = state.requests.filter((r) => r.url.includes('/api/structure/'))
check('[22] no /api/structure/* request is made by Compare', structureCalls.length === 0, `${structureCalls.length} calls`)

const bodyText = await page.locator('.cmp-layout').innerText()
check(
  '[7] all four responses render in the table',
  (await page.locator('.cmp-table tbody tr').count()) === 4 &&
    INDEXES.every((k) => state.responses.some((r) => r.body?.index === k)),
  `${await page.locator('.cmp-table tbody tr').count()} rows`,
)

/* ========================================================= C. equality logic */
head('C. Result equality')

const verdictText = await page.locator('.cmp-verdict').innerText()
check(
  '[8] verdict is IDENTICAL for the canonical demo query',
  /\bIDENTICAL\b/.test(verdictText) && !/DIFFERENT/.test(verdictText),
  verdictText.split('\n')[1] ?? verdictText.slice(0, 80),
)

// The rendered per-index id lines must be the backend's own id lists, in order.
const backendKnn = {}
for (const index of INDEXES) backendKnn[index] = await backendQuery('nearest', { index })

const renderedIds = await page.evaluate(() =>
  [...document.querySelectorAll('.cmp-confirm__row')].map((row) => ({
    label: row.querySelector('.cmp-confirm__label')?.innerText.trim(),
    ids: (row.querySelector('.cmp-confirm__ids')?.innerText || '').trim(),
  })),
)
const idCheck = INDEXES.map((index) => {
  const expected = backendKnn[index].results.map((r) => r.id).join(' ')
  const label = backendKnn[index].index_label ?? index
  const row = renderedIds.find((r) => r.label === label)
  return { index, ok: Boolean(row) && row.ids === expected, expected, got: row?.ids }
})
check(
  '[9] rendered per-index id sequences are the backend ids, in backend order',
  idCheck.every((c) => c.ok),
  idCheck.filter((c) => !c.ok).map((c) => `${c.index}: got "${c.got}" want "${c.expected}"`).join(' | ') || 'all 4 match',
)

const knnMarks = await readMarks(page)
const knnExpected = expectedMarks(backendKnn, INDEXES)
check(
  '[8c] kNN: all four indexes carry the sequence-agreement mark "="',
  INDEXES.every((k) => knnMarks[backendKnn[k].index_label] === '=') &&
    INDEXES.every((k) => knnExpected[k] === '='),
  INDEXES.map((k) => `${k}:${knnMarks[backendKnn[k].index_label]}`).join(' '),
)

/* The rendered answer must be the backend's own rows, not hard-coded text */
head('C3. Result rendering fidelity')

const sharedRows = await page.evaluate(() =>
  [...document.querySelectorAll('.cmp-results__shared .cmp-result')].map((li) => ({
    rank: li.querySelector('.cmp-result__rank')?.innerText.trim(),
    name: li.querySelector('.cmp-result__name')?.innerText.trim(),
    category: li.querySelector('.cmp-result__meta')?.innerText.trim(),
    distance: li.querySelector('.cmp-result__dist')?.innerText.trim(),
    id: li.querySelector('.cmp-result__id')?.innerText.trim(),
  })),
)
const knnResults = backendKnn.quadtree.results
check(
  '[7b] the shared answer renders rank, name, category, distance and id for every result',
  sharedRows.length === knnResults.length &&
    sharedRows.every((row, i) => {
      const r = knnResults[i]
      return (
        row.id === r.id &&
        row.name === r.name &&
        row.category === (r.category_label ?? r.category) &&
        row.distance === `${Number(r.distance_km).toFixed(3)} km` &&
        Number(row.rank) === (r.rank ?? i + 1)
      )
    }),
  sharedRows.map((r) => `#${r.rank} ${r.id}`).join(' '),
)

const idToName = Object.fromEntries(knnResults.map((r) => [r.id, r.name]))
check(
  '[7c] result names come from the API, not from hard-coded text',
  sharedRows.length > 0 && sharedRows.every((row) => idToName[row.id] === row.name),
  `${sharedRows.length} names matched against the live response`,
)

const categoriesCalls = state.requests.filter((r) => r.url.includes('/api/categories'))
check(
  '[22b] the taxonomy is fetched once per page load (no duplicate cache)',
  categoriesCalls.length === 1,
  `${categoriesCalls.length} GET /api/categories`,
)

/* The deliberately mismatched test: drive the REAL module (served by Vite) */
head('C2. Equality logic driven directly (deliberately mismatched inputs)')

const moduleTests = await page.evaluate(async () => {
  const mod = await import('/src/lib/compareEquality.js')
  const ix = ['quadtree', 'rtree', 'linear', 'oned']
  const res = (ids) => ({ results: ids.map((id) => ({ id, name: `POI ${id}` })) })
  const same = ['A', 'B', 'C']
  const cases = {}

  cases.identical = mod.compareResults(
    { quadtree: res(same), rtree: res(same), linear: res(same), oned: res(same) },
    ix,
  ).verdict

  cases.orderDiffers = mod.compareResults(
    { quadtree: res(same), rtree: res(['C', 'B', 'A']), linear: res(same), oned: res(same) },
    ix,
  ).verdict

  const diff = mod.compareResults(
    { quadtree: res(same), rtree: res(same), linear: res(['A', 'B', 'Z']), oned: res(same) },
    ix,
  )
  cases.setDiffers = diff.verdict
  cases.setDiffers_names = diff.differing

  const missing = mod.compareResults(
    { quadtree: res(same), rtree: res(same), linear: res(same) },
    ix,
  )
  cases.missingIndex = missing.verdict
  cases.missingIndex_claimsIdentical = missing.identicalOrder

  // Same ids, different distances and names: equality must still hold, which
  // proves the comparison is over ids and not over any recomputed value.
  const withDistances = (ids, d) => ({
    results: ids.map((id, i) => ({ id, name: `renamed-${id}`, distance_km: d + i })),
  })
  cases.distancesDiffer = mod.compareResults(
    {
      quadtree: withDistances(same, 1),
      rtree: withDistances(same, 99),
      linear: withDistances(same, 500),
      oned: withDistances(same, 7),
    },
    ix,
  ).verdict

  cases.emptyAll = mod.compareResults(
    { quadtree: res([]), rtree: res([]), linear: res([]), oned: res([]) },
    ix,
  ).allEmpty

  return cases
})

check(
  '[10a] identical id lists -> "identical"',
  moduleTests.identical === 'identical',
  `verdict = ${moduleTests.identical}`,
)
check(
  '[10b] same ids, different order -> NOT identical',
  moduleTests.orderDiffers !== 'identical',
  `verdict = ${moduleTests.orderDiffers}`,
)
check(
  '[10c] a mismatched index is detected and named (deliberately mismatched input)',
  moduleTests.setDiffers === 'different' && JSON.stringify(moduleTests.setDiffers_names) === JSON.stringify(['linear']),
  `verdict = ${moduleTests.setDiffers}, differing = ${JSON.stringify(moduleTests.setDiffers_names)}`,
)
check(
  '[10d] a failed/missing index never produces an IDENTICAL verdict',
  moduleTests.missingIndex === 'incomplete' && moduleTests.missingIndex_claimsIdentical === false,
  `verdict = ${moduleTests.missingIndex}`,
)
check(
  '[9b] equality is decided on ids alone (distances renamed -> still identical)',
  moduleTests.distancesDiffer === 'identical',
  `verdict = ${moduleTests.distancesDiffer}`,
)

/* ============================================== D. counters vs live backend */
head('D. Deterministic counters vs the live backend')

for (const index of INDEXES) {
  const expected = backendKnn[index]
  const row = await readRow(page, expected.index_label ?? index)
  if (!row) {
    check(`[11] ${index} row renders`, false, 'row not found')
    continue
  }
  const treeless = expected.nodes_visited === 0 && expected.nodes_pruned === 0 && expected.pruning_ratio == null
  const want = {
    count: usCount(expected.count),
    points_examined: usCount(expected.points_examined),
    nodes_visited: treeless ? 'N/A' : String(expected.nodes_visited),
    nodes_pruned: treeless ? 'N/A' : String(expected.nodes_pruned),
    pruning_ratio: treeless ? 'N/A' : pct(expected.pruning_ratio),
  }
  const got = {
    count: row.count,
    points_examined: row.points_examined,
    nodes_visited: row.nodes_visited,
    nodes_pruned: row.nodes_pruned,
    pruning_ratio: row.pruning_ratio,
  }
  const ok = Object.keys(want).every((k) => want[k] === got[k])
  check(
    `[11] ${index} counters equal the live API values`,
    ok,
    ok
      ? `${JSON.stringify(got)}`
      : `want ${JSON.stringify(want)} got ${JSON.stringify(got)}`,
  )
}

const linearRow = await readRow(page, backendKnn.linear.index_label)
const onedRow = await readRow(page, backendKnn.oned.index_label)
const treelessRows = [['linear', linearRow], ['oned', onedRow]]
check(
  '[12] Linear Scan / 1-D show N/A (never 0) for visited, pruned and ratio',
  treelessRows.every(
    ([, r]) =>
      r &&
      r.nodes_visited === 'N/A' &&
      r.nodes_pruned === 'N/A' &&
      r.pruning_ratio === 'N/A',
  ),
  JSON.stringify({ linear: linearRow, oned: onedRow }),
)
check(
  '[12b] the N/A cells explain the API reports 0 rather than hiding it',
  /no tree to open — the API reports 0/.test(bodyText),
  'note rendered next to the N/A cells',
)
check(
  '[12c] points examined is NOT turned into N/A for tree-less methods (it is real)',
  linearRow.points_examined === usCount(backendKnn.linear.points_examined) &&
    onedRow.points_examined === usCount(backendKnn.oned.points_examined),
  `${linearRow.points_examined} / ${onedRow.points_examined}`,
)

/* ==================================================== E. honesty of display */
head('E. No speedup, no winner, elapsed disclaimer')

const pageText = await page.locator('body').innerText()
// A page that REFUSES to show a speedup necessarily contains the word
// "speedup" ("No speedup is derived from this"). The assertion is therefore
// about figures and about claims, not about the word itself:
//   (a) no numeric speed-up figure anywhere        (b) every sentence that
//   mentions speed / faster also refuses it.
const speedupFigure =
  /speed-?up\s*[:=]?\s*\d/i.test(pageText) ||
  /\d+(\.\d+)?\s*(x|×)\s*(faster|slower|speed-?up)/i.test(pageText) ||
  /\d+(\.\d+)?\s*times\s*(faster|slower)/i.test(pageText)
check('[13] no speed-up figure is displayed', !speedupFigure, 'no number is presented as a speed-up')

const speedSentences = sentences(pageText).filter((s) => /speed-?up|faster|slower|\d+\s*[x×]\b/i.test(s))
const unrefused = speedSentences.filter((s) => !NEGATED.test(s))
check(
  '[13b] every mention of speed / faster is a refusal, not a claim',
  unrefused.length === 0,
  unrefused.length ? unrefused.join(' | ') : `${speedSentences.length} sentence(s), all refusals`,
)

const prominent = await page.evaluate(() => {
  const sel = 'h1, h2, h3, .badge, .cmp-table th, .cmp-label, .cmp-card__title, .cmp-confirm__label'
  return [...document.querySelectorAll(sel)].map((el) => el.innerText.trim())
})
const WINNER = /winner|wins\b|fastest|best index|leaderboard|medal|outperform|ranked #|speed-?up/i
const offenders = prominent.filter((t) => WINNER.test(t))
check(
  '[14] no winner / leaderboard / fastest language in headings, badges or labels',
  offenders.length === 0,
  offenders.length ? offenders.join(' | ') : `${prominent.length} prominent elements clean`,
)
check(
  '[14b] the page states the no-universal-winner thesis',
  /not proving that one index is universally superior/i.test(pageText) &&
    /different amounts of work/i.test(pageText),
  'thesis sentence present',
)

// Rows must stay in the fixed index order — sorting by elapsed would be a ranking.
const rowOrder = await page.evaluate(() =>
  [...document.querySelectorAll('.cmp-table tbody tr')].map((tr) => tr.querySelector('th')?.innerText.trim()),
)
const expectedOrder = INDEXES.map((k) => backendKnn[k].index_label ?? k)
check(
  '[14c] table rows keep the fixed index order (never sorted by elapsed)',
  JSON.stringify(rowOrder) === JSON.stringify(expectedOrder),
  JSON.stringify(rowOrder),
)

check(
  '[15] elapsed is labelled as one sample, persistently',
  /single query on this machine, one sample — not a benchmark/.test(pageText),
  'disclaimer visible with the table',
)

// Same reasoning as [13]: the page must contain the WORDS winner/fastest in
// order to say it refuses to name one. What is forbidden is a sentence that
// actually confers the title.
const winnerSentences = sentences(pageText).filter((s) =>
  /\bwinner\b|\bwins\b|fastest|best index|leaderboard|medal|outperform/i.test(s),
)
const winnerClaims = winnerSentences.filter((s) => !NEGATED.test(s))
check(
  '[14d] no sentence confers "winner" / "fastest" / "best index" on any index',
  winnerClaims.length === 0,
  winnerClaims.length ? winnerClaims.join(' | ') : `${winnerSentences.length} sentence(s), all refusals`,
)

const elapsedCells = await page.evaluate(() =>
  [...document.querySelectorAll('.cmp-table__timing [data-metric="elapsed_ms"]')].map((el) => el.innerText.trim()),
)
check(
  '[15b] four elapsed values are shown, all in ms',
  elapsedCells.length === 4 && elapsedCells.every((t) => /^\d+\.\d{3} ms$/.test(t)),
  elapsedCells.join(', '),
)
check(
  '[15c] elapsed is never zero or blank (a real measurement is always shown)',
  elapsedCells.every((t) => parseFloat(t) > 0),
  elapsedCells.join(', '),
)

await page.screenshot({ path: path.join(SHOTS, 'e2-compare-knn.png'), fullPage: true })

/* ========================================================= F. range query */
head('F. Range mode')

await page.selectOption('#cmp-mode', 'range')
await runAndWait(page, state)
const rangeReqs = searchReqs(state).filter((r) => r.url.endsWith('/api/search/range'))
check(
  '[3b] range mode fires four /api/search/range requests',
  rangeReqs.length === 4,
  `${rangeReqs.length} range requests`,
)
check(
  '[4c] range requests keep the same four indexes and trace: true',
  JSON.stringify(rangeReqs.map((r) => r.body?.index)) === JSON.stringify(INDEXES) &&
    rangeReqs.every((r) => r.body?.trace === true),
  JSON.stringify(rangeReqs.map((r) => r.body?.index)),
)
const rangeVerdict = await page.locator('.cmp-verdict').innerText()
check(
  '[8b] a verdict is produced for range mode too',
  /IDENTICAL|DIFFERENT|INCOMPLETE/.test(rangeVerdict),
  rangeVerdict.split('\n')[1] ?? '',
)
const backendRange = {}
for (const index of INDEXES) backendRange[index] = await backendQuery('range', { index })

const rangeMarks = await readMarks(page)
const rangeExpected = expectedMarks(backendRange, INDEXES)
const labelOf = (k) => backendRange[k].index_label ?? k

check(
  '[8d] range verdict reads "DIFFERENT — same set, different order"',
  /DIFFERENT\s*—\s*same set, different order/.test(rangeVerdict),
  (rangeVerdict.split('\n').find((l) => /DIFFERENT|IDENTICAL|INCOMPLETE/.test(l)) ?? '').trim(),
)

check(
  '[8e] the reference index shows "="',
  rangeMarks[labelOf(INDEXES[0])] === '=' && rangeExpected[INDEXES[0]] === '=',
  `${labelOf(INDEXES[0])}: ${rangeMarks[labelOf(INDEXES[0])]}`,
)

const orderDiffering = INDEXES.filter((k) => rangeExpected[k] === '\u2248')
check(
  '[8f] no order-differing index is marked "=" (the bug this patch fixes)',
  orderDiffering.length > 0 &&
    orderDiffering.every((k) => rangeMarks[labelOf(k)] === '\u2248'),
  `${orderDiffering.length} order-differing index(es): ${orderDiffering
    .map((k) => `${k}=${rangeMarks[labelOf(k)]}`)
    .join(' ')}`,
)

check(
  '[8g] every index mark matches what the live backend order actually was',
  INDEXES.every((k) => rangeMarks[labelOf(k)] === rangeExpected[k]),
  INDEXES.map((k) => `${k}:${rangeMarks[labelOf(k)]}`).join(' '),
)

check(
  '[8h] the SAME_SET path is genuinely exercised by the live backend (not hypothetical)',
  INDEXES.some((k) => rangeExpected[k] === '\u2248'),
  `marks: ${INDEXES.map((k) => rangeExpected[k]).join(' ')}`,
)

const legend = await page.locator('.cmp-results__per .cmp-note').last().innerText()
check(
  '[8i] the legend states the meaning of all three marks',
  /=/.test(legend) && /\u2248/.test(legend) && /\u2260/.test(legend) && /different order/i.test(legend),
  legend.replace(/\s+/g, ' ').slice(0, 180),
)
const rangeCountRow = await readRow(page, backendRange.quadtree.index_label)
check(
  '[11b] range counters match the live API',
  rangeCountRow.count === usCount(backendRange.quadtree.count) &&
    rangeCountRow.points_examined === usCount(backendRange.quadtree.points_examined),
  `${rangeCountRow.count} / ${rangeCountRow.points_examined}`,
)
const rangeDistance = await page.evaluate(() => {
  const first = document.querySelector('.cmp-result__dist')
  return first ? first.innerText.trim() : null
})
check(
  '[7d] a range query shows N/A for distance because the API returns none',
  rangeDistance === 'N/A',
  `distance cell = ${rangeDistance}`,
)
await page.screenshot({ path: path.join(SHOTS, 'e2-compare-range.png'), fullPage: true })

/* A live DIFFERENT-sets run cannot be produced by a correct backend, so the
   harness rewrites ONE index's RESPONSE (the app is untouched) to prove the
   third marker renders end to end. */
head('C4. The "different result set" marker, driven through the real UI')

const diffPage = await context.newPage()
attach(diffPage, newState())
await diffPage.goto(`${WEB}/compare`, { waitUntil: 'networkidle' })
await diffPage.route('**/api/search/nearest', async (route) => {
  const response = await route.fetch()
  const body = await response.json()
  if (body?.index === 'rtree' && body.results?.length) {
    // Swap one member so the SET differs (not just the order).
    body.results[body.results.length - 1] = {
      ...body.results[body.results.length - 1],
      id: 'ZZZ999',
      name: 'Different member (harness-substituted response)',
    }
  }
  await route.fulfill({ response, body: JSON.stringify(body) })
})
await runAndWait(diffPage, newState())
await diffPage.waitForTimeout(600)

const diffVerdict = await diffPage.locator('.cmp-verdict').innerText()
const diffMarks = await readMarks(diffPage)
check(
  '[8j] a differing index renders "≠" (response rewritten by the harness, app untouched)',
  diffMarks['R-Tree'] === '\u2260' && /DIFFERENT RESULT SETS/.test(diffVerdict),
  `rtree = ${diffMarks['R-Tree']}, verdict = ${(diffVerdict.split('\n').find((l) => /IDENTICAL|DIFFERENT|INCOMPLETE/.test(l)) ?? '').trim()}`,
)
check(
  '[8k] the marks of the other indexes are unaffected by that one differing index',
  diffMarks['Quad Tree'] === '=' && diffMarks['Linear Scan'] === '=' && diffMarks['1D Index (sorted by X)'] === '=',
  `quadtree ${diffMarks['Quad Tree']}, linear ${diffMarks['Linear Scan']}, oned ${diffMarks['1D Index (sorted by X)']}`,
)
await diffPage.screenshot({ path: path.join(SHOTS, 'e2-compare-different-set.png'), fullPage: true })
await diffPage.close()

/* ========================================================= G. loading state */
head('G. Loading, error, partial failure, empty')

await page.selectOption('#cmp-mode', 'nearest')
let slowState = newState()
const slowPage = await context.newPage()
attach(slowPage, slowState)
await slowPage.goto(`${WEB}/compare`, { waitUntil: 'networkidle' })
await slowPage.route('**/api/search/**', async (route) => {
  await sleep(1200)
  await route.continue()
})
await slowPage.getByRole('button', { name: /Run on all four indexes/ }).click()
await slowPage.waitForTimeout(350)
const loadingText = await slowPage.locator('body').innerText()
check('[16] loading state is shown while the four queries run', /Running the same query across 4 indexes/.test(loadingText), loadingText.split('\n').find((l) => /Running/.test(l)) ?? '')
await slowPage.waitForTimeout(2000)
await slowPage.close()

// --- total failure: every request aborts
let failState = newState()
const failPage = await context.newPage()
attach(failPage, failState)
await failPage.goto(`${WEB}/compare`, { waitUntil: 'networkidle' })
await failPage.route('**/api/search/**', (route) => route.abort('failed'))
await failPage.getByRole('button', { name: /Run on all four indexes/ }).click()
await failPage.waitForTimeout(1500)
const failText = await failPage.locator('body').innerText()
check(
  '[17] error state identifies that the index requests failed',
  /Comparison failed/i.test(failText) && !/\bIDENTICAL\b/.test(failText),
  failText.split('\n').filter((l) => /fail|error/i.test(l))[0] ?? '',
)
await failPage.screenshot({ path: path.join(SHOTS, 'e2-compare-error.png'), fullPage: true })
await failPage.close()

// --- partial failure: ONE index aborts, three succeed
let partState = newState()
const partPage = await context.newPage()
attach(partPage, partState)
await partPage.goto(`${WEB}/compare`, { waitUntil: 'networkidle' })
await partPage.route('**/api/search/nearest', (route) => {
  const body = route.request().postData() || ''
  if (body.includes('"index":"quadtree"')) return route.abort('failed')
  return route.continue()
})
await partPage.getByRole('button', { name: /Run on all four indexes/ }).click()
await partPage.waitForTimeout(2500)
const partText = await partPage.locator('.cmp-layout').innerText()
check(
  '[17b] a single failed index does NOT produce an IDENTICAL verdict',
  /INCOMPLETE|DIFFERENT/.test(partText) && !/IDENTICAL/.test(partText),
  partText.split('\n').find((l) => /INCOMPLETE|IDENTICAL|DIFFERENT/.test(l)) ?? '',
)
check(
  '[17c] the failed index is shown as unavailable, not as zero results',
  /unavailable — request failed/.test(partText),
  'row marked unavailable',
)
const partRows = await partPage.evaluate(() =>
  [...document.querySelectorAll('.cmp-table tbody tr')].map((tr) => ({
    label: tr.querySelector('th')?.innerText.trim(),
    visited: tr.querySelector('[data-metric="nodes_visited"]')?.innerText.trim(),
  })),
)
check(
  '[17d] the healthy indexes still show their real counters, the failed one shows none',
  partRows.filter((r) => r.visited && r.visited !== 'N/A').length === 1 &&
    partRows.filter((r) => r.visited === 'N/A').length === 2 &&
    partRows.filter((r) => r.visited === undefined).length === 1,
  JSON.stringify(partRows),
)
await partPage.screenshot({ path: path.join(SHOTS, 'e2-compare-partial-failure.png'), fullPage: true })
await partPage.close()

// --- empty state: a rectangle with no POIs in it
let emptyBox = null
for (const box of [
  [13.0, 80.36, 13.01, 80.37],
  [13.2, 80.4, 13.21, 80.41],
  [12.9, 80.4, 12.91, 80.41],
  [13.05, 80.34, 13.055, 80.345],
]) {
  const probe = await backendQuery('range', {
    min_lat: box[0],
    min_lon: box[1],
    max_lat: box[2],
    max_lon: box[3],
    category: null,
    index: 'quadtree',
  })
  if (probe.count === 0) {
    emptyBox = box
    break
  }
}
if (!emptyBox) {
  check('[18] empty state', false, 'no zero-result rectangle found to test with')
} else {
  const emptyPage = await context.newPage()
  const emptyState = newState()
  attach(emptyPage, emptyState)
  await emptyPage.goto(`${WEB}/compare`, { waitUntil: 'networkidle' })
  await emptyPage.selectOption('#cmp-mode', 'range')
  await emptyPage.fill('#cmp-minlat', String(emptyBox[0]))
  await emptyPage.fill('#cmp-minlon', String(emptyBox[1]))
  await emptyPage.fill('#cmp-maxlat', String(emptyBox[2]))
  await emptyPage.fill('#cmp-maxlon', String(emptyBox[3]))
  await runAndWait(emptyPage, emptyState)
  await emptyPage.waitForTimeout(800)
  const emptyText = await emptyPage.locator('.cmp-layout').innerText()
  check(
    '[18] empty state says no results matched',
    /No results matched this query/i.test(emptyText),
    `box ${emptyBox.join(', ')}`,
  )
  await emptyPage.screenshot({ path: path.join(SHOTS, 'e2-compare-empty.png'), fullPage: true })
  await emptyPage.close()
}

/* ========================================================= H. keyboard nav */
head('H. Keyboard operation')

const kbdPage = await context.newPage()
const kbdState = newState()
attach(kbdPage, kbdState)
await kbdPage.goto(`${WEB}/compare`, { waitUntil: 'networkidle' })
await kbdPage.getByRole('button', { name: /Run on all four indexes/ }).focus()
await kbdPage.keyboard.press('Enter')
await kbdPage.waitForTimeout(2500)
check(
  '[12d] the Run button is reachable and operable by keyboard',
  searchReqs(kbdState).length === 4,
  `${searchReqs(kbdState).length} requests after Enter`,
)
await kbdPage.close()

/* ========================================================= I. responsive */
head('I. Responsive — no horizontal overflow')

const widths = [390, 966, 1040, 1064]
for (const width of widths) {
  const rp = await context.newPage()
  const rs = newState()
  attach(rp, rs)
  await rp.setViewportSize({ width, height: 900 })
  await rp.goto(`${WEB}/compare`, { waitUntil: 'networkidle' })
  await runAndWait(rp, rs)
  await rp.waitForTimeout(600)
  const o = await overflow(rp)
  check(
    `[20] no horizontal overflow at ${width}px (fresh load)`,
    o.scrollWidth <= o.clientWidth + 1,
    `scrollWidth ${o.scrollWidth} vs clientWidth ${o.clientWidth}`,
  )
  await rp.screenshot({ path: path.join(SHOTS, `e2-compare-${width}.png`), fullPage: true })
  await rp.close()
}

// The defect this phase found: shrinking an already-rendered page used to pin
// the layout to its previous width. Reload at 1512, run, then shrink stepwise.
const shrinkPage = await context.newPage()
const shrinkState = newState()
attach(shrinkPage, shrinkState)
await shrinkPage.setViewportSize({ width: 1512, height: 950 })
await shrinkPage.goto(`${WEB}/compare`, { waitUntil: 'networkidle' })
await runAndWait(shrinkPage, shrinkState)
await shrinkPage.waitForTimeout(600)
const shrinkLog = []
for (const width of [1366, 1064, 1040, 966, 390]) {
  await shrinkPage.setViewportSize({ width, height: 900 })
  await shrinkPage.waitForTimeout(700)
  const o = await overflow(shrinkPage)
  shrinkLog.push(`${width}:${o.scrollWidth}/${o.clientWidth}`)
  check(
    `[20b] no horizontal overflow after shrinking to ${width}px`,
    o.scrollWidth <= o.clientWidth + 1,
    `scrollWidth ${o.scrollWidth} vs clientWidth ${o.clientWidth}`,
  )
}
await shrinkPage.screenshot({ path: path.join(SHOTS, 'e2-compare-shrunk-390.png'), fullPage: true })
await shrinkPage.close()
check(
  '[21] the comparison table stays usable at 390px (stacked, nothing hidden)',
  await (async () => {
    const mp = await context.newPage()
    const ms2 = newState()
    attach(mp, ms2)
    await mp.setViewportSize({ width: 390, height: 900 })
    await mp.goto(`${WEB}/compare`, { waitUntil: 'networkidle' })
    await runAndWait(mp, ms2)
    await mp.waitForTimeout(500)
    const info = await mp.evaluate(() => {
      const rows = [...document.querySelectorAll('.cmp-table tbody tr')]
      const first = rows[0]
      const labels = [...first.querySelectorAll('td')].map((td) => td.getAttribute('data-label'))
      const values = [...first.querySelectorAll('[data-metric]')].map((el) => el.innerText.trim())
      return {
        rows: rows.length,
        labels,
        values,
        headerHidden: getComputedStyle(document.querySelector('.cmp-table thead')).position === 'absolute',
      }
    })
    await mp.close()
    return info.rows === 4 && info.values.length >= 6 && info.headerHidden
  })(),
  '4 rows, per-cell labels, no value dropped',
)

/* ================================================== J. console + static */
head('J. Console health and static architecture checks')

// Two pages abort requests on purpose (the total-failure and partial-failure
// tests), so their "Failed to load resource" lines are induced by the test
// itself. They are counted separately and must contain nothing ELSE.
const induced = [...failState.consoleErrors, ...partState.consoleErrors]
const inducedUnexpected = induced.filter((t) => !/Failed to load resource|ERR_FAILED|net::/i.test(t))
const healthyStates = [state, slowState, shrinkState, kbdState]
const consoleErrors = healthyStates.flatMap((s) => s.consoleErrors)
const pageErrors = healthyStates.flatMap((s) => s.pageErrors)
check(
  '[19] no console errors on any normal page',
  consoleErrors.length === 0,
  consoleErrors.slice(0, 3).join(' | '),
)
check(
  '[19c] the deliberately aborted pages produce only the expected network errors',
  inducedUnexpected.length === 0,
  `${induced.length} induced network-failure messages, ${inducedUnexpected.length} unexpected`,
)
check('[19b] no uncaught page errors', pageErrors.length === 0, pageErrors.slice(0, 3).join(' | '))

const pkg = JSON.parse(fs.readFileSync(path.join(ROOT, 'frontend', 'package.json'), 'utf8'))
const runtimeDeps = Object.keys(pkg.dependencies ?? {})
const buildDeps = Object.keys(pkg.devDependencies ?? {})
const allDeps = [...runtimeDeps, ...buildDeps].sort()
const FORBIDDEN_DEPS = [
  'leaflet', 'react-leaflet', 'mapbox-gl', 'maplibre-gl', 'ol', 'openlayers',
  '@turf/turf', 'rbush', 'kdbush', 'flatbush', 'geolib', 'haversine',
  'd3-geo', 'geotiff', 's2-geometry', 'gis',
]
const BASELINE = ['@vitejs/plugin-react', 'react', 'react-dom', 'react-router-dom', 'vite']
check(
  '[23] dependency set unchanged (3 runtime + 2 build = 5) and no spatial/GIS library added',
  JSON.stringify(allDeps) === JSON.stringify(BASELINE) &&
    !allDeps.some((d) => FORBIDDEN_DEPS.includes(d)),
  allDeps.join(', '),
)

const compareFiles = [
  'frontend/src/pages/Compare.jsx',
  'frontend/src/lib/compareEquality.js',
  'frontend/src/components/compare/ComparisonTable.jsx',
  'frontend/src/components/compare/EqualityVerdict.jsx',
  'frontend/src/components/compare/SharedResults.jsx',
  'frontend/src/components/compare/IndexCards.jsx',
  'frontend/src/components/compare/QueryBar.jsx',
]
const SPATIAL = /Math\.(sqrt|hypot|pow|acos|asin|atan2)|haversine|earth_radius|6371|euclidean/i
const spatialHits = compareFiles
  .map((f) => [f, fs.readFileSync(path.join(ROOT, f), 'utf8')])
  .filter(([, src]) => SPATIAL.test(src))
  .map(([f]) => f)
check(
  '[24] no spatial algorithm (distance maths) in the compare code',
  spatialHits.length === 0,
  spatialHits.join(', ') || `${compareFiles.length} files scanned`,
)

const sources = compareFiles.map((f) => [f, fs.readFileSync(path.join(ROOT, f), 'utf8')])
const compareSrc = sources.map(([, src]) => src).join('\n')

// Sorting is allowed in exactly two places, and only ever on a COPY of the id
// list, because it is used to answer "same members?" — never to decide what
// order is displayed. Anything else would be the frontend re-ranking results.
const SET_TEST_FILES = [
  'frontend/src/lib/compareEquality.js',
  'frontend/src/components/compare/SharedResults.jsx',
]
const filesThatSort = sources.filter(([, src]) => /\.sort\(/.test(src)).map(([f]) => f)
const sortLines = sources.flatMap(([, src]) =>
  src.split('\n').filter((line) => /\.sort\(/.test(line)),
)
// A "copy" sort is one applied to a freshly built array: a spread ([...ids])
// or a projection (.map(r => r.id)). Sorting a bare `results` list in place is
// what this check exists to catch. (The naive \.map\([^)]*\) regex fails here
// because the callback itself contains a ')'.)
const sortsACopy = sortLines.every((line) => /\.\.\.|\.map\(/.test(line))

check(
  '[24b] the only sorting in the compare code is the two documented id-set tests, on copies',
  filesThatSort.every((f) => SET_TEST_FILES.includes(f)) && filesThatSort.length === 2 && sortsACopy,
  filesThatSort.length ? `${filesThatSort.join(', ')} — ${sortLines.length} line(s), all sorting a mapped copy` : 'no sorting at all',
)
check(
  '[24c] no backend result list is ever sorted in place or de-duplicated',
  !/results\s*\.sort\(|results\s*=\s*\[?\s*\.\.\.|new Set\((results|byIndex)/.test(compareSrc),
  'result arrays are displayed in backend order',
)

/* ------------------------------------------------------------------ report */
const passed = results.filter((r) => r.ok).length
const failed = results.filter((r) => !r.ok)

fs.mkdirSync(DOCS_QA, { recursive: true })
fs.writeFileSync(
  path.join(DOCS_QA, 'phaseE_e2_compare_result.json'),
  JSON.stringify(
    {
      suite: 'phaseE_e2_compare_validate',
      generatedAt: new Date().toISOString(),
      totals: { checks: results.length, passed, failed: failed.length },
      shrinkSequence: shrinkLog,
      backendGroundTruth: {
        knn: Object.fromEntries(INDEXES.map((k) => [k, {
          count: backendKnn[k].count,
          points_examined: backendKnn[k].points_examined,
          nodes_visited: backendKnn[k].nodes_visited,
          nodes_pruned: backendKnn[k].nodes_pruned,
          pruning_ratio: backendKnn[k].pruning_ratio,
        }])),
      },
      equalityModuleTests: moduleTests,
      results,
    },
    null,
    2,
  ),
)

console.log(`\n${'═'.repeat(66)}`)
console.log(`E2 /compare validation: ${passed} passed, ${failed.length} failed (${results.length} checks)`)
if (failed.length) {
  console.log('\nFAILURES:')
  for (const f of failed) console.log(`  - [${f.section}] ${f.name} — ${f.detail}`)
}
console.log('═'.repeat(66))

await browser.close()
process.exit(failed.length ? 1 : 0)
