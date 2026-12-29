import type { BuildingDesign } from './api'
import { fmt } from './shared'

export type Kind = 'auto' | 'single' | 'x' | 'y' | 'raft' | 'pile'
export const NAMES: Record<Kind, string> = { auto: 'Shared footings only where they touch', single: 'One footing under each column', x: 'Shared footings across the plan', y: 'Shared footings down the plan', raft: 'Raft, one slab under everything', pile: 'Piles' }

/** One kind of foundation, summed up from the design of the whole building with it. */
export interface Row { kind: Kind; units: string; size: string; concrete: number; steel: number; press: string; count: number; bad: number; touch: number; soft: number; cost: number; estimate: boolean; limits: string[]; open: string[]; sinks: string; /** Clay that was not tested could sink it past the limit. */ doubt: boolean; settle: 'none' | 'over' | 'open' | 'ok' }

export function rowOf(kind: Kind, d: BuildingDesign, cost: number): Row {
  const feet = d.parts.filter((p) => p.kind === 'footing'), q = d.loads.quantities!, piles = d.loads.piles, sbc = d.loads.ground.sbc
  const parts = q.kinds.filter((k) => k.kind === 'footing' || k.kind === 'pile')
  const thick = feet.map((p) => p.thick ?? 0).filter(Boolean)
  const range = (list: number[], unit: string) => (list.length ? `${Math.min(...list)}${Math.max(...list) > Math.min(...list) ? ` to ${Math.max(...list)}` : ''} ${unit}` : '')
  const slab = feet.find((p) => p.shape), shared = feet.filter((p) => (p.columns?.length ?? 0) > 1).length
  const fails = (name: string) => feet.filter((p) => p.fails.some((f) => f.name.includes(name))).length
  const bad = feet.filter((p) => p.state !== 'ok').length
  const sink = d.loads.settle
  const straps = d.parts.filter((p) => p.kind === 'tie' && p.title?.startsWith('Strap')).length
  return {
    kind, cost, count: feet.length, bad, touch: fails('Clear gap'), soft: fails('ressure on the soil') + fails('Soil pressure'), estimate: feet.some((p) => p.estimate),
    units: piles ? `${piles.count} piles${slab ? ', 1 slab' : `, ${feet.length} caps`}` : slab ? '1 slab' : `${feet.length}${shared ? `, ${shared} shared` : ''}${straps ? `, ${straps} with a strap beam` : ''}`,
    size: `${piles ? `${piles.dia} mm wide, ${fmt(piles.length, 1)} m long; ` : ''}${slab ? `${fmt(slab.area ?? 0, 0)} m², ` : ''}${range(thick, 'mm')} thick`,
    concrete: parts.reduce((t, k) => t + k.concrete, 0), steel: parts.reduce((t, k) => t + k.steel.reduce((s, x) => s + x.kg, 0), 0),
    open: sink?.missing ?? [], settle: sink?.state ?? 'none', doubt: !!sink?.doubt && sink.state !== 'over',
    sinks: sink?.high === undefined ? 'not known' : `${sink.short ? 'at least ' : ''}${sink.low! < sink.high ? `${sink.low} to ` : ''}${sink.high} mm, ${sink.limit} allowed${sink.apart && !sink.apart.ok && sink.apart.sure ? `; ${sink.apart.a} and ${sink.apart.b} too unevenly` : ''}`,
    press: piles ? `${fmt(Math.max(...feet.map((p) => p.pile?.most ?? 0)), 0)} of ${fmt(piles.safe, 0)} kN` : `${fmt(sbc * Math.max(...feet.map((p) => p.use ?? 0)), 0)} of ${fmt(sbc, 0)} kN/m²`,
    limits: piles ? [piles.given ? 'The load of one pile is the one you typed.' : piles.bored ? 'The load of one pile is worked out from your borehole.' : 'The load of one pile is only estimated from the soil at the surface. It is not a tested value.', 'Test-load a pile before the rest are made.']
      : slab ? ['Worked out as a stiff slab. An engineer should confirm it with a plate analysis.'] : [],
  }
}

export const passes = (r: Row) => !r.bad && r.settle !== 'over'
/** The cheapest kind that passes. One that untested clay could sink too far only counts where there is no other. */
export const bestOf = (rows: Row[]) => rows.filter(passes).reduce<Row | null>((a, b) => (!a || (a.doubt !== b.doubt ? a.doubt : b.cost < a.cost) ? b : a), null)

/** Why a kind is first choice here, or why it is not. */
export function verdict(r: Row, best: Row | null): string {
  if (!passes(r)) {
    const why = [r.touch ? `${r.touch} of the footings touch or overlap` : '', r.soft ? `${r.soft === 1 && r.count === 1 ? 'it presses' : `${r.soft} press`} too hard on the soil` : '', r.settle === 'over' ? 'it sinks too much or too unevenly' : '',
      r.bad && !r.touch && !r.soft ? `${r.bad} of ${r.count} do not pass their checks` : ''].filter(Boolean)
    return `Not possible as it is: ${why.join(', and ')}.`
  }
  if (r.doubt) return `Strong enough, but the clay below could sink it too much over the years. Have the clay tested before you choose it.${best && r !== best && best.cost < r.cost ? ` It also costs ₹${Math.round(r.cost - best.cost).toLocaleString('en-IN')} more.` : ''}`
  const unsure = r.settle === 'ok' ? '' : r.settle === 'none' ? ' How much it sinks is not known.' : ' How much it sinks is not certain.'
  if (r === best || !best) return `Passes all its checks and costs the least of the kinds that do.${unsure}`
  return `Passes too, but costs ₹${Math.round(r.cost - best.cost).toLocaleString('en-IN')} more.${unsure}`
}

export interface Compared { rows: Row[]; /** Kinds left out, and why. */ left: string[] }
/** Designs the whole building with every kind of foundation that makes sense here. */
export async function compareKinds({ now, chosen, settlement, design, cost, step }: {
  now: BuildingDesign | null; chosen: string; settlement: string
  design: (foot: Kind) => Promise<BuildingDesign | null>; cost: (d: BuildingDesign) => number; step?: (busy: Kind, rows: Row[]) => void
}): Promise<Compared> {
  const rows: Row[] = [], left: string[] = []
  const same = (a: Row, b: Row) => a.units === b.units && Math.abs(a.concrete - b.concrete) < 0.05 && Math.abs(a.steel - b.steel) < 1
  const run = async (kind: Kind) => {
    step?.(kind, [...rows])
    const d = await design(kind).catch(() => null)
    if (!d?.loads.quantities) return null
    const row = rowOf(kind, d, cost(d))
    if (kind === 'raft' && !d.parts.some((p) => p.shape)) { left.push('A raft cannot be worked out for this plan.'); return null }
    if (kind === 'auto' && d.parts.some((p) => p.shape)) return null // the raft, which has its own row
    if (!rows.some((r) => same(r, row))) rows.push(row)
    return row
  }
  if (!now?.loads.lifts.some((l) => l.core)) {
    const single = await run('single')
    if (single && !passes(single)) { await run('auto'); await run('x'); await run('y') } else left.push('Shared footings are not needed: separate ones pass and do not touch.')
  } else left.push('Separate and shared footings are left out: the concrete lift walls need one slab to stand on.')
  await run('raft')
  const pile = now?.loads.groundView?.options.find((o) => o.kind === 'pile')
  if (pile?.why.startsWith('Rock')) left.push('Piles are left out: rock carries footings well.')
  else if (pile?.look || Number(settlement) > 50 || chosen === 'pile' || chosen === 'aim' || !rows.some((r) => passes(r) && !r.doubt)) await run('pile')
  else left.push('Piles are left out: a cheaper foundation passes on this soil.')
  return { rows, left }
}
