import type { Impact } from './api'

/** How much of its strength a part uses in an earthquake. The limit of the code is 1; the steps below it only help to compare. */
export type Band = 'low' | 'some' | 'high' | 'over' | 'none'
export const BANDS: Record<Band, { name: string; colour: number }> = {
  low: { name: 'Under 50% used', colour: 0x2f9e5b },
  some: { name: '50 to 75%', colour: 0xe8c22e },
  high: { name: '75 to 100%', colour: 0xe8792b },
  over: { name: 'Over its strength, or a check fails', colour: 0xc9281e },
  none: { name: 'Not worked out by itself', colour: 0xa9b2bf },
}
export function bandOf(use: number | undefined, fails = false): Band {
  if (use === undefined) return 'none'
  return fails || use > 1.0005 ? 'over' : use >= 0.75 ? 'high' : use >= 0.5 ? 'some' : 'low'
}

export type Order = 'most' | 'adds'
/** The parts an earthquake asks most of, or those it asks most more of than the building's own loads do. */
export function ranked(parts: Impact[], order: Order, kind: Impact['kind'] | 'all', storey?: number): Impact[] {
  const use = (x: Impact) => (storey === undefined ? x.quake : usedOn(x, storey) ?? -1)
  return parts.filter((x) => (kind === 'all' || x.kind === kind) && use(x) >= 0)
    .sort((a, b) => (order === 'adds' ? b.adds - a.adds : use(b) - use(a)) || a.id.localeCompare(b.id, undefined, { numeric: true }))
}
const FORMS = { pad: 'Footing', shared: 'Shared footing', strap: 'Footing with strap beam', raft: 'Raft', piles: 'Piles under', pileRaft: 'Slab on piles' }
const NAMES = { beam: 'Beam', column: 'Column', footing: 'Footing', core: 'Lift walls' }
/** The name of a part as the lists show it. A slab under the whole building needs no column names. */
export function titleOf(x: Impact): string {
  const id = x.id.replace(/\/.*/, '')
  if (x.kind !== 'footing' || !x.form) return `${NAMES[x.kind]} ${id}`
  return x.form === 'raft' || x.form === 'pileRaft' ? FORMS[x.form] : `${FORMS[x.form]} ${id}`
}
/** The columns on a foundation; the first is the one to show for it. */
export const standOn = (x: Impact): string[] => x.columns ?? [x.id.replace(/\/.*/, '')]

/** Use on one storey. Lift walls and footings have one figure for all of them. */
export const usedOn = (x: Impact, storey: number): number | undefined => (x.levels ? x.levels[storey] : x.kind === 'footing' ? undefined : x.quake)

/** From the roof down: the push on each floor, and all that must pass through the storey under it, kN. */
export function pushDown(push: number[]): { level: number; push: number; through: number }[] {
  let sum = 0
  return push.map((f, k) => ({ level: k + 1, push: f })).reverse().map((x) => { sum += x.push; return { ...x, through: sum } })
}

const mixed = (from: number, to: number, share: number) =>
  [16, 8, 0].reduce((out, at) => out | (Math.round(((from >> at) & 255) + (((to >> at) & 255) - ((from >> at) & 255)) * share) << at), 0)
export const FLOW = { pale: 0xd5e4f5, deep: 0x0b4a92, none: 0xc4cad3 }
/** A column's colour by the share of the push it takes, against the column on that storey that takes most. */
export const flowColour = (share: number) => mixed(FLOW.pale, FLOW.deep, Math.min(Math.max(share, 0), 1))
export const css = (colour: number) => `#${colour.toString(16).padStart(6, '0')}`
