import type { Cheaper, Ease, Quantities } from './api'
import { amounts, type Estimate } from './cost'
import { fmt } from './shared'

/** What a search for savings brings down (thrift.py). */
export type Aim = 'cost' | 'material' | 'build'
export const AIMS: Record<Aim, { name: string; says: string }> = {
  cost: { name: 'Lowest cost', says: 'The least money for the structure, at your prices.' },
  material: { name: 'Least material', says: 'The least concrete and steel together. Neither goes up.' },
  build: { name: 'Easiest to build', says: 'Fewer different sizes of columns, beams and footings. It may cost up to 5% more.' },
}
/** What an easier version may cost more. */
const ROOM = 0.05

export type Plan = Cheaper['plans'][number]
export interface Priced extends Plan { then: Estimate; mine: number }
export interface Now { quantities: Quantities; ease: Ease; total: number }

/** How many different things the site has to make, and how many columns have crowded bars. */
export const kindsOf = (e: Ease) => e.column + e.beam + e.tie + e.footing + e.bar + e.crowded

/** Concrete and steel as a share of what the building takes now, half and half. */
export function materialShare(q: Quantities, now: Quantities): number {
  const [a, z] = [amounts(now), amounts(q)]
  return (z.m3 / a.m3 + z.kg / a.kg) / 2
}

const scoreOf = (aim: Aim, p: Priced, now: Now) => (aim === 'cost' ? p.mine / now.total : aim === 'material' ? materialShare(p.quantities, now.quantities) : kindsOf(p.ease) / kindsOf(now.ease))
function helps(aim: Aim, p: Priced, now: Now): boolean {
  if (aim === 'cost') return p.mine < 0.995 * now.total
  if (aim === 'build') return kindsOf(p.ease) < kindsOf(now.ease) && p.mine <= (1 + ROOM) * now.total
  const [a, z] = [amounts(now.quantities), amounts(p.quantities)]
  return z.m3 <= a.m3 && z.kg <= a.kg && scoreOf(aim, p, now) < 0.995
}

/** The best two versions for an aim, out of all that were found, also while looking for another aim. */
export function bestFor(aim: Aim, plans: Priced[], now: Now): Priced[] {
  const seen = new Set<string>()
  return plans.filter((p) => helps(aim, p, now)).sort((p, q) => scoreOf(aim, p, now) - scoreOf(aim, q, now) || p.mine - q.mine)
    .filter((p) => { const key = JSON.stringify(p.set); return !seen.has(key) && seen.add(key) }).slice(0, 2)
}

/** What a version brings, for its aim, in a few words. */
export function gain(aim: Aim, p: Priced, now: Now): string {
  if (aim === 'cost') return `Saves ${fmt(100 * (1 - p.mine / now.total), 0)}%`
  if (aim === 'build') return `${kindsOf(p.ease)} different things to make instead of ${kindsOf(now.ease)}`
  const [a, z] = [amounts(now.quantities), amounts(p.quantities)]
  return `${fmt(100 * (1 - z.m3 / a.m3), 0)}% less concrete, ${fmt(100 * (1 - z.kg / a.kg), 0)}% less steel`
}

