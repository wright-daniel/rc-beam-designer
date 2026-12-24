// Where a stair lies on the plan, and its outline seen from the side. Shared by
// the plan, the 3D view, the drawings and the report. All in m.

import type { Stair, StairShape } from './api'

export const HALF_WALL = 0.115

/** One flight or landing. outline: [distance from the wall at the stair's end, height above the lower floor]. from and to: across the stair. */
export interface Piece { flight: boolean; outline: [number, number][]; from: number; to: number; at: [number, number]; steps: number[] }

/** The flights and landings of one storey. steps: where the edges of the steps are, from the wall. */
export function pieces(g: StairShape, waist: number, side: 0 | 1): Piece[] {
  const t = waist / 1000
  const deep = t * Math.hypot(g.rise, g.tread) / g.tread // thickness of the sloping slab, measured straight down
  const edge = Math.max(0, (g.zone - g.width * g.flights.length * (g.kind === 'dog' ? 1 : 1 / g.flights.length) - (g.kind === 'dog' ? g.well : 0)) / 2)
  /** A flight that starts at (u, z) and goes away from the wall (way 1) or towards it (-1). */
  const flight = (u: number, z: number, n: number, way: 1 | -1, from: number, to: number): Piece => {
    const outline: [number, number][] = [[u, z]]
    const steps: number[] = []
    for (let k = 0; k < n; k++) {
      steps.push(u + way * k * g.tread)
      outline.push([u + way * k * g.tread, z + (k + 1) * g.rise])
      if (k < n - 1) outline.push([u + way * (k + 1) * g.tread, z + (k + 1) * g.rise])
    }
    const end = u + way * (n - 1) * g.tread
    outline.push([end, z + (n - 1) * g.rise - deep], [u, z - deep])
    return { flight: true, outline, from, to, at: [Math.min(u, end), Math.max(u, end)], steps }
  }
  const flat = (a: number, b: number, z: number, from: number, to: number): Piece => ({ flight: false, outline: [[a, z], [b, z], [b, z - t], [a, z - t]], from, to, at: [a, b], steps: [] })
  if (g.kind === 'dog') {
    const near = HALF_WALL + g.landing
    const [low, high] = [[edge, edge + g.width], [g.zone - edge - g.width, g.zone - edge]]
    const [first, second] = side ? [high, low] : [low, high]
    const mid = g.flights[0] * g.rise
    return [flight(near + g.going[0], 0, g.flights[0], -1, first[0], first[1]), flat(0, near, mid, 0, g.zone), flight(near, mid, g.flights[1], 1, second[0], second[1])]
  }
  const [a, b] = [edge, edge + g.width]
  const out = [flight(HALF_WALL, 0, g.flights[0], 1, a, b)]
  let u = HALF_WALL + g.going[0]
  if (g.flights.length > 1) {
    const z = g.flights[0] * g.rise
    out.push(flat(u, u + g.landing, z, a, b), flight(u + g.landing, z, g.flights[1], 1, a, b))
    u += g.landing + g.going[1]
  }
  if (g.top > 0.01) out.push(flat(u, g.run, g.height, a, b))
  return out
}

/** Where an opening lies in its room; a stair or a lift. */
type Place = Pick<Stair, 'room' | 'end' | 'start' | 'zone' | 'run'>
type Rect = [number, number, number, number]

/** From (distance from the wall, distance across the stair) to a place on the plan. */
export function placer(st: Place, X: number[], Y: number[]) {
  const [[i, j], [p, q]] = st.room
  const box: Rect = [X[i], Y[j], X[p + 1], Y[q + 1]]
  const at = (u: number, v: number): [number, number] => (st.end === 'top' ? [box[0] + st.start + v, box[1] + u] : st.end === 'bottom' ? [box[0] + st.start + v, box[3] - u]
    : st.end === 'left' ? [box[0] + u, box[1] + st.start + v] : [box[2] - u, box[1] + st.start + v])
  /** left, top, right, bottom */
  const rect = (u: number, u2: number, v: number, v2: number): Rect => {
    const [a, b] = [at(u, v), at(u2, v2)]
    return [Math.min(a[0], b[0]), Math.min(a[1], b[1]), Math.max(a[0], b[0]), Math.max(a[1], b[1])]
  }
  return { at, rect, box, down: st.end === 'top' || st.end === 'bottom' }
}

export const fits = (st: Pick<Stair, 'room'>, X: number[], Y: number[]) => st.room[1][0] + 1 < X.length && st.room[1][1] + 1 < Y.length

/** The floor that stays around the opening of a stair, as rectangles on the plan. */
export function floorLeft(st: Place, X: number[], Y: number[]): Rect[] {
  const { rect, box, down } = placer(st, X, Y)
  const across = down ? box[2] - box[0] : box[3] - box[1]
  const along = down ? box[3] - box[1] : box[2] - box[0]
  const out: Rect[] = []
  if (st.start > 0.01) out.push(rect(0, st.run, -st.start, 0))
  if (across - st.start - st.zone > 0.01) out.push(rect(0, st.run, st.zone, across - st.start))
  if (along - st.run > 0.01) out.push(rect(st.run, along, -st.start, across - st.start))
  return out
}

/** Lines of the steps on the plan, and an arrow up along the first flight and on. */
export function planLines(st: Stair, g: StairShape, X: number[], Y: number[]) {
  const { at, rect } = placer(st, X, Y)
  const parts = pieces(g, st.waist, st.side)
  const steps = parts.flatMap((p) => p.steps.map((u) => [...at(u, p.from), ...at(u, p.to)] as Rect))
  const boxes = parts.map((p) => rect(p.at[0], p.at[1], p.from, p.to))
  const first = parts[0], mid = (first.from + first.to) / 2
  const up = g.kind === 'dog' ? [at(first.at[1] - 0.1, mid), at(first.at[0] + 0.1, mid)] : [at(first.at[0] + 0.1, mid), at(first.at[1] - 0.1, mid)]
  return { steps, boxes, up, opening: rect(0, st.run, 0, st.zone) }
}
