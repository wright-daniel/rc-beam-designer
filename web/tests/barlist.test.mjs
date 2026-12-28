// The bar cutting list, against sums done by hand.
import assert from 'node:assert/strict'
import { after, before, test } from 'node:test'
import { fileURLToPath } from 'node:url'
import { createServer } from 'vite'

let vite, b
before(async () => {
  vite = await createServer({ configFile: false, root: fileURLToPath(new URL('..', import.meta.url)), server: { middlewareMode: true, watch: null }, logLevel: 'error', appType: 'custom' })
  b = await vite.ssrLoadModule('/src/barList.ts')
})
after(() => vite.close())

const row = (dia, each, length, metres = (each * length) / 1000) => ({ what: 'Bars', shape: 'Straight', dims: '', dia, each, length, metres })
const group = (mark, at, ...rows) => ({ mark, kind: 'beam', at, rows })
const pieces = (patterns) => patterns.reduce((m, p) => { for (const x of p.pieces) m[x.length] = (m[x.length] ?? 0) + p.times * x.count; return m }, {})

test('counts all parts of a floor together, in whole bars', () => {
  const [x] = b.onFloor([group('B1', [[1, ['A', 'B', 'C']], [2, ['A']]], row(12, 2.5, 4000))], 1)
  assert.equal(x.rows[0].count, 8) // 3 x 2.5 = 7.5
  assert.equal(x.rows[0].metres, 32)
  assert.ok(Math.abs(x.rows[0].kg - (32 * 144) / 162.2) < 1e-9)
  assert.equal(b.onFloor([group('B1', [[1, ['A']]], row(12, 4.01, 4000))], 1)[0].rows[0].count, 4)
})

test('cuts long pieces first and fills the bar with short ones', () => {
  const lines = b.everything([group('B1', [[1, ['A']]], row(16, 2, 7000), row(16, 2, 5000), row(16, 3, 4000))])
  const cut = b.cutting(lines, 1, 16)
  assert.deepEqual(cut.map((p) => [p.times, p.left]), [[2, 0], [1, 0]])
  assert.deepEqual(pieces(cut), { 7000: 2, 5000: 2, 4000: 3 })
})

test('makes pieces longer than 12 m from two bars with a lap', () => {
  const lines = b.everything([group('B1', [[1, ['A']]], row(20, 1, 15000))])
  // 12 m + 4 m with a lap of 50 x 20 mm = 15 m
  assert.deepEqual(pieces(b.cutting(lines, 1, 20)), { 12000: 1, 4000: 1 })
})

test('every piece is cut, no bar is over 12 m, and the weight to buy covers it', () => {
  const rows = Array.from({ length: 40 }, (_, k) => row([10, 12, 16][k % 3], 1 + (k * 7) % 11, 700 + ((k * 1370) % 11000)))
  const list = [group('B1', [[1, ['A', 'B']], [2, ['A']]], ...rows, row(8, 50, 900)), group('F1', [[0, ['A']]], row(12, 0, null, 110))]
  const { sizes, patterns } = b.toBuy(list)
  for (const p of patterns) assert.equal(p.pieces.reduce((t, x) => t + x.length * x.count, 0) + p.left, 12000)
  for (const level of [1, 2]) for (const dia of [10, 12, 16]) {
    const want = {}
    for (const x of b.onFloor(list, level)) for (const r of x.rows) if (r.dia === dia) want[r.length] = (want[r.length] ?? 0) + r.count
    assert.deepEqual(pieces(patterns.filter((p) => p.level === level && p.dia === dia)), want)
  }
  assert.equal(patterns.filter((p) => p.level === 0).reduce((t, p) => t + p.times, 0), 10) // 110 m / (12 - 0.6)
  for (const s of sizes) assert.ok(s.buy >= s.kg - 1e-9)
  assert.equal(sizes.find((s) => s.dia === 8).bars, null)
})
