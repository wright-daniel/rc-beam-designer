// Keeping versions of a building, and what is said about two of them.
import assert from 'node:assert/strict'
import { after, before, test } from 'node:test'
import { fileURLToPath } from 'node:url'
import { createServer } from 'vite'

let vite, v
before(async () => {
  vite = await createServer({ configFile: false, root: fileURLToPath(new URL('..', import.meta.url)), server: { middlewareMode: true, watch: null }, logLevel: 'error', appType: 'custom' })
  v = await vite.ssrLoadModule('/src/versions.ts')
})
after(() => vite.close())

const part = (kind, id, size, state = 'ok', storey) => ({ kind, id, size, state, storey })
const facts = (cost, bad = 0, area = 100) => ({ cost, bad, area, parts: 10 })

test('a version survives being saved as text, and rubbish is dropped', () => {
  const one = { name: 'Version 1', note: 'small', at: '2026-12-24T10:00:00Z', form: { floors: '3' }, from: '', steps: ['Added a floor'] }
  assert.deepEqual(v.readHistory(JSON.stringify({ from: 'Version 1', list: [one] })), { from: 'Version 1', list: [one] })
  assert.deepEqual(v.readHistory(undefined), { from: '', list: [] })
  assert.deepEqual(v.readHistory('{"list":5}'), { from: '', list: [] })
  const odd = v.readHistory(JSON.stringify({ list: [null, 3, { name: 'x' }, { ...one, form: { floors: '2', bad: 7 }, steps: 'no' }] }))
  assert.deepEqual(odd.list, [{ ...one, form: { floors: '2' }, steps: [] }])
})

test('prices and the typed description do not make another version', () => {
  const form = { floors: '3', xs: '4,4' }
  assert.ok(v.sameDesign(form, { ...form, text: 'a house', overhead: '12', quotes: '[]', wind: '' }))
  assert.ok(!v.sameDesign(form, { ...form, wind: '50' }))
  assert.deepEqual(v.designOnly({ ...form, text: 'x', city: 'Pune' }), form)
})

test('names are free ones', () => {
  assert.equal(v.nextName([]), 'Version 1')
  assert.equal(v.nextName([{ name: 'Version 2' }]), 'Version 3')
})

test('parts that change alike are named together, and unchanged ones are not named', () => {
  const a = { parts: [part('column', 'A1', '230 × 230 mm'), part('column', 'B1', '230 × 230 mm'), part('beam', 'A1-B1', '230 × 300 mm'), part('slab', 'A1-B2', '125 mm', 'ok', 1)] }
  const b = { parts: [part('column', 'A1', '300 × 300 mm'), part('column', 'B1', '300 × 300 mm'), part('beam', 'A1-B1', '230 × 300 mm', 'fail')] }
  assert.deepEqual(v.partChanges(a, b), [
    { kind: 'slab', name: 'Slabs', ids: ['A1-B2'], now: '125 mm', then: 'none' },
    { kind: 'beam', name: 'Beams', ids: ['A1-B1'], now: '230 × 300 mm', then: '230 × 300 mm, does not pass' },
    { kind: 'column', name: 'Columns', ids: ['A1', 'B1'], now: '230 × 230 mm', then: '300 × 300 mm' },
  ])
})

test('the cheaper building is never preferred while it fails', () => {
  assert.match(v.verdict(facts(1000000), facts(900000), ['One', 'Two']), /^Two costs about ₹1,00,000 less, and every part passes/)
  assert.match(v.verdict(facts(1000000), facts(900000, 2), ['One', 'Two']), /^One is the safe choice: all its parts pass, and 2 do not in Two\. One costs about ₹1,00,000 more, but the cheaper one is not finished/)
  assert.match(v.verdict(facts(900000), facts(1000000, 1), ['One', 'Two']), /^One is the safe choice: .* 1 does not in Two\. One costs about ₹1,00,000 less/)
  assert.match(v.verdict(facts(1000000, 1), facts(900000, 2), ['One', 'Two']), /^Neither is ready: 1 part needs attention in One and 2 in Two/)
  assert.match(v.verdict(facts(1000000), facts(1000100, 0, 150), ['One', 'Two']), /^Both cost about the same, .* cost per m²/)
})
