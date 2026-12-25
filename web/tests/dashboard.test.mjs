// What the Building page tells a home owner, a student and an engineer: always from the design, never better than it is.
import assert from 'node:assert/strict'
import { after, before, test } from 'node:test'
import { fileURLToPath } from 'node:url'
import { createServer } from 'vite'

let vite, dash
before(async () => {
  vite = await createServer({ configFile: false, root: fileURLToPath(new URL('..', import.meta.url)), server: { middlewareMode: true, watch: null }, logLevel: 'error', appType: 'custom' })
  dash = await vite.ssrLoadModule('/src/dashboard.ts')
})
after(() => vite?.close())

const LEVELS = ['home', 'student', 'engineer'], TABS = ['design', 'explore', 'improve', 'review']
const part = (kind, id, more = {}) => ({ kind, id, state: 'ok', use: 0.5, reason: '', ...more })
function known({ parts = [], source = 'assumed', whole = [], warnings = [], missing = [], drift = 0.002 } = {}) {
  const way = (base) => ({ base, share: base / 1000 })
  const loads = {
    slab: 125, slabMine: false, warnings, ground: { sbc: 100, source }, total: { dead: 900, live: 100, area: 100 }, earthquake: { zone: 'III' },
    slabs: [{ floor: { dead: 4, live: 2 }, roof: { dead: 5, live: 1.5 } }],
    columns: [{ id: 'A1', at: [0, 0], storeys: [{}], footing: { dead: 100, live: 20 } }, { id: 'B1', at: [1, 0], storeys: [{}, {}], footing: { dead: 300, live: 60 } }],
    beams: [{ id: 'A1-B1', from: [0, 0], to: [1, 0] }], whole,
    frame: { sway: { limit: 0.004, drift, wind: { basic: 50 }, directions: { x: way(40), y: way(60) } } },
    quantities: { kinds: [{ kind: 'slab', concrete: 10, steel: [{ dia: 10, kg: 800 }] }] },
  }
  const design = { loads, parts: [part('slab', 's1'), part('footing', 'A1/f', { columns: ['A1'], rect: [0, 0, 1, 1] }), part('footing', 'B1/f', { columns: ['B1'], rect: [0, 0, 2, 1.5] }), ...parts] }
  return { form: { use: 'home', fck: '25', fy: '500', zone: 'III', footDepth: '1.5', wind: '' }, loads, design, cost: { total: 1720000, low: 1410000, high: 1940000, missing } }
}
const find = (rows, name) => rows.find((r) => r.name === name)

test('buildings kept before open in the view that is nearest', () => {
  assert.deepEqual(['guided', 'pro', undefined, 'student', 'engineer', 'home'].map(dash.levelOf), ['home', 'engineer', 'home', 'student', 'engineer', 'home'])
})

test('every view and step has words, also before the first design', () => {
  for (const k of [known(), { ...known(), design: null, cost: null }, { ...known(), loads: null, design: null, cost: null }]) for (const l of LEVELS) {
    dash.facts(l, k)
    for (const t of TABS) {
      const p = dash.panel(l, t, k)
      assert.ok(p.title && p.lead, `${l} ${t}`)
      assert.doesNotMatch(JSON.stringify(p) + JSON.stringify(dash.facts(l, k)), /NaN|undefined|Infinity/)
    }
  }
})

test('while it is checked, nothing is called strong', () => {
  for (const l of LEVELS) assert.ok(dash.facts(l, { ...known(), design: null, cost: null }).every((r) => r.tone !== 'ok'))
})

test('a part that fails is told in every view', () => {
  const k = known({ parts: [part('beam', 'A1-B1', { state: 'fail', reason: 'Too shallow.' })] })
  assert.equal(find(dash.facts('home', k), 'Strong enough?').value, '1 thing to fix')
  assert.equal(find(dash.facts('engineer', k), 'Parts passing').value, '3 of 4')
  assert.match(dash.panel('student', 'improve', k).lead, /1 beam.*A1-B1: Too shallow/)
  for (const l of LEVELS) assert.match(dash.panel(l, 'improve', k).title, /^1 part needs a change/)
  assert.equal(find(dash.panel('home', 'review', k).rows, 'Every part strong enough').tone, 'bad')
})

test('a foundation that still has to be tested is not called strong', () => {
  const k = known({ parts: [part('footing', 'C1/f', { state: 'check', estimate: true, columns: ['C1'] })] })
  assert.equal(find(dash.facts('home', k), 'Strong enough?').tone, 'look')
  assert.equal(find(dash.facts('engineer', k), 'Parts passing').value, '3 of 4')
  assert.match(dash.panel('home', 'improve', k).lead, /estimate/)
})

test('only a soil report counts as a tested ground, and the signature is always needed', () => {
  for (const source of ['assumed', 'own', 'layers']) assert.equal(find(dash.facts('home', known({ source })), 'The ground').value, 'Not tested yet')
  const k = known({ source: 'report' })
  assert.equal(find(dash.facts('home', k), 'The ground').value, 'Tested')
  assert.match(dash.panel('home', 'review', k).lead, /^Not yet/)
  assert.equal(find(dash.panel('home', 'review', k).rows, 'Engineer’s signature').value, 'Needed')
})

test('missing prices are said, not hidden in a total', () => {
  for (const [l, name] of [['home', 'Likely cost'], ['student', 'Cost of the frame'], ['engineer', 'Cost']]) assert.match(find(dash.facts(l, known({ missing: ['steel'] })), name).note, /Too low/)
})

test('the student follows the heaviest column to its own footing', () => {
  const { rows } = dash.panel('student', 'explore', known())
  assert.equal(find(rows, '3. Column B1').value, '360 kN')
  assert.equal(find(rows, '4. Footing').value, '2 × 1.5 m')
  assert.equal(find(rows, '2. Beams').value, '1 meet here')
})

test('the engineer sees the worse direction and a drift over its limit in red', () => {
  const rows = dash.facts('engineer', known({ drift: 0.005 }))
  assert.equal(find(rows, 'Base shear').value, '60 kN')
  assert.deepEqual([find(rows, 'Largest drift').value, find(rows, 'Largest drift').tone], ['1/200', 'bad'])
})

test('checks that are not met come first, and all of them', () => {
  const w = (name, state) => ({ name, state, text: 't', clause: 'c', do: '' })
  const { rows, lead } = dash.panel('engineer', 'review', known({ whole: [w('a', 'ok'), w('b', 'look'), w('c', 'bad'), w('d', 'look'), w('e', 'look'), w('f', 'bad')], warnings: ['x'] }))
  assert.deepEqual(rows.slice(0, 5).map((r) => r.name), ['c', 'f', 'b', 'd', 'e'])
  assert.match(lead, /5 of 6/)
  assert.ok(find(rows, 'Things to look out for'))
})
