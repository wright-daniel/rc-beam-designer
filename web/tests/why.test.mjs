// Why a beam or column has its size: only what a design of the whole building really showed.
import assert from 'node:assert/strict'
import { after, before, test } from 'node:test'
import { fileURLToPath } from 'node:url'
import { createServer } from 'vite'

let vite, why
before(async () => {
  vite = await createServer({ configFile: false, root: fileURLToPath(new URL('..', import.meta.url)), server: { middlewareMode: true, watch: null }, logLevel: 'error', appType: 'custom' })
  why = await vite.ssrLoadModule('/src/why.ts')
})
after(() => vite?.close())

const part = (kind, id, more = {}) => ({ kind, id, state: 'ok', use: 0.5, reason: 'All checks satisfied.', fails: [], mine: false, ...more })
const design = (parts, concrete = 10, kg = 800) => ({ parts, loads: { quantities: { kinds: [{ kind: 'column', concrete, steel: [{ dia: 16, kg }] }] } } })
const JOINT = { name: 'Joint with the beams', provided: 612, required: 679, unit: 'kN' }
const SQUASH = { name: 'Squash stress', provided: 11.1, required: 10, unit: 'N/mm²' }

test('smaller sizes keep the shape and stop at the least size', () => {
  assert.deepEqual(why.smaller('column', [400, 400]), [[350, 350], [300, 300]])
  assert.deepEqual(why.smaller('column', [300, 300]), [])
  assert.deepEqual(why.smaller('column', [350, 750]), []) // 300 × 700 is thinner than 0.45
  assert.deepEqual(why.smaller('beam', [230, 350]), [[230, 300], [230, 250]])
})

test('a smaller size that fails says what it has and what it needs', () => {
  const now = design([part('column', 'A2'), part('footing', 'A2/f')])
  const got = why.judge(now, design([part('column', 'A2', { state: 'fail', fails: [JOINT, SQUASH] }), part('footing', 'A2/f', { state: 'check' })]), 'column', 'A2', [350, 350], 9000)
  assert.equal(got.passes, false)
  assert.match(got.text, /has 612 kN, needs 679 kN/)
  assert.match(got.text, /11\.1 N\/mm², the limit is 10/)
  assert.match(got.text, /also makes footing A2 fail/)
  assert.match(why.answer([got], true), /smallest of this shape/)
})

test('a size that only harms another part does not count as passing', () => {
  const now = design([part('beam', 'A1-B1'), part('column', 'A1')])
  const got = why.judge(now, design([part('beam', 'A1-B1'), part('column', 'A1', { state: 'fail' })]), 'beam', 'A1-B1', [230, 500], -4000)
  assert.equal(got.passes, false)
  assert.match(got.text, /passes itself, but makes column A1/)
})

test('a part that failed before is not blamed on the smaller size', () => {
  const bad = part('slab', 'A1', { state: 'fail' })
  assert.equal(why.judge(design([part('beam', 'b'), bad]), design([part('beam', 'b'), bad]), 'beam', 'b', [230, 500], 0).passes, true)
})

test('a smaller size that passes is admitted, with what it really saves', () => {
  const now = design([part('beam', 'b')])
  const dear = why.judge(now, design([part('beam', 'b')], 9.5, 900), 'beam', 'b', [230, 500], 3000)
  assert.match(dear.text, /₹3,000 more, with 0\.5 m³ less concrete and 100 kg more steel/)
  assert.match(why.answer([dear], true), /saves nothing/)
  const cheap = why.judge(now, design([part('beam', 'b')], 9.5, 800), 'beam', 'b', [230, 450], -4000)
  assert.match(why.answer([dear, cheap], true), /^230 × 450 mm would pass/)
})

test('nothing smaller, and nothing tried yet', () => {
  assert.match(why.answer([], true), /no smaller size/)
  assert.equal(why.answer([], false), '')
})

test('what the size rests on is read from the design', () => {
  const loads = { earthquake: { zone: 'IV' }, beams: [{ id: 'b', span: 4.5, levels: [{ level: 1, dead: 80, live: 20 }, { level: 2, dead: 60, live: 10 }] }],
    columns: [{ id: 'A1', b: 350, D: 350, storeys: [{ level: 1, dead: 200, live: 50 }, { level: 2, dead: 90, live: 20 }] }] }
  const said = why.facts(loads, part('column', 'A1')).join(' ')
  assert.match(said, /2 floors: 250 kN at the bottom/)
  assert.match(said, /does not start below 350/)
  assert.doesNotMatch(why.facts(loads, part('column', 'A1', { mine: true })).join(' '), /does not start below/)
  assert.match(why.facts(loads, part('beam', 'b')).join(' '), /4\.5\d* m and carries up to 100 kN/)
})
