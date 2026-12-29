import { useRef, useState } from 'react'
import type { KeyboardEvent, PointerEvent } from 'react'
import type { BuildingBeam, BuildingLoads, Stair } from './api'
import { HIGH, LOW, NEW_BALCONY, SMALLEST, addRooms, beside, canHang, canStickOut, cutRange, floorName, isRoom, joinAt, nodeName, removeRooms, roomName, roomAt, roomSpots, roomsOn, sizeOf, slantsOf, splitOne, splitRoom, liftIn, stairIn, storeys, tankIn, toggleBalcony, usualDir } from './grid'
import type { Dir, Grid, Pick, Room, Slant } from './grid'
import { wellLines } from './liftDrawing'
import { dropAt, flat, nudge, roomOf } from './placing'
import type { Drop, Standing } from './placing'
import { fits, planLines, placer } from './stairShape'
import { edgeOf, footingsOf, liftPart, lookOf, partKey } from './status'
import type { Parts } from './status'

const FOOT = 40 // room for the size boxes below the plan and to its right
const SIDE = 62
const SNAP = 0.1
const RING = 1.6 // m, the strip outside the plan where a new room or balcony can go

export type Tool = 'loads' | 'rooms' | 'split' | 'balcony' | 'stair' | 'lift' | 'tank'
type Axis = 'xs' | 'ys'

/** Every change says what it did, for the list of steps. Changes with the same key in a row are one step. */
export type Edit = (g: Grid, label: string, key?: string) => void

let drags = 0
/** The last press on a stair or lift was a drag, not a tap. */
let slid = false

const cm = (v: number) => Math.round(v * 100) / 100
/** Lines closer than the usual least gap may stay that close. */
const least = (gap: number) => Math.min(LOW, cm(gap))
const lineName = (axis: Axis, n: number) => (axis === 'xs' ? String.fromCharCode(65 + n) : String(n + 1))
const area = (g: Grid) => g.xs.reduce((sum, gx, i) => sum + g.ys.reduce((s, gy, j) => s + gx * gy * storeys(g, i, j), 0), 0)

/** One gap between column lines, typed in place. */
function Gap({ value, low, label, style, onChange }: { value: number; low: number; label: string; style: { left: string; top: string }; onChange: (v: number) => void }) {
  const [draft, setDraft] = useState<string | null>(null)
  const ok = (v: number) => v >= low && v <= HIGH
  return (
    <input className="gap" type="number" inputMode="decimal" step={SNAP} min={low} max={HIGH} aria-label={label} style={style} value={draft ?? String(value)}
      aria-invalid={draft !== null && !ok(Number(draft))} title={`${low} to ${HIGH} m`} onFocus={(e) => e.target.select()} onBlur={() => setDraft(null)}
      onKeyDown={(e) => { if (e.key === 'Enter') e.currentTarget.blur() }}
      onChange={(e) => { setDraft(e.target.value); if (ok(Number(e.target.value))) onChange(Math.round(Number(e.target.value) * 100) / 100) }} />
  )
}

/** The lines with a column on them, and the outer ones. All lines until the engine has answered. */
function linesWith(loads: BuildingLoads | null, axis: 0 | 1, count: number): number[] {
  const on = new Set(loads?.columns.map((c) => c.at[axis]))
  return Array.from({ length: count }, (_, n) => n).filter((n) => !loads || n === 0 || n === count - 1 || on.has(n))
}

/** The plan of one floor: type or drag its sizes, tap a part to see its loads, or change rooms and balconies. */
export function Plan({ grid, level, loads, picked, onPick, onGrid, tool, wide, wholeLine, cut: want, hangOut, parts, sketch, say, ground, onStair, onLift, onTank, onPlace }: {
  grid: Grid; level: number; loads: BuildingLoads | null; picked: Pick | null; onPick: (p: Pick) => void; onGrid: Edit; tool: Tool
  /** Edits reach the other floors too. */
  wide: boolean
  /** Splitting puts in a line of columns through the whole building. */
  wholeLine: boolean
  /** The way a new split runs and its distance from the first wall, m; blank for the usual way and the middle. */
  cut: { dir: Dir | ''; first: number | null }
  /** Depth of a new balcony, m. */
  hangOut: number
  parts: Parts
  /** Walls from the sketch, moved to this plan. */
  sketch: number[][]; say: (s: string) => void
  /** Show what is in the ground: footings, and the beams between the columns there. */
  ground: boolean
  /** Put a stair in this room, or take it out. */
  onStair: (r: Room) => void
  onLift: (r: Room) => void
  onTank: (r: Room) => void
  /** Move a stair or lift that stands already. */
  onPlace: (s: Standing, to: Drop) => void
}) {
  const svg = useRef<SVGSVGElement>(null)
  const [drag, setDrag] = useState<{ axis: Axis; line: number; key: string } | null>(null)
  // A stair or lift under the finger. It only counts as moving after a few pixels, so that a tap still picks it.
  const [mover, setMover] = useState<{ s: Standing; from: [number, number]; off: [number, number]; to: Drop | string | null } | null>(null)
  const at = (gaps: number[]) => gaps.reduce((out, g) => [...out, out[out.length - 1] + g], [0])
  const X = at(grid.xs), Y = at(grid.ys)
  const W = X[X.length - 1], H = Y[Y.length - 1]
  const hung = [...Object.entries(grid.balconies), ...Object.entries(grid.bumps)].filter(([key]) => key.endsWith(`,${level}`)).map(([, out]) => out)
  // Pile caps are wide: leave room for all of them.
  const capped = loads?.piles && level === 1 && tool === 'loads' ? Math.max(0, ...[...(parts?.values() ?? [])].flatMap((p) => (p.piles && p.rect ? [-p.rect[0], -p.rect[1], p.rect[2] - W, p.rect[3] - H] : []))) : 0
  const ring = tool === 'rooms' || tool === 'balcony' ? RING : Math.max(hung.length ? Math.max(...hung) + 0.2 : 0, capped)
  const k = Math.min(440 / (W + 2 * ring), 440 / (H + 2 * ring))
  // Only lines with a column on them get a circle and a size box. The others end a wall somewhere, and move with their neighbours.
  const shown = { xs: linesWith(loads, 0, X.length), ys: linesWith(loads, 1, Y.length) }
  /** Circles that would overlap go in a second row. */
  const second = (at: number[], on: number[]) => {
    const out = new Set<number>()
    on.forEach((n, m) => { if (m && !out.has(on[m - 1]) && (at[n] - at[on[m - 1]]) * k < 23) out.add(n) })
    return out
  }
  const low = { xs: second(X, shown.xs), ys: second(Y, shown.ys) }
  const PAD = low.xs.size || low.ys.size ? 58 : 34
  const x = (v: number) => PAD + (v + ring) * k, y = (v: number) => PAD + (v + ring) * k
  const width = x(W + ring) + SIDE, height = y(H + ring) + FOOT
  const floor = `${floorName(level).toLowerCase()} floor`
  const cutting = tool === 'split' && wholeLine
  const is = (kind: Pick['kind'], id: string) => picked?.kind === kind && picked.id === id

  /** Set the distance between two lines; lines between them keep their share. */
  function setGap(axis: Axis, i: number, to: number, v: number) {
    const at = axis === 'xs' ? X : Y
    const was = at[to] - at[i]
    const gaps = grid[axis].map((g, n) => (n >= i && n < to ? Math.max(Math.round((g * v / was) * 100) / 100, SMALLEST) : g))
    gaps[to - 1] = Math.max(Math.round((v - gaps.slice(i, to - 1).reduce((a, b) => a + b, 0)) * 100) / 100, SMALLEST)
    onGrid({ ...grid, [axis]: gaps }, `${lineName(axis, i)} to ${lineName(axis, to)}: ${v} m`, `gap-${axis}-${i}`)
  }

  /** Move one line; an inner line keeps the building's size, the last one changes it. */
  function move(axis: Axis, line: number, to: number, key: string) {
    const gaps = [...grid[axis]]
    const before = at(gaps)[line - 1]
    const last = line === gaps.length
    const both = gaps[line - 1] + (gaps[line] ?? 0)
    const least = Math.min(LOW, gaps[line - 1], gaps[line] ?? LOW) // lines that are close already may stay close
    let gap = Math.min(Math.max(Math.round((to - before) / SNAP) * SNAP, least), HIGH)
    if (!last) gap = Math.min(Math.max(gap, both - HIGH), both - least)
    gap = Math.round(gap * 100) / 100
    if (gap === gaps[line - 1] || gap < least) return
    gaps[line - 1] = gap
    if (!last) gaps[line] = Math.round((both - gap) * 100) / 100
    onGrid({ ...grid, [axis]: gaps }, `Moved line ${lineName(axis, line)}`, key)
  }

  const under = (e: PointerEvent) => new DOMPoint(e.clientX, e.clientY).matrixTransform(svg.current!.getScreenCTM()!.inverse())
  const metres = (p: { x: number; y: number }) => [(p.x - PAD) / k - ring, (p.y - PAD) / k - ring]
  function onMove(e: PointerEvent) {
    if (mover && svg.current) {
      if (!slid && Math.hypot(e.clientX - mover.from[0], e.clientY - mover.from[1]) < 6) return
      if (!slid) svg.current.setPointerCapture(e.pointerId)
      slid = true
      const [u, v] = metres(under(e))
      return setMover({ ...mover, to: dropAt(grid, mover.s, level, u - mover.off[0], v - mover.off[1]) })
    }
    if (!drag || !svg.current) return
    const p = under(e)
    move(drag.axis, drag.line, ((drag.axis === 'xs' ? p.x : p.y) - PAD) / k - ring, drag.key)
  }

  function letGo() {
    setDrag(null)
    setMover(null)
    if (!mover || !slid || !mover.to) return
    if (typeof mover.to === 'string') return say(mover.to)
    onPlace(mover.s, mover.to)
  }
  /** Tap to pick a stair or lift, drag it to another place, or move it with the arrow keys. */
  const movable = (s: Standing, act: () => void) => {
    const pick = press(() => { if (!slid) act() })
    const [a, b, c, d] = placer(s, X, Y).rect(0, s.run, 0, s.zone)
    return {
      ...pick, className: 'movable',
      onPointerDown: (e: PointerEvent) => {
        if (e.button) return
        slid = false
        const [u, v] = metres(under(e))
        setMover({ s, from: [e.clientX, e.clientY], off: [u - (a + c) / 2, v - (b + d) / 2], to: null })
      },
      onKeyDown: (e: KeyboardEvent) => {
        slid = false
        const way = ({ ArrowLeft: -1, ArrowRight: 1, ArrowUp: -1, ArrowDown: 1 } as const)[e.key]
        if (!way || flat(s.end) !== (e.key === 'ArrowLeft' || e.key === 'ArrowRight')) return pick.onKeyDown(e)
        e.preventDefault()
        const r = roomOf(s), [w, h] = sizeOf(grid, r), across = flat(s.end) ? w : h
        const start = nudge(s.start, way, s.zone, across)
        if (start !== s.start) onPlace(s, { room: r, end: s.end, start, zone: s.zone, run: s.run, across, joins: false })
      },
    }
  }

  function split(r: Room, id: string) {
    const { i, j } = r
    const [across, down] = sizeOf(grid, r)
    const dir = want.dir || (wholeLine && want.first === null ? undefined : wholeLine ? (across >= down ? 'y' : 'x') : usualDir(grid, r))
    const first = want.first ?? undefined
    if (first !== undefined && dir && (wholeLine || !grid.splits[`${i},${j},${level}`])) {
      const [low, high] = cutRange(dir === 'x' ? down : across, wholeLine)
      if (first < low || first > high) {
        return say(high < low ? `This room is too small to split that way.` : `In this room the first part can be ${low} to ${high} m, not ${first} m.`)
      }
    }
    if (wholeLine) {
      const next = splitRoom(grid, r, dir, first)
      if (!next) return say(`A room must be at least ${2 * LOW} m long to split.`)
      onGrid(next, `New column line through ${id}`)
      return say('Split in two. The new line of columns runs through the whole building.')
    }
    const next = splitOne(grid, r, level, wide, dir, first)
    if (!next) return say('This room is too small to split.')
    const joined = !!grid.splits[`${i},${j},${level}`]
    onGrid(next, `${joined ? 'Joined' : 'Split'} room ${id}, ${wide ? 'every floor' : floor}`)
    say(joined ? 'The two halves are one room again.'
      : 'Only this room is split. The new beam rests on the beams at its ends, so it needs no columns. Under Parts, tap it to move or turn it.')
  }

  function room(r: Room, id: string) {
    const { i, j } = r
    const had = storeys(grid, i, j)
    if (isRoom(grid, i, j, level)) {
      const next = removeRooms(grid, r, level, wide)
      if (!next) return say('A building needs at least one room.')
      onGrid(next, `Removed room ${id}, ${floor}${wide && had > level ? ' and above' : ''}`)
      return say(had === level ? 'Room removed.' : wide ? 'Removed here and on the floors above.'
        : 'Room removed on this floor only. Its columns and beams stay, because they hold up the floors above.')
    }
    onGrid(addRooms(grid, r, level, wide), `Added a room, ${floor}${wide && had < level - 1 ? ' and below' : ''}`)
    say(had >= level - 1 ? 'Room added on this floor.' : wide ? 'Room added here and on the floors below.'
      : 'Room added on this floor only. The space below stays open, with columns down to the ground to hold it. For a small overhang with no columns, use Balcony.')
  }

  function hang(dir: Dir, i: number, j: number) {
    const next = toggleBalcony(grid, dir, i, j, level, wide, hangOut || NEW_BALCONY)
    const gone = !next.balconies[`${dir},${i},${j},${level}`]
    onGrid(next, `${gone ? 'Removed' : 'Added'} a balcony, ${wide ? 'every floor' : floor}`)
    say(gone ? 'Balcony removed.'
      : 'Balcony added. It hangs from the beam, so there are no columns and nothing changes on the floor below. Under Parts, tap it to change its depth.')
  }

  function join(axis: Axis, line: number) {
    const next = joinAt(grid, axis, line)
    if (!next) return say(`Joined rooms would be longer than ${HIGH} m.`)
    onGrid(next, `Took out line ${lineName(axis, line)}`)
    say(area(next) > area(grid) + 0.01 ? 'Line of columns taken out. Where only one side had a room, that room now fills both sides.' : 'Line of columns taken out.')
  }

  const press = (act: () => void) => ({ role: 'button', tabIndex: 0, onClick: act, onKeyDown: (e: KeyboardEvent) => { if (e.key === 'Enter') act() } })

  const bubble = (axis: Axis, line: number) => {
    const v = axis === 'xs' ? X[line] : Y[line]
    const row = low[axis].has(line) ? 37 : 13
    const [cx, cy] = axis === 'xs' ? [x(v), row] : [row, y(v)]
    const name = lineName(axis, line)
    const inner = line > 0 && line < grid[axis].length
    const keys = (e: KeyboardEvent) => {
      const step = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[e.key]
      if (!step) return
      e.preventDefault()
      move(axis, line, v + step * SNAP, `keys-${axis}-${line}`)
    }
    const act = cutting ? (inner ? { ...press(() => join(axis, line)), 'aria-label': `Take out line ${name}` } : {}) : line ? {
      role: 'slider', tabIndex: 0, 'aria-label': `Line ${name}`, 'aria-valuenow': Math.round(v * 100) / 100, 'aria-valuetext': `${v.toFixed(2)} m`, onKeyDown: keys,
      onPointerDown: (e: PointerEvent) => { svg.current?.setPointerCapture(e.pointerId); setDrag({ axis, line, key: `drag-${++drags}` }) },
    } : {}
    return (
      <g key={axis + line} className={cutting ? (inner ? 'bubble cut' : 'bubble') : line ? 'bubble moves' : 'bubble'} {...act}>
        <circle cx={cx} cy={cy} r={20} className="hit" />
        <circle cx={cx} cy={cy} r={11} />
        <text x={cx} y={cy + 4} textAnchor="middle">{cutting && inner ? '×' : name}</text>
      </g>
    )
  }

  /** The engine's name for the slab of a room: one slab can have other sizes on other floors. */
  const slabId = (r: Room) => loads?.slabs.find((s) => s.bay[0] === r.i && s.bay[1] === r.j)?.id ?? roomName(r)
  const spots = tool === 'rooms' ? roomSpots(grid, level) : []
  const isSpot = (r: Room) => spots.some((s) => s.i === r.i && s.j === r.j && s.p === r.p && s.q === r.q)
  const tankHere = (r: Room) => storeys(grid, r.i, r.j) === level && tankIn(grid, r)
  const cells = [...roomsOn(grid, level).filter((r) => !isSpot(r)), ...spots].map((r) => {
    const { i, j } = r
    const here = isRoom(grid, i, j, level)
    const open = !here && storeys(grid, i, j) >= level // columns only
    const outside = i < 0 || j < 0 || r.p === grid.xs.length || r.q === grid.ys.length
    const id = outside ? '' : here || open ? slabId(r) : roomName(r)
    const cut = !!grid.splits[`${i},${j},${level}`]
    const [x1, x2] = [i < 0 ? -ring : X[i], i < 0 ? 0 : X[r.p + 1] ?? W + ring]
    const [y1, y2] = [j < 0 ? -ring : Y[j], j < 0 ? 0 : Y[r.q + 1] ?? H + ring]
    const gapped = outside ? 3 : 0
    const [across, down] = [(x2 - x1) * k, (y2 - y1) * k]
    const act = {
      loads: here || open ? { name: `Slab ${id}`, sign: open ? 'open' : cut || across < 56 || stairIn(grid, r, level) || liftIn(grid, r) || tankHere(r) ? '' : sizeOf(grid, r).join(' × '), go: () => onPick({ kind: 'slab', id }) } : null,
      rooms: here ? { name: `Remove room ${id}`, sign: '×', go: () => room(r, id) } : { name: `Add room ${outside ? `outside, ${i},${j}` : id}`, sign: '+', go: () => room(r, id) },
      split: here || open ? { name: `${cut && !wholeLine ? 'Join' : 'Split'} room ${id}`, sign: cut && !wholeLine ? '×' : '÷', go: () => split(r, id) } : null,
      balcony: null,
      stair: here ? { name: `${stairIn(grid, r, level) ? 'Remove the stair from' : 'Put a stair in'} room ${id}`, sign: stairIn(grid, r, level) ? '×' : '+', go: () => onStair(r) } : null,
      lift: here ? { name: `${liftIn(grid, r) ? 'Remove the lift from' : 'Put a lift in'} room ${id}`, sign: liftIn(grid, r) ? '×' : '+', go: () => onLift(r) } : null,
      tank: here && storeys(grid, i, j) === level ? { name: `${tankIn(grid, r) ? 'Remove the water tank from' : 'Put a water tank on'} room ${id}`, sign: tankIn(grid, r) ? '×' : '+', go: () => onTank(r) } : null,
    }[tool]
    const small = tool === 'loads'
    const stepped = small && !!(stairIn(grid, r, level) || liftIn(grid, r))
    return (
      <g key={`${i},${j}`} {...(act ? { ...press(act.go), 'aria-label': act.name } : {})}>
        <rect className={`room ${here && small && !(stepped && !loads?.slabs.some((s) => s.id === id)) ? lookOf(parts.get(partKey('slab', id))) : ''} ${here ? '' : open ? 'open' : 'gone'} ${tool === 'rooms' && !here ? 'add' : ''} ${is('slab', id) ? 'picked' : ''}`} x={x(x1) + gapped} y={y(y1) + gapped}
          width={across - 2 * gapped} height={down - 2 * gapped} rx={gapped} />
        {act?.sign && <text className={small ? 'soft-text' : 'sign'} x={x((x1 + x2) / 2)} y={y((y1 + y2) / 2) + (small ? 4 : cut && tool === 'split' ? 26 : 8)} textAnchor="middle">{act.sign}</text>}
      </g>
    )
  })

  // Shown for the newest grid only: names move when a line is added.
  const known = (s: [number, number]) => s[0] < X.length && s[1] < Y.length
  const beams = (loads?.beams ?? []).flatMap((b): { b: BuildingBeam; x1: number; y1: number; x2: number; y2: number }[] => {
    if ('from' in b) {
      if (!known(b.from) || !known(b.to) || !b.levels.some((l) => l.level === level)) return []
      return [{ b, x1: x(X[b.from[0]]), y1: y(Y[b.from[1]]), x2: x(X[b.to[0]]), y2: y(Y[b.to[1]]) }]
    }
    const [i, j] = b.bay
    const held = b.cuts.find((c) => c.level === level)
    // From the grid, so it follows at once; the beam at the open side of a stair is the engine's.
    const cut = grid.splits[`${i},${j},${level}`] ?? (held && (stairIn(grid, roomAt(grid, i, j, level), level) || liftIn(grid, roomAt(grid, i, j, level))) ? { dir: held.dir, at: held.share } : null)
    if (!cut || i >= grid.xs.length || j >= grid.ys.length) return []
    const r = roomAt(grid, i, j, level)
    const [wide, long] = sizeOf(grid, r)
    const [cx, cy] = [x(X[i] + wide * cut.at), y(Y[j] + long * cut.at)]
    return [cut.dir === 'x' ? { b, x1: x(X[i]), y1: cy, x2: x(X[r.p + 1]), y2: cy } : { b, x1: cx, y1: y(Y[j]), x2: cx, y2: y(Y[r.q + 1]) }]
  })
  const raft = loads?.raft ? [...(parts?.values() ?? [])].find((p) => p.shape) : undefined
  const columns = loads?.columns.filter((c) => known(c.at) && c.storeys.length >= level) ?? []
  // Outer edges where a balcony hangs or could hang.
  const edges = [
    ...grid.xs.flatMap((_, i) => Y.map((_, j) => ({ dir: 'x' as const, i, j }))), ...grid.ys.flatMap((_, j) => X.map((_, i) => ({ dir: 'y' as const, i, j }))),
  ].filter((e) => canHang(grid, e.dir, e.i, e.j, level) && !grid.bumps[`${e.dir},${e.i},${e.j},${level}`] && (tool === 'balcony' || grid.balconies[`${e.dir},${e.i},${e.j},${level}`]))

  /** Parts of rooms that go on past their outer beam, inside the wall that was drawn. */
  const bump = (key: string, out: number) => {
    const [d, a, b] = key.split(',')
    const [dir, i, j] = [d as Dir, Number(a), Number(b)]
    if (!canStickOut(grid, dir, i, j, level)) return null
    const [[p, q]] = beside(dir, i, j)
    const start = (dir === 'x' ? Y[j] : X[i]) - (storeys(grid, p, q) >= level ? 0 : out)
    const box = dir === 'x' ? { x: x(X[i]), y: y(start), width: grid.xs[i] * k, height: out * k } : { x: x(start), y: y(Y[j]), width: out * k, height: grid.ys[j] * k }
    const id = `${nodeName(i, j)}-${dir === 'x' ? nodeName(i + 1, j) : nodeName(i, j + 1)}/b`
    const part = parts.get(partKey('balcony', id, level)) ?? parts.get(partKey('balcony', id, level + 1))
    const act = tool === 'loads' ? { ...press(() => onPick({ kind: 'balcony', id })), 'aria-label': `Floor past beam ${id.replace('/b', '')}` } : { className: 'still' }
    return <g key={`b${key}`} {...act}><rect className={`bump ${lookOf(part)} ${is('balcony', id) ? 'picked' : ''}`} {...box} /></g>
  }

  /** A triangle of floor behind a slanted wall. */
  const corner = (t: Slant) => {
    if (![t.from, t.to, t.square].every(known)) return null
    const act = tool === 'loads' ? { ...press(() => onPick({ kind: 'slab', id: t.slab })), 'aria-label': `Slab ${t.slab.replace('/v', '')}` } : { className: 'still' }
    return <g key={t.key} {...act}><polygon className={`bump ${lookOf(parts.get(partKey('slab', t.slab)))} ${is('slab', t.slab) ? 'picked' : ''}`} points={[t.from, t.to, t.square].map(([i, j]) => `${x(X[i])},${y(Y[j])}`).join(' ')} /></g>
  }

  const balcony = ({ dir, i, j }: { dir: Dir; i: number; j: number }) => {
    const out = grid.balconies[`${dir},${i},${j},${level}`]
    const deep = out ?? 1
    const [[a, c]] = beside(dir, i, j)
    const after = storeys(grid, a, c) >= level - 1 // the room is before this line, so the balcony comes after it
    const start = (dir === 'x' ? Y[j] : X[i]) - (after ? 0 : deep)
    const box = dir === 'x' ? { x: x(X[i]) + 3, y: y(start), width: grid.xs[i] * k - 6, height: deep * k } : { x: x(start), y: y(Y[j]) + 3, width: deep * k, height: grid.ys[j] * k - 6 }
    const id = `${nodeName(i, j)}-${dir === 'x' ? nodeName(i + 1, j) : nodeName(i, j + 1)}`
    const act = tool === 'balcony' ? { ...press(() => hang(dir, i, j)), 'aria-label': `${out ? 'Remove' : 'Add'} balcony at ${id}` }
      : tool === 'loads' ? { ...press(() => onPick({ kind: 'balcony', id: `${id}/b` })), 'aria-label': `Balcony ${id}` } : { className: 'still' }
    return (
      <g key={id} {...act}>
        <rect className={`balcony ${out ? lookOf(parts.get(partKey('balcony', `${id}/b`, level))) : 'add'} ${is('balcony', `${id}/b`) ? 'picked' : ''}`} {...box} />
        {tool !== 'rooms' && <text className={tool === 'balcony' ? 'sign' : 'soft-text'} x={box.x + box.width / 2} y={box.y + box.height / 2 + (tool === 'balcony' ? 8 : 4)} textAnchor="middle">
          {tool === 'balcony' ? (out ? '×' : '+') : `${out} m`}</text>}
      </g>
    )
  }

  // Where a column or beam was taken out: tap to put it back. Lines that only end a wall somewhere are left out:
  // a column can go where beams meet, a beam between two columns.
  const there = new Set(columns.map((c) => c.at.join(',')))
  const beamAt = (d: Dir, i: number, j: number) => beside(d, i, j).some(([a, b]) => storeys(grid, a, b) >= level) && !grid.goneBeams[`${d},${i},${j},${level}`]
  const goneColumns = Object.entries(grid.goneColumns).filter(([at, from]) => from <= level && !there.has(at)).map(([at]) => at.split(',').map(Number))
    .filter(([i, j]) => (beamAt('x', i - 1, j) || beamAt('x', i, j)) && (beamAt('y', i, j - 1) || beamAt('y', i, j)))
  const goneBeams = Object.keys(grid.goneBeams).filter((k2) => k2.endsWith(`,${level}`)).map((k2) => k2.split(',')).filter(([d, i, j]) =>
    there.has(`${i},${j}`) && there.has(d === 'x' ? `${Number(i) + 1},${j}` : `${i},${Number(j) + 1}`) &&
    !loads?.beams.some((b) => 'from' in b && b.from.join() === `${i},${j}` && (b.from[1] === b.to[1]) === (d === 'x') && b.levels.some((l) => l.level === level)))
  function restore(name: string, next: Grid) {
    onGrid(next, `Put back ${name}`)
    say(`${name[0].toUpperCase()}${name.slice(1)} is back.`)
  }
  const without = <T,>(r: Record<string, T>, key: string) => Object.fromEntries(Object.entries(r).filter(([k2]) => k2 !== key)) as Record<string, T>
  const flag = (cx: number, cy: number, look: string) => (look === 'fail' || look === 'check' ? <text className={`flag ${look}`} x={cx} y={cy + 5} textAnchor="middle">!</text>
    : look === 'mine' ? <circle className="flag-dot" cx={cx} cy={cy} r={2.6} /> : null)

  // Stairs that go up from this floor, and the openings of those that come up to it.
  const stairs = (loads?.stairs ?? []).filter((st) => fits(st, X, Y)).flatMap((st): { st: Stair; lines: ReturnType<typeof planLines> | null; open: number[] }[] => {
    const here = st.levels.find((l) => l.level === level)
    if (!here) return st.levels.some((l) => l.level === level - 1) ? [{ st, lines: null, open: placer(st, X, Y).rect(0, st.run, 0, st.zone) }] : []
    if (!stairIn(grid, { i: st.room[0][0], j: st.room[0][1], p: st.room[1][0], q: st.room[1][1] }, level)) return []
    const lines = planLines(st, here.geometry, X, Y)
    return [{ st, lines, open: lines.opening }]
  })
  const boxOf = ([a, b, c, d]: number[]) => ({ x: x(a), y: y(b), width: (c - a) * k, height: (d - b) * k })
  const stairMark = ({ st, lines, open }: (typeof stairs)[number]) => {
    if (!lines) return <rect key={st.id} className="stair-hole" {...boxOf(open)} />
    const state = lookOf(parts.get(partKey('stair', st.id)))
    const [from, to] = lines.up.map(([a, b]) => [x(a), y(b)])
    const turn = Math.atan2(to[1] - from[1], to[0] - from[0])
    const tip = (off: number) => `${to[0] - 7 * Math.cos(turn + off)},${to[1] - 7 * Math.sin(turn + off)}`
    const draw = (
      <>
        <rect className={`stair ${state} ${is('stair', st.id) ? 'picked' : ''}`} {...boxOf(open)} />
        {lines.boxes.map((b, n) => <rect key={n} className="stair-line" {...boxOf(b)} />)}
        {lines.steps.map(([a, b, c, d], n) => <line key={n} className="stair-line" x1={x(a)} y1={y(b)} x2={x(c)} y2={y(d)} />)}
        <path className="stair-up" d={`M${from.join()} L${to.join()} M${tip(0.5)} L${to.join()} L${tip(-0.5)}`} />
      </>
    )
    return tool === 'loads' ? <g key={st.id} {...movable(st, () => onPick({ kind: 'stair', id: st.id }))} aria-label={`Stair ${st.id}`}>{draw}{flag(x((open[0] + open[2]) / 2), y((open[1] + open[3]) / 2), state)}</g> : <g key={st.id} className="still">{draw}</g>
  }

  const lifts = (loads?.lifts ?? []).filter((l) => fits(l, X, Y) && l.levels.some((v) => v.level === level) && liftIn(grid, { i: l.room[0][0], j: l.room[0][1], p: l.room[1][0], q: l.room[1][1] })).map((l) => {
    const { opening, inside, cars, sills, between, walls } = wellLines(l, X, Y)
    const state = lookOf(liftPart(parts, l.id))
    const draw = (
      <>
        <rect className={`stair ${state} ${is('lift', l.id) ? 'picked' : ''}`} {...boxOf(opening)} />
        {walls.map((w, n) => <rect key={n} className="lift-wall" {...boxOf(w)} />)}
        <rect className="stair-line" {...boxOf(inside)} />
        {between.map((b, n) => <rect key={`b${n}`} className="lift-rail" {...boxOf(b)} />)}
        {cars.map(boxOf).map((c, n) => (
          <g key={`c${n}`}>
            <rect className="lift-car" {...c} />
            <line className="stair-line" x1={c.x} y1={c.y} x2={c.x + c.width} y2={c.y + c.height} /><line className="stair-line" x1={c.x + c.width} y1={c.y} x2={c.x} y2={c.y + c.height} />
          </g>
        ))}
        {sills.map((d, n) => <rect key={`d${n}`} className="lift-door" {...boxOf(d)} />)}
      </>
    )
    return tool === 'loads' ? <g key={l.id} {...movable(l, () => onPick({ kind: 'lift', id: l.id }))} aria-label={`Lift ${l.id}`}>{draw}{flag(x((opening[0] + opening[2]) / 2), y((opening[1] + opening[3]) / 2), state)}</g> : <g key={l.id} className="still">{draw}</g>
  })

  const tanks = (loads?.tanks ?? []).filter((t) => t.level === level && fits(t, X, Y) && tankIn(grid, { i: t.room[0][0], j: t.room[0][1], p: t.room[1][0], q: t.room[1][1] })).map((t) => {
    const b = boxOf(t.rect)
    const state = lookOf(parts.get(partKey('tank', t.id)))
    const [cx, cy] = [b.x + b.width / 2, b.y + b.height / 2]
    const wall = ((t.wall ?? 0) / 1000) * k
    const draw = (
      <>
        <rect className={`stair ${state} ${is('tank', t.id) ? 'picked' : ''}`} {...b} />
        {t.kind === 'plastic' ? <circle className="tank-water" cx={cx} cy={cy} r={(t.size[0] / 2) * k} /> : <rect className="tank-water" x={b.x + wall} y={b.y + wall} width={Math.max(b.width - 2 * wall, 1)} height={Math.max(b.height - 2 * wall, 1)} />}
        <text className="soft-text" x={cx} y={cy + 4} textAnchor="middle">{t.litres >= 1000 ? `${t.litres / 1000} kL` : `${t.litres} L`}</text>
      </>
    )
    return tool === 'loads' ? <g key={t.id} {...press(() => onPick({ kind: 'tank', id: t.id }))} aria-label={`Water tank ${t.id}`}>{draw}{flag(cx, b.y + 8, state)}</g> : <g key={t.id} className="still">{draw}</g>
  })

  // Beams in the ground, and places for one.
  const between = (from: number[], to: number[]) => ({ x1: x(X[from[0]]), y1: y(Y[from[1]]), x2: x(X[to[0]]), y2: y(Y[to[1]]) })
  const buried = ground && loads ? (
    <>
      {loads.untied.filter((u) => u.possible && known(u.from) && known(u.to)).map((u) => {
        const name = `${nodeName(...u.from)}-${nodeName(...u.to)}`
        return (
          <g key={name} {...press(() => { onGrid({ ...grid, tieSet: { ...grid.tieSet, [u.at.join(',')]: 1 } }, `Beam in the ground ${name}`); say(`Beam ${name} added in the ground.`) })} aria-label={`Add a beam in the ground at ${name}`}>
            <line {...between(u.from, u.to)} className="hit" /><line {...between(u.from, u.to)} className={`was ${u.want ? 'wanted' : ''}`} />
          </g>
        )
      })}
      {loads.ties.filter((t) => known(t.from) && known(t.to)).map((t) => {
        const line = between(t.from, t.to)
        const state = lookOf(parts.get(partKey('tie', t.id)))
        return (
          <g key={t.id} {...press(() => onPick({ kind: 'tie', id: t.id }))} aria-label={`${t.name} ${t.id.replace(/\/[te]$/, '')}`}>
            <line {...line} className="hit" /><line {...line} className={`beam ${t.kind !== 'plinth' ? 'deep' : ''} ${state} ${is('tie', t.id) ? 'picked' : ''}`} strokeWidth={2 + t.D / 130} />
            {flag((line.x1 + line.x2) / 2, (line.y1 + line.y2) / 2, state)}
          </g>
        )
      })}
    </>
  ) : null

  // Where the stair or lift would stand if it were let go now, with its open side marked.
  const drop = mover?.to && typeof mover.to !== 'string' ? mover.to : null
  const ghost = drop && (() => {
    const p = placer({ room: [[drop.room.i, drop.room.j], [drop.room.p, drop.room.q]], end: drop.end, start: drop.start, zone: drop.zone, run: drop.run }, X, Y)
    const box = boxOf(p.rect(0, drop.run, 0, drop.zone))
    const [low, high] = [drop.start, drop.across - drop.start - drop.zone]
    return (
      <g className="still">
        <rect className="ghost" {...box} /><rect className="lift-door" {...boxOf(p.rect(drop.run - 0.06, drop.run + 0.06, 0, drop.zone))} />
        <text className="ghost-text" x={box.x + box.width / 2} y={box.y + box.height / 2 + 4} textAnchor="middle">{drop.joins ? 'Side by side' : low < 0.01 || high < 0.01 ? 'At the wall' : `${low.toFixed(2)} m | ${high.toFixed(2)} m`}</text>
      </g>
    )
  })()

  const pc = (v: number, of: number) => `${(100 * v) / of}%`
  return (
    <div className="plan-box" style={{ aspectRatio: `${width} / ${height}`, maxWidth: Math.min(620, (560 * width) / height) }}>
      <svg ref={svg} className="plan" viewBox={`0 0 ${width} ${height}`} role="group" aria-label="Floor plan"
        onPointerMove={onMove} onPointerUp={letGo} onPointerCancel={() => { setDrag(null); setMover(null) }}>
        {shown.xs.map((i) => <line key={`x${i}`} className="grid-line" x1={x(X[i])} x2={x(X[i])} y1={24} y2={y(H)} />)}
        {shown.ys.map((j) => <line key={`y${j}`} className="grid-line" x1={24} x2={x(W)} y1={y(Y[j])} y2={y(Y[j])} />)}
        {!ground && cells}
        {!ground && Object.entries(grid.bumps).filter(([key]) => key.endsWith(`,${level}`)).map(([key, out]) => bump(key, out))}
        {!ground && slantsOf(grid).filter((t) => t.level === level).map(corner)}
        {!ground && edges.map(balcony)}
        {!ground && stairs.map(stairMark)}
        {!ground && lifts}
        {!ground && tanks}
        {!ground && beams.map(({ b, ...line }) => {
          const state = lookOf(parts.get(partKey('beam', b.id)))
          const look = `beam ${'bay' in b ? 'extra' : ''} ${state} ${is('beam', b.id) ? 'picked' : ''}`
          // Drawn thicker as it gets deeper, so heavy beams stand out.
          const beam = <line {...line} className={look} strokeWidth={2 + b.D / 130} />
          return tool === 'loads' ? (
            <g key={b.id} {...press(() => onPick({ kind: 'beam', id: b.id }))} aria-label={`Beam ${b.id.replace('/d', ', slanted')}`}><line {...line} className="hit" />{beam}{flag((line.x1 + line.x2) / 2, (line.y1 + line.y2) / 2, state)}</g>
          ) : <g key={b.id} className="still">{beam}</g>
        })}
        {!ground && sketch.map(([x1, y1, x2, y2], n) => <line key={n} className="drawn" x1={x(x1)} y1={y(y1)} x2={x(x2)} y2={y(y2)} />)}
        {tool === 'loads' && !ground && goneBeams.map(([d, i, j]) => {
          const [a, b] = [Number(i), Number(j)]
          const line = { x1: x(X[a]), y1: y(Y[b]), x2: x(X[a + (d === 'x' ? 1 : 0)]), y2: y(Y[b + (d === 'y' ? 1 : 0)]) }
          const key = `${d},${i},${j},${level}`
          return <g key={key} {...press(() => restore('the beam', { ...grid, goneBeams: without(grid.goneBeams, key) }))} aria-label={`Put back beam at ${nodeName(a, b)}`}><line {...line} className="hit" /><line {...line} className="was" /></g>
        })}
        {tool === 'loads' && goneColumns.filter(([i, j]) => i < X.length && j < Y.length).map(([i, j]) => (
          <g key={`gone${i},${j}`} {...press(() => restore(`column ${nodeName(i, j)}`, { ...grid, goneColumns: without(grid.goneColumns, `${i},${j}`) }))} aria-label={`Put back column ${nodeName(i, j)}`}>
            <circle className="hit" cx={x(X[i])} cy={y(Y[j])} r={15} /><rect className="was" x={x(X[i]) - 6} y={y(Y[j]) - 6} width={12} height={12} />
          </g>
        ))}
        {level === 1 && tool === 'loads' && footingsOf(columns, parts, (c) => [X[c.at[0]], Y[c.at[1]]]).map((f) => (
          <rect key={`foot${f.key}`} className={`footing ${lookOf(f.part)}${f.part?.shape ? ' slab' : ''}`} x={x(f.x)} y={y(f.y)} width={f.w * k} height={f.h * k} />
        ))}
        {level === 1 && tool === 'loads' && loads?.piles && [...(parts?.values() ?? [])].flatMap((f) => f.piles?.map(([u, v], n) => (
          <circle key={`pile${f.id}${n}`} className={`footing ${lookOf(f)}`} cx={x(u)} cy={y(v)} r={(f.pile!.dia / 2000) * k} />)) ?? [])}
        {level === 1 && tool === 'loads' && raft?.shape && edgeOf(raft.shape).map((e) => (
          <line key={`raft${e}`} className={`raft-edge ${lookOf(raft)}`} x1={x(e[0])} y1={y(e[1])} x2={x(e[2])} y2={y(e[3])} />
        ))}
        {(ground || level === 1) && tool === 'loads' && loads?.plot?.map((at, side) => at === null ? null : side % 2
          ? <line key={`plot${side}`} className="plot-line" x1={2} x2={width - 2} y1={y(at)} y2={y(at)} /> : <line key={`plot${side}`} className="plot-line" y1={2} y2={height - 2} x1={x(at)} x2={x(at)} />)}
        {buried}
        {columns.map((c) => {
          const state = lookOf(parts.get(partKey('column', c.id)))
          const [w, h] = c.b === c.D ? [12, 12] : [c.b, c.D].map((v) => Math.max(7, (15 * v) / c.size)) // a mark, not to scale
          const box = <rect className={`column ${state} ${is('column', c.id) ? 'picked' : ''}`} x={x(X[c.at[0]]) - w / 2} y={y(Y[c.at[1]]) - h / 2} width={w} height={h} />
          return tool === 'loads' ? (
            <g key={c.id} {...press(() => onPick({ kind: 'column', id: c.id }))} aria-label={`Column ${c.id}`}>
              <circle className="hit" cx={x(X[c.at[0]])} cy={y(Y[c.at[1]])} r={15} />{box}{flag(x(X[c.at[0]]), y(Y[c.at[1]]), state)}
            </g>
          ) : <g key={c.id} className="still">{box}</g>
        })}
        {ghost}
        {shown.xs.map((i) => bubble('xs', i))}
        {shown.ys.map((j) => bubble('ys', j))}
      </svg>
      {shown.xs.slice(1).map((to, n) => [shown.xs[n], to]).filter(([i, to]) => (X[to] - X[i]) * k >= 30).map(([i, to]) => <Gap key={`x${i}`} value={cm(X[to] - X[i])} low={least(X[to] - X[i])}
        label={`Width between ${lineName('xs', i)} and ${lineName('xs', to)}, m`} style={{ left: pc(x((X[i] + X[to]) / 2), width), top: pc(y(H + ring) + FOOT / 2 + 2, height) }} onChange={(v) => setGap('xs', i, to, v)} />)}
      {shown.ys.slice(1).map((to, n) => [shown.ys[n], to]).filter(([j, to]) => (Y[to] - Y[j]) * k >= 22).map(([j, to]) => <Gap key={`y${j}`} value={cm(Y[to] - Y[j])} low={least(Y[to] - Y[j])}
        label={`Length between ${j + 1} and ${to + 1}, m`} style={{ left: pc(x(W + ring) + SIDE / 2 + 2, width), top: pc(y((Y[j] + Y[to]) / 2), height) }} onChange={(v) => setGap('ys', j, to, v)} />)}
    </div>
  )
}
