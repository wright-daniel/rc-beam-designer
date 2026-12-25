// The moving building bends as calculated, and a load is followed to the soil without losing any.
import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import { after, before, test } from 'node:test'
import { fileURLToPath } from 'node:url'
import { createServer } from 'vite'

const root = fileURLToPath(new URL('../..', import.meta.url))
let vite, bend, path, status, d
before(async () => {
  vite = await createServer({ configFile: false, root: fileURLToPath(new URL('..', import.meta.url)), server: { middlewareMode: true, watch: null }, logLevel: 'error', appType: 'custom' })
  bend = await vite.ssrLoadModule('/src/bend.ts')
  path = await vite.ssrLoadModule('/src/loadPath.ts')
  status = await vite.ssrLoadModule('/src/status.ts')
  const code = `import json, building_design
b = dict(xs=[4, 3.5, 4], ys=[4, 4.5], off=[[2, 1, 2]], floors=3, storeyHeight=3, use="home", walls="brick", zone="IV", soil="medium", sbc=150, splits=[[0, 1, 1, "x", 0.5]], balconies=[["x", 0, 2, 2, 1.2]])
print(json.dumps(building_design.design(b)))`
  d = JSON.parse(execFileSync('python3', ['-c', code], { cwd: root, maxBuffer: 1e9 }).toString())
})
after(() => vite?.close())
const near = (a, b, by = 1e-6) => assert.ok(Math.abs(a - b) <= by, `${a} is not ${b}`)
const tops = [0, 3, 6, 9]

test('columns stand still at the foot and go along with every floor', () => {
  for (const way of ['x', 'y']) {
    const p = d.loads.frame.sway.directions[way].picture
    const move = bend.bender(p, tops, 1.5)
    const X = [0, 4, 7.5, 11.5], Y = [0, 4, 8.5]
    for (const c of d.loads.columns) {
      const [x, y] = [X[c.at[0]], Y[c.at[1]]], of = { kind: 'column', id: c.id }
      assert.deepEqual(move(of, x, -1.5, y), [0, 0, 0])
      for (const s of c.storeys) {
        const [a, b] = [move(of, x, tops[s.level], y), move({ kind: 'floor' }, x, tops[s.level], y)]
        near(a[0], b[0]); near(a[2], b[2])
      }
    }
  }
})
test('a beam meets its columns and leaves them at their turn', () => {
  const p = { floors: [[0.01, 0, 0]], joints: { A: { x: [[1, 0.01, 0.002]] }, B: { x: [[1, 0.01, 0.002]] } }, at: [[0, 0]], scale: 1 }
  const move = bend.bender(p, [0, 3], 1), of = { kind: 'beam', along: 'x', from: 'A', to: 'B', level: 1, start: 0, end: 4 }
  near(move(of, 0, 3, 0)[1], 0); near(move(of, 4, 3, 0)[1], 0)
  near(move(of, 0.001, 3, 0)[1] / 0.001, -0.002, 1e-5) // clockwise: down on the right of the joint
  near(move(of, 0, 3, 0)[0], 0.01)
})
test('a footing on soft soil turns and sinks with its column', () => {
  const p = { floors: [[0.01, 0, 0]], joints: { A: { x: [[1, 0.01, 0.002]] }, B: { x: [[1, 0.01, 0.002]] } }, at: [[0, 0]], scale: 1, feet: { A: { x: [0.004, 0.003] }, B: { x: [-0.004, 0.003] } } }
  const move = bend.bender(p, [0, 3], 1, new Map([['A', [0, 0]], ['B', [4, 0]]]))
  assert.deepEqual(move({ kind: 'fixed' }, 0, -1, 0).map((v) => v + 0), [0, 0.004, 0])
  near(move({ kind: 'fixed' }, 1, -1, 0)[1], 0.001) // down on the right as it turns clockwise
  near(move({ kind: 'column', id: 'A' }, 0, -1, 0)[1], 0.004); near(move({ kind: 'column', id: 'A' }, 0, -0.999, 0)[0] / 0.001, 0.003, 1e-4)
  const beam = { kind: 'beam', along: 'x', from: 'A', to: 'B', level: 1, start: 0, end: 4 }
  near(move(beam, 0, 3, 0)[1], 0.004); near(move(beam, 4, 3, 0)[1], -0.004)
  near(move({ kind: 'floor' }, 4, 3, 0)[1], -0.004, 1e-5)
})
test('the picture is enlarged by a round number', () => { assert.equal(bend.enlarge(0.01, 9), 50); assert.equal(bend.enlarge(5, 9), 1) })
test('it swings from side to side, and stops when paused', () => {
  const m = new bend.Motion()
  m.set({ playing: true, speed: 1 })
  m.step(0.25); near(m.at, 1)
  m.step(0.5); near(m.at, -1)
  m.set({ playing: false }); m.step(0.1); near(m.at, -1)
  m.put(0.5); m.set({ playing: true, back: true }); m.step(1 / 12); near(m.at, 0)
})
test('each load reaches the soil', () => {
  const parts = status.partsOf(d.parts)
  for (const [kind, list] of [['slab', d.loads.slabs], ['beam', d.loads.beams], ['column', d.loads.columns]]) for (const one of list) for (const level of [1, 2, 3]) {
    const r = path.route(d.loads, parts, { kind, id: one.id }, level)
    assert.ok(r, `${kind} ${one.id}`)
    assert.ok(r.stops.some((s) => s.stage === 'footing'))
    assert.ok(!r.open.some((t) => /could be followed|No beam/.test(t)), r.open.join())
    assert.ok(r.open.some((t) => /soil report/.test(t))) // nobody has tested this soil
    for (const s of r.stops.filter((s) => s.stage === 'slab' || s.stage === 'beam')) near(s.gives.reduce((t, g) => t + g.load, 0), s.load, 0.02 * s.load + 0.5)
  }
})
test('a slab hands on its whole weight', () => {
  const s = d.loads.slabs.find((x) => x.id === 'A1-B2') ?? d.loads.slabs[0]
  const r = path.route(d.loads, status.partsOf(d.parts), { kind: 'slab', id: s.id }, 1)
  near(r.stops[0].load, (s.floor.dead + s.floor.live) * s.lx * s.ly, 0.02 * r.stops[0].load)
})
test('while a part is still being checked its way is not complete', () => {
  const r = path.route(d.loads, new Map(), { kind: 'column', id: d.loads.columns[0].id }, 1)
  assert.ok(r.open.some((t) => /still being checked/.test(t)))
})
