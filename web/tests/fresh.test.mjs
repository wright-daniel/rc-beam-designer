// A new plan never inherits the foundation of the building before it, and a lift pit never fails every layout.
import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import { after, before, test } from 'node:test'
import { fileURLToPath } from 'node:url'
import { createServer } from 'vite'

const root = fileURLToPath(new URL('../..', import.meta.url))
let vite, fresh
before(async () => {
  vite = await createServer({ configFile: false, root: fileURLToPath(new URL('..', import.meta.url)), server: { middlewareMode: true, watch: null }, logLevel: 'error', appType: 'custom' })
  fresh = await vite.ssrLoadModule('/src/fresh.ts')
})
after(() => vite?.close())

const design = async (b) => JSON.parse(execFileSync('python3', ['-c', 'import json, sys, building_design; print(json.dumps(building_design.design(json.load(sys.stdin))))'], { cwd: root, input: JSON.stringify(b), maxBuffer: 1e9 }).toString())
const HOUSE = { xs: [4, 3.5, 4], ys: [4, 4.5], floors: 2, storeyHeight: 3, use: 'home', walls: 'brick', inner: 'usual', zone: 'III', soil: 'auto', soilKind: 'unknown', sbc: null, footDepth: 1.5, fck: 25, fy: 500, foot: 'auto', lifts: [] }
const LIFT = [0, 0, 'left', 0, 6]
const BLOCK = { ...HOUSE, xs: Array(5).fill(4), ys: Array(3).fill(5), floors: 6 }

test('piles, a raft or an estimate left from the last building are not carried over', async () => {
  for (const foot of ['pile', 'aim', 'raft', 'single']) {
    const got = await fresh.freshFoundation({ ...HOUSE, foot, lifts: [LIFT] }, design)
    assert.equal(got.set.foot, 'auto')
    assert.equal(fresh.standsOn(got.design), 'Separate footings')
    assert.deepEqual(fresh.failing(got.design), [])
    assert.ok(got.set.footDepth > 1.5) // under the lift pit
    assert.equal(fresh.pitDepth(got.design), 0)
  }
})

test('concrete lift walls give way to brick, so that no raft is needed', async () => {
  const got = await fresh.freshFoundation({ ...HOUSE, lifts: [[...LIFT, 'concrete']] }, design)
  assert.deepEqual(got.set.lifts, [LIFT])
  assert.equal(got.design.loads.raft, null)
  assert.deepEqual(fresh.failing(got.design), [])
})

test('piles come only when footings and a raft both fail, and the page says why', async () => {
  const got = await fresh.freshFoundation(BLOCK, design)
  assert.equal(got.set.foot, 'pile')
  assert.deepEqual(fresh.failing(got.design), [])
  assert.match(fresh.whyPiles(got.design), /soil that carries 100 kN\/m². That value is only assumed/)
  const firm = await fresh.freshFoundation({ ...BLOCK, foot: 'pile', sbc: 250 }, design)
  assert.equal(firm.set.foot, 'auto')
  assert.equal(fresh.whyPiles(firm.design), '')
})

test('rock never gets piles, and a pile load from a report stays', async () => {
  assert.equal((await fresh.freshFoundation({ ...BLOCK, soilKind: 'rock', sbc: 60 }, design)).set.foot, 'auto')
  const own = await fresh.freshFoundation({ ...HOUSE, foot: 'pile', pileDia: 400, pileLength: 10, pileSafe: 300 }, design)
  assert.equal(own.set.foot, undefined)
  assert.equal(fresh.standsOn(own.design), 'Piles')
})

test('a failure is named with its reason, and an estimate is not a failure', async () => {
  const pit = await design({ ...HOUSE, lifts: [LIFT] })
  assert.match(fresh.whyFails(pit), /^1 lift\. The lift pit and the footing/)
  const aim = await design({ ...HOUSE, foot: 'aim' })
  assert.equal(fresh.whyFails(aim), '')
  assert.ok(aim.parts.some((p) => p.estimate))
})
