import type { Form } from './shared'

/** Gaps between column lines (m), how many storeys each room has (`tall`, for
 *  rooms with fewer than all of them) and the members sized by hand (mm). */
export interface Grid { xs: number[]; ys: number[]; floors: number; tall: Record<string, number>; sizes: Record<string, number[]> }

export interface Pick { kind: 'slab' | 'beam' | 'column'; id: string }

export const MAX_BAYS = 8
export const MAX_FLOORS = 10
export const [LOW, HIGH] = [2, 10]
const NEW_ROOM = 3.5

/** Column names as on a drawing: letters across, numbers down. */
export const nodeName = (i: number, j: number) => `${String.fromCharCode(65 + i)}${j + 1}`

export const floorName = (level: number) => (level === 1 ? 'Ground' : ['1st', '2nd', '3rd'][level - 2] ?? `${level - 1}th`)

const cm = (v: number) => Math.round(v * 100) / 100
const numbers = (s: string) => (s ?? '').split(',').map(Number).filter((n) => n > 0).slice(0, MAX_BAYS)
const spots = (g: Grid) => g.xs.flatMap((_, i) => g.ys.map((_, j) => [i, j] as const))

/** Storeys of the room at (i, j); 0 where there is none. */
export const storeys = (g: Grid, i: number, j: number) =>
  i < 0 || j < 0 || i >= g.xs.length || j >= g.ys.length ? 0 : Math.min(g.tall[`${i},${j}`] ?? g.floors, g.floors)

/** The form keeps the grid as text, like every other box, so it is saved the same way. */
export function gridOf(f: Form): Grid {
  const xs = numbers(f.xs), ys = numbers(f.ys)
  const floors = Math.min(Math.max(Math.round(Number(f.floors)) || 1, 1), MAX_FLOORS)
  const tall = Object.fromEntries((f.off ?? '').split(';').filter(Boolean).map((p) => p.split(',').map(Number)).map(([i, j, k]) => [`${i},${j}`, k || 0]))
  const sizes = Object.fromEntries((f.sizes ?? '').split(';').filter(Boolean).map((p) => p.split(':')).map(([id, s]) => [id, s.split('x').map(Number)]))
  const g = { xs: xs.length ? xs : [4], ys: ys.length ? ys : [4], floors, tall, sizes }
  return spots(g).some(([i, j]) => storeys(g, i, j)) ? g : { ...g, tall: {} }
}

export const offList = (g: Grid) => spots(g).filter(([i, j]) => storeys(g, i, j) < g.floors).map(([i, j]) => [i, j, storeys(g, i, j)])

export const gridText = (g: Grid): Form => ({
  xs: g.xs.join(','), ys: g.ys.join(','), floors: String(g.floors), off: offList(g).map((o) => o.join(',')).join(';'),
  sizes: Object.entries(g.sizes).map(([id, s]) => `${id}:${s.join('x')}`).join(';'),
})

/** Rename the hand-made sizes when column lines move to other letters or numbers. */
function rename(sizes: Grid['sizes'], axis: 'xs' | 'ys', to: (line: number) => number | null): Grid['sizes'] {
  const node = (n: string): [number, number] | null => {
    const at = [n.charCodeAt(0) - 65, Number(n.slice(1)) - 1] as [number, number]
    const k = axis === 'xs' ? 0 : 1
    const moved = to(at[k])
    if (moved === null) return null
    at[k] = moved
    return at
  }
  return Object.fromEntries(Object.entries(sizes).flatMap(([id, size]) => {
    const ends = id.split('-').map(node)
    if (ends.some((e) => !e)) return []
    // A beam that was cut in two, or joined to its neighbour, is sized again.
    if (ends.length === 2 && ends[1]![0] - ends[0]![0] + ends[1]![1] - ends[0]![1] !== 1) return []
    return [[ends.map((e) => nodeName(...e!)).join('-'), size]]
  }))
}

/** Rebuild one direction: `from[k]` is the old gap that new gap k copies its rooms from, or null for no rooms. */
function rebuild(g: Grid, axis: 'xs' | 'ys', gaps: number[], from: (number | null)[], line: (old: number) => number | null): Grid {
  const next: Grid = { ...g, [axis]: gaps, tall: {}, sizes: rename(g.sizes, axis, line) }
  for (const [i, j] of spots(next)) {
    const old = from[axis === 'xs' ? i : j]
    const h = old === null ? 0 : axis === 'xs' ? storeys(g, old, j) : storeys(g, i, old)
    if (h < g.floors) next.tall[`${i},${j}`] = h
  }
  return next
}

const steps = (n: number) => Array.from({ length: n }, (_, k) => k)

/** Drop outer strips that have no room left. */
function trim(g: Grid): Grid {
  for (const axis of ['xs', 'ys'] as const) {
    const n = g[axis].length
    const empty = (k: number) => spots(g).every(([i, j]) => (axis === 'xs' ? i : j) !== k || !storeys(g, i, j))
    if (n > 1 && empty(0)) return trim(rebuild(g, axis, g[axis].slice(1), steps(n - 1).map((k) => k + 1), (l) => (l ? l - 1 : null)))
    if (n > 1 && empty(n - 1)) return trim(rebuild(g, axis, g[axis].slice(0, -1), steps(n - 1), (l) => (l < n ? l : null)))
  }
  return g
}

/** Can a room go here? One strip outside the plan counts too. */
export const canAdd = (g: Grid, i: number, j: number) =>
  (i >= 0 && i < g.xs.length || g.xs.length < MAX_BAYS) && (j >= 0 && j < g.ys.length || g.ys.length < MAX_BAYS)
  && [[1, 0], [-1, 0], [0, 1], [0, -1]].some(([di, dj]) => storeys(g, i + di, j + dj) > 0)

/** Add a room on one floor, with the rooms it stands on. (i, j) may be one step outside the plan. */
export function addRoom(g: Grid, i: number, j: number, level: number): Grid {
  let next = g
  for (const [axis, at] of [['xs', i], ['ys', j]] as const) {
    const n = next[axis].length
    if (at < 0) next = rebuild(next, axis, [NEW_ROOM, ...next[axis]], [null, ...steps(n)], (l) => l + 1)
    if (at >= n) next = rebuild(next, axis, [...next[axis], NEW_ROOM], [...steps(n), null], (l) => l)
  }
  return { ...next, tall: { ...next.tall, [`${Math.max(i, 0)},${Math.max(j, 0)}`]: Math.max(level, storeys(next, Math.max(i, 0), Math.max(j, 0))) } }
}

/** Remove a room and those above it. Returns null if it is the last one. */
export function removeRoom(g: Grid, i: number, j: number, level: number): Grid | null {
  const next = { ...g, tall: { ...g.tall, [`${i},${j}`]: level - 1 } }
  return spots(next).some(([a, b]) => storeys(next, a, b)) ? trim(next) : null
}

/** Put a column line through the middle of a room, across its longer side. */
export function splitRoom(g: Grid, i: number, j: number): Grid | null {
  const order = (g.xs[i] >= g.ys[j] ? [['xs', i], ['ys', j]] : [['ys', j], ['xs', i]]) as ['xs' | 'ys', number][]
  for (const [axis, k] of order) {
    const gap = g[axis][k], n = g[axis].length
    if (gap < 2 * LOW || n >= MAX_BAYS) continue
    const half = cm(Math.round(gap / 2 * 10) / 10)
    return rebuild(g, axis, [...g[axis].slice(0, k), half, cm(gap - half), ...g[axis].slice(k + 1)], [...steps(k + 1), ...steps(n - k).map((s) => s + k)],
      (l) => (l > k ? l + 1 : l))
  }
  return null
}

/** Take out an inner column line, so the rooms on both sides become one. */
export function joinAt(g: Grid, axis: 'xs' | 'ys', line: number): Grid | null {
  const gaps = g[axis], both = cm(gaps[line - 1] + gaps[line])
  if (both > HIGH) return null
  const n = gaps.length
  const next = rebuild(g, axis, [...gaps.slice(0, line - 1), both, ...gaps.slice(line + 1)], [...steps(line), ...steps(n - line - 1).map((s) => s + line + 1)],
    (l) => (l === line ? null : l > line ? l - 1 : l))
  // The joined room is as tall as the taller of the two.
  for (const other of steps((axis === 'xs' ? g.ys : g.xs).length)) {
    const h = Math.max(...[line - 1, line].map((k) => (axis === 'xs' ? storeys(g, k, other) : storeys(g, other, k))))
    next.tall[axis === 'xs' ? `${line - 1},${other}` : `${other},${line - 1}`] = h
  }
  return next
}

/** More floors repeat the top one; fewer cut it off. */
export function setFloors(g: Grid, floors: number): Grid {
  const n = Math.min(Math.max(floors, 1), MAX_FLOORS)
  const tall = Object.fromEntries(spots(g).map(([i, j]) => [i, j, storeys(g, i, j)] as const).filter(([, , h]) => h < g.floors && h < n).map(([i, j, h]) => [`${i},${j}`, h]))
  return { ...g, floors: n, tall }
}

/** Give every floor above the rooms of this one. */
export const repeatUp = (g: Grid, level: number): Grid => ({ ...g, tall: Object.fromEntries(Object.entries(g.tall).filter(([, h]) => h < level)) })
