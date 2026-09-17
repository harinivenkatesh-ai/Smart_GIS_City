/**
 * Final application validation (Phase E3–E5 completion).
 *
 *   node tools/qa/final_application_validate.mjs
 *   (backend on :8000, Vite dev server on :5173)
 *
 * Drives the REAL running application: every route is loaded, navigation is
 * exercised by clicking the nav (client-side, not a reload), the Compare page
 * is run in both modes, the benchmark page's numbers are compared against the
 * live /api/benchmark/summary payload, and the static architecture rules are
 * re-checked. Required checks are labelled [1]..[22].
 */
import { chromium } from 'playwright'
import { execFileSync } from 'node:child_process'
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const HERE = path.dirname(fileURLToPath(import.meta.url))
const ROOT = path.resolve(HERE, '..', '..')
const SHOTS = path.join(ROOT, 'docs', 'qa')
const WEB = 'http://localhost:5173'
const API = 'http://localhost:8000'

const results = []
let section = ''
const head = (name) => {
  section = name
  console.log(`\n── ${name} ${'─'.repeat(Math.max(0, 62 - name.length))}`)
}
function check(name, ok, detail = '') {
  results.push({ section, name, ok: Boolean(ok), detail })
  console.log(`  ${ok ? 'PASS' : 'FAIL'}  ${name}${detail ? `  — ${detail}` : ''}`)
}
const sleep = (ms) => new Promise((r) => setTimeout(r, ms))

/** Documented API surface. Anything outside this list is a contract change. */
const KNOWN_API = [
  '/api/health', '/api/dataset', '/api/categories', '/api/pois',
  '/api/structure/quadtree', '/api/structure/rtree',
  '/api/search/nearest', '/api/search/range', '/api/search/point', '/api/search/route',
  '/api/query/trace', '/api/benchmark/summary', '/api/poi',
]

/** Marker text that proves each route actually rendered its own content. */
const ROUTES = [
  { path: '/', label: 'Overview', marker: /Smart City GIS/i, id: 1 },
  { path: '/explorer', label: 'GIS Explorer', marker: /Explorer|Quad Tree|R-Tree|Query/i, id: 2 },
  { path: '/compare', label: 'Compare', marker: /one query, four indexes/i, id: 3 },
  { path: '/benchmarks', label: 'Benchmarks', marker: /measured, not estimated/i, id: 4 },
  { path: '/algorithms', label: 'Algorithms', marker: /Algorithms & complexity/i, id: 5 },
  { path: '/about', label: 'About', marker: /About this project/i, id: 6 },
]

const browser = await chromium.launch()
const context = await browser.newContext({ viewport: { width: 1440, height: 950 } })

/* record every request / error for the whole run */
const net = { requests: [], consoleErrors: [], pageErrors: [] }
function attach(page) {
  page.on('request', (req) => net.requests.push({ url: req.url(), method: req.method() }))
  page.on('console', (m) => m.type() === 'error' && net.consoleErrors.push(`${page.url()} :: ${m.text()}`))
  page.on('pageerror', (e) => net.pageErrors.push(`${page.url()} :: ${String(e)}`))
}

const overflowOf = (page) =>
  page.evaluate(() => ({
    sw: document.documentElement.scrollWidth,
    cw: document.documentElement.clientWidth,
  }))

/* ================================================== A. every route loads */
head('A. Routes load (desktop 1440)')

const pageText = {}
for (const route of ROUTES) {
  const page = await context.newPage()
  attach(page)
  await page.goto(`${WEB}${route.path}`, { waitUntil: 'networkidle' })
  await page.waitForTimeout(route.path === '/explorer' ? 2500 : 900)
  const body = await page.locator('body').innerText()
  pageText[route.path] = body
  const o = await overflowOf(page)
  check(
    `[${route.id}] ${route.label} (${route.path}) loads and renders its own content`,
    route.marker.test(body) && body.length > 400 && o.sw <= o.cw + 1,
    `${body.length} chars, overflow ${o.sw - o.cw}px`,
  )
  await page.screenshot({ path: path.join(SHOTS, `final-${route.path.replace(/\//g, '') || 'overview'}-1440.png`), fullPage: true })
  await page.close()
}

/* ==================================================== B. navigation works */
head('B. Navigation')

const navPage = await context.newPage()
attach(navPage)
await navPage.goto(`${WEB}/`, { waitUntil: 'networkidle' })
let navOk = true
let navDetail = []
for (const route of ROUTES.slice(1)) {
  await navPage.getByRole('link', { name: route.label, exact: true }).click()
  await navPage.waitForTimeout(route.path === '/explorer' ? 2500 : 700)
  const url = navPage.url()
  const active = await navPage.evaluate(
    (label) =>
      [...document.querySelectorAll('.app-nav__link')].some(
        (a) => a.classList.contains('is-active') && a.textContent.trim() === label,
      ),
    route.label,
  )
  const body = await navPage.locator('body').innerText()
  const ok = url.endsWith(route.path) && route.marker.test(body) && active
  if (!ok) {
    navOk = false
    navDetail.push(`${route.label}: url=${url} active=${active}`)
  }
}
check(
  '[7] client-side navigation reaches every route and marks it active',
  navOk,
  navDetail.length ? navDetail.join(' | ') : '6 routes, active link highlighted on each',
)

const navRequests = net.requests.filter((r) => r.url.includes('/api/structure/'))
check(
  '[7b] navigating away and back does not refetch tree structures on non-Explorer routes',
  navRequests.every((r) => navPage.url().includes('/explorer')) || navRequests.length === 0,
  `${navRequests.length} structure request(s) total`,
)
await navPage.close()

/* ============================================== C. Compare still works */
head('C. Compare — kNN and range')

const cmpPage = await context.newPage()
attach(cmpPage)
await cmpPage.goto(`${WEB}/compare`, { waitUntil: 'networkidle' })
const before = net.requests.length
await cmpPage.getByRole('button', { name: /Run on all four indexes/ }).click()
await cmpPage.waitForTimeout(2500)
const knnPosts = net.requests.slice(before).filter((r) => r.url.includes('/api/search/nearest') && r.method === 'POST')
const knnVerdict = await cmpPage.locator('.cmp-verdict').innerText()
const knnMarks = await cmpPage.evaluate(() =>
  [...document.querySelectorAll('.cmp-confirm__mark')].map((el) => el.getAttribute('data-mark')),
)
check('[8] Compare canonical kNN works (4 requests, IDENTICAL verdict)',
  knnPosts.length === 4 && /IDENTICAL/.test(knnVerdict) && !/DIFFERENT/.test(knnVerdict),
  `${knnPosts.length} requests; ${(knnVerdict.split('\n').find((l) => /IDENTICAL|DIFFERENT/.test(l)) ?? '').trim()}`)
check('[10] equality confirmation marks all four indexes as sequence-identical',
  knnMarks.length === 4 && knnMarks.every((m) => m === '='),
  knnMarks.join(' '))

await cmpPage.selectOption('#cmp-mode', 'range')
const beforeRange = net.requests.length
await cmpPage.getByRole('button', { name: /Run on all four indexes/ }).click()
await cmpPage.waitForTimeout(2500)
const rangePosts = net.requests.slice(beforeRange).filter((r) => r.url.includes('/api/search/range') && r.method === 'POST')
const rangeVerdict = await cmpPage.locator('.cmp-verdict').innerText()
const rangeMarks = await cmpPage.evaluate(() =>
  [...document.querySelectorAll('.cmp-confirm__mark')].map((el) => el.getAttribute('data-mark')),
)
check('[9] Compare range mode works (4 range requests, verdict rendered)',
  rangePosts.length === 4 && /IDENTICAL|DIFFERENT|INCOMPLETE/.test(rangeVerdict),
  `${rangePosts.length} requests; ${(rangeVerdict.split('\n').find((l) => /IDENTICAL|DIFFERENT|INCOMPLETE/.test(l)) ?? '').trim()}`)
check('[10b] range marks are order-honest (no "=" for a different order)',
  rangeMarks.length === 4 && rangeMarks[0] === '=' && rangeMarks.includes('≈'),
  rangeMarks.join(' '))
await cmpPage.screenshot({ path: path.join(SHOTS, 'final-compare-range.png'), fullPage: true })
await cmpPage.close()

/* ================================================= D. Benchmarks from API */
head('D. Benchmarks — data provenance')

const benchPage = await context.newPage()
attach(benchPage)
await benchPage.goto(`${WEB}/benchmarks`, { waitUntil: 'networkidle' })
await benchPage.waitForTimeout(1500)

const summary = await (await fetch(`${API}/api/benchmark/summary`)).json()
const benchText = await benchPage.locator('body').innerText()
const largestRow = summary.knn.uniform[summary.knn.uniform.length - 1]
const knnValue = Number(largestRow.quadtree_ms).toFixed(4)
const rangeRow = summary.range.uniform['0.05'].find((r) => r.n === largestRow.n)
const rangeSpeedup = Number(rangeRow.rtree_speedup).toFixed(2)

check('[11] benchmark figures on the page match the live API payload',
  benchText.includes(knnValue) &&
    benchText.includes(rangeSpeedup) &&
    benchText.includes(String(summary.method.trials)) &&
    benchText.includes(String(summary.method.queries_per_size)),
  `quadtree kNN ${knnValue} ms @n=${largestRow.n}, rtree ${rangeSpeedup}× @5% selectivity, ${summary.method.trials} trials × ${summary.method.queries_per_size} queries`)

const benchmarkCalls = net.requests.filter((r) => r.url.includes('/api/benchmark'))
const benchmarkWrites = benchmarkCalls.filter((r) => r.method !== 'GET')
check('[12] no benchmark generation: only GET /api/benchmark/summary, never a POST',
  benchmarkWrites.length === 0 &&
    benchmarkCalls.length > 0 &&
    benchmarkCalls.every((r) => r.url.endsWith('/api/benchmark/summary')),
  `${benchmarkCalls.length} call(s), ${benchmarkWrites.length} non-GET`)

check('[12b] the page states the results are precomputed and not single-query timings',
  /never re-runs|precomputed|not comparable/i.test(benchText) &&
    /not comparable with the single-query elapsed/i.test(benchText),
  'methodology + benchmark-vs-single-query distinction present')

check('[12c] the charts carry an accessible data table',
  (await benchPage.locator('table').count()) >= 3,
  `${await benchPage.locator('table').count()} tables (chart data tables + measurement tables)`)

const benchOverflow = await overflowOf(benchPage)
check('[16b] benchmarks page has no horizontal overflow', benchOverflow.sw <= benchOverflow.cw + 1,
  `${benchOverflow.sw} vs ${benchOverflow.cw}`)
await benchPage.screenshot({ path: path.join(SHOTS, 'final-benchmarks-1440.png'), fullPage: true })
await benchPage.close()

/* ================================================ E. Algorithms content */
head('E. Algorithms content')

const algText = pageText['/algorithms'] ?? ''
const FORBIDDEN = ['always O(log n)', 'O(log n) always', 'is O(log n).', 'always beats a linear scan', 'as fast as PostGIS', 'exact great-circle']
// The "what we do not claim" section QUOTES each forbidden claim in order to
// refute it, so the phrase is expected there. It must appear NOWHERE else.
const algPage = await context.newPage()
attach(algPage)
await algPage.goto(`${WEB}/algorithms`, { waitUntil: 'networkidle' })
const algParts = await algPage.evaluate(() => ({
  all: document.body.innerText,
  claims: document.querySelector('.alg-claims')?.innerText ?? '',
}))
await algPage.close()
const algOutsideClaims = algParts.all.replace(algParts.claims, '')
const forbiddenHits = FORBIDDEN.filter((p) => algOutsideClaims.toLowerCase().includes(p.toLowerCase()))
check('[13] algorithms page explains all seven documented topics',
  ['Linear Scan', '1-D Baseline', 'Quad Tree', 'R-Tree', 'Range', 'kNN', 'Route'].every((t) =>
    new RegExp(t, 'i').test(algText),
  ),
  'linear / 1-D / quadtree / rtree / range / kNN / route present')

check('[13b] the R-Tree height-vs-work nuance is stated explicitly',
  /height is logarithmic; the number of visited nodes is not/i.test(algText) ||
    /logarithmic height does not guarantee logarithmic query work/i.test(algText),
  'MBR-overlap caveat present')

check('[13c] no forbidden complexity claim is asserted (only quoted-then-refuted)',
  forbiddenHits.length === 0 &&
    !/R-Tree is (the )?best/i.test(algOutsideClaims) &&
    /is O\(log n\)\./i.test(algParts.claims) &&
    /as fast as PostGIS/i.test(algParts.claims) &&
    /exact great-circle/i.test(algParts.claims),
  forbiddenHits.length ? `outside the non-claims section: ${forbiddenHits.join(', ')}` : 'all 6 phrases appear only as refuted claims')

check('[13d] the "what we do not claim" section is rendered',
  /does not claim/i.test(algText),
  'non-claims section present')

/* ==================================================== F. About / dataset */
head('F. About — provenance and limitations')

const dataset = await (await fetch(`${API}/api/dataset`)).json()
const aboutText = pageText['/about'] ?? ''
const us = (v) => Number(v).toLocaleString('en-US')
check('[14] about page shows live dataset counts and provenance',
  aboutText.includes(us(dataset.total)) &&
    aboutText.includes(us(dataset.curated)) &&
    aboutText.includes(us(dataset.generated)) &&
    /curated/i.test(aboutText) && /generated|synthetic/i.test(aboutText),
  `total ${dataset.total}, curated ${dataset.curated}, generated ${dataset.generated}`)

check('[14b] about page states the dataset is not exhaustive and distances are planar',
  /not an exhaustive/i.test(aboutText) && /planar/i.test(aboutText) && /field-verified/i.test(aboutText),
  'limitations stated')

// Same rule as on /compare: a sentence that raises a claim only to refuse it
// is not a claim.
const NEGATED = /\bno\b|\bnot\b|\bnever\b|instead of|rather than|refus|without|cannot|neither/i
const winnerSentences = (aboutText.match(/[^.!?\n]+/g) ?? []).filter((s) =>
  /best index|universally (superior|best)|the fastest|outperforms/i.test(s),
)
const winnerClaims = winnerSentences.filter((s) => !NEGATED.test(s))
check('[14c] about page makes no universal-winner claim',
  winnerClaims.length === 0,
  winnerClaims.length ? winnerClaims.join(' | ') : `${winnerSentences.length} sentence(s), all refusals`)

/* ================================================ G. mobile / responsive */
head('G. Mobile 390px and overflow')

const mobilePage = await context.newPage()
attach(mobilePage)
await mobilePage.setViewportSize({ width: 390, height: 844 })
let mobileOk = true
const mobileDetail = []
for (const route of ROUTES) {
  await mobilePage.goto(`${WEB}${route.path}`, { waitUntil: 'networkidle' })
  await mobilePage.waitForTimeout(route.path === '/explorer' ? 2500 : 800)
  const o = await overflowOf(mobilePage)
  const body = await mobilePage.locator('body').innerText()
  if (o.sw > o.cw + 1 || !route.marker.test(body)) {
    mobileOk = false
    mobileDetail.push(`${route.path}: overflow ${o.sw - o.cw}px`)
  }
  await mobilePage.screenshot({ path: path.join(SHOTS, `final-${route.path.replace(/\//g, '') || 'overview'}-390.png`), fullPage: true })
}
check('[17] every route renders and fits at 390px', mobileOk,
  mobileDetail.length ? mobileDetail.join(' | ') : '6 routes clean at 390px')

for (const width of [966, 1366]) {
  await mobilePage.setViewportSize({ width, height: 900 })
  await mobilePage.goto(`${WEB}/benchmarks`, { waitUntil: 'networkidle' })
  await mobilePage.waitForTimeout(1200)
  const o = await overflowOf(mobilePage)
  check(`[16c] benchmarks page fits at ${width}px`, o.sw <= o.cw + 1, `${o.sw} vs ${o.cw}`)
}
await mobilePage.close()

/* ===================================================== H. console health */
head('H. Console health')

check('[15] no console errors across the whole run', net.consoleErrors.length === 0,
  net.consoleErrors.slice(0, 3).join(' | '))
check('[15b] no uncaught page errors', net.pageErrors.length === 0,
  net.pageErrors.slice(0, 3).join(' | '))

/* ============================================= I. static + API contract */
head('I. Architecture and API contract')

const pkg = JSON.parse(fs.readFileSync(path.join(ROOT, 'frontend', 'package.json'), 'utf8'))
const deps = [...Object.keys(pkg.dependencies ?? {}), ...Object.keys(pkg.devDependencies ?? {})].sort()
const BASELINE = ['@vitejs/plugin-react', 'react', 'react-dom', 'react-router-dom', 'vite']
const FORBIDDEN_DEPS = ['leaflet', 'react-leaflet', 'mapbox-gl', 'maplibre-gl', 'ol', '@turf/turf', 'rbush', 'kdbush', 'flatbush', 'geolib', 'haversine', 'd3-geo']
check('[20] dependencies unchanged (5) and no spatial/GIS library added',
  JSON.stringify(deps) === JSON.stringify(BASELINE) && !deps.some((d) => FORBIDDEN_DEPS.includes(d)),
  deps.join(', '))

let scanOutput = ''
try {
  scanOutput = execFileSync('python3', [path.join(HERE, 'dsa_integrity_scan.py')], { cwd: ROOT, encoding: 'utf8' })
} catch (err) {
  scanOutput = String(err.stdout ?? '') + String(err.stderr ?? '')
}
check('[21] DSA integrity scan passes (no spatial algorithm in the frontend)',
  /DSA INTEGRITY: PASS/.test(scanOutput),
  (scanOutput.trim().split('\n').pop() ?? '').trim())

const apiPaths = [
  ...new Set(
    net.requests
      .map((r) => new URL(r.url).pathname)
      .filter((p) => p.startsWith('/api/')),
  ),
]
const unknownApi = apiPaths.filter((p) => !KNOWN_API.some((k) => p === k || p.startsWith(`${k}/`)))
check('[22] every API call the app makes is part of the documented contract',
  unknownApi.length === 0,
  unknownApi.length ? unknownApi.join(', ') : `${apiPaths.length} distinct endpoints, all documented`)

/* ==================================================== J. production build */
head('J. Production build')

let buildOutput = ''
let buildOk = true
try {
  buildOutput = execFileSync('npm', ['run', 'build'], { cwd: path.join(ROOT, 'frontend'), encoding: 'utf8' })
} catch (err) {
  buildOk = false
  buildOutput = String(err.stdout ?? '') + String(err.stderr ?? '')
}
fs.writeFileSync(path.join(SHOTS, 'final_build.log'), buildOutput)
check('[19] production build succeeds', buildOk && /built in/.test(buildOutput),
  (buildOutput.trim().split('\n').filter((l) => /built in|dist\//.test(l)).slice(0, 2).join(' · ') || 'build failed'))

/* --------------------------------------------------------------- report */
const passed = results.filter((r) => r.ok).length
const failed = results.filter((r) => !r.ok)
fs.writeFileSync(
  path.join(SHOTS, 'final_application_result.json'),
  JSON.stringify({ suite: 'final_application_validate', generatedAt: new Date().toISOString(), totals: { checks: results.length, passed, failed: failed.length }, results }, null, 2),
)

console.log(`\n${'═'.repeat(66)}`)
console.log(`FINAL APPLICATION VALIDATION: ${passed} passed, ${failed.length} failed (${results.length} checks)`)
if (failed.length) {
  console.log('\nFAILURES:')
  for (const f of failed) console.log(`  - [${f.section}] ${f.name} — ${f.detail}`)
}
console.log('═'.repeat(66))

await browser.close()
process.exit(failed.length ? 1 : 0)
