import type { Sway } from './api'

export type Picture = NonNullable<Sway['picture']>
export type Move = [number, number, number]
/** What a corner of the 3D model belongs to: this decides how it moves. */
export type Bent =
  | { kind: 'column'; id: string }
  | { kind: 'beam'; along: 'x' | 'y'; from: string; to: string; level: number; start: number; end: number }
  | { kind: 'fixed' }
  | { kind: 'floor' }

/** A curve between two joints, 0 to 1 along it, from their moves and slopes. */
function curve(t: number, long: number, u0: number, s0: number, u1: number, s1: number): number {
  const a = t * t * (3 - 2 * t)
  return u0 * (1 - a) + u1 * a + long * (s0 * t * (1 - t) ** 2 - s1 * t * t * (1 - t))
}

/** How far a point of the building moves in the calculated shape, in m: across, up, down the plan.
 *  tops: height of each floor from the ground, 0 first. foot: where the columns are held, below the ground.
 *  where: the place of each column, m, for footings that turn and sink on soil that gives way. */
export function bender(p: Picture, tops: number[], foot: number, where?: Map<string, [number, number]>) {
  const feet = p.feet && where ? [...where].flatMap(([id, at]) => (p.feet![id] ? [{ id, at, ...p.feet![id] }] : [])) : []
  const under = (id: string, way: 'x' | 'y') => (feet.length ? p.feet![id]?.[way] : undefined) ?? [0, 0]
  /** Up at a column: both ways of frames lift the same footing. */
  const lift = (id: string) => under(id, 'x')[0] + under(id, 'y')[0]
  /** Up between the columns: that of a column at the column, and smoothly from one to the next. */
  const rise = (x: number, y: number) => {
    let all = 0, sum = 0
    for (const f of feet) {
      const near = 1 / ((f.at[0] - x) ** 2 + (f.at[1] - y) ** 2 + 1e-6) ** 2
      all += near
      sum += near * lift(f.id)
    }
    return all ? sum / all : 0
  }
  /** A footing turns with the column on it. A joined one is shown by its nearest column at each corner. */
  const footing = (x: number, h: number, y: number): Move => {
    if (!feet.length) return [0, 0, 0]
    const f = feet.reduce((a, b) => ((b.at[0] - x) ** 2 + (b.at[1] - y) ** 2 < (a.at[0] - x) ** 2 + (a.at[1] - y) ** 2 ? b : a))
    const [tx, ty] = [under(f.id, 'x')[1], under(f.id, 'y')[1]]
    return [tx * (h + foot), lift(f.id) - tx * (x - f.at[0]) - ty * (y - f.at[1]), ty * (h + foot)]
  }
  const plate = (level: number, x: number, y: number): [number, number] => {
    const [u, v, turn] = level > 0 ? p.floors[Math.min(level, p.floors.length) - 1] : [0, 0, 0]
    return [u - turn * y, v + turn * x]
  }
  const joints = (id: string, way: 'x' | 'y') => [{ h: -foot, move: 0, turn: under(id, way)[1] }, ...(p.joints[id]?.[way] ?? []).map(([level, move, turn]) => ({ h: tops[level], move, turn }))]
  const column = (id: string, way: 'x' | 'y', h: number) => {
    const rows = joints(id, way)
    const n = rows.findIndex((r) => r.h >= h - 1e-9)
    if (n < 0) return rows[rows.length - 1].move
    if (!n) return 0
    const [a, b] = [rows[n - 1], rows[n]]
    return curve((h - a.h) / (b.h - a.h), b.h - a.h, a.move, a.turn, b.move, b.turn)
  }
  const turnAt = (id: string, way: 'x' | 'y', level: number) => p.joints[id]?.[way]?.find((j) => j[0] === level)?.[2] ?? 0
  const between = (x: number, h: number, y: number): [number, number] => {
    if (h <= -foot) return [0, 0]
    const n = tops.findIndex((t, k) => k > 0 && t >= h - 1e-9)
    if (n < 0) return plate(tops.length - 1, x, y)
    const low = n === 1 ? -foot : tops[n - 1], t = (h - low) / (tops[n] - low)
    const [a, b] = [plate(n === 1 ? 0 : n - 1, x, y), plate(n, x, y)]
    return [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t]
  }
  return (of: Bent, x: number, h: number, y: number): Move => {
    if (of.kind === 'fixed') return footing(x, h, y)
    if (of.kind === 'column') return [column(of.id, 'x', h), lift(of.id), column(of.id, 'y', h)]
    if (of.kind === 'beam') {
      const long = of.end - of.start
      const t = Math.min(Math.max(((of.along === 'x' ? x : y) - of.start) / long, 0), 1)
      // A joint that turns clockwise pushes the beam on its right down, and the one on its left up.
      const up = curve(t, long, lift(of.from), -turnAt(of.from, of.along, of.level), lift(of.to), -turnAt(of.to, of.along, of.level))
      const [u, v] = of.level > 0 ? plate(of.level, x, y) : (['x', 'y'] as const).map((w) => (column(of.from, w, 0) * (1 - t) + column(of.to, w, 0) * t))
      return [u, up, v]
    }
    const [u, v] = between(x, h, y)
    return [u, rise(x, y), v]
  }
}

/** How much larger to show the movement, so that the top moves about a twelfth of the height: a round number. */
export function enlarge(top: number, height: number): number {
  const want = height / 12 / Math.max(top, 1e-6)
  const ten = 10 ** Math.floor(Math.log10(want))
  return Math.max(1, ten * (want / ten >= 5 ? 5 : want / ten >= 2 ? 2 : 1))
}

/** How much larger to show two shapes, so that the difference of their tops can be seen and the building does not fall over. */
export function enlargeBoth(top: number, less: number, height: number): number {
  const want = Math.min(height / 20 / Math.max(top - less, 1e-6), height / 5 / Math.max(top, 1e-6))
  const ten = 10 ** Math.floor(Math.log10(Math.max(want, 1)))
  return Math.max(1, ten * Math.floor(want / ten))
}

/** The moving picture, shared by its buttons and the 3D view. at: -1 to 1, from one side to the other. */
export class Motion {
  dir: 'x' | 'y' = 'x'
  at = 0
  larger = 1
  playing = false
  speed = 0.25
  back = false
  period = 1
  phase = 0
  /** Hears where the building is. */
  private hear: ((at: number) => void) | null = null
  /** Asks the 3D view for a new picture. */
  private wake: (() => void) | null = null

  set(to: Partial<Pick<Motion, 'dir' | 'larger' | 'playing' | 'speed' | 'back' | 'period'>>) {
    Object.assign(this, to)
    this.wake?.()
  }
  put(at: number) {
    this.playing = false
    this.at = at
    this.phase = Math.asin(at)
    this.wake?.()
  }
  onAt(hear: ((at: number) => void) | null) { this.hear = hear }
  onWake(wake: (() => void) | null) { this.wake = wake }
  /** One step: the building swings to and fro in the time of its own slowest sway. */
  step(seconds: number) {
    if (!this.playing) return
    this.phase += ((this.back ? -1 : 1) * 2 * Math.PI * this.speed * seconds) / this.period
    this.at = Math.sin(this.phase)
    this.hear?.(this.at)
  }
}
