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
let vite, design, shape, dxf

before(async () => {
  design = JSON.parse(execFileSync('python3', ['-c', 'import json, sys, building_design as d; print(json.dumps(d.design(json.load(sys.stdin))))'], { cwd: root, input: JSON.stringify(input), maxBuffer: 1e8 }))
  vite = await createServer({ configFile: false, root: `${root}/web`, server: { middlewareMode: true, watch: null }, logLevel: 'error', appType: 'custom' })
  shape = await vite.ssrLoadModule('/src/stairShape.ts')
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
