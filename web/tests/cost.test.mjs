// The construction cost, against sums done by hand.
import assert from 'node:assert/strict'
import { after, before, test } from 'node:test'
import { fileURLToPath } from 'node:url'
import { createServer } from 'vite'

let vite, c
before(async () => {
  vite = await createServer({ configFile: false, root: fileURLToPath(new URL('..', import.meta.url)), server: { middlewareMode: true, watch: null }, logLevel: 'error', appType: 'custom' })
  // The real file changes every month, so the sums use a fixed one.
  const { default: monthly } = await vite.ssrLoadModule('/src/monthly.json')
  Object.assign(monthly.steel, { date: '2026-11-30', price: 66.02, before: { date: '2026-10-31', price: 66.65 } })
  c = await vite.ssrLoadModule('/src/cost.ts')
})
after(() => vite.close())

const TODAY = '2026-12-24'
const Q = { fck: 25, fy: 500, missing: 0, rates: {}, earth: { dug: 100, back: 80, left: 20 },
  kinds: [{ kind: 'slab', concrete: 10, form: 80, steel: [{ dia: 8, kg: 600 }] }, { kind: 'footing', concrete: 5, form: 12, steel: [{ dia: 12, kg: 200 }] }] }
const PLAIN = { rateSpill: '0', rateLaps: '0', overhead: '0', tax: '0', contingency: '0', delivery: '0' }
const quote = (key, price, date, more = {}) => ({ key, price, date, place: 'Bhubaneswar', ...more })
const close = (a, b, by = 0.5) => assert.ok(Math.abs(a - b) <= by, `${a} is not ${b}`)

test('each kind of work costs what its materials, labour and machines add up to', () => {
  const e = c.estimate(Q, PLAIN, TODAY)
  const of = Object.fromEntries(e.items.map((i) => [i.id, i]))
  close(of.high.cost, 10 * (5286 + 29.5 + 0.17 * 841 + 2.9 * 582 + 528))
  close(of.low.cost, 5 * (5286 + 29.5 + 0.17 * 841 + 2.9 * 582 + 278))
  close(of.steel.cost, 800 * (66.02 + 1.2 + 0.01 * 816 + 0.01 * 582))
  close(of['form-slab'].cost, 80 * (149.1 + 0.2222 * 877 + 0.4444 * 582))
  close(of.dig.cost, 100 * (174.6 + 0.7 + 0.01 * 582))
  close(e.total, e.items.reduce((a, i) => a + i.cost, 0))
  close(e.total, e.material + e.labour + e.equipment)
})

test('the government rate comes back when its own prices are used', () => {
  // CPWD 5.33.2.1: 6,931 rupees of material, labour and machines for 1 m3 of M25 above the ground.
  const gov = { cement: 257.8, sand: 1450 / 1.6, agg20: 1425 / 1.5, agg10: 1400 / 1.5, mason: 857, helper: (2 * 736 + 0.9 * 816) / 2.9 }
  const quotes = Object.entries(gov).map(([k, v]) => quote(k, v, TODAY))
  const e = c.estimate(Q, { ...PLAIN, mix: 'site', quotes: JSON.stringify(quotes) }, TODAY)
  close(e.items.find((i) => i.id === 'high').rate, 6931.08, 5)
})

test('waste, overheads, tax and the sum kept aside are each added once', () => {
  const plain = c.estimate(Q, PLAIN, TODAY)
  const e = c.estimate(Q, { ...PLAIN, rateLaps: '10', overhead: '15', tax: '18', contingency: '5', delivery: '1000' }, TODAY)
  const bare = plain.total + 80 * (66.02 + 1.2) // 10% more of 800 kg, material only
  close(e.total, (bare + 1000) * 1.15 * 1.18 * 1.05, 1)
  close(e.waste, 80 * 67.22)
})

test('a builder’s own rate replaces the work and gets no overheads', () => {
  const e = c.estimate(Q, { ...PLAIN, rateSteel: '100', overhead: '15' }, TODAY)
  const steel = e.items.find((i) => i.id === 'steel')
  close(steel.cost, 80000)
  assert.ok(steel.allIn && !e.shopping.some((s) => s.key === 'steel'))
  close(e.total, (e.total - e.allIn - e.overhead) * 1.15 + 80000)
})

test('recent own prices win, the middle one is used, and old or other-place prices do not count', () => {
  const at = (list, form = {}) => c.priceOf('steel', { quotes: JSON.stringify(list), ...form }, TODAY)
  assert.deepEqual(at([]).range, [66.02, 56, 66.02])
  const three = at([quote('steel', 70, '2026-12-01'), quote('steel', 62, '2026-12-05'), quote('steel', 65, '2026-12-10')])
  assert.deepEqual([three.status, three.range], ['yours', [65, 62, 70]])
  assert.equal(at([quote('steel', 90, '2025-01-01')]).status, 'official')
  assert.equal(at([quote('steel', 90, '2026-12-01', { place: 'Delhi' })]).range[0], 66.02)
  const away = c.priceOf('sand', { city: c.ELSEWHERE, town: 'Rourkela' }, TODAY)
  assert.match(away.note, /not Rourkela/)
})

test('a rate that is only in the government book is marked, and old lists go out of date', () => {
  const labour = c.priceOf('mason', { city: 'Mumbai' }, TODAY)
  assert.deepEqual([labour.status, labour.date], ['government', '2023-09-14'])
  assert.equal(c.priceOf('steel', {}, '2028-01-01').status, 'old')
  const none = c.estimate({ ...Q, fck: 40 }, { city: 'Mumbai' }, TODAY)
  assert.deepEqual(none.missing, ['rmc40'])
})

test('the newest price that can be compared is used, and the others are shown with their dates', () => {
  const steel = c.priceOf('steel', { city: 'Bhubaneswar' }, TODAY)
  assert.deepEqual([steel.status, steel.date], ['official', '2026-11-30'])
  assert.deepEqual(steel.others.map((o) => [o.price, o.date]), [[60, '2026-08-12'], [65, '2026-01-27']])
  // A price before GST, or of cement of an unknown kind, never changes the price used.
  const cement = c.priceOf('cement', { city: 'Kolkata' }, TODAY)
  assert.deepEqual([cement.range[0], cement.others[0].price], [383, 330])
  // Half a year without a new monthly report: it is no longer used as the price now.
  assert.equal(c.priceOf('steel', { city: 'Mumbai' }, '2027-12-01').status, 'old')
  assert.equal(c.priceOf('steel', { quotes: JSON.stringify([quote('steel', 70, TODAY)]) }, TODAY).others.length, 3)
})

test('prices that cannot be right are refused or questioned', () => {
  assert.ok(c.quoteProblem(quote('steel', 0, TODAY), [], TODAY).stop)
  assert.ok(c.quoteProblem(quote('steel', 60, '2027-05-01'), [], TODAY).stop)
  assert.ok(c.quoteProblem(quote('steel', 60, TODAY), [quote('steel', 60, TODAY)], TODAY).stop)
  assert.match(c.quoteProblem(quote('steel', 60000, TODAY), [], TODAY).look, /unit/)
  assert.deepEqual(c.quoteProblem(quote('steel', 61, TODAY), [], TODAY), {})
  assert.deepEqual(c.quotesOf({ quotes: '[{"key":"steel","price":-4,"date":"2026-12-01","place":"x"},{"key":"gold"},null]' }), [])
  assert.deepEqual(c.quotesOf({ quotes: 'broken' }), [])
})

test('the range follows the prices: one sure price for everything leaves only the waste and the government rates', () => {
  const wide = c.estimate(Q, PLAIN, TODAY)
  assert.ok(wide.low < wide.total && wide.high > wide.total)
  const keys = wide.shopping.map((s) => s.key)
  const sure = c.estimate(Q, { ...PLAIN, quotes: JSON.stringify(keys.map((k) => quote(k, c.priceOf(k, {}, TODAY).range[0], TODAY))) }, TODAY)
  close(sure.total, wide.total)
  assert.ok(sure.fromPrices < 0.5 * wide.fromPrices)
  close(c.byKind(Q, wide).reduce((a, k) => a + k.cost, 0), wide.total)
})

test('the changes of a cheaper version add up, and more concrete is explained', () => {
  const kinds = (m3, kg, form) => [{ kind: 'slab', concrete: m3, form, steel: [{ dia: 8, kg }] }, { kind: 'footing', concrete: 5, form: 12, steel: [{ dia: 12, kg: 200 }] }]
  const now = { ...Q, fck: 30, kinds: kinds(100, 6000, 900) }, then = { ...Q, fck: 25, kinds: kinds(102, 6100, 700) }
  const [a, z] = [now, then].map((q) => c.estimate(q, {}, TODAY))
  const rows = c.costChanges(a, z)
  close(rows.reduce((t, r) => t + r.now, 0), a.total)
  close(rows.reduce((t, r) => t + r.then, 0), z.total)
  assert.ok(z.total < a.total)
  const why = c.whyCheaper(now, then, a, z)
  assert.match(why, /^It takes 2 m³ more concrete and 100 kg more steel, and is still cheaper: /)
  assert.match(why, /M25 concrete costs ₹[\d,]+ less for each m³ than M30/)
  assert.match(why, /shuttering costs ₹[\d,]+ less/)
  assert.equal(c.whyCheaper(then, { ...then, kinds: kinds(90, 5000, 700) }, z, c.estimate({ ...then, kinds: kinds(90, 5000, 700) }, {}, TODAY)), '')
})
