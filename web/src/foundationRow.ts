import type { BuildingDesign } from './api'
import { fmt } from './shared'

export type Kind = 'auto' | 'single' | 'x' | 'y' | 'raft' | 'pile'
export const NAMES: Record<Kind, string> = { auto: 'Shared footings only where they touch', single: 'One footing under each column', x: 'Shared footings across the plan', y: 'Shared footings down the plan', raft: 'Raft, one slab under everything', pile: 'Piles' }

/** One kind of foundation, summed up from the design of the whole building with it. */
export interface Row { kind: Kind; units: string; size: string; concrete: number; steel: number; press: string; count: number; bad: number; touch: number; soft: number; cost: number; estimate: boolean; limits: string[]; open: string[]; sinks: string; settle: 'none' | 'over' | 'open' | 'ok' }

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
    open: sink?.missing ?? [], settle: sink?.state ?? 'none',
    sinks: sink?.high === undefined ? 'not known' : `${sink.short ? 'at least ' : ''}${sink.low! < sink.high ? `${sink.low} to ` : ''}${sink.high} mm, ${sink.limit} allowed${sink.apart && !sink.apart.ok && sink.apart.sure ? `; ${sink.apart.a} and ${sink.apart.b} too unevenly` : ''}`,
    press: piles ? `${fmt(Math.max(...feet.map((p) => p.pile?.most ?? 0)), 0)} of ${fmt(piles.safe, 0)} kN` : `${fmt(sbc * Math.max(...feet.map((p) => p.use ?? 0)), 0)} of ${fmt(sbc, 0)} kN/m²`,
    limits: piles ? [piles.given ? 'The load of one pile is the one you typed.' : piles.bored ? 'The load of one pile is worked out from your borehole.' : 'The load of one pile is only estimated from the soil at the surface. It is not a tested value.', 'Test-load a pile before the rest are made.']
      : slab ? ['Worked out as a stiff slab. An engineer should confirm it with a plate analysis.'] : [],
  }
}
