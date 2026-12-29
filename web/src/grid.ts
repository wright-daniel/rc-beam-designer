import type { Wall } from './api'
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
 *  - slants: "corner,i,j,p,q,s" of the empty cells i, j to p, q whose corner (tl, tr, bl, br) a slanted wall of storey s cuts off
 *  - bumps: "dir,i,j,s" of the outer beam that the room of storey s goes past, metres out, inside walls
 *  - sizes: members sized by hand (mm), and "slab"
 *  - heights: storeys with a height of their own (m)
 *  - goneColumns: "i,j", the storey from which the column is left out (1: all of it)
 *  - goneBeams: "dir,i,j,s"
 *  - lifts: from the ground to the top of the room
 *  - tanks: on the roof of the room, by "i,j"
 *  - stairs: from the floor of storey s up to the next
 *  - tieSet: beams in the ground put in (1) or taken out (0) by hand, by "dir,i,j" */
export interface Grid {
  xs: number[]; ys: number[]; floors: number; tall: Record<string, number>; open: Record<string, true>
  splits: Record<string, { dir: Dir; at: number }>; partitions: Record<string, number>; balconies: Record<string, number>; bumps: Record<string, number>; slants: Record<string, true>; sizes: Record<string, number[]>
  heights: Record<string, number>; goneColumns: Record<string, number>; goneBeams: Record<string, true>
  stairs: Record<string, StairWish>; lifts: Record<string, LiftWish>; tanks: Record<string, TankWish>; tieSet: Record<string, 0 | 1>
}

export interface Pick { kind: 'slab' | 'beam' | 'column' | 'balcony' | 'stair' | 'lift' | 'tank' | 'tie'; id: string }

/** A lift as the user asked for it. people: 0 for the usual size. count: lifts side by side, 1 when left out. at: m from the left or top wall
 *  of the room to its opening; left out, it stands in the corner that side says. */
export interface LiftWish { end: Wall; side: 0 | 1; people: number; walls?: 'concrete'; count?: number; at?: number }
/** A water tank as the user asked for it. litres: 0 for a day's water. */
export interface TankWish { litres: number; kind: 'plastic' | 'concrete' }
/** A stair as the user asked for it. width and landing in m, 0 for automatic. at: as for a lift; side is also the side of the first flight. */
export interface StairWish { kind: 'dog' | 'straight'; end: Wall; side: 0 | 1; width: number; landing: number; at?: number }

export const MAX_BAYS = 16
export const MAX_FLOORS = 10
export const [LOW, HIGH] = [1, 10]
/** Lines that carry no column may be this close, m. */
export const SMALLEST = 0.3
const NEW_ROOM = 3.5
export const NEW_BALCONY = 1.2
export const BALCONY_RANGE = [0.5, 2.5]

/** Column names as on a drawing: letters across, numbers down. */
export const nodeName = (i: number, j: number) => `${String.fromCharCode(65 + i)}${j + 1}`

export const floorName = (level: number) => (level === 1 ? 'Ground' : ['1st', '2nd', '3rd'][level - 2] ?? `${level - 1}th`)

const cm = (v: number) => Math.round(v * 100) / 100
const numbers = (s: string) => (s ?? '').split(',').map(Number).filter((n) => n > 0).slice(0, MAX_BAYS)
export const spots = (g: Grid) => g.xs.flatMap((_, i) => g.ys.map((_, j) => [i, j] as const))

/** Storeys of the room at (i, j); 0 where there is none. */
export const storeys = (g: Grid, i: number, j: number) =>
  i < 0 || j < 0 || i >= g.xs.length || j >= g.ys.length ? 0 : Math.min(g.tall[`${i},${j}`] ?? g.floors, g.floors)

export const isRoom = (g: Grid, i: number, j: number, s: number) => storeys(g, i, j) >= s && !g.open[`${i},${j},${s}`]

/** A room or the slab over it, from its first cell to its last. Cells with no beam between them are one room. */
export interface Room { i: number; j: number; p: number; q: number }

/** The rooms of a storey, open ones as well. Cells that together are not a rectangle stay apart, as in the engine. */
export function roomsOn(g: Grid, s: number): Room[] {
  const left = new Set(spots(g).filter(([i, j]) => storeys(g, i, j) >= s).map(([i, j]) => `${i},${j}`))
  const out: Room[] = []
  while (left.size) {
    const start = left.values().next().value!
    left.delete(start)
    const cells = [start.split(',').map(Number)]
    for (const [i, j] of cells) {
      for (const [a, b, edge] of [[i + 1, j, `y,${i + 1},${j}`], [i - 1, j, `y,${i},${j}`], [i, j + 1, `x,${i},${j + 1}`], [i, j - 1, `x,${i},${j}`]] as [number, number, string][]) {
        if (left.has(`${a},${b}`) && g.goneBeams[`${edge},${s}`]) {
          left.delete(`${a},${b}`)
          cells.push([a, b])
        }
      }
    }
    const [is, js] = [cells.map((c) => c[0]), cells.map((c) => c[1])]
    const r = { i: Math.min(...is), j: Math.min(...js), p: Math.max(...is), q: Math.max(...js) }
    if (cells.length === (r.p - r.i + 1) * (r.q - r.j + 1)) out.push(r)
    else out.push(...cells.map(([i, j]) => ({ i, j, p: i, q: j })))
  }
  return out
}
export const roomAt = (g: Grid, i: number, j: number, s: number): Room =>
  roomsOn(g, s).find((r) => i >= r.i && i <= r.p && j >= r.j && j <= r.q) ?? { i, j, p: i, q: j }
export const cellsOf = (r: Room) => Array.from({ length: r.p - r.i + 1 }, (_, a) => Array.from({ length: r.q - r.j + 1 }, (_, b) => [r.i + a, r.j + b] as const)).flat()
const sum = (gaps: number[], from: number, to: number) => cm(gaps.slice(from, to + 1).reduce((a, b) => a + b, 0))
/** Width and length of a room, m. */
export const sizeOf = (g: Grid, r: Room) => [sum(g.xs, r.i, r.p), sum(g.ys, r.j, r.q)]
export const roomName = (r: Room) => `${nodeName(r.i, r.j)}-${nodeName(r.p + 1, r.q + 1)}`

/** A beam between two grid points as entries for goneBeams, one for each piece between lines. */
export const piecesOf = (i: number, j: number, p: number, q: number, s: number): Record<string, true> =>
  Object.fromEntries(Array.from({ length: p - i + q - j }, (_, k) => [j === q ? `x,${i + k},${j},${s}` : `y,${i},${j + k},${s}`, true as const]))

/** The rooms on both sides of a beam line. */
export const beside = (dir: Dir, i: number, j: number) => (dir === 'x' ? [[i, j - 1], [i, j]] : [[i - 1, j], [i, j]])

/** Can a balcony hang here: a room on this floor, and only air on the other side? */
export function canHang(g: Grid, dir: Dir, i: number, j: number, s: number): boolean {
  const held = beside(dir, i, j).filter(([a, b]) => storeys(g, a, b) >= s - 1)
  return s >= 2 && held.length === 1 && isRoom(g, held[0][0], held[0][1], s)
}

/** Can the room of this floor go on past this beam: a room on one side, and none on the other? */
export const canStickOut = (g: Grid, dir: Dir, i: number, j: number, s: number) => beside(dir, i, j).filter(([a, b]) => storeys(g, a, b) >= s).length === 1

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
    bumps: Object.fromEntries(rows(f, 'bumps').map(([d, i, j, s, out]) => [`${d},${i},${j},${s}`, Number(out)])),
    slants: Object.fromEntries(rows(f, 'slants').map((r) => [r.join(','), true])),
    sizes: Object.fromEntries((f.sizes ?? '').split(';').filter(Boolean).map((p) => p.split(':')).map(([id, v]) => [id, v.split('x').map(Number)])),
    heights: Object.fromEntries(rows(f, 'heights').map(([s, m]) => [s, Number(m)])),
    goneColumns: Object.fromEntries(rows(f, 'goneColumns').map(([i, j, s]) => [`${i},${j}`, Number(s)])),
    goneBeams: Object.fromEntries(rows(f, 'goneBeams').map((r) => [r.join(','), true])),
    stairs: Object.fromEntries(rows(f, 'stairs').map(([i, j, s, kind, end, side, width, landing, at]) => [`${i},${j},${s}`, { kind, end, side: Number(side), width: Number(width), landing: Number(landing), ...(at && { at: Number(at) }) } as StairWish])),
    lifts: Object.fromEntries(rows(f, 'lifts').map(([i, j, end, side, people, walls, count, at]) => [`${i},${j}`, { end, side: Number(side), people: Number(people), ...(walls === 'concrete' && { walls }), ...(Number(count) > 1 && { count: Number(count) }), ...(at && { at: Number(at) }) } as LiftWish])),
    tanks: Object.fromEntries(rows(f, 'tanks').map(([i, j, litres, kind]) => [`${i},${j}`, { litres: Number(litres), kind } as TankWish])),
    tieSet: Object.fromEntries(rows(f, 'tieSet').map(([d, i, j, on]) => [`${d},${i},${j}`, Number(on) ? 1 : 0])),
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
    bumps: keep(g.bumps, (_, k) => { const [d, i, j, s] = k.split(','); return canStickOut(g, d as Dir, Number(i), Number(j), Number(s)) }),
    slants: keep(g.slants, (n) => n[5] <= g.floors && cellsOf({ i: n[1], j: n[2], p: n[3], q: n[4] }).every(([i, j]) => i < g.xs.length && j < g.ys.length && storeys(g, i, j) < n[5])),
    heights: keep(g.heights, ([s]) => s <= g.floors),
    goneColumns: Object.fromEntries(Object.entries(g.goneColumns).filter(([, s]) => s <= g.floors)),
    goneBeams: keep(g.goneBeams, (n) => n[3] <= g.floors),
    stairs: keep(g.stairs, ([i, j, s]) => isRoom(g, i, j, s)),
    lifts: keep(g.lifts, ([i, j]) => isRoom(g, i, j, 1)),
    tanks: keep(g.tanks, ([i, j]) => storeys(g, i, j) > 0),
    tieSet: keep(g.tieSet, ([, i, j]) => i <= g.xs.length && j <= g.ys.length),
  }
}

/** The end of a lift's row: only as long as it has to be, so that plain lifts read as they always did. */
const liftMore = (v: LiftWish) => (v.at !== undefined ? `,${v.walls ?? 'brick'},${v.count ?? 1},${v.at}` : (v.count ?? 1) > 1 ? `,${v.walls ?? 'brick'},${v.count}` : v.walls ? `,${v.walls}` : '')

export function gridText(raw: Grid): Form {
  const g = clean(raw)
  return {
    xs: g.xs.join(','), ys: g.ys.join(','), floors: String(g.floors),
    off: spots(g).filter(([i, j]) => storeys(g, i, j) < g.floors).map(([i, j]) => `${i},${j},${storeys(g, i, j)}`).join(';'),
    open: Object.keys(g.open).join(';'), splits: text(g.splits, (v: { dir: Dir; at: number }) => `,${v.dir},${v.at}`),
    partitions: text(g.partitions, (v: number) => `,${v}`), balconies: text(g.balconies, (v: number) => `,${v}`), bumps: text(g.bumps, (v: number) => `,${v}`), slants: Object.keys(g.slants).join(';'),
    sizes: Object.entries(g.sizes).map(([id, v]) => `${id}:${v.join('x')}`).join(';'),
    heights: text(g.heights, (v: number) => `,${v}`), goneColumns: text(g.goneColumns, (v: number) => `,${v}`), goneBeams: Object.keys(g.goneBeams).join(';'),
    stairs: text(g.stairs, (v: StairWish) => `,${v.kind},${v.end},${v.side},${v.width},${v.landing}${v.at === undefined ? '' : `,${v.at}`}`), lifts: text(g.lifts, (v: LiftWish) => `,${v.end},${v.side},${v.people}${liftMore(v)}`), tanks: text(g.tanks, (v: TankWish) => `,${v.litres},${v.kind}`), tieSet: text(g.tieSet, (v: number) => `,${v}`),
  }
}

/** A row of the form as the engine wants it: numbers, and letters as they are. */
export const listOf = (f: Form, k: string) => rows(f, k).map((r) => r.map((v) => (Number.isNaN(Number(v)) ? v : Number(v))))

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
    if (id === 'slab') return [[id, size]]
    const [name, inside] = id.split('/')
    const ends = name.split('-').map(node)
    if (ends.some((e) => !e)) return []
    // A beam that was cut in two, or joined to its neighbour, is sized again.
    const far = ([a, b]: number[][]) => b[0] - a[0] + b[1] - a[1]
    const was = name.split('-').map((n) => [n.charCodeAt(0) - 65, Number(n.slice(1)) - 1])
    if (ends.length === 2 && (!inside || inside === 't') && far(ends as number[][]) !== far(was)) return []
    return [[ends.map((e) => nodeName(...e!)).join('-') + (inside ? `/${inside}` : ''), size]]
  }))
}

/** Rebuild one direction: `from[k]` is the old gap that new gap k copies its rooms from, or null for no rooms. */
function rebuild(g: Grid, axis: 'xs' | 'ys', gaps: number[], from: (number | null)[], line: (old: number) => number | null): Grid {
  const next: Grid = { ...g, [axis]: gaps, tall: {}, open: {}, splits: {}, partitions: {}, balconies: {}, bumps: {}, slants: {}, goneColumns: {}, goneBeams: {}, stairs: {}, lifts: {}, tanks: {}, tieSet: {}, sizes: rename(g.sizes, axis, line) }
  for (const [i, j] of spots(next)) {
    const old = from[axis === 'xs' ? i : j]
    const [oi, oj] = axis === 'xs' ? [old, j] : [i, old]
    const h = oi === null || oj === null ? 0 : storeys(g, oi, oj)
    if (h < g.floors) next.tall[`${i},${j}`] = h
    if (oi !== null && oj !== null && g.lifts[`${oi},${oj}`] && from.indexOf(old) === (axis === 'xs' ? i : j)) next.lifts[`${i},${j}`] = g.lifts[`${oi},${oj}`]
    if (oi !== null && oj !== null && g.tanks[`${oi},${oj}`] && from.indexOf(old) === (axis === 'xs' ? i : j)) next.tanks[`${i},${j}`] = g.tanks[`${oi},${oj}`]
    const halves = from.filter((k) => k === old).length
    for (let s = 1; s <= h; s++) {
      const [to, was] = [`${i},${j},${s}`, `${oi},${oj},${s}`]
      if (g.open[was]) next.open[to] = true
      // A room cut by a new column line loses an extra beam that ran the same way.
      if (g.splits[was] && (halves === 1 || g.splits[was].dir !== (axis === 'xs' ? 'y' : 'x'))) next.splits[to] = g.splits[was]
      if (g.stairs[was] && from.indexOf(old) === (axis === 'xs' ? i : j)) next.stairs[to] = g.stairs[was]
      if (g.partitions[was]) next.partitions[to] = cm(g.partitions[was] / halves)
    }
  }
  for (const [k, s] of Object.entries(g.goneColumns)) {
    const [i, j] = k.split(',').map(Number)
    const to = line(axis === 'xs' ? i : j)
    if (to !== null) next.goneColumns[axis === 'xs' ? `${to},${j}` : `${i},${to}`] = s
  }
  /** Where an edge on one storey went. */
  const edge = (k: string) => {
    const [d, i, j, s] = k.split(',')
    const along = (d === 'x') === (axis === 'xs')
    const at = Number(axis === 'xs' ? i : j)
    const places = along ? from.flatMap((o, n) => (o === at ? [n] : [])) : [line(at)].filter((n) => n !== null)
    return places.map((n) => (axis === 'xs' ? `${d},${n},${j},${s}` : `${d},${i},${n},${s}`))
  }
  for (const [k, out] of Object.entries(g.balconies)) for (const to of edge(k)) next.balconies[to] = out
  for (const [k, out] of Object.entries(g.bumps)) for (const to of edge(k)) next.bumps[to] = out
  for (const k of Object.keys(g.slants)) {
    const [corner, ...n] = k.split(',')
    const [a, z] = axis === 'xs' ? [0, 2] : [1, 3]
    const [first, last] = [from.indexOf(Number(n[a])), from.lastIndexOf(Number(n[z]))]
    if (first < 0 || last < 0) continue
    n[a] = String(first)
    n[z] = String(last)
    next.slants[[corner, ...n].join(',')] = true
  }
  for (const k of Object.keys(g.goneBeams)) { // a beam that was cut in two comes back
    for (const to of edge(k)) next.goneBeams[to] = true
  }
  for (const [k, on] of Object.entries(g.tieSet)) for (const to of edge(`${k},0`)) next.tieSet[to.slice(0, -2)] = on
  return next
}

/** Take out the columns on a new line that would hold nothing: where it crosses the middle of a room. */
function clearLine(g: Grid, axis: 'xs' | 'ys', line: number): Grid {
  const goneColumns = { ...g.goneColumns }
  const other = axis === 'xs' ? g.ys : g.xs
  for (let n = 1; n < other.length; n++) {
    const [i, j] = axis === 'xs' ? [line, n] : [n, line]
    const across = axis === 'xs' ? [`x,${i - 1},${j}`, `x,${i},${j}`] : [`y,${i},${j - 1}`, `y,${i},${j}`]
    if (Array.from({ length: g.floors }, (_, k) => k + 1).every((s) => across.every((e) => g.goneBeams[`${e},${s}`]))) goneColumns[`${i},${j}`] = 1
  }
  return { ...g, goneColumns }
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

/** Places beside the plan of a storey where a room can go: next to one whole side of a room, or a gap between rooms.
 *  Cells may lie one step outside the plan. */
export function roomSpots(g: Grid, level: number): Room[] {
  const taken = new Set(spots(g).filter(([i, j]) => isRoom(g, i, j, level)).map(([i, j]) => `${i},${j}`))
  const out: Room[] = roomsOn(g, level).filter((r) => !isRoom(g, r.i, r.j, level)) // open floors: only columns there now
  for (const r of out) for (const [i, j] of cellsOf(r)) taken.add(`${i},${j}`)
  const near = [...roomsOn(g, level), ...(level > 1 ? roomsOn(g, level - 1) : [])]
  const fits = (r: Room) => cellsOf(r).every(([i, j]) => !taken.has(`${i},${j}`) && canAdd(g, i, j))
  const put = (r: Room) => { if (fits(r)) { out.push(r); for (const [i, j] of cellsOf(r)) taken.add(`${i},${j}`) } }
  if (level > 1) for (const r of roomsOn(g, level - 1)) put(r) // on top of the room below
  for (const r of near) {
    for (const way of [[1, 0], [-1, 0], [0, 1], [0, -1]]) {
      const gaps = way[0] ? g.xs : g.ys
      const start = way[0] ? (way[0] > 0 ? r.p + 1 : r.i - 1) : way[1] > 0 ? r.q + 1 : r.j - 1
      const step = way[0] + way[1]
      const strip = (end: number): Room => { const [a, z] = [Math.min(start, end), Math.max(start, end)]; return way[0] ? { i: a, j: r.j, p: z, q: r.q } : { i: r.i, j: a, p: r.p, q: z } }
      let end = start
      const free = (n: number) => cellsOf({ ...strip(n), ...(way[0] ? { i: n, p: n } : { j: n, q: n }) }).every(([i, j]) => !taken.has(`${i},${j}`) && !storeys(g, i, j))
      const wide = () => (end < 0 || end >= gaps.length ? NEW_ROOM : sum(gaps, Math.min(start, end), Math.max(start, end)))
      while (wide() < 2 && end + step >= 0 && end + step < gaps.length && free(end + step)) end += step
      // Only the first strip has to touch the plan.
      const spot = strip(end)
      if (cellsOf(strip(start)).every(([i, j]) => !taken.has(`${i},${j}`) && canAdd(g, i, j)) && cellsOf(spot).every(([i, j]) => !taken.has(`${i},${j}`))) {
        out.push(spot)
        for (const [i, j] of cellsOf(spot)) taken.add(`${i},${j}`)
      }
    }
  }
  return out
}

/** Add a room over several cells, with no beams or columns inside it. */
export function addRooms(g: Grid, r: Room, level: number, below: boolean): Grid {
  let next = g
  const [di, dj] = [r.i < 0 ? 1 : 0, r.j < 0 ? 1 : 0] // the plan moves over when a strip is added before it
  cellsOf(r).forEach(([i, j], n) => { next = addRoom(next, n ? i + di : i, n ? j + dj : j, level, below) })
  const at = { i: r.i + di, j: r.j + dj, p: r.p + di, q: r.q + dj }
  const goneBeams = { ...next.goneBeams }, goneColumns = { ...next.goneColumns }
  for (let s = 1; s <= level; s++) {
    for (const [i, j] of cellsOf(at)) {
      if (i < at.p) goneBeams[`y,${i + 1},${j},${s}`] = true
      if (j < at.q) goneBeams[`x,${i},${j + 1},${s}`] = true
    }
  }
  for (const [i, j] of cellsOf(at)) { // on the outer walls, where nothing else meets
    for (const [a, b] of [[i + 1, j], [i + 1, j + 1], [i, j + 1]]) {
      const around = [[a - 1, b - 1], [a, b - 1], [a - 1, b], [a, b]].filter(([c, d]) => storeys(next, c, d) > 0)
      if (around.length && around.every(([c, d]) => c >= at.i && c <= at.p && d >= at.j && d <= at.q) && around.length !== 1) goneColumns[`${a},${b}`] = 1
    }
  }
  return { ...next, goneBeams, goneColumns }
}

/** Remove a whole room. */
export function removeRooms(g: Grid, r: Room, level: number, above: boolean): Grid | null {
  const cells = cellsOf(r)
  if (above || storeys(g, r.i, r.j) <= level) { // all at once, as the plan shrinks when a strip is empty
    const tall = { ...g.tall }
    for (const [i, j] of cells) {
      let h = Math.min(level - 1, storeys(g, i, j))
      while (h > 0 && g.open[`${i},${j},${h}`]) h--
      tall[`${i},${j}`] = h
    }
    const next = clean({ ...g, tall })
    return spots(next).some(([a, b]) => storeys(next, a, b)) ? trim(next) : null
  }
  let next: Grid | null = g
  for (const [i, j] of cells) next = next && removeRoom(next, i, j, level, false)
  return next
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

/** How far from the first wall a split may go, in m: `line` is a line of columns, otherwise a beam. */
export const cutRange = (whole: number, line: boolean) => (line ? [LOW, cm(whole - LOW)] : [Math.ceil(whole * 8) / 100, Math.floor(whole * 92) / 100])

/** The way a split runs if none is chosen: across the longer side. */
export const usualDir = (g: Grid, r: Room): Dir => { const [w, l] = sizeOf(g, r); return l >= w ? 'x' : 'y' }

/** Cut one room in two on the given storeys, or take the cut out if it has one. `first`: m from the top or left wall. */
export function splitOne(g: Grid, r: Room, level: number, every: boolean, dir: Dir = usualDir(g, r), first?: number): Grid | null {
  const { i, j } = r
  const key = (s: number) => `${i},${j},${s}`
  const cut = !g.splits[key(level)]
  const whole = sizeOf(g, r)[dir === 'x' ? 1 : 0]
  if (cut && whole < 1.5) return null
  const splits = { ...g.splits }
  for (let s = every ? 1 : level; s <= (every ? storeys(g, i, j) : level); s++) {
    if (cut) splits[key(s)] = { dir, at: first ? Math.round((first / whole) * 1e4) / 1e4 : 0.5 }
    else delete splits[key(s)]
  }
  return { ...g, splits }
}

export interface Slant { key: string; from: [number, number]; to: [number, number]; square: [number, number]; beam: string; slab: string; cells: Room; level: number }

/** The triangles of floor behind slanted walls, named like the engine names them (building.py, slant_ends). */
export const slantsOf = (g: Grid): Slant[] => Object.keys(g.slants).map((key) => {
  const [corner, ...n] = key.split(',')
  const [i, j, p, q, level] = n.map(Number)
  const [left, right, up, down] = [i, p + 1, j, q + 1]
  const [from, to, square] = ({
    tl: [[left, down], [right, up], [right, down]], br: [[left, down], [right, up], [left, up]], tr: [[left, up], [right, down], [left, down]], bl: [[left, up], [right, down], [right, up]],
  } as Record<string, [number, number][]>)[corner]
  return { key, from, to, square, beam: `${nodeName(...from)}-${nodeName(...to)}/d`, slab: `${roomName({ i, j, p, q })}/v`, cells: { i, j, p, q }, level }
})

/** Cut the outer corner off a room with a slanted wall, on every floor. Null where it is not a corner room or the slab would be too sharp or large. */
export function cutCorner(g: Grid, r: Room): Grid | null {
  const h = storeys(g, r.i, r.j)
  const empty = (i: number, j: number) => storeys(g, i, j) === 0
  const inside = (i: number, j: number) => storeys(g, i, j) >= h
  const [wide, long] = sizeOf(g, r)
  const cells = cellsOf(r)
  const columns = cells.filter(([, j]) => j === r.j).map(([i]) => i), lines = cells.filter(([i]) => i === r.i).map(([, j]) => j)
  const up = columns.every((i) => empty(i, r.j - 1)), down = columns.every((i) => empty(i, r.q + 1)), left = lines.every((j) => empty(r.i - 1, j)), right = lines.every((j) => empty(r.p + 1, j))
  const held = (up ? columns.every((i) => inside(i, r.q + 1)) : columns.every((i) => inside(i, r.j - 1))) && (left ? lines.every((j) => inside(r.p + 1, j)) : lines.every((j) => inside(r.i - 1, j)))
  if (h < 1 || up === down || left === right || !held || cells.some(([i, j]) => storeys(g, i, j) !== h) || Object.keys(g.open).some((k) => cells.some(([i, j]) => k.startsWith(`${i},${j},`)))) return null
  if (Math.hypot(wide, long) > 7 || Math.min(wide, long) / Math.max(wide, long) < 0.35) return null
  const corner = `${up ? 't' : 'b'}${left ? 'l' : 'r'}`
  return clean({
    ...g, tall: { ...g.tall, ...Object.fromEntries(cells.map(([i, j]) => [`${i},${j}`, 0])) },
    slants: { ...g.slants, ...Object.fromEntries(Array.from({ length: h }, (_, k) => [`${corner},${r.i},${r.j},${r.p},${r.q},${k + 1}`, true as const])) },
  })
}

/** Back from a slanted wall to a whole room, on the floors that had the slant. id: of its beam or slab. */
export function squareCorner(g: Grid, id: string): Grid {
  const mine = slantsOf(g).filter((t) => t.beam === id || t.slab === id)
  if (!mine.length) return g
  const top = Math.max(...mine.map((t) => t.level))
  return clean({ ...g, slants: keep(g.slants, (_, k) => !mine.some((t) => t.key === k)), tall: { ...g.tall, ...Object.fromEntries(cellsOf(mine[0].cells).map(([i, j]) => [`${i},${j}`, top])) } })
}

/** Add or remove a balcony on this floor, or on every floor where one can hang. */
export function toggleBalcony(g: Grid, dir: Dir, i: number, j: number, level: number, every: boolean, out = NEW_BALCONY): Grid {
  const key = (s: number) => `${dir},${i},${j},${s}`
  const add = !g.balconies[key(level)]
  const balconies = { ...g.balconies }
  for (let s = every ? 2 : level; s <= (every ? g.floors : level); s++) {
    if (!add) delete balconies[key(s)]
    else if (canHang(g, dir, i, j, s)) balconies[key(s)] = out
  }
  return { ...g, balconies }
}

/** Put a column line through a room: the way it is asked for, or across its longer side. */
export function splitRoom(g: Grid, r: Room, dir?: Dir, first?: number): Grid | null {
  const [w, l] = sizeOf(g, r)
  for (const axis of (dir ? [dir === 'x' ? 'ys' : 'xs'] : w >= l ? ['xs', 'ys'] : ['ys', 'xs']) as ['xs' | 'ys']) {
    const [from, to] = axis === 'xs' ? [r.i, r.p] : [r.j, r.q]
    const room = sum(g[axis], from, to), n = g[axis].length
    if (room < 2 * LOW) continue
    const at = first ? cm(first) : cm(Math.round(room / 2 * 10) / 10)
    // Where a line already crosses the room close by, its beams come back.
    const line = Array.from({ length: to - from }, (_, k) => from + 1 + k).find((k) => Math.abs(sum(g[axis], from, k - 1) - at) < SMALLEST - 1e-9)
    if (line) return showLine(g, r, axis, line)
    if (n >= MAX_BAYS) continue
    let k = from
    while (sum(g[axis], from, k) < at) k++
    const gap = g[axis][k], half = cm(at - (k > from ? sum(g[axis], from, k - 1) : 0))
    return clearLine(rebuild(g, axis, [...g[axis].slice(0, k), half, cm(gap - half), ...g[axis].slice(k + 1)], [...steps(k + 1), ...steps(n - k).map((s) => s + k)],
      (l) => (l > k ? l + 1 : l)), axis, k + 1)
  }
  return null
}

/** Put the beams back on a line through a room, on every floor, with columns at their ends. */
function showLine(g: Grid, r: Room, axis: 'xs' | 'ys', line: number): Grid {
  const on = axis === 'xs' ? Array.from({ length: r.q - r.j + 1 }, (_, k) => `y,${line},${r.j + k},`) : Array.from({ length: r.p - r.i + 1 }, (_, k) => `x,${r.i + k},${line},`)
  const ends = axis === 'xs' ? [`${line},${r.j}`, `${line},${r.q + 1}`] : [`${r.i},${line}`, `${r.p + 1},${line}`]
  return { ...g, goneBeams: keep(g.goneBeams, (_, k) => !on.some((e) => k.startsWith(e))), goneColumns: keep(g.goneColumns, (_, k) => !ends.includes(k)) }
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

/** The stair in a room on storey s, under the cell it is kept by. */
export const stairIn = (g: Grid, r: Room, s: number) => cellsOf(r).map(([i, j]) => `${i},${j},${s}`).find((k) => g.stairs[k])

/** Storeys from which a stair in this room can go up to another floor: those with a room over them, or only the roof. */
export function stairStoreys(g: Grid, r: Room): number[] {
  const high = storeys(g, r.i, r.j)
  const all = Array.from({ length: high }, (_, k) => k + 1).filter((s) => isRoom(g, r.i, r.j, s))
  const under = all.filter((s) => s < high)
  return under.length ? under : all
}

/** Put a stair in a room on these storeys, or take it out there. */
export function setStair(g: Grid, r: Room, on: number[], wish: StairWish | null): Grid {
  const cells = new Set(cellsOf(r).map(([i, j]) => `${i},${j}`))
  const stairs = keep(g.stairs, ([i, j, s]) => !(cells.has(`${i},${j}`) && on.includes(s)))
  if (wish) for (const s of on) stairs[`${r.i},${r.j},${s}`] = wish
  return { ...g, stairs }
}

/** Stairs worth trying in a room, best first: half-way landing on an outer wall where a window fits, flights along the longer side. */
export function stairWishes(g: Grid, r: Room, s: number): StairWish[] {
  const [w, l] = sizeOf(g, r)
  const outer: Record<Wall, boolean> = { top: !isRoom(g, r.i, r.j - 1, s), bottom: !isRoom(g, r.i, r.q + 1, s), left: !isRoom(g, r.i - 1, r.j, s), right: !isRoom(g, r.p + 1, r.j, s) }
  const long = (e: Wall) => (e === 'top' || e === 'bottom') === l >= w
  const walls = (['top', 'bottom', 'left', 'right'] as Wall[]).sort((a, b) => Number(long(b)) - Number(long(a)) || Number(outer[b]) - Number(outer[a]))
  const at = (kind: StairWish['kind']) => walls.map((end): StairWish => ({ kind, end, side: (end === 'top' || end === 'bottom') ? (outer.left || !outer.right ? 0 : 1) : outer.top || !outer.bottom ? 0 : 1, width: 0, landing: 0 }))
  return [...at('dog'), ...at('straight')]
}

/** The cell under which the lift in this room is kept. */
export const liftIn = (g: Grid, r: Room) => cellsOf(r).map(([i, j]) => `${i},${j}`).find((k) => g.lifts[k])

/** Put a lift in a room, change it, or take it out. */
export function setLift(g: Grid, r: Room, wish: LiftWish | null): Grid {
  const had = liftIn(g, r)
  const lifts = keep(g.lifts, (_, k) => k !== had)
  if (wish) lifts[`${r.i},${r.j}`] = wish
  return { ...g, lifts }
}

/** Lifts worth trying in a room, best first: the usual size or a smaller one, with an outer wall behind it so that inner rooms lose nothing. */
export function liftWishes(g: Grid, r: Room): LiftWish[] {
  const outer: Record<Wall, boolean> = { top: !isRoom(g, r.i, r.j - 1, 1), bottom: !isRoom(g, r.i, r.q + 1, 1), left: !isRoom(g, r.i - 1, r.j, 1), right: !isRoom(g, r.p + 1, r.j, 1) }
  const walls = (['top', 'bottom', 'left', 'right'] as Wall[]).sort((a, b) => Number(outer[b]) - Number(outer[a]))
  return [0, 6, 4].flatMap((people) => walls.map((end): LiftWish => ({ end, side: (end === 'top' || end === 'bottom') ? (outer.left || !outer.right ? 0 : 1) : outer.top || !outer.bottom ? 0 : 1, people })))
}

/** The cell under which the tank on this room's roof is kept. */
export const tankIn = (g: Grid, r: Room) => cellsOf(r).map(([i, j]) => `${i},${j}`).find((k) => g.tanks[k])

/** Put a water tank on the roof of a room, change it, or take it off. */
export function setTank(g: Grid, r: Room, wish: TankWish | null): Grid {
  const had = tankIn(g, r)
  const tanks = keep(g.tanks, (_, k) => k !== had)
  if (wish) tanks[`${r.i},${r.j}`] = wish
  return { ...g, tanks }
}

/** Copy the walls, beams and balconies of storey `from` to storey `to`. */
function copyStorey(g: Grid, from: number, to: number): Grid {
  const copy = <T,>(r: Record<string, T>) => {
    const out = Object.fromEntries(Object.entries(r).filter(([k]) => !k.endsWith(`,${to}`)))
    for (const [k, v] of Object.entries(r)) if (k.endsWith(`,${from}`)) out[k.replace(/\d+$/, String(to))] = v
    return out
  }
  return { ...g, splits: copy(g.splits), partitions: copy(g.partitions), balconies: from >= 2 ? copy(g.balconies) : g.balconies, bumps: copy(g.bumps), slants: copy(g.slants), goneBeams: copy(g.goneBeams), stairs: copy(g.stairs) }
}

const stairsOn = (g: Grid, s: number) => Object.keys(g.stairs).some((k) => k.endsWith(`,${s}`))
/** Stairs end at the top floor, unless one went on to the roof before. */
const noRoofStair = (g: Grid, before: Grid): Grid => (stairsOn(before, before.floors) ? g : { ...g, stairs: keep(g.stairs, ([, , s]) => s < g.floors) })

/** More floors repeat the top one; fewer cut it off. */
export function setFloors(g: Grid, floors: number): Grid {
  const n = Math.min(Math.max(floors, 1), MAX_FLOORS)
  const tall = Object.fromEntries(spots(g).map(([i, j]) => [i, j, storeys(g, i, j)] as const).filter(([, , h]) => h < g.floors && h < n).map(([i, j, h]) => [`${i},${j}`, h]))
  let next: Grid = { ...g, floors: n, tall }
  for (let s = g.floors + 1; s <= n; s++) {
    const up = !stairsOn(next, s - 1) && s > 2 ? keep(next.stairs, ([, , k]) => k === s - 2) : {}
    next = copyStorey(next, s - 1, s)
    next.stairs = { ...next.stairs, ...Object.fromEntries(Object.entries(up).map(([k, v]) => [k.replace(/\d+$/, String(s - 1)), v])) }
    if (next.heights[s - 1]) next.heights = { ...next.heights, [s]: next.heights[s - 1] }
  }
  if (n < g.floors) { // columns that now hold nothing go too
    for (const [i, j] of spots(next)) {
      let h = storeys(next, i, j)
      while (h > 0 && next.open[`${i},${j},${h}`]) h--
      if (h < n) next.tall[`${i},${j}`] = h
    }
  }
  return clean(noRoofStair(next, g))
}

/** Give every floor above the rooms, walls and balconies of this one. */
export function repeatUp(g: Grid, level: number): Grid {
  const tall = Object.fromEntries(spots(g).filter(([i, j]) => !isRoom(g, i, j, level)).map(([i, j]) => [`${i},${j}`, Math.min(storeys(g, i, j), level - 1)]))
  let next: Grid = { ...g, tall, open: keep(g.open, ([, , s]) => s < level) }
  for (let s = level + 1; s <= g.floors; s++) next = copyStorey(next, level, s)
  return clean(noRoofStair(next, g))
}

/** Height of every storey, m. `usual` is used where none is set. */
export const heightsOf = (g: Grid, usual: number) => Array.from({ length: g.floors }, (_, k) => g.heights[k + 1] ?? usual)
