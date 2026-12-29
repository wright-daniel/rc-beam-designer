// The three aims for savings, and the one status of a building.
import assert from 'node:assert/strict'
import { after, before, test } from 'node:test'
import { fileURLToPath } from 'node:url'
import { createServer } from 'vite'

let vite, savings, stage
before(async () => {
  vite = await createServer({ configFile: false, root: fileURLToPath(new URL('..', import.meta.url)), server: { middlewareMode: true, watch: null }, logLevel: 'error', appType: 'custom' })
  savings = await vite.ssrLoadModule('/src/savings.ts')
  stage = await vite.ssrLoadModule('/src/stage.ts')
})
after(() => vite?.close())

const amounts = (concrete, kg) => ({ kinds: [{ concrete, steel: [{ dia: 10, kg }] }] })
const ease = (column, footing) => ({ column, beam: 2, tie: 1, footing, bar: 5, crowded: 0 })
const plan = (name, mine, concrete, kg, e) => ({ set: { name }, mine, quantities: amounts(concrete, kg), ease: e })
const now = { quantities: amounts(100, 8000), ease: ease(3, 8), total: 1e6 }

test('each aim picks its own best, also from what another search found', () => {
  const cheap = plan('cheap', 9e5, 102, 7000, ease(3, 8)), lean = plan('lean', 9.2e5, 90, 7100, ease(4, 9)), easy = plan('easy', 1.02e6, 104, 8100, ease(1, 3)), dear = plan('dear', 1.2e6, 130, 9000, ease(1, 1))
  const all = [lean, easy, dear, cheap, { ...cheap }]
  const names = (aim) => savings.bestFor(aim, all, now).map((p) => p.set.name)
  assert.deepEqual(names('cost'), ['cheap', 'lean'])
  assert.deepEqual(names('material'), ['lean']) // the cheap one takes more concrete
  assert.deepEqual(names('build'), ['easy']) // the easiest of all costs 20% more
  assert.equal(savings.gain('cost', cheap, now), 'Saves 10%')
  assert.equal(savings.gain('build', easy, now), '12 different things to make instead of 19')
})

function building(more = {}, loads = {}) {
  return { parts: [{ kind: 'beam', id: 'A', state: 'ok' }], todo: [], ...more, loads: { ground: { source: 'report' }, whole: [], tall: [3], stairs: [], settle: { state: 'ok' }, ...loads } }
}
const of = (d, asks = { missing: false, wind: true }) => stage.statusOf(d, asks)

test('the status is never better than the design', () => {
  assert.equal(of(null, { missing: true, wind: true }).key, 'incomplete')
  assert.equal(of(null).key, 'checking')
  assert.equal(of(building()).key, 'checked')
  assert.match(of(building()).says, /engineer still has to review/)
  assert.equal(of(building(), { missing: false, wind: false }).key, 'review')
  for (const loads of [{ ground: { source: 'assumed' } }, { ground: { source: 'own' } }, { settle: { state: 'none' } }, { settle: { state: 'open', doubt: { mm: 90 } } }, { tall: [3, 3] }, { whole: [{ name: 'Twisting', state: 'look', text: '' }] }]) assert.equal(of(building({}, loads)).key, 'review', JSON.stringify(loads))
  assert.equal(of(building({ parts: [{ kind: 'footing', state: 'check', estimate: 'A load test' }] })).key, 'review')
  assert.equal(of(building({ parts: [{ kind: 'beam', state: 'fail' }] }, { ground: { source: 'assumed' } })).key, 'correct')
  assert.equal(of(building({}, { whole: [{ name: 'No soft floor', state: 'bad', text: '' }] })).key, 'correct')
  assert.equal(of(building({}, { settle: { state: 'over', text: '' } })).key, 'correct')
})

test('the app never says that an engineer approved it', () => {
  assert.doesNotMatch([of(building()), of(null)].map((s) => `${s.name} ${s.says}`).join(), /verified|approved|safe to build/i)
})
