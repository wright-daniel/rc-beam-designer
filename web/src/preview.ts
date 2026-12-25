import type { BuildingDesign, Spot } from './api'
import type { Grid, Pick } from './grid'
import { heightsOf } from './grid'
import { failing } from './fresh'

/** A building as the 3D view needs it. */
export interface Shown { grid: Grid; heights: number[]; design: BuildingDesign }
/** From one end to the other in m across, up and down the plan, with its width and height. */
export interface Line { from: [number, number, number]; to: [number, number, number]; wide: number; high: number }
export type Change = 'same' | 'size' | 'new'
export interface Difference { of: (part: Pick, on: number) => Change; gone: Line[]; added: { columns: number; beams: number }; taken: { columns: number; beams: number } }

const NEAR = 0.05 // m
const along = (gaps: number[]) => gaps.reduce((out, g) => [...out, out[out.length - 1] + g], [0])

interface Stick { id: string; level: number; a: [number, number]; b: [number, number]; size: string; wide: number; high: number }
function sticks({ grid, design: { loads } }: Shown): { columns: Stick[]; beams: Stick[] } {
  const X = along(grid.xs), Y = along(grid.ys)
  const at = ([i, j]: Spot): [number, number] => [X[i], Y[j]]
  return {
    columns: loads.columns.flatMap((c) => c.storeys.map((s) => ({ id: c.id, level: s.level, a: at(c.at), b: at(c.at), size: `${c.b} ${c.D}`, wide: c.b / 1000, high: c.D / 1000 }))),
    beams: loads.beams.flatMap((b) => ('from' in b ? b.levels.map((l) => ({ id: b.id, level: l.level, a: at(b.from), b: at(b.to), size: `${b.b} ${b.D}`, wide: b.b / 1000, high: b.D / 1000 })) : [])),
  }
}

/** Whether the middle of one lies on the other, on the same floor. A beam in two spans still covers one long one. */
function on(one: Stick, other: Stick): boolean {
  if (one.level !== other.level) return false
  const [px, py] = [(one.a[0] + one.b[0]) / 2, (one.a[1] + one.b[1]) / 2]
  const [ux, uy] = [other.b[0] - other.a[0], other.b[1] - other.a[1]]
  const long = ux * ux + uy * uy
  const t = long ? Math.min(Math.max(((px - other.a[0]) * ux + (py - other.a[1]) * uy) / long, 0), 1) : 0
  if (Math.hypot(px - other.a[0] - t * ux, py - other.a[1] - t * uy) > NEAR) return false
  const [vx, vy] = [one.b[0] - one.a[0], one.b[1] - one.a[1]]
  return Math.abs(ux * vy - uy * vx) <= NEAR * Math.sqrt(long * (vx * vx + vy * vy)) // and runs the same way
}

/** What another layout of the same rooms changes: its new and resized columns and beams, and the ones it leaves out. */
export function differences(now: Shown, then: Shown): Difference {
  const [a, z] = [sticks(now), sticks(then)]
  const found = new Map<string, Change>()
  for (const kind of ['columns', 'beams'] as const) {
    for (const s of z[kind]) {
      const was = a[kind].filter((o) => on(s, o) || on(o, s))
      found.set(`${kind} ${s.id} ${s.level}`, !was.length ? 'new' : was.every((o) => o.size === s.size) ? 'same' : 'size')
    }
  }
  const tops = along(now.heights)
  const lost = { columns: a.columns.filter((s) => !z.columns.some((o) => on(s, o))), beams: a.beams.filter((s) => !z.beams.some((o) => on(s, o) || on(o, s))) }
  const names = (list: Stick[]) => new Set(list.map((s) => s.id)).size
  const fresh = (kind: 'columns' | 'beams') => names(z[kind].filter((s) => found.get(`${kind} ${s.id} ${s.level}`) === 'new'))
  return {
    of: (part, level) => found.get(`${part.kind}s ${part.id} ${level}`) ?? 'same',
    gone: [
      ...lost.columns.map((s): Line => ({ from: [s.a[0], tops[s.level - 1], s.a[1]], to: [s.a[0], tops[s.level], s.a[1]], wide: s.wide, high: s.high })),
      ...lost.beams.map((s): Line => ({ from: [s.a[0], tops[s.level] - s.high / 2, s.a[1]], to: [s.b[0], tops[s.level] - s.high / 2, s.b[1]], wide: s.wide, high: s.high })),
    ],
    added: { columns: fresh('columns'), beams: fresh('beams') }, taken: { columns: names(lost.columns), beams: names(lost.beams) },
  }
}

/** Quiet colours: grey stays, pale blue changes size, blue is new. Only a part that fails is red. */
export const TINTS = { same: 0xb4bcc7, size: 0xa3bbe0, new: 0x5f86cc, slab: 0xdfe3e8, foot: 0xa8967f, fail: 0xd63a2f, gone: 0x7a8699 }
export function tinted(diff: Difference, design: BuildingDesign) {
  const bad = new Set(failing(design).flatMap((p) => (p.kind === 'footing' ? (p.columns ?? [p.id.split('/')[0]]).map((id) => `footing ${id}`) : [`${p.kind} ${p.id}`])))
  return (part: Pick, level: number, footing: boolean) => {
    if (bad.has(`${footing && part.kind === 'column' ? 'footing' : part.kind} ${part.id}`)) return TINTS.fail
    if (footing) return TINTS.foot
    if (part.kind === 'slab' || part.kind === 'balcony') return TINTS.slab
    return TINTS[diff.of(part, level)]
  }
}
export const shownOf = (grid: Grid, usual: number, design: BuildingDesign): Shown => ({ grid, heights: heightsOf(grid, usual), design })
