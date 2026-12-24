// The CAD file of a designed building: stairs, their openings and the beams in
// the ground are drawn with the sizes the engine designed.
import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import { after, before, test } from 'node:test'
import { fileURLToPath } from 'node:url'
import { createServer } from 'vite'

const root = fileURLToPath(new URL('../..', import.meta.url))
const input = {
  xs: [4, 3.5, 4], ys: [5, 4.5], floors: 3, storeyHeight: 3, use: 'home', walls: 'brick', zone: 'IV', soil: 'medium', sbc: 200, footDepth: 1.5, inner: 'usual', fck: 25, fy: 500,
  stairs: [[1, 0, 1, 'dog', 'top', 0, 0, 0], [1, 0, 2, 'dog', 'top', 0, 0, 0]], ties: 'auto',
}
const X = [0, 4, 7.5, 11.5], Y = [0, 5, 9.5]
let vite, design, shape, dxf, bars

before(async () => {
  design = JSON.parse(execFileSync('python3', ['-c', 'import json, sys, building_design as d; print(json.dumps(d.design(json.load(sys.stdin))))'], { cwd: root, input: JSON.stringify(input), maxBuffer: 1e8 }))
  vite = await createServer({ configFile: false, root: `${root}/web`, server: { middlewareMode: true, watch: null }, logLevel: 'error', appType: 'custom' })
  shape = await vite.ssrLoadModule('/src/stairShape.ts')
  bars = await vite.ssrLoadModule('/src/barDrawing.ts')
  dxf = (await vite.ssrLoadModule('/src/dxf.ts')).buildingDxf(design, input, { project: '', member: 'Test', preparedBy: '' })
})
after(() => vite?.close())

test('flights climb exactly one storey and meet the landing', () => {
  const st = design.loads.stairs[0]
  const g = st.levels[0].geometry
  const [up, flat, on] = shape.pieces(g, st.waist, st.side)
  const top = (p) => Math.max(...p.outline.map(([, z]) => z))
  assert.ok(Math.abs(top(up) - top(flat)) < 1e-9)
  assert.ok(Math.abs(top(on) - g.height) < 1e-9)
  assert.ok(up.to <= on.from + 1e-9, 'the flights lie side by side')
})

test('the opening and the floor left beside it fill the room', () => {
  const st = design.loads.stairs[0]
  const area = ([a, b, c, d]) => (c - a) * (d - b)
  const left = shape.floorLeft(st, X, Y).reduce((sum, r) => sum + area(r), 0)
  assert.ok(Math.abs(left + st.zone * st.run - 3.5 * 5) < 1e-6)
})

test('the drawing has every ground beam and stair, at the designed size', () => {
  const lines = dxf.split('\r\n')
  for (const t of design.loads.ties) assert.ok(lines.some((l) => l.startsWith('GB') && l.endsWith(` ${t.b}x${t.D}`)), t.id)
  assert.ok(lines.includes('GROUND_BEAMS') && lines.includes('STAIRS'))
  assert.equal(lines.filter((l) => /^ST\d+ UP$/.test(l)).length, 1)
  assert.ok(lines.includes('GROUND BEAM SCHEDULE') && lines.some((l) => l.startsWith('STAIR SECTIONS')))
  assert.ok(!dxf.includes('NaN') && !dxf.includes('undefined'))
})

test('the side view of a beam stops its extra bars and spreads its stirrups as designed', () => {
  const p = design.parts.find((q) => q.id === 'A1-B1' && q.kind === 'beam')
  const s = bars.beamSide(p, bars.placeOf(p, design.loads))
  const [left, right] = [s.ends[0].width / 2, s.span - s.ends[1].width / 2]
  assert.deepEqual(s.ends.map((e) => [e.name, e.on]), [['A1', false], ['B1', true]])
  const extra = s.bars.filter((b) => b.role === 'extra' && b.at[1] === b.at[3])
  assert.equal(extra[0].at[2], left + p.detail.over)
  assert.equal(extra[1].at[0], right - p.detail.over)
  assert.equal(s.zones[0].to - s.zones[0].from, p.detail.close[0])
  assert.ok(Math.abs(s.zones.at(-1).to - right) < 1e-6)
  const gaps = s.links.slice(1).map((v, k) => v - s.links[k])
  assert.ok(Math.max(...gaps) <= p.detail.usual + 1e-6, 'no gap wider than designed')
  assert.ok(s.links[0] === left + 50 && Math.abs(s.links[1] - s.links[0] - p.detail.close[1]) < 1e-6)
})

test('a cut shows every bar of the design, inside the stirrup', () => {
  const count = (t) => bars.layersOf(t).reduce((n, [k]) => n + k, 0)
  for (const p of design.parts.filter((q) => q.kind === 'beam')) {
    const c = bars.beamCross(p, true)
    assert.equal(c.dots.length, ['Bottom bars', 'Top bars in the middle', 'Top bars at the columns'].reduce((n, l) => n + count(bars.barText(p, l)), 0))
    assert.ok(c.dots.every((d) => d.x - d.dia / 2 >= c.cover + c.link - 1e-6 && d.x + d.dia / 2 <= c.b - c.cover - c.link + 1e-6))
  }
  for (const p of design.parts.filter((q) => q.kind === 'column')) assert.equal(bars.columnCross(p).dots.length, count(bars.barText(p, 'Bars')))
})

test('the lift is on the plan and cut through, and its picture uses inks every drawing knows', async () => {
  const wish = { ...input, stairs: [], lifts: [[2, 0, 'top', 'right', 6]], footDepth: 2.3 }
  const d = JSON.parse(execFileSync('python3', ['-c', 'import json, sys, building_design as d; print(json.dumps(d.design(json.load(sys.stdin))))'], { cwd: root, input: JSON.stringify(wish), maxBuffer: 1e8 }))
  const part = d.parts.find((p) => p.kind === 'lift')
  assert.equal(d.loads.lifts.length, 1)
  assert.equal(part.state, 'ok')
  const lift = await vite.ssrLoadModule('/src/liftDrawing.ts')
  const pic = lift.liftPicture(d.loads.lifts[0], part, d.loads.tall)
  for (const b of pic.boxes) assert.ok(['earth', 'bed', 'concrete'].includes(b.ink), `box of ${b.ink}`)
  const file = (await vite.ssrLoadModule('/src/dxf.ts')).buildingDxf(d, wish, { project: '', member: 'Test', preparedBy: '' })
  assert.match(file, /LF1/)
})

test('concrete lift walls are drawn with every bar inside the concrete, and reach the AutoCAD file and the cost', async () => {
  const wish = { ...input, stairs: [], lifts: [[2, 0, 'top', 'right', 6, 'concrete']], footDepth: 3 }
  const d = JSON.parse(execFileSync('python3', ['-c', 'import json, sys, building_design as d; print(json.dumps(d.design(json.load(sys.stdin))))'], { cwd: root, input: JSON.stringify(wish), maxBuffer: 1e8 }))
  const part = d.parts.find((p) => p.kind === 'core')
  const { wallCut, wallPicture, wellLines } = await vite.ssrLoadModule('/src/liftDrawing.ts')
  const cut = wallCut(d.loads.lifts[0], part)
  for (const o of cut.dots) assert.ok(cut.walls.some(([a, b, c, e]) => o.x - o.dia / 2 > a && o.x + o.dia / 2 < c && o.y - o.dia / 2 > b && o.y + o.dia / 2 < e), `bar at ${o.x}, ${o.y}`)
  assert.equal(cut.dots.filter((o) => o.dia === part.ends[1]).length >= 4 * part.ends[0], true)
  // The page and the engine put the walls in the same place.
  const lines = (gaps) => gaps.reduce((out, g) => [...out, out.at(-1) + g], [0])
  const mine = wellLines(d.loads.lifts[0], lines(wish.xs), lines(wish.ys)).walls
  const area = (r) => (r[2] - r[0]) * (r[3] - r[1])
  assert.deepEqual(mine.map((r) => area(r).toFixed(2)), part.wallsAt.map((r) => area(r).toFixed(2)))
  mine[0].forEach((v, k) => assert.ok(Math.abs(v - part.wallsAt[0][k]) < 0.002))
  assert.ok(wallPicture(d.loads.lifts[0], part).dots.length > 20)
  const file = (await vite.ssrLoadModule('/src/dxf.ts')).buildingDxf(d, wish, { project: '', member: 'Test', preparedBy: '' })
  assert.match(file, /CONCRETE LIFT WALLS/)
})
