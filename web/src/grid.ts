import type { Form } from './shared'

export type Dir = 'x' | 'y'

/** Gaps between column lines (m) and what differs from room to room. Keys are
 *  "i,j" for a room and "i,j,s" for a room on storey s, counted from 1.
 *  - tall: how many storeys of frame a room has, if fewer than all
 *  - open: storeys with columns only, under a room higher up
 *  - splits: a wall that cuts the room in two, with a beam over it. dir is the
 *    way it runs, at the share of the room before it
 *  - partitions: metres of other walls, resting on the slab
 *  - balconies: "dir,i,j,s" of the outer edge they hang from, metres out
 *  - sizes: members sized by hand (mm) */
export interface Grid {
  xs: number[]; ys: number[]; floors: number; tall: Record<string, number>; open: Record<string, true>
  splits: Record<string, { dir: Dir; at: number }>; partitions: Record<string, number>; balconies: Record<string, number>; sizes: Record<string, number[]>
}

export interface Pick { kind: 'slab' | 'beam' | 'column' | 'balcony'; id: string }

export const MAX_BAYS = 8
export const MAX_FLOORS = 10
export const [LOW, HIGH] = [1, 10]
const NEW_ROOM = 3.5
export const NEW_BALCONY = 1.2

/** Column names as on a drawing: letters across, numbers down. */
export const nodeName = (i: number, j: number) => `${String.fromCharCode(65 + i)}${j + 1}`

export const floorName = (level: number) => (level === 1 ? 'Ground' : ['1st', '2nd', '3rd'][level - 2] ?? `${level - 1}th`)

const cm = (v: number) => Math.round(v * 100) / 100
const numbers = (s: string) => (s ?? '').split(',').map(Number).filter((n) => n > 0).slice(0, MAX_BAYS)
const spots = (g: Grid) => g.xs.flatMap((_, i) => g.ys.map((_, j) => [i, j] as const))

/** Storeys of the room at (i, j); 0 where there is none. */
export const storeys = (g: Grid, i: number, j: number) =>
  i < 0 || j < 0 || i >= g.xs.length || j >= g.ys.length ? 0 : Math.min(g.tall[`${i},${j}`] ?? g.floors, g.floors)

export const isRoom = (g: Grid, i: number, j: number, s: number) => storeys(g, i, j) >= s && !g.open[`${i},${j},${s}`]

/** The rooms on both sides of a beam line. */
export const beside = (dir: Dir, i: number, j: number) => (dir === 'x' ? [[i, j - 1], [i, j]] : [[i - 1, j], [i, j]])

/** Can a balcony hang here: a room on this floor, and only air on the other side? */
export function canHang(g: Grid, dir: Dir, i: number, j: number, s: number): boolean {
  const held = beside(dir, i, j).filter(([a, b]) => storeys(g, a, b) >= s - 1)
  return s >= 2 && held.length === 1 && isRoom(g, held[0][0], held[0][1], s)
}

const rows = (f: Form, k: string) => (f[k] ?? '').split(';').filter(Boolean).map((p) => p.split(','))
const text = (r: Record<string, unknown>, show: (v: never) => string) => Object.entries(r).map(([k, v]) => `${k}${show(v as never)}`).join(';')

/** The form keeps the grid as text, like every other box, so it is saved the same way. */
export function gridOf(f: Form): Grid {
  const xs = numbers(f.xs), ys = numbers(f.ys)
  const g: Grid = {
    xs: xs.length ? xs : [4], ys: ys.length ? ys : [4], floors: Math.min(Math.max(Math.round(Number(f.floors)) || 1, 1), MAX_FLOORS),
    tall: Object.fromEntries(rows(f, 'off').map(([i, j, k]) => [`${i},${j}`, Number(k) || 0])),
    open: Object.fromEntries(rows(f, 'open').map((r) => [r.join(','), true])),
    splits: Object.fromEntries(rows(f, 'splits').map(([i, j, s, dir, at]) => [`${i},${j},${s}`, { dir: dir as Dir, at: Number(at) }])),
    partitions: Object.fromEntries(rows(f, 'partitions').map(([i, j, s, m]) => [`${i},${j},${s}`, Number(m)])),
    balconies: Object.fromEntries(rows(f, 'balconies').map(([d, i, j, s, out]) => [`${d},${i},${j},${s}`, Number(out)])),
    sizes: Object.fromEntries((f.sizes ?? '').split(';').filter(Boolean).map((p) => p.split(':')).map(([id, v]) => [id, v.split('x').map(Number)])),
  }
  return spots(g).some(([i, j]) => storeys(g, i, j)) ? g : { ...g, tall: {} }
}

const keep = <T,>(r: Record<string, T>, ok: (n: number[], k: string) => boolean) =>
  Object.fromEntries(Object.entries(r).filter(([k]) => ok(k.split(',').map(Number), k))) as Record<string, T>

/** Forget what belonged to rooms that are gone. */
function clean(g: Grid): Grid {
  return {
    ...g,
    open: keep(g.open, ([i, j, s]) => storeys(g, i, j) > s),
    splits: keep(g.splits, ([i, j, s]) => storeys(g, i, j) >= s),
    partitions: keep(g.partitions, ([i, j, s]) => isRoom(g, i, j, s)),
    balconies: keep(g.balconies, (_, k) => { const [d, i, j, s] = k.split(','); return canHang(g, d as Dir, Number(i), Number(j), Number(s)) }),
  }
}

export function gridText(raw: Grid): Form {
  const g = clean(raw)
  return {
    xs: g.xs.join(','), ys: g.ys.join(','), floors: String(g.floors),
    off: spots(g).filter(([i, j]) => storeys(g, i, j) < g.floors).map(([i, j]) => `${i},${j},${storeys(g, i, j)}`).join(';'),
    open: Object.keys(g.open).join(';'), splits: text(g.splits, (v: { dir: Dir; at: number }) => `,${v.dir},${v.at}`),
    partitions: text(g.partitions, (v: number) => `,${v}`), balconies: text(g.balconies, (v: number) => `,${v}`),
    sizes: Object.entries(g.sizes).map(([id, v]) => `${id}:${v.join('x')}`).join(';'),
  }
}

/** A row of the form as the engine wants it: numbers, and letters as they are. */
export const listOf = (f: Form, k: string) => rows(f, k).map((r) => r.map((v) => (v === 'x' || v === 'y' ? v : Number(v))))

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
    const [name, inside] = id.split('/')
    const ends = name.split('-').map(node)
    if (ends.some((e) => !e)) return []
    // A beam that was cut in two, or joined to its neighbour, is sized again.
    if (ends.length === 2 && !inside && ends[1]![0] - ends[0]![0] + ends[1]![1] - ends[0]![1] !== 1) return []
    return [[ends.map((e) => nodeName(...e!)).join('-') + (inside ? '/s' : ''), size]]
  }))
}

/** Rebuild one direction: `from[k]` is the old gap that new gap k copies its rooms from, or null for no rooms. */
function rebuild(g: Grid, axis: 'xs' | 'ys', gaps: number[], from: (number | null)[], line: (old: number) => number | null): Grid {
  const next: Grid = { ...g, [axis]: gaps, tall: {}, open: {}, splits: {}, partitions: {}, balconies: {}, sizes: rename(g.sizes, axis, line) }
  for (const [i, j] of spots(next)) {
    const old = from[axis === 'xs' ? i : j]
    const [oi, oj] = axis === 'xs' ? [old, j] : [i, old]
    const h = oi === null || oj === null ? 0 : storeys(g, oi, oj)
    if (h < g.floors) next.tall[`${i},${j}`] = h
    const halves = from.filter((k) => k === old).length
    for (let s = 1; s <= h; s++) {
      const [to, was] = [`${i},${j},${s}`, `${oi},${oj},${s}`]
      if (g.open[was]) next.open[to] = true
      // A room cut by a new column line loses an extra beam that ran the same way.
      if (g.splits[was] && (halves === 1 || g.splits[was].dir !== (axis === 'xs' ? 'y' : 'x'))) next.splits[to] = g.splits[was]
      if (g.partitions[was]) next.partitions[to] = cm(g.partitions[was] / halves)
    }
  }
  for (const [k, out] of Object.entries(g.balconies)) {
    const [d, i, j, s] = k.split(',')
    const along = (d === 'x') === (axis === 'xs')
    const at = Number(axis === 'xs' ? i : j)
    const places = along ? from.flatMap((o, n) => (o === at ? [n] : [])) : [line(at)].filter((n) => n !== null)
    for (const n of places) next.balconies[axis === 'xs' ? `${d},${n},${j},${s}` : `${d},${i},${n},${s}`] = out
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

/** Add a room. (i, j) may be one step outside the plan. With `below`, the
 *  floors under it get the room too; without, they get only its columns. */
export function addRoom(g: Grid, i: number, j: number, level: number, below: boolean): Grid {
  let next = g
  for (const [axis, at] of [['xs', i], ['ys', j]] as const) {
    const n = next[axis].length
    if (at < 0) next = rebuild(next, axis, [NEW_ROOM, ...next[axis]], [null, ...steps(n)], (l) => l + 1)
    if (at >= n) next = rebuild(next, axis, [...next[axis], NEW_ROOM], [...steps(n), null], (l) => l)
  }
  const [a, b] = [Math.max(i, 0), Math.max(j, 0)]
  const had = storeys(next, a, b)
  const open = { ...next.open }
  for (let s = 1; s <= level; s++) {
    if (below || s === level) delete open[`${a},${b},${s}`]
    else if (s > had) open[`${a},${b},${s}`] = true
  }
  return { ...next, open, tall: { ...next.tall, [`${a},${b}`]: Math.max(level, had) } }
}

/** Remove a room: with `above`, the ones over it too; without, a room that
 *  carries others leaves its columns behind. Null if it is the last one. */
export function removeRoom(g: Grid, i: number, j: number, level: number, above: boolean): Grid | null {
  const key = `${i},${j}`
  if (!above && storeys(g, i, j) > level) {
    const next = { ...g, open: { ...g.open, [`${key},${level}`]: true as const } }
    return next
  }
  let h = level - 1
  while (h > 0 && g.open[`${key},${h}`]) h-- // columns that held nothing else
  const next = clean({ ...g, tall: { ...g.tall, [key]: h } })
  return spots(next).some(([a, b]) => storeys(next, a, b)) ? trim(next) : null
}

/** Cut one room in two on the given storeys, or take the cut out if it has one. */
export function splitOne(g: Grid, i: number, j: number, level: number, every: boolean): Grid | null {
  const key = (s: number) => `${i},${j},${s}`
  const cut = !g.splits[key(level)]
  const long = Math.max(g.xs[i], g.ys[j])
  if (cut && long < 2) return null
  const splits = { ...g.splits }
  for (let s = every ? 1 : level; s <= (every ? storeys(g, i, j) : level); s++) {
    if (cut) splits[key(s)] = { dir: g.ys[j] >= g.xs[i] ? 'x' : 'y', at: 0.5 }
    else delete splits[key(s)]
  }
  return { ...g, splits }
}

/** Add or remove a balcony on this floor, or on every floor where one can hang. */
export function toggleBalcony(g: Grid, dir: Dir, i: number, j: number, level: number, every: boolean): Grid {
  const key = (s: number) => `${dir},${i},${j},${s}`
  const add = !g.balconies[key(level)]
  const balconies = { ...g.balconies }
  for (let s = every ? 2 : level; s <= (every ? g.floors : level); s++) {
    if (!add) delete balconies[key(s)]
    else if (canHang(g, dir, i, j, s)) balconies[key(s)] = NEW_BALCONY
  }
  return { ...g, balconies }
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

/** Copy the walls, beams and balconies of storey `from` to storey `to`. */
function copyStorey(g: Grid, from: number, to: number): Grid {
  const copy = <T,>(r: Record<string, T>) => {
    const out = Object.fromEntries(Object.entries(r).filter(([k]) => !k.endsWith(`,${to}`)))
    for (const [k, v] of Object.entries(r)) if (k.endsWith(`,${from}`)) out[k.replace(/\d+$/, String(to))] = v
    return out
  }
  return { ...g, splits: copy(g.splits), partitions: copy(g.partitions), balconies: from >= 2 ? copy(g.balconies) : g.balconies }
}

/** More floors repeat the top one; fewer cut it off. */
export function setFloors(g: Grid, floors: number): Grid {
  const n = Math.min(Math.max(floors, 1), MAX_FLOORS)
  const tall = Object.fromEntries(spots(g).map(([i, j]) => [i, j, storeys(g, i, j)] as const).filter(([, , h]) => h < g.floors && h < n).map(([i, j, h]) => [`${i},${j}`, h]))
  let next: Grid = { ...g, floors: n, tall }
  for (let s = g.floors + 1; s <= n; s++) next = copyStorey(next, s - 1, s)
  if (n < g.floors) { // columns that now hold nothing go too
    for (const [i, j] of spots(next)) {
      let h = storeys(next, i, j)
      while (h > 0 && next.open[`${i},${j},${h}`]) h--
      if (h < n) next.tall[`${i},${j}`] = h
    }
  }
  return clean(next)
}

/** Give every floor above the rooms, walls and balconies of this one. */
export function repeatUp(g: Grid, level: number): Grid {
  const tall = Object.fromEntries(spots(g).filter(([i, j]) => !isRoom(g, i, j, level)).map(([i, j]) => [`${i},${j}`, Math.min(storeys(g, i, j), level - 1)]))
  let next: Grid = { ...g, tall, open: keep(g.open, ([, , s]) => s < level) }
  for (let s = level + 1; s <= g.floors; s++) next = copyStorey(next, level, s)
  return clean(next)
}

/** Walls of the sketch: [x1, y1, x2, y2] in m. */
export const wallsOf = (s: string): number[][] => (s ?? '').split(';').filter(Boolean).map((w) => w.split(',').map(Number)).filter((w) => w.length === 4)
