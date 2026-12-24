/** Walls of a drawing: [x1, y1, x2, y2] in m, running straight across, straight down or slanted. */
export type Wall = number[]

const cm = (v: number) => Math.round(v * 100) / 100
const same = (a: number, b: number) => Math.abs(a - b) < 0.005
export const isDown = (w: Wall) => same(w[0], w[2])
export const isSlant = (w: Wall) => !same(w[0], w[2]) && !same(w[1], w[3])
export const lengthOf = (w: Wall) => cm(Math.hypot(w[2] - w[0], w[3] - w[1]))
export const textOf = (walls: Wall[]) => walls.map((w) => w.map(cm).join(',')).join(';')

/** Position across, start and end. */
const span = (w: Wall) => (isDown(w) ? [w[0], Math.min(w[1], w[3]), Math.max(w[1], w[3])] : [w[1], Math.min(w[0], w[2]), Math.max(w[0], w[2])])
const wall = (down: boolean, at: number, a: number, z: number): Wall => (down ? [at, a, at, z] : [a, at, z, at])

/** How far a point is from a wall. */
export function away(w: Wall, x: number, y: number): number {
  const [dx, dy] = [w[2] - w[0], w[3] - w[1]]
  const t = Math.min(Math.max(((x - w[0]) * dx + (y - w[1]) * dy) / (dx * dx + dy * dy || 1), 0), 1)
  return Math.hypot(x - w[0] - t * dx, y - w[1] - t * dy)
}

/** Is the point on this wall? */
const on = (w: Wall, x: number, y: number) => {
  if (isSlant(w)) return away(w, x, y) < 0.02 // its points are rounded to the cm
  const [at, a, z] = span(w)
  const [across, along] = isDown(w) ? [x, y] : [y, x]
  return same(across, at) && along > a - 0.005 && along < z + 0.005
}

/** Add walls. One drawn over another becomes one wall, so that it moves and erases as one. */
export function addWalls(walls: Wall[], fresh: Wall[]): Wall[] {
  let out = walls
  for (let w of fresh) {
    if (isSlant(w)) {
      if (!out.some((o) => textOf([o]) === textOf([w]) || textOf([o]) === textOf([[w[2], w[3], w[0], w[1]]]))) out = [...out, w]
      continue
    }
    for (;;) {
      const [at, a, z] = span(w)
      const over = out.find((o) => !isSlant(o) && isDown(o) === isDown(w) && same(span(o)[0], at) && Math.min(span(o)[2], z) - Math.max(span(o)[1], a) > 0.005)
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
      if (isSlant(w)) { // its end goes where the wall under it goes
        if (chosen.some((c) => on(walls[c], w[k], w[k + 1]))) { out[k] = cm(w[k] + dx); out[k + 1] = cm(w[k + 1] + dy) }
        continue
      }
      const held = chosen.map((c) => walls[c]).filter((c) => (isSlant(c) || isDown(c) !== isDown(w)) && on(c, w[k], w[k + 1]))
      if (!held.length) continue
      if (isDown(w)) out[k + 1] = cm(w[k + 1] + dy)
      else out[k] = cm(w[k] + dx)
    }
    return out
  })
}

/** Move one end of a wall (0: left or top, 1: right or bottom) to another place along it, with whatever stands there. */
export function moveEnd(walls: Wall[], n: number, end: 0 | 1, to: number): Wall[] {
  const w = walls[n], down = isDown(w)
  if (isSlant(w)) return walls
  const [at, a, z] = span(w)
  const was = end ? z : a, by = cm(to - was)
  const [x, y] = down ? [at, was] : [was, at]
  const there = walls.flatMap((o, k) => (!isSlant(o) && isDown(o) !== down && on(o, x, y) ? [k] : []))
  if (there.length) return moveWalls(walls, there, down ? 0 : by, down ? by : 0)
  const tip = down ? [x, cm(to)] : [cm(to), y]
  return walls.map((o, k) => {
    if (k === n) return wall(down, at, end ? a : cm(to), end ? cm(to) : z)
    if (!isSlant(o)) return o
    return [0, 2].flatMap((q) => (same(o[q], x) && same(o[q + 1], y) ? tip : [o[q], o[q + 1]])) // a slanted wall that starts here comes along
  })
}

/** Give a wall another length. `end` is the one that moves; the other stays where it is. */
export function resizeWall(walls: Wall[], n: number, length: number, end: 0 | 1 = 1): Wall[] {
  const w = walls[n]
  if (isSlant(w)) { // it keeps its slope
    const first = w[0] < w[2] ? 0 : 2, from = end ? first : 2 - first, k = length / lengthOf(w)
    const tip = [w[from] + (w[2 - from] - w[from]) * k, w[from + 1] + (w[3 - from] - w[from + 1]) * k].map(cm)
    return walls.map((o, q) => (q === n ? [w[from], w[from + 1], ...tip] : o))
  }
  const [, a, z] = span(w)
  return moveEnd(walls, n, end, end ? a + length : z - length)
}

/** Where walls that run the other way meet or cross this one, between its ends. */
const cuts = (walls: Wall[], w: Wall) => {
  const [at, a, z] = span(w)
  const crossed = walls.filter(isSlant).flatMap((o) => {
    const [p, q] = isDown(w) ? [[o[0], o[1]], [o[2], o[3]]] : [[o[1], o[0]], [o[3], o[2]]] // across and along this wall
    if ((p[0] - at) * (q[0] - at) > 1e-9) return []
    const x = cm(p[1] + ((q[1] - p[1]) * (at - p[0])) / (q[0] - p[0]))
    return x > a + 0.005 && x < z - 0.005 ? [x] : []
  })
  return [...new Set([...crossed, ...walls.filter((o) => !isSlant(o) && isDown(o) !== isDown(w)).flatMap((o) => {
    const [x, from, to] = span(o)
    return x > a + 0.005 && x < z - 0.005 && at > from - 0.005 && at < to + 0.005 ? [x] : []
  })])].sort((p, q) => p - q)
}

/** Cut away the piece of a wall at a point, up to the walls that cross it. Null where none does. */
export function trimWall(walls: Wall[], n: number, x: number, y: number): { piece: Wall; walls: Wall[] } | null {
  const w = walls[n], down = isDown(w)
  if (isSlant(w)) return null
  const [at, a, z] = span(w)
  const at2 = cuts(walls, w)
  if (!at2.length) return null
  const along = down ? y : x
  const from = at2.filter((c) => c <= along).pop() ?? a, to = at2.find((c) => c > along) ?? z
  const rest = [[a, from], [to, z]].filter(([p, q]) => q - p > 0.005).map(([p, q]) => wall(down, at, p, q))
  return { piece: wall(down, at, from, to), walls: walls.flatMap((o, k) => (k === n ? rest : [o])) }
}

/** Lengthen a wall, at the end nearest the point, to the next wall in its way. Null where there is none. */
export function extendWall(walls: Wall[], n: number, x: number, y: number): { piece: Wall; walls: Wall[] } | null {
  const w = walls[n], down = isDown(w)
  if (isSlant(w)) return null
  const [at, a, z] = span(w)
  const late = (down ? y : x) > (a + z) / 2, end = late ? z : a
  const ahead = walls.flatMap((o, k) => {
    if (k === n || isSlant(o)) return []
    const [p, from, to] = span(o)
    if (isDown(o) !== down) return at > from - 0.005 && at < to + 0.005 ? [p] : []
    return same(p, at) ? [late ? from : to] : []
  }).filter((p) => (late ? p > end + 0.005 : p < end - 0.005)).sort((p, q) => Math.abs(p - end) - Math.abs(q - end))
  if (!ahead.length) return null
  return { piece: wall(down, at, Math.min(end, ahead[0]), Math.max(end, ahead[0])), walls: walls.map((o, k) => (k === n ? wall(down, at, late ? a : ahead[0], late ? ahead[0] : z) : o)) }
}

const STUB = 0.6 // m of wall past a corner that goes when the corner is joined

/** Bring the end of a wall to a point on its line. A wall that runs well past the point stays: that is a T. */
function reach(walls: Wall[], w: Wall, to: number): Wall {
  const down = isDown(w), [at, a, z] = span(w)
  if (to < a) return wall(down, at, to, z)
  if (to > z) return wall(down, at, a, to)
  const [first, last] = [Math.min(...cuts(walls, w), to), Math.max(...cuts(walls, w), to)]
  if (z - to <= STUB && last <= to + 0.005 && z - to <= to - a) return wall(down, at, a, to)
  if (to - a <= STUB && first >= to - 0.005) return wall(down, at, to, z)
  return w
}

/**
 * Join walls. Two that run the same way become one; two that do not get a
 * corner. Of three or more, only ends up to 1 m apart are closed. The answer
 * is the walls with the joined ones chosen, or what stands in the way.
 */
export function joinWalls(walls: Wall[], chosen: number[]): { walls: Wall[]; ids: number[] } | string {
  if (chosen.some((n) => isSlant(walls[n]))) return 'A slanted wall cannot be joined like this. Draw it from corner to corner, or move its ends by drawing it again.'
  let all = walls
  let mine = chosen.map((n) => walls[n])
  const two = mine.length === 2
  const swap = (from: Wall, to: Wall) => { all = all.map((w) => (w === from ? to : w)); mine = mine.map((w) => (w === from ? to : w)) }
  let done = false
  for (let i = 0; i < mine.length; i += 1) {
    for (let j = i + 1; j < mine.length; j += 1) {
      const p = mine[i], q = mine[j]
      const [at, a, z] = span(p), [at2, a2, z2] = span(q)
      if (isDown(p) === isDown(q)) {
        const apart = Math.max(a, a2) - Math.min(z, z2)
        if (Math.abs(at - at2) > (two ? 1 : 0.005) || (!two && apart > 1)) {
          if (two) return 'These two run side by side. Move one onto the line of the other first.'
          continue
        }
        const k = all.indexOf(q), by = cm(at - at2)
        const moved = by ? moveWalls(all, [k], isDown(q) ? by : 0, isDown(q) ? 0 : by) : all
        mine = mine.map((w) => moved[all.indexOf(w)])
        all = moved
        const [one, other] = [mine[i], mine[j]]
        const whole = wall(isDown(one), at, Math.min(a, a2), Math.max(z, z2))
        all = all.filter((w) => w !== other)
        mine = mine.filter((w) => w !== other)
        swap(one, whole)
        done = true
        j = i
      } else {
        const far = (v: number, from: number, to: number) => Math.max(from - v, v - to, 0)
        if (!two && Math.max(far(at2, a, z), far(at, a2, z2)) > 1) continue
        const [p2, q2] = [reach(all, p, at2), reach(all, q, at)]
        if (textOf([p2, q2]) === textOf([p, q])) continue
        swap(p, p2)
        swap(q, q2)
        done = true
      }
    }
  }
  if (!done) return two ? 'These two are joined already.' : 'Nothing to join: no two ends are within 1 m of each other.'
  return { walls: all, ids: mine.map((w) => all.indexOf(w)) }
}

/** Gaps up to this many m are closed by themselves. It is less than a door, so an opening someone meant stays open. */
export const NEAR = 0.6

/**
 * Add walls and close the small gaps between them and the walls that stand
 * already: ends that stop short of a wall, of a corner or of the next wall in
 * their line. `closed` is how many gaps that were.
 */
export function addJoined(walls: Wall[], fresh: Wall[]): { walls: Wall[]; closed: number } {
  const old = walls.map((w) => [...w]), mine = fresh.map((w) => [...w])
  let closed = 0
  const point = (w: Wall, end: number) => { const [at, a, z] = span(w); const u = end ? z : a; return isDown(w) ? [at, u] : [u, at] }
  const free = (w: Wall, end: number) => { const [x, y] = point(w, end); return ![...old, ...mine].some((o) => o !== w && on(o, x, y)) }
  const set = (w: Wall, a: number, z: number) => { wall(isDown(w), span(w)[0], a, z).forEach((v, k) => { w[k] = cm(v) }) }
  const grow = (w: Wall, end: number, to: number) => { const [, a, z] = span(w); if (end ? to > z : to < a) set(w, end ? a : to, end ? to : z) }
  const close = (w: Wall, end: number, others: Wall[]) => {
    if (isSlant(w) || !free(w, end)) return
    const [at, a, z] = span(w), here = end ? z : a
    const ahead = (to: number) => (end ? to - here : here - to)
    let best: { far: number; to: number; whole?: number; other?: Wall } | null = null
    for (const o of others) {
      if (o === w || isSlant(o)) continue
      const [p, from, till] = span(o)
      const to = isDown(o) !== isDown(w) ? p : end ? from : till
      const aside = isDown(o) !== isDown(w) ? Math.max(from - at, at - till, 0) : Math.abs(p - at) < 0.005 ? 0 : Infinity
      const far = Math.max(ahead(to), aside)
      if (ahead(to) > -0.005 && far <= NEAR + 0.005 && (!best || far < best.far)) best = { far, to, whole: isDown(o) === isDown(w) ? (end ? till : from) : undefined, other: aside ? o : undefined }
    }
    if (!best) return
    grow(w, end, best.whole ?? best.to) // over the whole of a wall in the same line, so that the two become one
    if (best.other) for (const e of [0, 1]) grow(best.other, e, at) // the other one stops short of the corner too
    closed += 1
  }
  for (const w of mine) for (const end of [0, 1]) close(w, end, [...old, ...mine])
  for (const w of old) for (const end of [0, 1]) close(w, end, mine)
  return { walls: addWalls(old, mine), closed }
}

/** This wall and all that hang together with it. */
export function connected(walls: Wall[], n: number): number[] {
  const got = [n]
  const touch = (p: Wall, q: Wall) => {
    if (isSlant(p) || isSlant(q)) return on(p, q[0], q[1]) || on(p, q[2], q[3]) || on(q, p[0], p[1]) || on(q, p[2], p[3])
    const [at, a, z] = span(p), [at2, a2, z2] = span(q)
    return isDown(p) === isDown(q) ? same(at, at2) && Math.max(a, a2) <= Math.min(z, z2) + 0.005
      : at2 > a - 0.005 && at2 < z + 0.005 && at > a2 - 0.005 && at < z2 + 0.005
  }
  for (const g of got) walls.forEach((w, k) => { if (!got.includes(k) && touch(walls[g], w)) got.push(k) })
  return got
}

/** The wall nearest to a point, if it is within `reach`. */
export function nearest(walls: Wall[], x: number, y: number, reach: number): number | null {
  let best: number | null = null
  walls.forEach((w, n) => {
    const far = away(w, x, y)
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
