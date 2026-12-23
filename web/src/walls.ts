/** Walls of a drawing: [x1, y1, x2, y2] in m, running straight across or straight down. */
export type Wall = number[]

const cm = (v: number) => Math.round(v * 100) / 100
const same = (a: number, b: number) => Math.abs(a - b) < 0.005
export const isDown = (w: Wall) => same(w[0], w[2])
export const lengthOf = (w: Wall) => cm(Math.abs(w[2] - w[0]) + Math.abs(w[3] - w[1]))
export const textOf = (walls: Wall[]) => walls.map((w) => w.map(cm).join(',')).join(';')

/** Position across, start and end. */
const span = (w: Wall) => (isDown(w) ? [w[0], Math.min(w[1], w[3]), Math.max(w[1], w[3])] : [w[1], Math.min(w[0], w[2]), Math.max(w[0], w[2])])
const wall = (down: boolean, at: number, a: number, z: number): Wall => (down ? [at, a, at, z] : [a, at, z, at])

/** Is the point on this wall? */
const on = (w: Wall, x: number, y: number) => {
  const [at, a, z] = span(w)
  const [across, along] = isDown(w) ? [x, y] : [y, x]
  return same(across, at) && along > a - 0.005 && along < z + 0.005
}

/** Add walls. One drawn over another becomes one wall, so that it moves and erases as one. */
export function addWalls(walls: Wall[], fresh: Wall[]): Wall[] {
  let out = walls
  for (let w of fresh) {
    for (;;) {
      const [at, a, z] = span(w)
      const over = out.find((o) => isDown(o) === isDown(w) && same(span(o)[0], at) && Math.min(span(o)[2], z) - Math.max(span(o)[1], a) > 0.005)
      if (!over) break
      w = wall(isDown(w), at, Math.min(a, span(over)[1]), Math.max(z, span(over)[2]))
      out = out.filter((o) => o !== over)
    }
    out = [...out, w]
  }
  return out
}

/** Move the chosen walls. Walls that end on them stretch, so rooms stay closed. */
export function moveWalls(walls: Wall[], chosen: number[], dx: number, dy: number): Wall[] {
  return walls.map((w, n) => {
    if (chosen.includes(n)) return [w[0] + dx, w[1] + dy, w[2] + dx, w[3] + dy].map(cm)
    const out = [...w]
    for (const k of [0, 2]) {
      const held = chosen.map((c) => walls[c]).filter((c) => isDown(c) !== isDown(w) && on(c, w[k], w[k + 1]))
      if (!held.length) continue
      if (isDown(w)) out[k + 1] = cm(w[k + 1] + dy)
      else out[k] = cm(w[k] + dx)
    }
    return out
  })
}

/** Give a wall another length by moving its far end, and whatever stands there. */
export function resizeWall(walls: Wall[], n: number, length: number): Wall[] {
  const w = walls[n], down = isDown(w)
  const [at, a, z] = span(w)
  const by = cm(length - (z - a))
  const [x, y] = down ? [at, z] : [z, at]
  const there = walls.flatMap((o, k) => (isDown(o) !== down && on(o, x, y) ? [k] : []))
  if (there.length) return moveWalls(walls, there, down ? 0 : by, down ? by : 0)
  return walls.map((o, k) => (k === n ? wall(down, at, a, cm(z + by)) : o))
}

/** The wall nearest to a point, if it is within `reach`. */
export function nearest(walls: Wall[], x: number, y: number, reach: number): number | null {
  let best: number | null = null
  walls.forEach((w, n) => {
    const [at, a, z] = span(w)
    const [across, along] = isDown(w) ? [x, y] : [y, x]
    const far = Math.hypot(across - at, Math.max(a - along, along - z, 0))
    if (far <= reach) { reach = far; best = n }
  })
  return best
}

/** Walls that a box touches. */
export const inside = (walls: Wall[], [x1, y1, x2, y2]: number[]) => walls.flatMap((w, n) =>
  (Math.max(w[0], w[2]) >= Math.min(x1, x2) && Math.min(w[0], w[2]) <= Math.max(x1, x2) && Math.max(w[1], w[3]) >= Math.min(y1, y2) && Math.min(w[1], w[3]) <= Math.max(y1, y2) ? [n] : []))

export const wallsOf = (s: string): Wall[] => (s ?? '').split(';').filter(Boolean).map((w) => w.split(',').map(Number)).filter((w) => w.length === 4)

/** Drawings of single floors, kept in one box of the form as "2=walls|3=walls". */
export const floorsOf = (s: string): Record<number, string> =>
  Object.fromEntries((s ?? '').split('|').filter(Boolean).map((p) => { const at = p.indexOf('='); return [Number(p.slice(0, at)), p.slice(at + 1)] }))
export const floorsText = (r: Record<number, string>) => Object.entries(r).map(([n, w]) => `${n}=${w}`).join('|')

/** The drawing a floor follows: its own, or the one for every floor, or the nearest floor that has one. */
export function planOf(common: string, own: Record<number, string>, floor: number): string {
  if (floor in own) return own[floor]
  if (common) return common
  const others = Object.keys(own).map(Number).filter((n) => own[n]).sort((a, b) => Math.abs(a - floor) - Math.abs(b - floor) || a - b)
  return others.length ? own[others[0]] : ''
}
