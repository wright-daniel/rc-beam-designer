// Where a lift or stair may stand in its room, and what dragging or turning it asks for. The rule is that of spot() in stairs.py.
import type { Lift, Stair, Wall } from './api'
import { isRoom, liftIn, roomsOn, sizeOf, stairIn } from './grid.ts'
import type { Grid, Room } from './grid'

/** Floor beside an opening is at least this wide, m. */
const NARROW = 0.8
/** Stands for "against the right or lower wall", however wide the room is. */
export const FAR = 99
export const MOST_LIFTS = 4
/** This near a corner or the middle, m, a dragged opening goes there. */
const PULL = 0.25

export type Standing = Lift | Stair
export const isLift = (s: Standing): s is Lift => 'car' in s
export const roomOf = (s: Standing): Room => ({ i: s.room[0][0], j: s.room[0][1], p: s.room[1][0], q: s.room[1][1] })
export const flat = (end: Wall) => end === 'top' || end === 'bottom'
const cm = (v: number) => Math.round(v * 100) / 100

/** The nearest place, m from the left or top wall, that lies against a wall or leaves useful floor on both sides. */
export function spotOf(at: number, zone: number, across: number): number {
  const rest = across - zone
  if (rest < 1e-6) return 0
  const places = [0, rest, ...(rest >= 2 * NARROW ? [Math.min(Math.max(at, NARROW), rest - NARROW)] : [])]
  return places.reduce((a, b) => (Math.abs(b - at) < Math.abs(a - at) ? b : a))
}

/** One step along the wall from here, over the strip that would be too narrow. */
export function nudge(start: number, way: 1 | -1, zone: number, across: number): number {
  for (let step = 0.1; step <= across; step += 0.1) {
    const to = spotOf(start + way * step, zone, across)
    if (Math.abs(to - start) > 0.01) return to
  }
  return start
}

/** The place as it is kept: against a wall it stays there when the room changes size. */
export function keptAt(start: number, zone: number, across: number): number {
  return start < 0.01 ? 0 : start > across - zone - 0.01 ? FAR : cm(start)
}

/** Room for it across and from back to front, m: a lift that was given the whole room can be narrower elsewhere. */
export const needOf = (s: Standing): [number, number] => (isLift(s) && s.need ? s.need : [s.zone, s.run])

export interface Drop { room: Room; end: Wall; start: number; zone: number; run: number; across: number; joins: boolean }

const place = (r: Room, xs: number[], ys: number[]) => {
  const sum = (g: number[], n: number) => g.slice(0, n).reduce((a, b) => a + b, 0)
  return [sum(xs, r.i), sum(ys, r.j)]
}

/** What letting go of a lift or stair with its middle here asks for, or why it can't stand there. */
export function dropAt(g: Grid, s: Standing, level: number, x: number, y: number): Drop | string {
  const r = roomsOn(g, level).find((r) => {
    const [a, b] = place(r, g.xs, g.ys), [w, h] = sizeOf(g, r)
    return x >= a && x <= a + w && y >= b && y <= b + h && isRoom(g, r.i, r.j, level)
  })
  if (!r) return 'Let go inside a room.'
  const own = roomOf(s), same = r.i === own.i && r.j === own.j
  if (!same && stairIn(g, r, level)) return `There is a stair in that room. Put ${isLift(s) ? 'the lift' : 'this one'} in the room beside it, against the wall between them.`
  const joins = !same && !!liftIn(g, r)
  if (joins && !isLift(s)) return 'There is a lift in that room. Put the stair in the room beside it, against the wall between them.'
  const [a, b] = place(r, g.xs, g.ys), [w, h] = sizeOf(g, r)
  const [u, v] = [x - a, y - b]
  const end: Wall = flat(s.end) ? (v <= h / 2 ? 'top' : 'bottom') : u <= w / 2 ? 'left' : 'right'
  // In the same room it only goes to the opposite wall when its middle is well past the middle of the room.
  const deep = flat(s.end) ? v / h : u / w
  const stay = same && Math.abs(deep - 0.5) < 0.12 ? s.end : end
  return { room: r, end: stay, joins, ...fit(needOf(s), stay, w, h, flat(stay) ? u : v) }
}

/** The opening against this wall with its middle here, m along the wall. */
function fit([need, deep]: [number, number], end: Wall, w: number, h: number, middle: number) {
  const [across, along] = flat(end) ? [w, h] : [h, w]
  const zone = across - need < NARROW ? across : need
  const run = along - deep < 1 ? along : deep
  let at = middle - zone / 2
  for (const mark of [0, (across - zone) / 2, across - zone]) if (Math.abs(at - mark) < PULL) at = mark
  return { zone, run, across, start: spotOf(at === (across - zone) / 2 ? at : Math.round(at * 20) / 20, zone, across) }
}

/** The next walls round the room, clockwise, with the opening as near to where it is now as it goes. */
export function turns(g: Grid, s: Standing): { end: Wall; at: number }[] {
  const r = roomOf(s), [w, h] = sizeOf(g, r)
  const round: Wall[] = ['top', 'right', 'bottom', 'left']
  const mid = s.start + s.zone / 2, far = s.run / 2
  const [x, y] = { top: [mid, far], bottom: [mid, h - far], left: [far, mid], right: [w - far, mid] }[s.end]
  return [1, 2, 3].map((n) => {
    const end = round[(round.indexOf(s.end) + n) % 4]
    const f = fit(needOf(s), end, w, h, flat(end) ? x : y)
    return { end, at: keptAt(f.start, f.zone, f.across) }
  })
}
