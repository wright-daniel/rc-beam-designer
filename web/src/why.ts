import type { BuildingDesign, BuildingLoads, Part } from './api'
import { floorName } from './grid'
import { fmt } from './shared'

export const failing = (d: BuildingDesign) => d.parts.filter((p) => p.state !== 'ok')
export const name = (p: Part) => `${p.kind} ${p.id.replace(/\/.*/, '')}`
export const steelOf = (d: BuildingDesign) => d.loads.quantities!.kinds.reduce((t, k) => t + k.steel.reduce((s, x) => s + x.kg, 0), 0)
export const concreteOf = (d: BuildingDesign) => d.loads.quantities!.kinds.reduce((t, k) => t + (k.kind === 'bed' ? 0 : k.concrete), 0)

/** The same shape, 50 mm less each time: a column on both sides, a beam in depth. The largest first. */
export function smaller(kind: 'beam' | 'column', [b, D]: number[]): number[][] {
  return [50, 100, 150].map((less) => (kind === 'column' ? [b - less, D - less] : [b, D - less]))
    .filter((s) => (kind === 'column' ? Math.min(...s) >= 300 && Math.min(...s) >= 0.45 * Math.max(...s) : s[1] >= 250 && s[1] >= s[0])) // IS 13920 Cl. 7.1
}

/** What a part does not manage, with the figures of its checks. */
export function shortOf(p: Part): string {
  const said = p.fails.filter((f) => f.provided !== null && f.required !== null).slice(0, 2).map((f) => {
    const [has, needs] = [f.provided!, f.required!].map((v) => `${fmt(v, Math.abs(v) < 10 ? 2 : Math.abs(v) < 100 ? 1 : 0)}${f.unit ? ` ${f.unit}` : ''}`)
    return `${f.name}: ${f.provided! < f.required! ? `has ${has}, needs ${needs}` : `${has}, the limit is ${needs}`}`
  })
  return said.length ? `${said.join('. ')}.` : p.reason
}

/** What is known about the size without trying another one. */
export function facts(loads: BuildingLoads, part: Part): string[] {
  const out: string[] = []
  const column = part.kind === 'column' ? loads.columns.find((c) => c.id === part.id) : undefined
  const beam = part.kind === 'beam' ? loads.beams.find((b) => b.id === part.id) : undefined
  const most = (rows: { dead: number; live: number; level: number }[]) => rows.reduce((a, r) => (r.dead + r.live > a.dead + a.live ? r : a))
  if (column?.storeys.length) {
    const n = column.storeys.length, low = most(column.storeys)
    out.push(`It carries ${n} floor${n === 1 ? '' : 's'}: ${fmt(low.dead + low.live, 0)} kN at the bottom.`)
  }
  if (beam?.levels.length) {
    const top = most(beam.levels)
    out.push(`It spans ${fmt(beam.span, 2)} m and carries up to ${fmt(top.dead + top.live, 0)} kN, over the ${floorName(top.level).toLowerCase()} floor.`)
  }
  if (part.use !== null) out.push(`Its hardest check uses ${fmt(100 * part.use, 0)}% of what it can take.`)
  if (part.mine) out.push('You chose this size.')
  else if (column && loads.earthquake.zone !== 'II' && Math.min(column.b, column.D) === 350) out.push('In zones III to V the app does not start below 350 mm: the bars of the beams need a column at least 20 bar sizes wide to grip (IS 13920).')
  return out
}

/** A smaller size, designed with the whole building. */
export interface Smaller { size: number[]; passes: boolean; text: string; more: number }

export function judge(now: BuildingDesign, then: BuildingDesign, kind: Part['kind'], id: string, size: number[], more: number): Smaller | null {
  const part = then.parts.find((p) => p.kind === kind && p.id === id)
  if (!part) return null
  const before = new Set(failing(now).map(name))
  const others = [...new Set(failing(then).filter((p) => p !== part).map(name))].filter((n) => !before.has(n))
  const own = part.state !== 'ok'
  const also = others.length ? `${own ? 'It also makes' : 'It passes itself, but makes'} ${others.slice(0, 3).join(', ')}${others.length > 3 ? ` and ${others.length - 3} more` : ''} fail or need a closer look.` : ''
  if (own || also) return { size, passes: false, more, text: [own && shortOf(part), also].filter(Boolean).join(' ') }
  const change = (v: number, unit: string, digits: number) => (Math.abs(v) < 0.5 * 10 ** -digits ? '' : `${fmt(Math.abs(v), digits)} ${unit} ${v > 0 ? 'more' : 'less'}`)
  const amounts = [[change(concreteOf(then) - concreteOf(now), 'm³', 1), 'concrete'], [change(steelOf(then) - steelOf(now), 'kg', 0), 'steel']].filter(([v]) => v).map(([v, of]) => `${v} ${of}`).join(' and ')
  const cost = Math.abs(more) < 500 ? 'costs about the same' : `costs ₹${fmt(Math.abs(more), 0)} ${more > 0 ? 'more' : 'less'}`
  return { size, passes: true, more, text: `It passes too. The whole building then ${cost}${amounts ? `, with ${amounts}` : ''}.` }
}

/** The answer in one or two sentences. all: every smaller size worth trying was tried, or one failed. */
export function answer(tried: Smaller[], all: boolean): string {
  const good = tried.filter((t) => t.passes)
  if (!tried.length) return all ? 'The app uses no smaller size than this.' : ''
  if (!good.length) return 'One size smaller does not pass, so this is the smallest of this shape that does.'
  const best = good.reduce((a, t) => (t.more < a.more ? t : a))
  const mm = `${best.size.join(' × ')} mm`
  if (best.more > -500) return 'A smaller size would pass, but it saves nothing on the whole building.'
  return `${mm} would pass and cost ₹${fmt(-best.more, 0)} less. The app gives each part a usual size first, then makes parts larger where a check asks for it. "Find savings" tries smaller sizes for all parts together.`
}
