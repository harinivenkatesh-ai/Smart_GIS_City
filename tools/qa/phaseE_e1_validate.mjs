/**
 * Phase E1 validation.
 *
 *   node tools/qa/phaseE_e1_validate.mjs
 *
 * Part 1  Node unit tests — the pure modules are imported directly (the
 *         frontend package is "type": "module"), so no bundler is involved.
 * Part 2  Chart render tests — the real JSX components are bundled with the
 *         esbuild that already ships inside vite (NO new dependency) and
 *         rendered with react-dom/server, then the produced SVG/HTML string is
 *         asserted on. Nothing here touches a browser or the network.
 *
 * Fixtures live HERE, in tools/qa. They are never imported by src/, so they
 * cannot become production data.
 */
import { createRequire } from 'module'
import esbuild from '/home/user/smartcity_gis/frontend/node_modules/esbuild/lib/main.js'

/* The chart bundle is emitted as CJS: react-dom's node server build uses
   require('stream'), which an ESM bundle cannot do. Loading it through
   createRequire keeps everything self-contained without adding a dependency. */
const require = createRequire(import.meta.url)

const FRONTEND = '/home/user/smartcity_gis/frontend'
const SRC = `${FRONTEND}/src`

const PASS = []
const FAIL = []

function check(name, ok, detail = '') {
  ;(ok ? PASS : FAIL).push(name)
  console.log(`  [${ok ? 'PASS' : 'FAIL'}] ${name}${detail ? ' :: ' + detail : ''}`)
}
const note = (t) => console.log(`         ${t}`)

/* ========================================================== PART 1: units == */
console.log('='.repeat(78))
console.log('PART 1 — pure module unit tests (Node, no DOM)')
console.log('='.repeat(78))

/* ---------------------------------------------------- immutableCache ------- */
console.log('\n-- lib/immutableCache.js')
const { createImmutableCache } = await import(`${SRC}/lib/immutableCache.js`)

{
  let calls = 0
  const cache = createImmutableCache(async () => {
    calls += 1
    return { calls }
  })

  const [a, b, c] = await Promise.all([cache.get(), cache.get(), cache.get()])
  check('3 concurrent get() calls produce exactly 1 fetch', calls === 1, `fetcher calls = ${calls}`)
  check('all callers receive the same value', a === b && b === c)

  await cache.get()
  check('a get() after settle does not refetch', calls === 1, `fetcher calls = ${calls}`)
  check('peek() returns the settled value', cache.peek()?.calls === 1)
  check('hasValue() is true after settle', cache.hasValue() === true)

  cache.invalidate()
  check('invalidate() clears the value', cache.hasValue() === false && cache.peek() === undefined)
  await cache.get()
  check('get() after invalidate refetches', calls === 2, `fetcher calls = ${calls}`)
}

{
  // A failure must never be cached, otherwise the user could not retry.
  let calls = 0
  const cache = createImmutableCache(async () => {
    calls += 1
    if (calls === 1) throw new Error('boom')
    return 'recovered'
  })
  let threw = false
  try {
    await cache.get()
  } catch {
    threw = true
  }
  check('a failed fetch propagates', threw)
  check('a failed fetch is not cached', cache.hasValue() === false)
  const value = await cache.get()
  check('retry after failure succeeds', value === 'recovered', `calls = ${calls}`)
  check('the retry hit the network exactly once more', calls === 2)
}

{
  // The property StrictMode actually needs: two mounts share one request.
  let calls = 0
  const cache = createImmutableCache(async () => {
    calls += 1
    await new Promise((r) => setTimeout(r, 10))
    return 'ok'
  })
  const mountA = cache.get()
  const mountB = cache.get() // second StrictMode mount, still in flight
  await Promise.all([mountA, mountB])
  check('two mounts while a request is in flight share it (StrictMode)', calls === 1,
    `fetcher calls = ${calls}`)
}

/* ---------------------------------------------------------- display -------- */
console.log('\n-- lib/display.js')
const display = await import(`${SRC}/lib/display.js`)

check('valueOrNA(null) is N/A', display.valueOrNA(null) === 'N/A')
check('valueOrNA(undefined) is N/A', display.valueOrNA(undefined) === 'N/A')
check('valueOrNA(0) shows 0, not N/A (zero is a real measurement)',
  display.valueOrNA(0) === 0 && display.valueOrNA(0) !== 'N/A', String(display.valueOrNA(0)))
check('valueOrNA(0, formatter) applies the formatter', display.valueOrNA(0, (v) => `${v}%`) === '0%')
check('formatMs rounds and units', display.formatMs(0.32812) === '0.328 ms')
check('formatMs(null) is N/A', display.formatMs(null) === 'N/A')
check('formatCount thousands', display.formatCount(1474) === '1,474')
check('formatCount(null) is N/A', display.formatCount(null) === 'N/A')
check('formatPercent', display.formatPercent(0.4375) === '43.8%')
check('formatPercent(null) is N/A', display.formatPercent(null) === 'N/A')
check('formatShare', display.formatShare(57, 2000) === '57 of 2,000 (2.85%)')
check('formatShare with no total is N/A', display.formatShare(57, 0) === 'N/A')
check('indexColor known key', display.indexColor('quadtree') === '#38bdf8')
check('indexColor unknown key falls back', display.indexColor('nope') === '#7dd3fc')
check('every index has a colour', ['quadtree', 'rtree', 'linear', 'oned']
  .every((k) => display.INDEX_COLORS[k]), JSON.stringify(display.INDEX_COLORS))
check('HONESTY strings exist', ['elapsed', 'counters', 'benchmarkVsSingle', 'naRule',
  'notUniversallyFaster', 'noRanking'].every((k) => typeof display.HONESTY[k] === 'string' && display.HONESTY[k].length > 20))
check('HONESTY contains no benchmark numbers', !/\d+\.\d+\s*(ms|x|×)/.test(JSON.stringify(display.HONESTY)))

/* ---------------------------------------------------------- scales --------- */
console.log('\n-- components/charts/scales.js')
const scales = await import(`${SRC}/components/charts/scales.js`)

const BENCH_SIZES = [100, 500, 1000, 5000, 10000, 20000, 50000, 100000]
{
  const s = scales.logScale(BENCH_SIZES, [0, 500])
  const ys = BENCH_SIZES.map(s)
  check('log scale is finite for every benchmark size', ys.every((v) => Number.isFinite(v)),
    ys.map((v) => v.toFixed(1)).join(', '))
  check('log scale is strictly increasing', ys.every((v, i) => i === 0 || v > ys[i - 1]))
  check('log scale anchors the domain ends',
    Math.abs(ys[0] - 0) < 0.001 && Math.abs(ys[ys.length - 1] - 500) < 0.001,
    `${ys[0].toFixed(2)} .. ${ys[ys.length - 1].toFixed(2)}`)
  check('log scale clamps out-of-domain values', Number.isFinite(s(1e9)) && Number.isFinite(s(1)))
}
{
  const bad = scales.logScale([0, -5, null, undefined, NaN, Infinity], [0, 500])
  check('log scale with no positive input is finite', Number.isFinite(bad(100)), String(bad(100)))
  const mixed = scales.logScale([0, -1, 100, 100000], [0, 500])
  check('log scale ignores non-positive entries when building the domain',
    Number.isFinite(mixed(100)) && Number.isFinite(mixed(100000)))
  check('log scale maps a non-positive x to the axis start, not NaN', mixed(0) === 0)
}
{
  const lin = scales.linearScale([0, 100], [0, 200])
  check('linear scale maps ends', lin(0) === 0 && lin(100) === 200)
  check('linear scale handles a null input', Number.isFinite(lin(null)), String(lin(null)))
  const flat = scales.linearScale([5, 5], [0, 100])
  check('linear scale with a degenerate domain is finite', Number.isFinite(flat(5)), String(flat(5)))
}
check('padDomain separates equal bounds', (() => {
  const d = scales.padDomain([5, 5])
  return d && d[0] < d[1]
})())
check('padDomain(null) is null', scales.padDomain(null) === null)
check('extent ignores non-finite', JSON.stringify(scales.extent([3, NaN, 1, null])) === '[1,3]')
check('extent([]) is null', scales.extent([]) === null)
{
  const t = scales.logTicks(100, 100000)
  check('log ticks are one per decade', JSON.stringify(t) === '[100,1000,10000,100000]', JSON.stringify(t))
  const lt = scales.linearTicks(0, 100, 5)
  check('linear ticks are inside the domain', lt.every((v) => v >= 0 && v <= 100), JSON.stringify(lt))
  check('linear ticks with a degenerate domain do not hang', Array.isArray(scales.linearTicks(5, 5, 5)))
}
check('compactNumber(100000) = 100k', scales.compactNumber(100000) === '100k')
check('compactNumber(1500) = 1.5k', scales.compactNumber(1500) === '1.5k')
check('compactNumber(NaN) is empty string', scales.compactNumber(NaN) === '')

/* --------------------------------------------------------- content --------- */
console.log('\n-- content/algorithms.js')
const content = await import(`${SRC}/content/algorithms.js`)

const REQUIRED_IDS = ['quadtree', 'rtree', 'linear', 'oned', 'range-query', 'knn', 'route-filter']
check('all seven algorithm topics are present',
  REQUIRED_IDS.every((id) => content.ALGORITHM_TOPICS.some((t) => t.id === id)),
  content.ALGORITHM_TOPICS.map((t) => t.id).join(', '))
check('topic ids are unique',
  new Set(content.ALGORITHM_TOPICS.map((t) => t.id)).size === content.ALGORITHM_TOPICS.length)
for (const topic of content.ALGORITHM_TOPICS) {
  const ok =
    typeof topic.oneLine === 'string' &&
    topic.oneLine.length > 20 &&
    Array.isArray(topic.mechanism) &&
    topic.mechanism.length > 0 &&
    Array.isArray(topic.complexity) &&
    topic.complexity.length > 0 &&
    Array.isArray(topic.caveats) &&
    topic.caveats.length > 0 &&
    typeof topic.source === 'string' &&
    topic.source.length > 0
  check(`topic "${topic.id}" is complete (oneLine/mechanism/complexity/caveats/source)`, ok)
}
check('complexity rows separate expected from worst case',
  content.ALGORITHM_TOPICS.every((t) =>
    Array.isArray(t.complexity) && t.complexity.every((r) => r.expected && r.worst)))
check('NON_CLAIMS is rendered from the documented five', content.NON_CLAIMS.length === 5,
  `${content.NON_CLAIMS.length} entries`)
check('every non-claim has a correction',
  content.NON_CLAIMS.every((n) => n.claim && n.correction))
{
  // The forbidden phrasings may appear ONLY inside NON_CLAIMS (where they are
  // quoted as claims we refuse to make) — never in the explanatory prose.
  const prose = content.ALGORITHM_TOPICS.flatMap((t) => [
    t.oneLine,
    ...t.mechanism,
    ...t.caveats,
    ...(Array.isArray(t.complexity)
      ? t.complexity.flatMap((r) => [r.operation, r.expected, r.worst, r.note ?? ''])
      : []),
  ]).join(' \n ')
  const hits = content.FORBIDDEN_PHRASES.filter((p) => prose.toLowerCase().includes(p.toLowerCase()))
  check('no forbidden complexity phrasing appears in the topic prose', hits.length === 0,
    hits.length ? hits.join(' | ') : 'clean')
  const nonClaimsText = content.NON_CLAIMS.map((n) => n.claim).join(' ')
  check('the non-claims block does quote the forbidden claims (so it can refute them)',
    content.FORBIDDEN_PHRASES.some((p) => nonClaimsText.toLowerCase().includes(p.toLowerCase())))
}
check('the R-Tree topic explains MBR overlap',
  content.topicById('rtree').caveats.join(' ').toLowerCase().includes('overlap'))
check('the Quad Tree topic states the depth guarantee',
  content.topicById('quadtree').mechanism.join(' ').includes('max_depth'))
check('the route-filter topic explains both stages',
  /STAGE 1/.test(content.topicById('route-filter').mechanism.join(' ')) &&
  /STAGE 2/.test(content.topicById('route-filter').mechanism.join(' ')))
check('the kNN topic documents the deterministic tie-break',
  content.topicById('knn').mechanism.join(' ').includes('poi_id'))
check('content records its source document', content.SOURCE_DOC.file.includes('COMPLEXITY_ANALYSIS.md'))

/* ================================================= PART 2: chart rendering = */
console.log('\n' + '='.repeat(78))
console.log('PART 2 — chart render tests (SSR via esbuild, no browser, no network)')
console.log('='.repeat(78))

const ENTRY = `
import { renderToStaticMarkup } from 'react-dom/server'
import LineChart from '${SRC}/components/charts/LineChart'
import GroupedBarChart from '${SRC}/components/charts/GroupedBarChart'
export function renderLine(props) { return renderToStaticMarkup(<LineChart {...props} />) }
export function renderGrouped(props) { return renderToStaticMarkup(<GroupedBarChart {...props} />) }
`

const outfile = '/tmp/phaseE_e1_charts_bundle.cjs'
await esbuild.build({
  stdin: { contents: ENTRY, resolveDir: SRC, loader: 'jsx' },
  bundle: true,
  outfile,
  format: 'cjs',
  platform: 'node',
  jsx: 'automatic',
  logLevel: 'error',
  define: { 'process.env.NODE_ENV': '"production"' },
})
note(`bundled chart components -> ${outfile}`)

const { renderLine, renderGrouped } = require(outfile)

const has = (html, needle) => html.includes(needle)
const cleanOf = (html) => !has(html, 'NaN') && !has(html, 'Infinity') && !has(html, 'undefined')

/* ------------------------------------------------- LineChart: valid data --- */
{
  const html = renderLine({
    title: 'kNN mean query time',
    description: 'Mean milliseconds per kNN query against dataset size.',
    series: [
      { key: 'quadtree', label: 'Quad Tree', points: BENCH_SIZES.map((x, i) => ({ x, y: 0.02 * (i + 1) })) },
      { key: 'rtree', label: 'R-Tree', points: BENCH_SIZES.map((x, i) => ({ x, y: 0.03 * (i + 1) })) },
    ],
    xScaleKind: 'log',
    xLabel: 'dataset size (log scale)',
    yLabel: 'mean ms per query',
  })
  check('LineChart renders an <svg>', has(html, '<svg'))
  check('LineChart svg has role="img"', has(html, 'role="img"'))
  check('LineChart has a <title>', has(html, '<title'))
  check('LineChart has a <desc>', has(html, '<desc'))
  check('LineChart svg is labelled by title+desc', /aria-labelledby="[^"]+"/.test(html))
  check('LineChart renders a screen-reader data table', has(html, 'class="sr-only"') && has(html, '<table'))
  check('LineChart renders polylines', (html.match(/<polyline/g) || []).length === 2)
  check('LineChart renders one dot per point', (html.match(/<circle/g) || []).length === BENCH_SIZES.length * 2)
  check('LineChart labels the log axis', has(html, 'log scale'))
  check('LineChart output has no NaN/Infinity/undefined', cleanOf(html))
  check('LineChart legend names every series', has(html, 'Quad Tree') && has(html, 'R-Tree'))
  check('LineChart title text is present', has(html, 'kNN mean query time'))
}

/* -------------------------------------------- LineChart: hostile inputs ---- */
{
  const html = renderLine({
    title: 'hostile',
    description: 'points include nulls, non-finite values and non-positive x',
    series: [
      {
        key: 'linear',
        label: 'Linear Scan',
        points: [
          { x: 0, y: 1 },
          { x: null, y: 2 },
          { x: 100, y: NaN },
          { x: -5, y: 3 },
          { x: 1000, y: Infinity },
          { x: 10000, y: 4 },
          { x: 'oops', y: 5 },
        ],
      },
    ],
    xScaleKind: 'log',
  })
  check('bad points are dropped, not rendered as NaN', cleanOf(html))
  check('the chart still renders with some bad points', has(html, '<svg') && has(html, '<polyline'))
  const coords = (html.match(/points="([^"]+)"/) || ['', ''])[1].trim().split(/\s+/)
  check('on a log axis only the positive, finite points survive', coords.length === 1,
    coords.join(' | '))
  check('nothing is clamped onto the left edge (no x=0 coordinate)',
    coords.every((pair) => Number(pair.split(',')[0]) > 0), coords.join(' | '))

  // The SAME data on a LINEAR axis must keep 0 and the negative x: those are
  // perfectly valid positions there, and dropping them would be data loss.
  const linearHtml = renderLine({
    title: 'hostile linear',
    description: 'same data on a linear axis',
    series: [
      {
        key: 'linear',
        label: 'Linear Scan',
        points: [
          { x: 0, y: 1 },
          { x: null, y: 2 },
          { x: 100, y: NaN },
          { x: -5, y: 3 },
          { x: 1000, y: Infinity },
          { x: 10000, y: 4 },
        ],
      },
    ],
    xScaleKind: 'linear',
  })
  const linearCoords = (linearHtml.match(/points="([^"]+)"/) || ['', ''])[1].trim().split(/\s+/)
  check('on a linear axis zero and negative x are kept', linearCoords.length === 3,
    linearCoords.join(' | '))
  check('linear hostile output is clean', cleanOf(linearHtml))
}

{
  const html = renderLine({
    title: 'empty',
    description: 'no series',
    series: [],
    emptyHint: 'No series have any plottable measurements.',
  })
  check('empty LineChart renders EmptyState, not an empty SVG', !has(html, '<svg'))
  check('empty LineChart shows its hint', has(html, 'No series have any plottable measurements.'))
  check('empty LineChart output is clean', cleanOf(html))
}

{
  const html = renderLine({
    title: 'single point',
    description: 'degenerate domain',
    series: [{ key: 'quadtree', label: 'Quad Tree', points: [{ x: 5, y: 5 }] }],
  })
  check('a single-point series renders without NaN', cleanOf(html) && has(html, '<svg'))
}

/* -------------------------------------------- GroupedBarChart: valid data -- */
{
  const html = renderGrouped({
    title: 'range query by selectivity',
    description: 'Mean ms per range query, grouped by dataset size.',
    groups: [
      { label: 'n=100', values: [
        { key: 'quadtree', label: 'Quad Tree', value: 0.0093 },
        { key: 'rtree', label: 'R-Tree', value: 0.0069 },
        { key: 'linear', label: 'Linear Scan', value: 0.0041 },
      ] },
      { label: 'n=100000', values: [
        { key: 'quadtree', label: 'Quad Tree', value: 12.5 },
        { key: 'rtree', label: 'R-Tree', value: 18.9 },
        { key: 'linear', label: 'Linear Scan', value: 9.3 },
      ] },
    ],
    xLabel: 'dataset size',
    yLabel: 'mean ms per query',
  })
  check('GroupedBarChart renders an <svg>', has(html, '<svg'))
  check('GroupedBarChart has role/title/desc', has(html, 'role="img"') && has(html, '<title') && has(html, '<desc'))
  check('GroupedBarChart renders 6 bars', (html.match(/<rect/g) || []).length === 6)
  check('GroupedBarChart prints each value (legible without colour)', has(html, '12.5') && has(html, '0.0093'))
  check('GroupedBarChart renders a screen-reader table',
    has(html, 'class="sr-only"') && has(html, 'n=100') && has(html, 'n=100000'))
  check('GroupedBarChart legend names every index',
    has(html, 'Quad Tree') && has(html, 'R-Tree') && has(html, 'Linear Scan'))
  check('GroupedBarChart output is clean', cleanOf(html))
}

{
  const html = renderGrouped({ title: 'empty bars', description: 'no groups', groups: [] })
  check('empty GroupedBarChart renders EmptyState', !has(html, '<svg'))
  check('empty GroupedBarChart shows its hint', has(html, 'No grouped measurements are available.'))
}
{
  const html = renderGrouped({
    title: 'flat values',
    description: 'every bar identical — degenerate y domain',
    groups: [{ label: 'a', values: [{ key: 'linear', label: 'Linear', value: 1 }, { key: 'oned', label: '1-D', value: 1 }] }],
  })
  check('all-equal bar values render without NaN', cleanOf(html) && has(html, '<rect'))
}
{
  const html = renderGrouped({
    title: 'nulls',
    description: 'some values missing',
    groups: [{ label: 'a', values: [{ key: 'linear', label: 'Linear', value: null }, { key: 'oned', label: '1-D', value: 2 }] }],
  })
  check('null bar values are dropped without NaN', cleanOf(html))
  check('the remaining bar still renders', (html.match(/<rect/g) || []).length === 1)
}

/* ------------------------------------------------------ a11y id integrity -- */
{
  const html = renderLine({
    title: 'a11y',
    description: 'ids referenced by aria-labelledby must exist',
    series: [{ key: 'quadtree', label: 'Quad Tree', points: [{ x: 1, y: 1 }, { x: 2, y: 2 }] }],
  })
  const labelled = (html.match(/aria-labelledby="([^"]+)"/) || ['', ''])[1].split(/\s+/)
  const idsPresent = labelled.every((id) => html.includes(`id="${id}"`))
  check('aria-labelledby references ids that exist in the markup', labelled.length > 0 && idsPresent,
    labelled.join(', '))
  check('the sr-only table has a caption and scoped headers',
    has(html, '<caption') && has(html, 'scope="col"') && has(html, 'scope="row"'))
}


/* ============================================ PART 3: browser module check = */
console.log('\n' + '='.repeat(78))
console.log('PART 3 — real-browser module check (modules loaded through Vite)')
console.log('='.repeat(78))

/**
 * E1 adds no pages, so there is no route to click yet. The modules are still
 * exercised in a real browser by importing them through the Vite dev server:
 * that proves they run under the actual runtime, not just under Node.
 */
const UI_BASE = process.env.UI_BASE || 'http://localhost:5173'

try {
  const { chromium } = await import('playwright')
  const browser = await chromium.launch()
  const page = await browser.newPage()
  const pageErrors = []
  page.on('pageerror', (e) => pageErrors.push('pageerror: ' + e.message))
  page.on('console', (m) => { if (m.type() === 'error') pageErrors.push(m.text()) })

  await page.goto(UI_BASE, { waitUntil: 'networkidle' })

  const result = await page.evaluate(async () => {
    const out = {}
    const cache = await import('/src/lib/immutableCache.js')
    const display = await import('/src/lib/display.js')
    const scales = await import('/src/components/charts/scales.js')
    const content = await import('/src/content/algorithms.js')

    let calls = 0
    const c = cache.createImmutableCache(async () => { calls += 1; return { v: calls } })
    // Three concurrent consumers (what two StrictMode mounts look like).
    await Promise.all([c.get(), c.get(), c.get()])
    out.calls = calls
    out.peek = c.peek()

    out.na = display.valueOrNA(null)
    out.zero = display.valueOrNA(0)
    out.indexColor = display.indexColor('rtree')

    const logScale = scales.logScale([100, 1000, 10000, 100000], [0, 300])
    out.logPoints = [100, 1000, 10000, 100000].map(logScale)

    out.topics = content.ALGORITHM_TOPICS.length
    out.nonClaims = content.NON_CLAIMS.length
    return out
  })

  check('browser: 3 concurrent consumers cause 1 fetch', result.calls === 1, `calls = ${result.calls}`)
  check('browser: cached value is readable', result.peek?.v === 1)
  check('browser: valueOrNA(null) is N/A', result.na === 'N/A')
  check('browser: valueOrNA(0) is 0, not N/A', result.zero === 0)
  check('browser: index colours resolve', result.indexColor === '#a78bfa')
  check('browser: log scale is finite and monotonic',
    result.logPoints.every(Number.isFinite) &&
    result.logPoints.every((v, i) => i === 0 || v > result.logPoints[i - 1]),
    result.logPoints.map((v) => v.toFixed(1)).join(', '))
  check('browser: content module exposes 7 topics and 5 non-claims',
    result.topics === 7 && result.nonClaims === 5, `${result.topics} topics / ${result.nonClaims} non-claims`)
  check('browser: loading E1 modules raises no page errors', pageErrors.length === 0,
    pageErrors.length ? pageErrors.slice(0, 3).join(' || ') : 'clean')

  await browser.close()
} catch (err) {
  check('browser module check could run (dev server on :5173)', false, String(err?.message ?? err))
}

/* ---------------------------------------------------------------- summary -- */
console.log('\n' + '='.repeat(78))
console.log(`RESULT: ${PASS.length} passed, ${FAIL.length} failed`)
if (FAIL.length) {
  console.log('FAILED CHECKS:')
  for (const f of FAIL) console.log('   - ' + f)
}
console.log('='.repeat(78))

process.exit(FAIL.length ? 1 : 0)
