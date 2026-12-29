// Kinds of foundation side by side say what the engine found, and borehole layers reach it only as typed.
import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import { after, before, test } from 'node:test'
import { fileURLToPath } from 'node:url'
import { createServer } from 'vite'

const root = fileURLToPath(new URL('../..', import.meta.url))
let vite, row, layers, made
before(async () => {
  vite = await createServer({ configFile: false, root: fileURLToPath(new URL('..', import.meta.url)), server: { middlewareMode: true, watch: null }, logLevel: 'error', appType: 'custom' })
  row = await vite.ssrLoadModule('/src/foundationRow.ts')
  layers = await vite.ssrLoadModule('/src/layers.ts')
  const code = `import json, building_design
b = dict(xs=[2, 3.5, 4], ys=[3, 4.5], floors=5, storeyHeight=3, use="home", walls="brick", zone="IV", soil="soft", sbc=90)
print(json.dumps({k: building_design.design({**b, "foot": k}) for k in ("single", "raft", "pile")}))`
  made = JSON.parse(execFileSync('python3', ['-c', code], { cwd: root, maxBuffer: 1e9 }).toString())
})
after(() => vite?.close())

test('each kind shows its own failures, amounts and limits', () => {
  const single = row.rowOf('single', made.single, 1), raft = row.rowOf('raft', made.raft, 1), pile = row.rowOf('pile', made.pile, 1)
  assert.equal(single.touch, 12)
  assert.equal(single.bad, 12)
  assert.equal(raft.units, '1 slab')
  assert.equal(raft.soft, 1) // 27% over the safe pressure, so it must not look like a pass
  assert.equal(raft.bad, 1)
  assert.match(pile.units, /^56 piles, 1 slab$/)
  assert.equal(pile.bad, 0)
  assert.ok(pile.concrete > raft.concrete) // the piles themselves are counted
  assert.match(pile.limits.join(' '), /only estimated .* not a tested value/)
})

test('layers go to the engine as typed, with gaps left as gaps', () => {
  const text = '3,fill,,,,;6,clay,8,,,18;12,sand,25,,34,'
  assert.equal(layers.layersText(layers.layersOf(text)), text)
  assert.deepEqual(layers.layersInput(text), [[3, 'fill', null, null, null, null], [6, 'clay', 8, null, null, 18], [12, 'sand', 25, null, 34, null]])
  const seen = layers.reviewLayers(layers.layersOf(text))
  assert.deepEqual(seen.problems, [])
  assert.ok(seen.gaps.some((t) => t.startsWith('Layer 2 has no shear strength')))
})

test('layers that make no sense are refused', () => {
  const bad = (text) => layers.reviewLayers(layers.layersOf(text)).problems.length
  assert.equal(bad('6,clay,,,,;4,sand,20,,,'), 1) // ends above the one before
  assert.equal(bad(',clay,,,,'), 1)
  assert.equal(bad('6,sand,900,,,'), 1)
  assert.equal(bad('6,sand,,,60,'), 1)
})

test('more boreholes are kept beside the first, and old buildings still open', () => {
  const old = layers.boresOf({ layers: '5,sand,9,,,', water: '2' })
  assert.equal(old.length, 1)
  assert.equal(old[0].water, '2')
  const form = layers.boresForm([...old, { name: 'BH-2', place: 'tl', date: '2026-01-05', water: '', layers: '6,clay,4,30,,18,0.4' }])
  assert.equal(form.layers, '5,sand,9,,,')
  assert.deepEqual(layers.boresOf(form)[1].name, 'BH-2')
  assert.deepEqual(layers.boresInput(form), [{ name: 'BH-2', place: 'tl', water: null, layers: [[6, 'clay', 4, 30, null, 18, 0.4]] }])
  assert.equal(layers.boresOf({ bores: 'not json' }).length, 1)
})

test('a kind that untested clay could sink too far is no first choice', () => {
  const kind = (k, cost, more) => ({ kind: k, cost, bad: 0, touch: 0, soft: 0, count: 1, settle: 'open', doubt: false, ...more })
  const raft = kind('raft', 100, { doubt: true }), pile = kind('pile', 150, { settle: 'ok' })
  assert.equal(row.bestOf([raft, pile]), pile)
  assert.equal(row.bestOf([pile, raft]), pile)
  assert.equal(row.bestOf([raft]), raft) // nothing else passes, but it says so
  assert.match(row.verdict(raft, raft), /Have the clay tested/)
  assert.match(row.verdict(pile, pile), /costs the least/)
})
