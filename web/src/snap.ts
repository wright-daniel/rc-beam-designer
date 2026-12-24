import { away, isDown, isSlant, NEAR } from './walls'
import type { Wall } from './walls'

/** What a point on the drawing was caught by: a corner, the side of a wall, a line that a wall end stands on, or only the squares. */
export type Caught = 'corner' | 'wall' | 'line' | 'squares'

const cm = (v: number) => Math.round(v * 100) / 100
const low = (w: Wall, k: number) => Math.min(w[k], w[k + 2]), high = (w: Wall, k: number) => Math.max(w[k], w[k + 2])

/** The ends of the walls and the places where they cross. */
export function cornersOf(walls: Wall[]): number[][] {
  const out = walls.flatMap((w) => [[w[0], w[1]], [w[2], w[3]]])
  for (const d of walls.filter(isDown)) {
    for (const a of walls) if (!isDown(a) && !isSlant(a) && low(a, 0) <= d[0] && high(a, 0) >= d[0] && low(d, 1) <= a[1] && high(d, 1) >= a[1]) out.push([d[0], a[1]])
  }
  return out
}

/**
 * How near a point must be to be caught, in m. A finger covers more than a
 * mouse, so it reaches further. `perPx` is how many m one dot of the screen is.
 */
export const reachOf = (perPx: number, step: number, finger: boolean) => Math.min(Math.max(perPx * (finger ? 24 : 12), 0.6 * step + 0.02), finger ? NEAR : 0.4)

/** Take a point to the nearest corner, or else to a wall, a line with other walls, or the squares. */
export function catchPoint(p: number[], walls: Wall[], step: number, reach: number): { at: number[]; by: Caught } {
  let best: number[] | null = null, far = reach
  for (const c of cornersOf(walls)) {
    const d = Math.hypot(c[0] - p[0], c[1] - p[1])
    if (d <= far) { far = d; best = c }
  }
  if (best) return { at: [...best], by: 'corner' }
  const slant = walls.filter(isSlant).map((w) => ({ w, d: away(w, p[0], p[1]) })).filter(({ d }) => d <= reach / 2).sort((a, b) => a.d - b.d)[0]?.w
  if (slant) {
    const [dx, dy] = [slant[2] - slant[0], slant[3] - slant[1]], t = ((p[0] - slant[0]) * dx + (p[1] - slant[1]) * dy) / (dx * dx + dy * dy)
    return { at: [cm(slant[0] + t * dx), cm(slant[1] + t * dy)], by: 'wall' }
  }
  let by: Caught = 'squares'
  const at = p.map((v, k) => {
    const side = walls.filter((w) => !isSlant(w) && isDown(w) === (k === 0) && Math.abs(w[k] - v) <= reach && p[1 - k] >= low(w, 1 - k) - reach && p[1 - k] <= high(w, 1 - k) + reach)
      .map((w) => w[k]).sort((a, b) => Math.abs(a - v) - Math.abs(b - v))[0]
    if (side !== undefined) { by = 'wall'; return side }
    const line = walls.flatMap((w) => [w[k], w[k + 2]]).filter((l) => Math.abs(l - v) < 0.6 * step + 0.02).sort((a, b) => Math.abs(a - v) - Math.abs(b - v))[0]
    if (line !== undefined) { if (by === 'squares') by = 'line'; return line }
    return cm(Math.round(v / step) * step)
  })
  return { at, by }
}

/**
 * Move the sides of a new room onto the walls of its neighbours, whatever
 * their sizes, so that they share the wall. Only gaps, or overlaps, of up to
 * `NEAR` m are taken up. `sides` is how many sides were moved.
 */
export function attachRoom(walls: Wall[], [x1, y1, x2, y2]: Wall): { room: Wall; sides: number } {
  const room = [x1, y1, x2, y2]
  let sides = 0
  for (const k of [0, 1]) {
    const [from, to] = [Math.min(room[1 - k], room[3 - k]), Math.max(room[1 - k], room[3 - k])]
    for (const n of [k, k + 2]) {
      const beside = walls.filter((w) => !isSlant(w) && isDown(w) === (k === 0) && Math.min(high(w, 1 - k), to) - Math.max(low(w, 1 - k), from) > 0.3)
      const near = beside.map((w) => w[k]).filter((v) => Math.abs(v - room[n]) <= NEAR + 0.005).sort((a, b) => Math.abs(a - room[n]) - Math.abs(b - room[n]))[0]
      const other = room[n === k ? k + 2 : k]
      if (near === undefined || Math.abs(near - room[n]) < 0.005 || Math.abs(near - other) < 1 || Math.sign(near - other) !== Math.sign(room[n] - other)) continue
      room[n] = near
      sides += 1
    }
  }
  return { room, sides }
}
