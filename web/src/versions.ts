import type { BuildingDesign, Part } from './api'
import { COST_FIELDS } from './cost'
import type { Form } from './shared'

/** A building as it was at one moment. Prices are left out: versions are compared at the prices of today. */
export interface Version {
  name: string
  /** Why it was kept, in the user's words. */
  note: string
  /** ISO time. */
  at: string
  form: Form
  /** The version this one was made from, and what was done since. */
  from: string
  steps: string[]
}
/** from: the version that the open building was made from. */
export interface History { from: string; list: Version[] }

export const MAX_VERSIONS = 20
const LEFT_OUT = ['text', ...COST_FIELDS]

/** The design itself: without the typed description and the prices. */
export const designOnly = (form: Form): Form => Object.fromEntries(Object.entries(form).filter(([k]) => !LEFT_OUT.includes(k)))
/** The same building, whatever order its boxes were filled in. Empty boxes and boxes that did not exist yet are alike. */
export const sameDesign = (a: Form, b: Form) => {
  const [p, q] = [designOnly(a), designOnly(b)]
  return [...new Set([...Object.keys(p), ...Object.keys(q)])].every((k) => (p[k] ?? '') === (q[k] ?? ''))
}

const words = (x: unknown) => (typeof x === 'string' ? x : '')

/** Versions as they are kept with the name of the building; anything unreadable is dropped. */
export function readHistory(text?: string): History {
  try {
    const { from, list } = JSON.parse(text ?? '')
    const good = (list as unknown[]).filter((v): v is Version => !!v && typeof v === 'object' && !!words((v as Version).name) && !!(v as Version).form && typeof (v as Version).form === 'object')
    return {
      from: words(from),
      list: good.slice(0, MAX_VERSIONS).map((v) => ({
        name: v.name, note: words(v.note), at: words(v.at), from: words(v.from), steps: Array.isArray(v.steps) ? v.steps.filter((s) => typeof s === 'string') : [],
        form: Object.fromEntries(Object.entries(v.form).filter(([, x]) => typeof x === 'string')),
      })),
    }
  } catch {
    return { from: '', list: [] }
  }
}

/** The first free name: Version 1, Version 2 and so on. */
export function nextName(list: Version[]): string {
  let n = list.length + 1
  while (list.some((v) => v.name === `Version ${n}`)) n += 1
  return `Version ${n}`
}

const KINDS: [Part['kind'], string][] = [['slab', 'Slabs'], ['beam', 'Beams'], ['column', 'Columns'], ['footing', 'Footings'], ['balcony', 'Balconies'], ['stair', 'Stairs'], ['lift', 'Lifts'], ['core', 'Lift walls'], ['tank', 'Water tanks'], ['tie', 'Beams in the ground']]

/** What decides between two buildings. */
export interface Facts { floors: number; area: number; columns: number; beams: number; concrete: number; steel: number; cost: number; drift: number | null; bad: number; parts: number; sizes: Record<string, string> }

/** Smallest and largest size among the parts of a kind, by the numbers in it. */
function sizesUsed(parts: Part[]): string {
  const bulk = (s: string) => (s.match(/\d+(\.\d+)?/g) ?? []).reduce((a, n) => a * Number(n), 1)
  const all = [...new Set(parts.map((p) => p.size))].filter(Boolean).sort((a, b) => bulk(a) - bulk(b))
  return all.length < 2 ? all[0] ?? '' : `${all[0]} to ${all[all.length - 1]}`
}

export function factsOf({ loads, parts }: BuildingDesign, cost: number): Facts {
  const { sway } = loads.frame ?? {}
  const kinds = loads.quantities?.kinds ?? []
  return {
    floors: loads.tall.length, area: loads.total.area, columns: loads.columns.length, beams: loads.beams.length, cost,
    concrete: kinds.reduce((a, k) => a + k.concrete, 0), steel: kinds.reduce((a, k) => a + k.steel.reduce((s, x) => s + x.kg, 0), 0),
    drift: sway ? sway.drift / sway.limit : null, bad: parts.filter((p) => p.state !== 'ok').length, parts: parts.length,
    sizes: Object.fromEntries(KINDS.map(([kind, name]) => [name, sizesUsed(parts.filter((p) => p.kind === kind))]).filter(([, s]) => s)),
  }
}

export interface PartChange { kind: Part['kind']; name: string; ids: string[]; now: string; then: string }

/** Parts whose size or result is not the same, those that changed alike together. Only for buildings on the same column lines: elsewhere A1 is another column. */
export function partChanges(a: BuildingDesign, b: BuildingDesign): PartChange[] {
  const key = (p: Part) => `${p.kind} ${p.id} ${p.storey ?? ''}`
  const say = (p?: Part) => (p ? `${p.size}${p.state === 'ok' ? '' : p.state === 'fail' ? ', does not pass' : ', needs a closer look'}` : 'none')
  const [was, is] = [a, b].map((d) => new Map(d.parts.map((p) => [key(p), p])))
  const out = new Map<string, PartChange>()
  for (const k of new Set([...was.keys(), ...is.keys()])) {
    const [p, q] = [was.get(k), is.get(k)]
    const [now, then] = [say(p), say(q)]
    if (now === then) continue
    const { kind, id } = (q ?? p)!
    const alike = `${kind}|${now}|${then}`
    const row = out.get(alike) ?? { kind, name: KINDS.find(([x]) => x === kind)![1], ids: [], now, then }
    const plain = id.replace(/\/.*/, '')
    if (!row.ids.includes(plain)) row.ids.push(plain)
    out.set(alike, row)
  }
  const order = KINDS.map(([k]) => k)
  return [...out.values()].sort((x, y) => order.indexOf(x.kind) - order.indexOf(y.kind) || y.ids.length - x.ids.length)
}

/** One line that says which is the better buy, and never prefers one that fails. */
export function verdict(a: Facts, b: Facts, names: [string, string]): string {
  const money = (v: number) => `₹${Math.round(v).toLocaleString('en-IN')}`
  const less = b.cost - a.cost
  const [low, high] = less > 0 ? [0, 1] : [1, 0]
  const same = Math.abs(less) < 0.005 * Math.max(a.cost, b.cost)
  const cost = same ? 'Both cost about the same' : `${names[low]} costs about ${money(Math.abs(less))} less`
  const bad = [a.bad, b.bad]
  if (!bad[0] && !bad[1]) return `${cost}, and every part passes its own checks in both.${Math.abs(a.area - b.area) > 0.01 * Math.max(a.area, b.area) ? ' They do not have the same floor area, so look at the cost per m² too.' : ''}`
  if (bad[0] && bad[1]) return `Neither is ready: ${bad[0]} part${bad[0] > 1 ? 's need' : ' needs'} attention in ${names[0]} and ${bad[1]} in ${names[1]}. ${cost}, but the fixes will change that.`
  const good = bad[0] ? 1 : 0
  return `${names[good]} is the safe choice: all its parts pass, and ${bad[1 - good]} do${bad[1 - good] > 1 ? '' : 'es'} not in ${names[1 - good]}.${same || low === good ? ` ${cost}.` : ` ${names[high]} costs about ${money(Math.abs(less))} more, but the cheaper one is not finished.`}`
}
