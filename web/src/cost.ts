// The construction cost of the frame: amounts measured by quantities.py, times
// what one unit of each kind of work takes (prices.json, from the CPWD Analysis
// of Rates), times prices that each say where and when they come from.
//
// Order of trust for a price: the user's own recent quotes for this place, the
// government's monthly price while it is newer than the price list, a price list
// for this place, the government's book of rates. Nothing is made up: what has
// no price is listed as missing. Prices that cannot be compared (another grade,
// GST not stated, too old) are shown beside the one used, but never mixed in.

import type { Quantities } from './api'
import monthly from './monthly.json'
import table from './prices.json'
import type { Form } from './shared'

export type Range = [number, number, number] // middle, low, high
export type Key = keyof typeof table.items
interface Place { state: string; date: string; url: string; prices: Partial<Record<Key, number[]>>; before?: { date: string; prices: Partial<Record<Key, number>> } }
const PLACES = table.market.places as unknown as Record<string, Place>
interface Monthly { source: string; date: string; price: number; before?: { date: string; price: number }; url: string; note: string }
const MONTHLY = monthly as Partial<Record<Key, Monthly>>
/** Another source's price, shown next to the one that is used. */
export interface Other { source: string; date: string; price: number; url: string; note?: string }
const SEEN = table.seen as (Other & { key: Key; city: string })[]
const GOVERNMENT = table.government.prices as Partial<Record<Key, number>>
export const KEYS = Object.keys(table.items) as Key[]
export const CITIES = Object.keys(PLACES)
export const ELSEWHERE = 'Another place'
export const nameOf = (k: Key) => table.items[k][0]
export const unitOf = (k: Key) => table.items[k][1]

/** Days after which a quote or a price list counts as old. */
export const QUOTE_DAYS = 90
export const LIST_DAYS = 180

export interface Quote { key: Key; price: number; date: string; place: string; supplier?: string }
export type Status = 'yours' | 'official' | 'indicative' | 'old' | 'government' | 'missing'
export const STATUS: Record<Status, string> = { yours: 'Your price', official: 'Government, monthly', indicative: 'Indicative', old: 'Out of date', government: 'Government rate, 2023', missing: 'No price' }
export interface Price { key: Key; status: Status; range: Range; ranged: boolean; source: string; date: string; url?: string; quotes: number; before?: { price: number; date: string }; note?: string; others: Other[] }

const days = (from: string, to: string) => (Date.parse(to) - Date.parse(from)) / 864e5
const middle = (list: number[]) => { const s = [...list].sort((a, b) => a - b); const k = s.length >> 1; return s.length % 2 ? s[k] : (s[k - 1] + s[k]) / 2 }
const sum = (list: number[]) => list.reduce((a, b) => a + b, 0)
const isDate = (v: unknown): v is string => typeof v === 'string' && /^\d{4}-\d\d-\d\d$/.test(v) && !Number.isNaN(Date.parse(v))

/** The user's quotes kept in the form. Anything that is not a sound quote is left out. */
export function quotesOf(form: Form): Quote[] {
  try {
    const list: unknown = JSON.parse(form.quotes || '[]')
    return Array.isArray(list) ? list.filter((q): q is Quote => !!q && q.key in table.items && typeof q.price === 'number' && q.price > 0 && Number.isFinite(q.price) && isDate(q.date) && typeof q.place === 'string') : []
  } catch { return [] }
}

export const placeOf = (form: Form) => (form.city === ELSEWHERE ? form.town?.trim() || ELSEWHERE : form.city || CITIES[0])
const listFor = (form: Form) => (form.city === ELSEWHERE ? (CITIES.includes(form.nearCity) ? form.nearCity : CITIES[0]) : CITIES.includes(form.city) ? form.city : CITIES[0])

/** Why a new quote cannot be taken (stop), or should be looked at again (look). */
export function quoteProblem(q: Quote, all: Quote[], today: string): { stop?: string; look?: string } {
  if (!(q.price > 0)) return { stop: 'Type a price above 0.' }
  if (!isDate(q.date)) return { stop: 'Choose the date of the price.' }
  if (days(q.date, today) < -1) return { stop: 'The date cannot be in the future.' }
  if (all.some((o) => o.key === q.key && o.place === q.place && o.date === q.date && o.price === q.price && (o.supplier ?? '') === (q.supplier ?? ''))) return { stop: 'You already added this price.' }
  const known = [...Object.values(PLACES).flatMap((p) => p.prices[q.key]?.[0] ?? []), ...(GOVERNMENT[q.key] ? [GOVERNMENT[q.key]!] : [])]
  if (known.length && (q.price > 2 * Math.max(...known) || q.price < Math.min(...known) / 2)) {
    return { look: `This is far from the usual ₹${Math.min(...known)} to ₹${Math.max(...known)} for each ${unitOf(q.key)}. Check the unit.` }
  }
  return {}
}

/** How far the government's rates usually are from the price lists, as a share, over everything that has both. */
export const GAP = middle(Object.values(PLACES).flatMap((p) => KEYS.flatMap((k) => (GOVERNMENT[k] && p.prices[k] ? [Math.abs(p.prices[k]![0] / GOVERNMENT[k]! - 1)] : []))))

export function priceOf(key: Key, form: Form, today: string): Price {
  const place = placeOf(form)
  const mine = quotesOf(form).filter((q) => q.key === key && q.place === place).sort((a, b) => (a.date < b.date ? 1 : -1))
  const fresh = mine.filter((q) => days(q.date, today) <= QUOTE_DAYS)
  const city = listFor(form)
  const near = form.city === ELSEWHERE
  const list = PLACES[city]
  const listed = list.prices[key]
  const month = MONTHLY[key]
  const official = month && days(month.date, today) <= LIST_DAYS && (!listed || month.date > list.date) ? month : undefined
  const fromList: Other[] = listed ? [{ source: `${table.market.source}, ${city}`, date: list.date, price: listed[0], url: list.url }] : []
  const seen = SEEN.filter((s) => s.key === key && s.city === city).map(({ source, date, price, url, note }) => ({ source, date, price, url, note }))
  const spread = (use: Quote[]): Range => [middle(use.map((q) => q.price)), Math.min(...use.map((q) => q.price)), Math.max(...use.map((q) => q.price))]
  const quoted = (use: Quote[], status: Status): Price => ({
    key, status, range: spread(use), ranged: use.length > 1, date: use[0].date, quotes: use.length,
    source: use.length > 1 ? `Middle of your ${use.length} prices` : use[0].supplier || 'Typed by you',
    before: mine.length > use.length ? { price: mine[use.length].price, date: mine[use.length].date } : official ? { price: official.price, date: official.date } : listed ? { price: listed[0], date: list.date } : undefined,
    others: [...(month ? [month] : []), ...fromList, ...seen],
  })
  if (fresh.length) return quoted(fresh, 'yours')
  // The local list still sets how far the price may be from the average of the four cities.
  if (official) {
    return { key, status: 'official', range: [official.price, Math.min(official.price, listed?.[1] ?? official.price), Math.max(official.price, listed?.[2] ?? official.price)], ranged: !!listed,
      source: official.source, date: official.date, url: official.url, quotes: mine.length, before: official.before, note: official.note, others: [...fromList, ...seen] }
  }
  if (listed && (!mine.length || days(list.date, today) <= LIST_DAYS)) {
    const old = list.before?.prices[key]
    return { key, status: days(list.date, today) > LIST_DAYS ? 'old' : 'indicative', range: listed as Range, ranged: true, source: `${table.market.source}, ${city}`, date: list.date, url: list.url, quotes: mine.length,
      before: old ? { price: old, date: list.before!.date } : undefined, note: near ? `The nearest list, not ${place}` : undefined, others: [...(month ? [month] : []), ...seen] }
  }
  if (mine.length) return quoted([mine[0]], 'old')
  const rate = GOVERNMENT[key]
  if (rate) return { key, status: 'government', range: [rate, rate, rate], ranged: false, source: `${table.government.source}, before GST`, date: table.government.date, url: table.government.url, quotes: 0, note: `No price for ${place}`, others: seen }
  return { key, status: 'missing', range: [0, 0, 0], ranged: false, source: '', date: '', quotes: 0, others: seen }
}

// ---- The bill of quantities ----

export type Part = 'material' | 'labour' | 'equipment'
interface Use { key: Key; amount: number } // for one unit of the work
export interface Item {
  id: string; name: string; unit: string; digits: number
  /** Measured, and with the extra for waste. */
  amount: number; extra: number; buy: number
  /** Rupees for one unit. A builder's all-in rate has only `rate`. */
  material: number; labour: number; equipment: number; rate: number; allIn: boolean
  uses: Use[]; cost: number; from: string
}
export interface Shopping { key: Key; amount: number; price: Price; cost: number }
export interface Estimate {
  items: Item[]; shopping: Shopping[]; missing: Key[]
  material: number; labour: number; equipment: number; allIn: number
  /** Waste is inside material. The rest is on top of the three. */
  waste: number; delivery: number | null; overhead: number; tax: number; contingency: number; total: number
  low: number; high: number; fromPrices: number; fromAmounts: number
  percent: Percents; mix: 'ready' | 'site'; notes: string[]; guesses: string[]; grade: number; place: string
}

export interface Percents { spill: number; laps: number; overhead: number; tax: number; contingency: number }
export const PERCENTS: Record<keyof Percents, { field: string; label: string; usual: number; high: number; hint: string }> = {
  spill: { field: 'rateSpill', label: 'Extra concrete for waste', usual: 3, high: 20, hint: 'Spilled or left over' },
  laps: { field: 'rateLaps', label: 'Extra steel for laps and waste', usual: 7, high: 30, hint: 'Where bars overlap, and cut ends' },
  overhead: { field: 'overhead', label: 'Contractor’s overheads and profit', usual: 15, high: 50, hint: 'CPWD adds 15%. Type 0 if you hire workers yourself' },
  tax: { field: 'tax', label: 'GST on the contractor’s bill', usual: 0, high: 28, hint: 'Type 18 if your contractor charges it' },
  contingency: { field: 'contingency', label: 'Kept aside for surprises', usual: 5, high: 30, hint: 'A common allowance' },
}
/** One price for material and labour together, as many builders quote. */
export const ALL_IN = {
  concrete: { field: 'rateConcrete', label: 'Concrete, in place', unit: '₹/m³', low: 1000, high: 50000 },
  steel: { field: 'rateSteel', label: 'Steel, cut and fixed', unit: '₹/kg', low: 20, high: 500 },
  form: { field: 'rateForm', label: 'Shuttering', unit: '₹/m²', low: 50, high: 5000 },
}
/** Everything about cost that is kept in the form, which the engine does not need. */
export const COST_FIELDS = ['quotes', 'city', 'town', 'nearCity', 'mix', 'delivery', ...Object.values(PERCENTS).map((p) => p.field), ...Object.values(ALL_IN).map((a) => a.field)]

const W = table.work
const typed = (form: Form, field: string) => (form[field] !== undefined && form[field] !== '' && Number.isFinite(Number(form[field])) ? Number(form[field]) : null)
export const percentsOf = (form: Form) => Object.fromEntries(Object.entries(PERCENTS).map(([k, p]) => [k, typed(form, p.field) ?? p.usual])) as unknown as Percents
/** Site mixing is only known for the mixes in the CPWD book. */
export const canMix = (fck: number) => String(fck) in W.mix

export function estimate(q: Quantities, form: Form, today: string): Estimate {
  const percent = percentsOf(form)
  const mix = form.mix === 'site' && canMix(q.fck) ? 'site' : 'ready'
  const got = new Map<Key, Price>()
  const price = (k: Key) => { if (!got.has(k)) got.set(k, priceOf(k, form, today)); return got.get(k)! }
  const of = (...kinds: string[]) => q.kinds.filter((k) => kinds.includes(k.kind))
  const stone = table.density.stone
  const items: Item[] = []

  function add(id: string, name: string, unit: string, digits: number, amount: number, extra: number, material: Use[], labour: Use[], money: { material?: number; equipment?: number }, from: string, own?: number | null) {
    if (amount < 1e-6) return
    const worth = (uses: Use[]) => sum(uses.map((u) => u.amount * price(u.key).range[0]))
    const allIn = !!own
    const [m, l, e] = allIn ? [0, 0, 0] : [worth(material) + (money.material ?? 0), worth(labour), money.equipment ?? 0]
    const buy = amount * (1 + extra / 100)
    // Waste is material only: nobody is paid to pour spilled concrete. An all-in rate is charged on what is bought.
    const cost = allIn ? buy * own! : buy * m + amount * (l + e)
    items.push({ id, name, unit, digits, amount, extra, buy, material: m, labour: l, equipment: e, rate: cost / amount, allIn, cost, from: allIn ? 'Your builder’s rate' : from,
      uses: allIn ? [] : [...material.map((u) => ({ ...u, amount: u.amount * buy })), ...labour.map((u) => ({ ...u, amount: u.amount * amount }))] })
  }

  const all = { concrete: typed(form, ALL_IN.concrete.field), steel: typed(form, ALL_IN.steel.field), form: typed(form, ALL_IN.form.field) }
  const place = W.place
  const m3 = (...kinds: string[]) => sum(of(...kinds).map((k) => k.concrete))
  const grade = `M${q.fck}`
  const recipe = canMix(q.fck) ? W.mix[String(q.fck) as keyof typeof W.mix] as { item: string; bags: number; plant: number; additive: number } : null
  const concrete: Use[] = mix === 'site'
    ? [{ key: 'cement', amount: recipe!.bags }, { key: 'sand', amount: W.mix.sand * table.density.sand }, { key: 'agg20', amount: W.mix.agg20 * stone }, { key: 'agg10', amount: W.mix.agg10 * stone }]
    : [{ key: `rmc${q.fck}` as Key, amount: 1 }]
  const crew: Use[] = [{ key: 'mason', amount: place.mason }, { key: 'helper', amount: place.helper }]
  const lean = W.lean
  const leanMix: Use[] = mix === 'site'
    ? [{ key: 'cement', amount: lean.bags }, { key: 'sand', amount: lean.sand * table.density.sand }, { key: 'agg40', amount: lean.agg40 * stone }, { key: 'agg20', amount: lean.agg20 * stone }]
    : [{ key: 'lean', amount: 1 }]
  const { dug, back } = q.earth ?? { dug: 0, back: 0 }
  add('dig', 'Digging for footings and ground beams', 'm³', 0, dug, 0, [], [{ key: 'helper', amount: W.dig.helper }], { equipment: W.dig.machine, material: W.dig.sundries }, `CPWD ${W.dig.item}`)
  add('fill', 'Filling back and ramming', 'm³', 0, back, 0, [], [{ key: 'helper', amount: W.fill.helper }], { material: W.fill.sundries }, `CPWD ${W.fill.item}`)
  if (q.bored) {
    const widths = Object.keys(W.bore) as (keyof typeof W.bore)[]
    const near = widths.reduce((a, b) => (Math.abs(Number(b) - q.bored!.dia) < Math.abs(Number(a) - q.bored!.dia) ? b : a)), b = W.bore[near]
    add('bore', `Boring the ${q.bored.dia} mm piles`, 'm', 0, q.bored.length, 0, [], [{ key: 'mason', amount: b.mason }, { key: 'helper', amount: b.helper }], { material: b.money, equipment: b.machine }, `CPWD ${b.item}`)
  }
  add('lean', 'Lean concrete under the footings', 'm³', 1, m3('bed'), percent.spill, leanMix, [{ key: 'mason', amount: lean.mason }, { key: 'helper', amount: lean.helper }],
    { material: lean.sundries, equipment: lean.vibrator + (mix === 'site' ? lean.plant : 0) }, `CPWD ${lean.item}`, all.concrete)
  const extras = { material: place.sundries + (mix === 'site' ? recipe!.additive : 0) }
  const plant = mix === 'site' ? recipe!.plant : 0
  add('low', `${grade} concrete up to the ground`, 'm³', 1, m3('footing', 'pile', 'tie', 'lift'), percent.spill, concrete, crew, { ...extras, equipment: place.pump + place.vibrator + plant }, `CPWD ${place.items}`, all.concrete)
  add('high', `${grade} concrete above the ground`, 'm³', 1, m3('column', 'beam', 'slab', 'stair', 'core', 'tank'), percent.spill, concrete, crew, { ...extras, equipment: place.pumpHigh + place.vibrator + plant }, `CPWD ${place.items}`, all.concrete)
  const kg = sum(q.kinds.flatMap((k) => k.steel.map((s) => s.kg)))
  add('steel', 'Steel bars, cut, bent and tied', 'kg', 0, kg, percent.laps, [{ key: 'steel', amount: 1 }], [{ key: 'bender', amount: W.steel.bender }, { key: 'helper', amount: W.steel.helper }], { material: W.steel.sundries }, `CPWD ${W.steel.item}`, all.steel)
  for (const [id, name, kinds] of [['footing', q.kinds.some((k) => k.kind === 'lift' && k.form) ? 'footings and the lift pit' : 'footings', ['footing', 'bed', 'lift']], ['column', q.kinds.some((k) => k.kind === 'core' && k.form) ? 'columns and lift walls' : 'columns', ['column', 'core']], ['beam', 'beams', ['beam', 'tie']], ['slab', q.kinds.some((k) => k.kind === 'tank' && k.form) ? 'slabs and the water tank' : 'slabs', ['slab', 'tank']], ['stair', 'stairs', ['stair']]] as const) {
    const f = W.form[id]
    add(`form-${id}`, `Shuttering of ${name}`, 'm²', 0, sum(of(...kinds).map((k) => k.form)), 0, [], [{ key: 'carpenter', amount: f.carpenter }, { key: 'helper', amount: f.helper }], { material: f.money }, `CPWD ${f.item}`, all.form)
  }

  const need = new Map<Key, number>()
  for (const u of items.flatMap((i) => i.uses)) need.set(u.key, (need.get(u.key) ?? 0) + u.amount)
  const shopping = KEYS.flatMap((key) => (need.has(key) ? [{ key, amount: need.get(key)!, price: price(key), cost: need.get(key)! * price(key).range[0] }] : []))
  const missing = shopping.filter((s) => s.price.status === 'missing').map((s) => s.key)
  const open = items.filter((i) => !i.allIn)
  const material = sum(open.map((i) => i.buy * i.material))
  const labour = sum(open.map((i) => i.amount * i.labour))
  const equipment = sum(open.map((i) => i.amount * i.equipment))
  const allIn = sum(items.filter((i) => i.allIn).map((i) => i.cost))
  const waste = sum(items.map((i) => (i.buy - i.amount) * (i.allIn ? i.rate / (1 + i.extra / 100) : i.material)))
  const delivery = typed(form, 'delivery')
  // A builder's all-in rate has overheads and profit in it already.
  const overhead = (material + labour + equipment + (delivery ?? 0)) * (percent.overhead / 100)
  const before = material + labour + equipment + allIn + (delivery ?? 0) + overhead
  const tax = before * (percent.tax / 100)
  const contingency = (before + tax) * (percent.contingency / 100)
  const total = before + tax + contingency

  // The range: every price at its low or its high end at once, and the allowance for waste not used, or used twice.
  const onTop = (1 + percent.tax / 100) * (1 + percent.contingency / 100)
  const load = (1 + percent.overhead / 100) * onTop
  const side = (k: 1 | 2) => sum(shopping.map(({ amount, price: p }) => amount * (p.status === 'government' ? p.range[0] * (k === 1 ? -GAP : GAP) : p.range[k] - p.range[0])))
  // Shuttering, machines and small things only have the government's price.
  const bare = sum(open.map((i) => i.buy * i.material + i.amount * i.equipment)) - sum(shopping.filter((s) => !['mason', 'helper', 'bender', 'carpenter'].includes(s.key)).map((s) => s.cost))
  const [down, up] = [side(1) - GAP * bare, side(2) + GAP * bare]
  const wasted = sum(items.map((i) => (i.buy - i.amount) * (i.allIn ? (i.rate / (1 + i.extra / 100)) * onTop : i.material * load)))

  const guesses: string[] = []
  const near = form.city === ELSEWHERE
  if (near) guesses.push(`There is no price list for ${placeOf(form)}, so prices of ${listFor(form)} are used. Add prices from your own suppliers.`)
  const with2023 = shopping.filter((s) => s.price.status === 'government')
  if (with2023.length) guesses.push(`No market price here for ${with2023.map((s) => nameOf(s.key).toLowerCase()).join(', ')}. The government’s 2023 rate is used.`)
  if (open.some((i) => i.id.startsWith('form')) || open.some((i) => i.equipment)) guesses.push('Shuttering material, digging machines and pumps have the government’s 2023 rates, before GST.')
  if (q.fy !== 500 && !all.steel) guesses.push(`Your design uses Fe${q.fy} bars. The price is for Fe500D, as there is no price for Fe${q.fy}.`)
  if (delivery === null && open.length) guesses.push('Delivery to your site is not counted. Ask your suppliers if it is in their price.')
  if (form.mix === 'site' && mix === 'ready') guesses.push(`Mixing on site is not worked out for ${grade}, so ready-mix is used.`)
  if (q.bored) guesses.push('Bringing the boring machine to your site, the deep soil test and the pile load test are not counted. Ask a piling company for a quote.')
  if (q.missing) guesses.push(`The steel of ${q.missing} part${q.missing > 1 ? 's' : ''} without a working design is missing.`)
  return { items, shopping, missing, material, labour, equipment, allIn, waste, delivery, overhead, tax, contingency, total,
    low: Math.max(total + down * load - wasted, 0), high: total + up * load + wasted, fromPrices: ((up - down) / 2) * load, fromAmounts: wasted,
    percent, mix, guesses, grade: q.fck, place: placeOf(form),
    notes: ['Not in this cost: walls, plaster, paint, flooring, doors, windows, water, drains, wiring, railings, the lift itself and the brick walls of its well, bought water tanks and waterproofing, the design fee and permits.',
      'Digging leaves 0.3 m to work in around each footing, with upright sides. Taking away the soil that is left over is not counted.',
      'Work for one unit comes from the CPWD Delhi Analysis of Rates 2023.'] }
}

/** Where the money goes, by kind of part, with everything on top shared out. */
export function byKind(q: Quantities, e: Estimate): { kind: Quantities['kinds'][number]['kind']; cost: number }[] {
  const of = (id: string) => e.items.find((i) => i.id === id)?.rate ?? 0
  const low = ['footing', 'pile', 'tie', 'lift']
  const own = q.kinds.map((k) => ({ kind: k.kind,
    cost: (k.kind === 'pile' && q.bored ? q.bored.length * of('bore') : 0) + k.concrete * of(k.kind === 'bed' ? 'lean' : low.includes(k.kind) ? 'low' : 'high') + sum(k.steel.map((s) => s.kg)) * of('steel')
      + k.form * of(`form-${k.kind === 'tie' ? 'beam' : k.kind === 'tank' ? 'slab' : k.kind === 'core' ? 'column' : k.kind === 'lift' ? 'footing' : k.kind === 'bed' ? 'footing' : k.kind}`) }))
  const parts = sum(own.map((k) => k.cost))
  return own.filter((k) => k.cost > 0).map((k) => ({ ...k, cost: parts ? (k.cost / parts) * e.total : 0 })).sort((a, b) => b.cost - a.cost)
}

export interface Change { name: string; now: number; then: number }
const GROUPS: [string, (id: string) => boolean][] = [
  ['Concrete', (id) => ['low', 'high', 'lean'].includes(id)],
  ['Steel', (id) => id === 'steel'],
  ['Shuttering', (id) => id.startsWith('form')],
  ['Digging and filling', (id) => ['dig', 'fill', 'bore'].includes(id)],
]

/** Rupees now and then for each kind of work, material and labour together. The rows add up to the total. */
export function costChanges(now: Estimate, then: Estimate): Change[] {
  const of = (e: Estimate, on: (id: string) => boolean) => sum(e.items.filter((i) => on(i.id)).map((i) => i.cost))
  const rows = GROUPS.map(([name, on]) => ({ name, now: of(now, on), then: of(then, on) }))
  const left = (e: Estimate, k: 'now' | 'then') => e.total - sum(rows.map((r) => r[k]))
  return [...rows, { name: 'Overheads, taxes, surprises', now: left(now, 'now'), then: left(then, 'then') }].filter((r) => r.now > 0.5 || r.then > 0.5)
}

/** Concrete and steel of the whole structure. */
export const amounts = (q: Quantities) => ({ m3: sum(q.kinds.map((k) => k.concrete)), kg: sum(q.kinds.flatMap((k) => k.steel.map((s) => s.kg))) })

/** Why a version costs less although it takes more concrete or steel. Empty if it takes less of both. */
export function whyCheaper(a: Quantities, z: Quantities, now: Estimate, then: Estimate): string {
  const [one, two] = [amounts(a), amounts(z)]
  const round = (v: number) => Math.round(v).toLocaleString('en-IN')
  const more = [two.m3 - one.m3 >= 0.5 ? `${round(two.m3 - one.m3)} m³ more concrete` : '', two.kg - one.kg >= 0.5 ? `${round(two.kg - one.kg)} kg more steel` : ''].filter(Boolean)
  if (!more.length || then.total >= now.total) return ''
  const rate = (e: Estimate) => e.items.find((i) => i.id === 'high')?.rate ?? 0
  const drop = rate(now) - rate(then)
  const less = costChanges(now, then).filter((r) => r.now - r.then >= 500 && !r.name.startsWith('Over')).sort((p, q) => q.now - q.then - (p.now - p.then))
    .map((r) => (r.name === 'Concrete' && a.fck !== z.fck && drop > 0 ? `M${z.fck} concrete costs ₹${round(drop)} less for each m³ than M${a.fck}, ₹${round(r.now - r.then)} in all` : `${r.name.toLowerCase()} costs ₹${round(r.now - r.then)} less`))
  return `It takes ${more.join(' and ')}, and is still cheaper: ${less.join('; ')}.`
}

export const todayText = () => new Date(Date.now() - new Date().getTimezoneOffset() * 6e4).toISOString().slice(0, 10)
