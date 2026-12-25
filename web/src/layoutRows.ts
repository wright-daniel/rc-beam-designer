import { useEffect, useState } from 'react'
import type { BuildingDesign, Spacing } from './api'
import { failing, standsOn, whyFails, whyPiles } from './fresh'

export const NAMES: Record<Spacing, string> = { usual: 'Balanced', fewer: 'Fewer columns, larger beams', closer: 'More columns, shorter beams' }
export const SPACINGS = Object.keys(NAMES) as Spacing[]

export interface Row { columns: number; beams: number; slab: number; concrete: number; steel: number; cost: number; bad: number; unproven: boolean; foot: string; why: string }
export const rowOf = (d: BuildingDesign, cost: number): Row => ({
  columns: d.loads.columns.length, beams: d.loads.beams.length, slab: d.loads.slab, concrete: d.loads.total.concrete + (d.loads.footConcrete ?? 0),
  steel: d.loads.quantities?.kinds.reduce((all, k) => all + k.steel.reduce((kg, s) => kg + s.kg, 0), 0) ?? 0, cost,
  bad: failing(d).length, unproven: d.parts.some((p) => p.estimate), foot: standsOn(d), why: whyFails(d) || whyPiles(d),
})
export const checksOf = (r: Row) => (r.bad ? `${r.bad} need${r.bad === 1 ? 's' : ''} attention` : r.unproven ? 'Estimate, to be proved' : 'All pass')

/** The fewest problems first, then the lowest cost. The first of equals wins. */
export const bestOf = <T extends { r: Row }>(all: T[]): T | null => (all.length ? all.reduce((a, b) => (b.r.bad < a.r.bad || (b.r.bad === a.r.bad && b.r.cost < a.r.cost) ? b : a)) : null)

/** The same rooms with other columns, one after the other, each designed in full. `of` says when the answers change. */
export function useSpacings<T>(of: string, design: (s: Spacing, live: () => boolean) => Promise<T | null>): Partial<Record<Spacing, T | 'none'>> {
  const [got, setGot] = useState<{ of: string; rows: Partial<Record<Spacing, T | 'none'>> }>({ of, rows: {} })
  useEffect(() => {
    let live = true
    void (async () => {
      for (const s of SPACINGS) {
        const d = await design(s, () => live).catch(() => null)
        if (!live) return
        setGot((g) => ({ of, rows: { ...(g.of === of ? g.rows : {}), [s]: d ?? 'none' } }))
      }
    })()
    return () => { live = false }
    // The design function is new on every drawing of the page; `of` says when the answer changes.
    // oxlint-disable-next-line react-hooks/exhaustive-deps
  }, [of])
  return got.of === of ? got.rows : {}
}
