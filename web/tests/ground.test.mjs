// The four soil pressures stay apart, every value keeps its page of the report, and each kind of foundation says why.
import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import { after, before, test } from 'node:test'
import { fileURLToPath } from 'node:url'
import { createServer } from 'vite'

const root = fileURLToPath(new URL('../..', import.meta.url))
let vite, layers, row, press, file, made
before(async () => {
  vite = await createServer({ configFile: false, root: fileURLToPath(new URL('..', import.meta.url)), server: { middlewareMode: true, watch: null }, logLevel: 'error', appType: 'custom' })
  const load = (name) => vite.ssrLoadModule(`/src/${name}.ts`)
  ;[layers, row, press, file] = await Promise.all(['layers', 'foundationRow', 'pressures', 'boreFile'].map(load))
  const code = `import json, building_design
b = dict(xs=[4, 5], ys=[4, 4], floors=3, storeyHeight=3, use="home", walls="brick", zone="III", soil="auto", sbc=90, layers=[[12, "sand", 18, None, 32, 18]], water=1)
print(json.dumps({k: building_design.design({**b, **m}) for k, m in dict(report=dict(sbcSource="report", sbcNet="yes"), own={}, layers=dict(sbcSource="layers"), high=dict(sbc=900, sbcSource="report")).items()}))`
  made = JSON.parse(execFileSync('python3', ['-c', code], { cwd: root, maxBuffer: 1e9 }).toString())
})
after(() => vite?.close())

test('four pressures, and only the engineer value or the chosen one is in use', () => {
  const { rows } = press.pressures(made.report.loads)
  assert.deepEqual(rows.map((r) => r.name), ['The soil gives way at', 'Safe for its strength', 'Safe for sinking', 'Advised by the soil engineer'])
  assert.deepEqual(rows.map((r) => r.used), [false, false, false, true])
  assert.ok(Math.abs(rows[0].net / 3 - rows[1].net) <= 1)
  assert.equal(rows[3].net, 90) // typed as net, and never changed
  assert.ok(rows[3].whole > 90)
  const own = press.pressures(made.own.loads).rows
  assert.equal(own.find((r) => r.used).name, 'Typed by you')
  assert.equal(own.at(-1).from, 'Not given')
  assert.equal(press.pressures(made.layers.loads).rows.find((r) => r.used).name, 'Estimate for all the footings')
  assert.match(press.pressures(made.high.loads).note, /more than the .* ask the soil engineer why/)
})

test('a value read from a file keeps its page until it is changed', () => {
  const got = file.readBores(['', 'Borehole,From (m),To (m),Soil description,SPT N\nBH-1,0,3,Medium dense sand,14\nBH-1,3,9,Dense sand,33'].map((t) => ({ name: '', rows: file.csvRows(t) })))
  assert.deepEqual(got[0].pages, [2])
  const o = { ...got[0].bore, file: 'report.pdf, page 2', read: got[0].bore.layers }
  assert.equal(layers.sourceOf(o, 1, 'N-value'), 'report.pdf, page 2')
  const next = layers.layersOf(o.layers); next[0].n = '10'
  const changed = { ...o, layers: layers.layersText(next) }
  assert.match(layers.sourceOf(changed, 1, 'N-value'), /^changed by you/)
  assert.equal(layers.sourceOf(changed, 2, 'N-value'), 'report.pdf, page 2')
  assert.deepEqual(layers.boresOf(layers.boresForm([changed, o]))[1].file, 'report.pdf, page 2')
  assert.equal(layers.sourceOf({ ...o, file: '', read: '' }, 1, 'N-value'), 'typed by you')
})

test('each kind says why it comes first or not', () => {
  const r = (kind, cost, more = {}) => ({ kind, cost, bad: 0, count: 9, touch: 0, soft: 0, settle: 'ok', ...more })
  const rows = [r('single', 1, { bad: 4, touch: 4 }), r('x', 5), r('raft', 9), r('pile', 2, { settle: 'over' })]
  const best = row.bestOf(rows)
  assert.equal(best.kind, 'x')
  assert.match(row.verdict(rows[0], best), /^Not possible as it is: 4 of the footings touch/)
  assert.match(row.verdict(rows[1], best), /costs the least/)
  assert.match(row.verdict(rows[2], best), /₹4 more/)
  assert.match(row.verdict(rows[3], best), /sinks too much/)
  assert.match(row.verdict(r('x', 5, { settle: 'none' }), null), /not known/)
  assert.equal(row.bestOf([rows[0]]), null)
})

test('the comparison tries shared footings only where separate ones do not do', async () => {
  const asked = []
  const got = await row.compareKinds({ now: made.report, chosen: 'auto', settlement: '', cost: () => 1, design: async (k) => { asked.push(k); return made.report } })
  assert.equal(asked[0], 'single')
  assert.ok(asked.includes('raft'))
  assert.ok(got.rows.length >= 1)
})
