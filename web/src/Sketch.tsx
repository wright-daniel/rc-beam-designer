import { useEffect, useRef, useState } from 'react'
import type { PointerEvent, ReactNode } from 'react'
import type { Frame } from './api'
import { inBox, useKeys } from './keys'
import { addWalls, connected, extendWall, inside, isDown, joinWalls, lengthOf, moveEnd, moveWalls, nearest, resizeWall, textOf, trimWall, wallsOf } from './walls'
import type { Wall } from './walls'
import { toast } from './toast'

const PAPERS = [[14, 10], [20, 15], [30, 22], [40, 30]]
const EDGE = 0.3
const [WIDEST, DEEPEST] = PAPERS[PAPERS.length - 1]
type SketchTool = 'move' | 'select' | 'room' | 'wall' | 'row' | 'erase' | 'join' | 'trim' | 'extend'

const EXAMPLE: Wall[] = [
  [1, 1, 12, 1], [12, 1, 12, 9], [12, 9, 1, 9], [1, 9, 1, 1], [5, 1, 5, 9], [9, 1, 9, 9], [1, 5, 5, 5], [9, 5, 12, 5], [5, 6.5, 9, 6.5], [10.5, 5, 10.5, 9],
]

const TOOLS: Record<SketchTool, { name: string; key: string; icon: ReactNode; help: string }> = {
  select: { name: 'Select', key: 'V', icon: <path d="M5 3l12 9-5.5 1L9 18.5z" />, help: 'Tap a wall to move it, delete it or type its length. Drag a box round several.' },
  room: { name: 'Room', key: 'R', icon: <rect x="4" y="5" width="14" height="12" />, help: 'Drag from one corner of a room to the other. Rooms can share walls.' },
  wall: { name: 'Wall', key: 'W', icon: <path d="M4 17L18 5" />, help: 'Drag along a wall. Draw straight through doors and windows.' },
  row: { name: 'Wall by wall', key: 'P', icon: <path d="M4 17V8h8v9h6V5" />, help: 'Tap each corner in turn. To stop, right-click, press End or tap End here. What you drew stays.' },
  move: { name: 'Move', key: 'H', icon: <path d="M11 3v16M3 11h16M8.5 5.5L11 3l2.5 2.5M8.5 16.5L11 19l2.5-2.5M5.5 8.5L3 11l2.5 2.5M16.5 8.5L19 11l-2.5 2.5" />, help: 'Drag the sheet to where you want it. Your walls stay where they are on it.' },
  erase: { name: 'Erase', key: 'E', icon: <path d="M8 18h10M4 13l8-8 6 6-7 7H8z" />, help: 'Tap a wall to rub it out.' },
  join: { name: 'Join', key: 'J', icon: <path d="M4 16h13V4M13 12l4 4M9 12l4 4" />, help: 'Tap two walls. In one line they become one wall; otherwise they meet in a corner.' },
  trim: { name: 'Trim', key: 'T', icon: <path d="M11 3v16M3 11h8M14 11h1.5M18 11h1" />, help: 'Tap the piece you do not want. It is cut off where other walls cross.' },
  extend: { name: 'Extend', key: 'X', icon: <path d="M18 3v16M3 11h11M11 7.5l3.5 3.5-3.5 3.5" />, help: 'Tap near the end of a wall. It grows to the next wall in its way.' },
}

export interface Mark { at: number[]; bad: boolean }

/** What the pointer is doing. `from` and `to` are in m. */
const DRAWING: SketchTool[] = ['select', 'room', 'wall', 'row', 'erase', 'move'], CORRECTING: SketchTool[] = ['join', 'trim', 'extend']

type Drag = { kind: 'draw' | 'box' | 'move'; from: number[]; to: number[]; picked: number[] } | { kind: 'pan'; at: number[]; centre: number[] } | { kind: 'end'; n: number; end: 0 | 1; to: number[] } | { kind: 'tap' }

/** A size in m. It takes effect on Enter or on leaving the box, because half a number would squash rooms. */
function SizeBox({ label, value, low, high, onChange }: { label: string; value: number; low: number; high: number; onChange: (v: number) => void }) {
  const [draft, setDraft] = useState<string | null>(null)
  const ok = (v: string) => v !== '' && Number(v) >= low && Number(v) <= high
  return (
    <label className={`number-box ${draft && !ok(draft) ? 'has-error' : ''}`}>{label}
      <span className="field-input">
        <input type="number" inputMode="decimal" step="any" min={low} max={high} value={draft ?? value} onChange={(e) => setDraft(e.target.value.replace('-', ''))}
          onKeyDown={(e) => { if (e.key === 'Enter') e.currentTarget.blur() }}
          onBlur={() => { if (draft !== null && ok(draft) && Number(draft) !== value) onChange(Number(draft)); setDraft(null) }} />
        <span className="unit">m</span>
      </span>
      {draft && !ok(draft) && <span className="error-text" role="alert">Between {low} and {high} m</span>}
    </label>
  )
}

/** A length typed right on the drawing. Enter takes it, Esc leaves it. */
function OnPaper({ at, value, onDone }: { at: number[]; value: number; onDone: (v: number | null) => void }) {
  const [draft, setDraft] = useState(String(value))
  const over = useRef(false)
  const end = (v: string | null) => { if (!over.current) { over.current = true; onDone(v !== null && Number(v) >= 0.5 && Number(v) <= WIDEST ? Number(v) : null) } }
  return (
    <input className="on-paper" type="number" inputMode="decimal" step="any" aria-label="Length of this wall in m" autoFocus style={{ left: at[0], top: at[1] }}
      value={draft} onFocus={(e) => e.currentTarget.select()} onChange={(e) => setDraft(e.target.value.replace('-', ''))}
      onKeyDown={(e) => { if (e.key === 'Enter') end(draft); else if (e.key === 'Escape') { e.preventDefault(); end(null) } }} onBlur={() => end(draft)} />
  )
}

/** Squared paper, 1 m to the square, for drawing the walls of a floor. */
export function Sketch({ value, below, marks, frame, storey, active, onChange }: {
  value: string
  /** The floor underneath, to line walls up with. */
  below: string
  marks: Mark[]
  /** The structure on offer, drawn over the walls. */
  frame: Frame | null; storey: number
  /** Do keys go to the paper? */
  active: boolean
  onChange: (v: string, label: string, key?: string) => void
}) {
  const walls = wallsOf(value)
  const all = [...walls, ...wallsOf(below)]
  const far = [Math.max(0, ...all.flatMap((w) => [w[0], w[2]])), Math.max(0, ...all.flatMap((w) => [w[1], w[3]]))]
  const fits = PAPERS.findIndex(([w, h]) => far[0] <= w && far[1] <= h)
  const [chosenPaper, setPaper] = useState(0)
  const paper = Math.max(chosenPaper, fits < 0 ? PAPERS.length - 1 : fits)
  const [W, H] = PAPERS[paper]
  const [tool, setTool] = useState<SketchTool>('room')
  const [step, setStep] = useState(0.5)
  const [drag, setDrag] = useState<Drag | null>(null)
  // A choice belongs to one state of the drawing, so undoing never leaves another wall chosen.
  const [choice, setChoice] = useState<{ value: string; ids: number[] }>({ value: '', ids: [] })
  const picked = choice.value === value ? choice.ids.filter((n) => n < walls.length) : []
  const [view, setView] = useState<{ zoom: number; centre: number[] | null }>({ zoom: 1, centre: null })
  const [space, setSpace] = useState(false)
  /** Corners tapped so far with "Wall by wall". */
  const [row, setRow] = useState<number[][]>([])
  /** Where the pointer is, for the tools that show what a tap would do. */
  const [at, setAt] = useState<number[] | null>(null)
  const [dims, setDims] = useState(true)
  const [still, setStill] = useState<0 | 1>(0) // the end of a wall that stays when its length is typed
  const [typing, setTyping] = useState<{ n: number; at: number[] } | null>(null)
  const svg = useRef<SVGSVGElement>(null)
  const fingers = useRef(new Map<number, number[]>())

  const pick = (ids: number[], of = value) => setChoice({ value: of, ids })
  function put(next: Wall[], label: string, ids: number[] = [], key?: string) {
    const kept = next.filter((w) => lengthOf(w) > 0)
    const text = textOf(kept)
    pick(kept.length === next.length ? ids : [], text)
    if (text !== value) onChange(text, label, key)
  }

  // The part of the paper that is shown.
  const [w, h] = [(W + 2 * EDGE) / view.zoom, (H + 2 * EDGE) / view.zoom]
  // The sheet can be moved a third of the view past its edge, so it is never lost.
  const hold = (v: number, size: number, most: number) => Math.min(Math.max(v, size / 6 - EDGE), most + EDGE - size / 6)
  const middle = [W / 2, H / 2]
  const [cx, cy] = [hold((view.centre ?? middle)[0], w, W), hold((view.centre ?? middle)[1], h, H)]
  function zoomTo(zoom: number, at = [cx, cy]) {
    setView((v) => {
      const next = Math.min(Math.max(zoom, 1), 8)
      if (next === 1) return { zoom: 1, centre: null }
      const from = v.centre ?? middle
      const keep = v.zoom / next // the point `at` stays where it is
      return { zoom: next, centre: [at[0] + (hold(from[0], (W + 2 * EDGE) / v.zoom, W) - at[0]) * keep, at[1] + (hold(from[1], (H + 2 * EDGE) / v.zoom, H) - at[1]) * keep] }
    })
  }

  const point = (e: { clientX: number; clientY: number }) => {
    const p = new DOMPoint(e.clientX, e.clientY).matrixTransform(svg.current!.getScreenCTM()!.inverse())
    return [p.x, p.y]
  }
  /** Onto a line that is already drawn if one is near, or else onto the squares. */
  const lines = [0, 1].map((k) => [...new Set(all.flatMap((a) => [a[k], a[k + 2]]))])
  const snap = (p: number[]) => p.map((v, k) => {
    const near = lines[k].filter((l) => Math.abs(l - v) < 0.6 * step + 0.02).sort((a, b) => Math.abs(a - v) - Math.abs(b - v))[0]
    return Math.min(Math.max(near ?? Math.round(Math.round(v / step) * step * 100) / 100, 0), [W, H][k])
  })
  const reach = 0.45 / Math.sqrt(view.zoom)
  /** The next corners of a row of walls. More than one when closing the shape takes a turn. */
  function corners(p: number[]): number[][] {
    const last = row[row.length - 1], first = row[0]
    if (!last) return [snap(p)]
    if (row.length > 2 && Math.hypot(p[0] - first[0], p[1] - first[1]) < Math.max(reach, 0.3)) {
      if (last[0] === first[0] || last[1] === first[1]) return [first]
      const across = row[row.length - 2][1] === last[1]
      return [across ? [last[0], first[1]] : [first[0], last[1]], first]
    }
    const [, , x, y] = straight(last, snap(p))
    return [[x, y]]
  }
  function finish(points: number[][]) {
    setRow([])
    setAt(null)
    const bends = points.filter((p, n) => !n || n === points.length - 1 || [0, 1].every((k) => points[n - 1][k] !== p[k] || p[k] !== points[n + 1][k]))
    const fresh = bends.slice(1).map((p, n) => [...bends[n], ...p]).filter((w) => lengthOf(w) > 0)
    if (fresh.length) put(addWalls(walls, fresh), `Drew ${fresh.length} wall${fresh.length > 1 ? 's' : ''} in a row`)
  }
  /** Take a change that may not fit the paper. */
  function fit(next: Wall[], label: string, ids: number[]) {
    if (next.some(([x1, y1, x2, y2]) => Math.min(x1, x2, y1, y2) < 0 || Math.max(x1, x2) > WIDEST || Math.max(y1, y2) > DEEPEST)) return toast(`That would run off the paper, which goes up to ${WIDEST} × ${DEEPEST} m. Move the drawing away from the edge first.`)
    put(next, label, ids)
  }
  function join(ids: number[]) {
    const r = joinWalls(walls, ids)
    if (typeof r === 'string') return toast(r)
    put(r.walls, `Joined ${ids.length} walls`, r.ids)
  }
  const setLength = (n: number, v: number, end: 0 | 1) => { if (v !== lengthOf(walls[n])) fit(resizeWall(walls, n, v, end), `Made a wall ${v} m long`, [n]) }
  /** What a tap at a point does, for the tools that work by tapping. */
  function tap(p: number[]) {
    if (tool === 'row') {
      const more = corners(p), last = row[row.length - 1], next = more[more.length - 1]
      if (last && next[0] === last[0] && next[1] === last[1]) return finish(row)
      if (row.length && next === row[0]) return finish([...row, ...more])
      return setRow([...row, ...more])
    }
    const hit = nearest(walls, p[0], p[1], reach)
    if (hit === null) return
    if (tool === 'join') {
      if (!picked.length || picked.includes(hit)) return pick(picked.includes(hit) ? [] : [hit])
      return join([picked[0], hit])
    }
    const done = tool === 'trim' ? trimWall(walls, hit, p[0], p[1]) : extendWall(walls, hit, p[0], p[1])
    if (!done) return toast(tool === 'trim' ? 'No other wall crosses this one, so there is no piece to cut off. Use Erase to remove all of it.' : 'There is no wall in that direction to grow to.')
    put(done.walls, tool === 'trim' ? `Trimmed ${lengthOf(done.piece)} m off a wall` : `Extended a wall by ${lengthOf(done.piece)} m`)
    setAt(null)
  }
  /** A wall keeps to the direction it is dragged furthest in. */
  const straight = ([x1, y1]: number[], [x2, y2]: number[]): Wall => (tool === 'room' ? [x1, y1, x2, y2] : Math.abs(x2 - x1) >= Math.abs(y2 - y1) ? [x1, y1, x2, y1] : [x1, y1, x1, y2])
  /** How far chosen walls have been dragged. One wall, or walls that run the same way, move sideways only. */
  function shift(d: { from: number[]; to: number[] }, picked: number[]) {
    const by = [0, 1].map((k) => Math.round((d.to[k] - d.from[k]) / step) * step)
    const down = picked.map((n) => isDown(walls[n]))
    if (down.every((v) => v)) by[1] = 0
    if (down.every((v) => !v)) by[0] = 0
    return by.map((v, k) => {
      const at = picked.flatMap((n) => [walls[n][k], walls[n][k + 2]])
      return Math.min(Math.max(v, -Math.min(...at)), [W, H][k] - Math.max(...at))
    })
  }

  /** The walls while an end is being dragged. */
  const stretched = (() => {
    if (drag?.kind !== 'end') return null
    const w = walls[drag.n], k = isDown(w) ? 1 : 0, ends = [Math.min(w[k], w[k + 2]), Math.max(w[k], w[k + 2])]
    const to = drag.end ? Math.max(drag.to[k], ends[0] + 0.5) : Math.min(drag.to[k], ends[1] - 0.5)
    return to === ends[drag.end] || to < 0 ? null : moveEnd(walls, drag.n, drag.end, to)
  })()
  const erase = (ids: number[]) => put(walls.filter((_, n) => !ids.includes(n)), ids.length > 1 ? `Removed ${ids.length} walls` : 'Removed a wall')

  function down(e: PointerEvent) {
    const p = point(e)
    svg.current!.setPointerCapture(e.pointerId)
    fingers.current.set(e.pointerId, [e.clientX, e.clientY])
    if (fingers.current.size > 1) return setDrag(null) // two fingers zoom
    if (e.button === 2) return row.length ? finish(row) : choose('select')
    if (space || e.button === 1 || tool === 'move') return setDrag({ kind: 'pan', at: [e.clientX, e.clientY], centre: [cx, cy] })
    if (e.button) return
    if (tool === 'room' || tool === 'wall') return setDrag({ kind: 'draw', from: snap(p), to: snap(p), picked: [] })
    if (tool !== 'select' && tool !== 'erase') { setAt(p); return setDrag({ kind: 'tap' }) }
    if (tool === 'select' && picked.length === 1) {
      const [x1, y1, x2, y2] = walls[picked[0]], ends = [[Math.min(x1, x2), Math.min(y1, y2)], [Math.max(x1, x2), Math.max(y1, y2)]]
      const end = ends.findIndex(([x, y]) => Math.hypot(x - p[0], y - p[1]) < reach)
      if (end >= 0 && lengthOf(walls[picked[0]]) > 2 * reach) return setDrag({ kind: 'end', n: picked[0], end: end as 0 | 1, to: ends[end] })
    }
    const hit = nearest(walls, p[0], p[1], reach)
    if (tool === 'erase') { if (hit !== null) erase([hit]); return }
    if (hit === null) return setDrag({ kind: 'box', from: p, to: p, picked: e.shiftKey ? picked : [] })
    if (e.shiftKey) return pick(picked.includes(hit) ? picked.filter((n) => n !== hit) : [...picked, hit])
    const ids = picked.includes(hit) ? picked : [hit]
    pick(ids)
    setDrag({ kind: 'move', from: p, to: p, picked: ids })
  }
  function move(e: PointerEvent) {
    const was = fingers.current.get(e.pointerId)
    if (was && fingers.current.size === 2) {
      const other = [...fingers.current].find(([id]) => id !== e.pointerId)![1]
      const now = [e.clientX, e.clientY]
      const gap = (a: number[]) => Math.hypot(a[0] - other[0], a[1] - other[1])
      const perPx = w / svg.current!.getBoundingClientRect().width
      fingers.current.set(e.pointerId, now)
      setView((v) => ({ zoom: Math.min(Math.max((v.zoom * gap(now)) / Math.max(gap(was), 1), 1), 8), centre: [cx - ((now[0] - was[0]) / 2) * perPx, cy - ((now[1] - was[1]) / 2) * perPx] }))
      return
    }
    if ((!drag || drag.kind === 'tap') && (tool === 'row' || CORRECTING.includes(tool))) setAt(point(e))
    if (!drag || drag.kind === 'tap') return
    if (drag.kind === 'pan') {
      const perPx = w / svg.current!.getBoundingClientRect().width
      return setView((v) => ({ ...v, centre: [drag.centre[0] - (e.clientX - drag.at[0]) * perPx, drag.centre[1] - (e.clientY - drag.at[1]) * perPx] }))
    }
    if (drag.kind === 'end') return setDrag({ ...drag, to: snap(point(e)) })
    setDrag({ ...drag, to: drag.kind === 'draw' ? snap(point(e)) : point(e) })
  }
  function up(e: PointerEvent) {
    fingers.current.delete(e.pointerId)
    if (!drag) return
    setDrag(null)
    if (drag.kind === 'tap') { tap(point(e)); if (e.pointerType !== 'mouse') setAt(null); return }
    if (drag.kind === 'end') { if (stretched) fit(stretched, `Made a wall ${lengthOf(stretched[drag.n])} m long`, [drag.n]); return }
    if (drag.kind === 'box') return pick([...new Set([...drag.picked, ...(Math.hypot(drag.to[0] - drag.from[0], drag.to[1] - drag.from[1]) < 0.2 ? [] : inside(walls, [...drag.from, ...drag.to]))])])
    if (drag.kind === 'move') {
      const [dx, dy] = shift(drag, drag.picked)
      if (dx || dy) put(moveWalls(walls, drag.picked, dx, dy), drag.picked.length > 1 ? `Moved ${drag.picked.length} walls` : 'Moved a wall', drag.picked)
      return
    }
    if (drag.kind !== 'draw') return
    const [x1, y1, x2, y2] = straight(drag.from, drag.to)
    const [a, b] = [Math.abs(x2 - x1), Math.abs(y2 - y1)].map((v) => Math.round(v * 100) / 100)
    if (tool === 'room' ? !a || !b : !a && !b) return
    put(addWalls(walls, tool === 'wall' ? [[x1, y1, x2, y2]] : [[x1, y1, x2, y1], [x2, y1, x2, y2], [x1, y2, x2, y2], [x1, y1, x1, y2]]), tool === 'wall' ? `Drew a wall, ${a + b} m` : `Drew a room, ${a} × ${b} m`)
  }

  // Ctrl with the wheel, or two fingers on a touchpad. The wheel alone still scrolls the page.
  const wheel = useRef<(e: WheelEvent) => void>(() => {})
  useEffect(() => { wheel.current = (e) => { if (e.ctrlKey || e.metaKey) { e.preventDefault(); zoomTo(view.zoom * Math.exp(-e.deltaY / 300), point(e)) } } })
  useEffect(() => {
    const el = svg.current!, on = (e: WheelEvent) => wheel.current(e)
    el.addEventListener('wheel', on, { passive: false })
    return () => el.removeEventListener('wheel', on)
  }, [])

  function choose(t: SketchTool) {
    if (t === 'join' && picked.length > 1) return join(picked)
    if (row.length) finish(row) // what is drawn stays
    setTool(t)
    setDrag(null)
    setAt(null)
    if (t !== 'select' && !(t === 'join' && picked.length === 1)) pick([])
  }
  useKeys(active, (e) => {
    if (inBox(e.target) || e.altKey) return
    const k = e.key.toLowerCase()
    const act = (go: () => void) => { e.preventDefault(); go() }
    if (e.ctrlKey || e.metaKey) { if (k === 'a' && walls.length) act(() => { setTool('select'); pick(walls.map((_, n) => n)) }); return }
    const arrow = { arrowleft: [-step, 0], arrowright: [step, 0], arrowup: [0, -step], arrowdown: [0, step] }[k]
    const next = (Object.keys(TOOLS) as SketchTool[]).find((t) => TOOLS[t].key.toLowerCase() === k)
    if (row.length && ['enter', 'end', 'backspace'].includes(k)) act(() => (k === 'backspace' ? setRow(row.slice(0, -1)) : finish(row)))
    else if ((k === 'delete' || k === 'backspace') && picked.length) act(() => erase(picked))
    else if (arrow && picked.length) act(() => {
      const at = [0, 1].map((n) => picked.flatMap((id) => [walls[id][n] + arrow[n], walls[id][n + 2] + arrow[n]]))
      if (at.every((v, n) => Math.min(...v) >= 0 && Math.max(...v) <= [W, H][n])) put(moveWalls(walls, picked, arrow[0], arrow[1]), 'Moved walls', picked, `nudge-${picked.join()}`)
    })
    else if (k === 'escape') act(() => { if (drag || tool !== 'select') { choose('select') } else pick([]) })
    else if (k === '+' || k === '=') act(() => zoomTo(view.zoom * 1.3))
    else if (k === '-') act(() => zoomTo(view.zoom / 1.3))
    else if (k === '0') act(() => zoomTo(1))
    else if (k === ' ' && !(e.target instanceof HTMLButtonElement)) act(() => setSpace(true))
    else if (next) act(() => choose(next))
  })
  // While corners are being tapped, Ctrl + Z takes back the last one. This runs before the undo of the whole page.
  useEffect(() => {
    if (!row.length) return
    const on = (e: globalThis.KeyboardEvent) => { if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'z') { e.preventDefault(); e.stopImmediatePropagation(); setRow(row.slice(0, -1)) } }
    window.addEventListener('keydown', on, true)
    return () => window.removeEventListener('keydown', on, true)
  }, [row])
  useEffect(() => {
    const off = (e: globalThis.KeyboardEvent) => { if (e.key === ' ') setSpace(false) }
    window.addEventListener('keyup', off)
    return () => window.removeEventListener('keyup', off)
  }, [])

  const shown = drag?.kind === 'move' ? moveWalls(walls, drag.picked, ...(shift(drag, drag.picked) as [number, number])) : stretched ?? walls
  // What a tap would do here, shown before it is done.
  const under = at && CORRECTING.includes(tool) ? nearest(walls, at[0], at[1], reach) : null
  const cut = under !== null && at && tool === 'trim' ? trimWall(walls, under, at[0], at[1])?.piece : null
  const grown = under !== null && at && tool === 'extend' ? extendWall(walls, under, at[0], at[1])?.piece : null
  const joined = under !== null && tool === 'join' && picked.length === 1 && under !== picked[0] ? joinWalls(walls, [picked[0], under]) : null
  const coming = tool === 'row' && row.length ? [...row, ...(at ? corners(at) : [])] : null
  const leg = coming && coming.length > row.length ? [...coming[row.length - 1], ...coming[row.length]] : null
  const now = drag?.kind === 'draw' ? straight(drag.from, drag.to) : null
  const size = now && [Math.abs(now[2] - now[0]), Math.abs(now[3] - now[1])].map((v) => Math.round(v * 100) / 100)
  const letter = w / 26
  const one = picked.length === 1 ? shown[picked[0]] : null
  const corner = walls.length ? [0, 1].map((k) => Math.min(...walls.flatMap((a) => [a[k], a[k + 2]]))) : [0, 0]
  const label = (text: string, x: number, y: number) => (
    <text className="length" x={Math.min(Math.max(x, cx - w / 2 + letter * 2.6), cx + w / 2 - letter * 2.6)} y={Math.min(Math.max(y, cy - h / 2 + letter * 1.2), cy + h / 2 - letter * 0.5)} textAnchor="middle" fontSize={letter}>{text}</text>
  )
  const whole = walls.length > 1 && [0, 1].map((k) => { const v = walls.flatMap((a) => [a[k], a[k + 2]]); return Math.round((Math.max(...v) - Math.min(...v)) * 100) / 100 })
  // The structure on this storey: only what touches a bay with a floor or roof here.
  const bays = frame?.tall.filter(([, , top]) => top >= storey) ?? []
  const on = (a: number, b: number) => bays.some(([i, j]) => i === a && j === b)
  const beams = frame?.beams.filter(([d, i, j]) => on(i, j) || (d === 'x' ? on(i, j - 1) : on(i - 1, j))) ?? []
  const columns = frame?.columns.filter(([x, y]) => bays.some(([i, j]) => [frame.xs[i], frame.xs[i + 1]].includes(x) && [frame.ys[j], frame.ys[j + 1]].includes(y))) ?? []
  return (
    <>
      <div className="tools" role="group" aria-label="Pencil">
        {[...DRAWING, ...CORRECTING].map((t) => (
          <button key={t} type="button" aria-pressed={tool === t} title={`${TOOLS[t].name} (${TOOLS[t].key})`} onClick={() => choose(t)}>
            <svg viewBox="0 0 22 22" width="20" height="20" aria-hidden="true">{TOOLS[t].icon}</svg>{TOOLS[t].name}<kbd>{TOOLS[t].key}</kbd>
          </button>
        ))}
        <span className="zoom">
          <button type="button" className="secondary" aria-label="Zoom out" disabled={view.zoom <= 1} onClick={() => zoomTo(view.zoom / 1.4)}>−</button>
          <button type="button" className="secondary" aria-label="Zoom in" disabled={view.zoom >= 8} onClick={() => zoomTo(view.zoom * 1.4)}>+</button>
          {(view.zoom > 1 || view.centre) && <button type="button" className="secondary" onClick={() => zoomTo(1)}>Whole paper</button>}
        </span>
      </div>
      <div className="paper-place">
      <svg ref={svg} className={`paper ${space || tool === 'move' ? 'pan' : tool}`} viewBox={`${cx - w / 2} ${cy - h / 2} ${w} ${h}`} role="img" aria-label="Paper for drawing walls"
        onContextMenu={(e) => e.preventDefault()} onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerLeave={() => { if (!drag) setAt(null) }} onPointerCancel={(e) => { fingers.current.delete(e.pointerId); setDrag(null); setAt(null) }}
        onDoubleClick={(e) => { const hit = tool === 'select' ? nearest(walls, ...(point(e) as [number, number]), reach) : null; if (hit !== null) pick(connected(walls, hit)) }}>
        {Array.from({ length: W + 1 }, (_, n) => <line key={`v${n}`} className={n % 5 ? 'square' : 'square five'} x1={n} x2={n} y1={0} y2={H} />)}
        {Array.from({ length: H + 1 }, (_, n) => <line key={`h${n}`} className={n % 5 ? 'square' : 'square five'} y1={n} y2={n} x1={0} x2={W} />)}
        {wallsOf(below).map(([x1, y1, x2, y2], n) => <line key={`b${n}`} className="below" x1={x1} y1={y1} x2={x2} y2={y2} />)}
        {frame && bays.map(([i, j]) => <rect key={`${i},${j}`} className="new-floor" x={frame.xs[i]} y={frame.ys[j]} width={frame.xs[i + 1] - frame.xs[i]} height={frame.ys[j + 1] - frame.ys[j]} />)}
        {frame && beams.map(([d, i, j]) => <line key={`${d}${i},${j}`} className="new-beam" x1={frame.xs[i]} y1={frame.ys[j]} x2={frame.xs[d === 'x' ? i + 1 : i]} y2={frame.ys[d === 'y' ? j + 1 : j]} />)}
        {shown.map(([x1, y1, x2, y2], n) => <line key={n} className={`wall ${picked.includes(n) ? 'picked' : ''} ${frame ? 'faint' : ''}`} x1={x1} y1={y1} x2={x2} y2={y2} />)}
        {columns.map(([x, y]) => <rect key={`${x},${y}`} className="new-column" x={x - 0.22} y={y - 0.22} width={0.44} height={0.44} />)}
        {now && [now[2], now[3]].map((v, k) => lines[k].some((l) => Math.abs(l - v) < 0.005) && (tool === 'room' || isDown(now) === (k === 1))
          && <line key={k} className="guide" {...(k ? { x1: 0, x2: W, y1: v, y2: v } : { x1: v, x2: v, y1: 0, y2: H })} />)}
        {now && (tool === 'room' ? <rect className="fresh" x={Math.min(now[0], now[2])} y={Math.min(now[1], now[3])} width={size![0]} height={size![1]} />
          : <line className="wall fresh" x1={now[0]} y1={now[1]} x2={now[2]} y2={now[3]} />)}
        {cut && <line className="wall cut" x1={cut[0]} y1={cut[1]} x2={cut[2]} y2={cut[3]} />}
        {grown && <line className="wall fresh" x1={grown[0]} y1={grown[1]} x2={grown[2]} y2={grown[3]} />}
        {joined && typeof joined !== 'string' && joined.ids.map((n) => { const [x1, y1, x2, y2] = joined.walls[n]; return <line key={n} className="wall fresh" x1={x1} y1={y1} x2={x2} y2={y2} /> })}
        {coming && <polyline className="row" points={coming.map((p) => p.join()).join(' ')} />}
        {coming && row.map(([x, y], n) => <circle key={n} className="corner" cx={x} cy={y} r={letter * (n ? 0.25 : 0.42)} />)}
        {one && tool === 'select' && [[0, 1], [2, 3]].map(([a, b]) => <circle key={a} className="corner" cx={one[a]} cy={one[b]} r={letter * 0.4} />)}
        {drag?.kind === 'box' && <rect className="box" x={Math.min(drag.from[0], drag.to[0])} y={Math.min(drag.from[1], drag.to[1])} width={Math.abs(drag.to[0] - drag.from[0])} height={Math.abs(drag.to[1] - drag.from[1])} />}
        {marks.map(({ at: [x, y], bad }, n) => <circle key={n} className={`mark ${bad ? 'bad' : ''}`} cx={x} cy={y} r={0.55} />)}
        {now && size![0] + size![1] > 0 && label(tool === 'room' ? `${size![0]} × ${size![1]} m` : `${size![0] + size![1]} m`, (now[0] + now[2]) / 2, Math.min(now[1], now[3]) - letter * 0.5)}
        {leg && lengthOf(leg) > 0 && label(`${lengthOf(leg)} m`, (leg[0] + leg[2]) / 2 + (isDown(leg) ? letter * 2 : 0), (leg[1] + leg[3]) / 2 - letter * 0.5)}
        {!frame && shown.map((a, n) => {
          const mine = picked.length === 1 && picked[0] === n, long = lengthOf(a)
          if (typing?.n === n || (!mine && (!dims || long < letter * 2.2))) return null
          const x = (a[0] + a[2]) / 2, y = (a[1] + a[3]) / 2, side = letter * (mine ? 0.5 : 0.35)
          return (
            <text key={n} className={`length ${mine ? '' : 'quiet'}`} x={x} y={y - side} textAnchor="middle" fontSize={letter * (mine ? 1 : 0.72)} transform={isDown(a) ? `rotate(-90 ${x} ${y})` : undefined}
              style={{ pointerEvents: tool === 'select' ? 'auto' : 'none' }} onPointerDown={(e) => {
                if (space || e.button || e.shiftKey) return
                e.stopPropagation()
                e.preventDefault() // or the box loses the cursor at once
                pick([n])
                const box = svg.current!.getBoundingClientRect(), spot = new DOMPoint(x, y).matrixTransform(svg.current!.getScreenCTM()!)
                setTyping({ n, at: [Math.min(Math.max(spot.x - box.left, 50), box.width - 50), Math.min(Math.max(spot.y - box.top, 24), box.height - 24)] })
              }}>{long} m</text>
          )
        })}
      </svg>
      {typing && walls[typing.n] && <OnPaper key={typing.n} at={typing.at} value={lengthOf(walls[typing.n])} onDone={(v) => { const { n } = typing; setTyping(null); if (v !== null) setLength(n, v, still ? 0 : 1) }} />}
      </div>
      <p className="row-note">{tool === 'join' && picked.length ? 'Now tap the wall to join it to.' : TOOLS[tool].help} One small square is 1 m.{whole && ` Your drawing is ${whole[0]} × ${whole[1]} m.`}</p>
      {row.length > 0 && (
        <div className="size-boxes chosen">
          <button type="button" disabled={row.length < 2} onClick={() => finish(row)}>End here</button>
          <button type="button" className="secondary" onClick={() => setRow(row.slice(0, -1))}>Back one corner</button>
        </div>
      )}
      {picked.length > 0 && (
        <div className="size-boxes chosen">
          {picked.length === 1 ? (
            <>
              <SizeBox key={`l${picked[0]}`} label="Length of this wall" value={lengthOf(walls[picked[0]])} low={0.5} high={WIDEST} onChange={(v) => setLength(picked[0], v, still ? 0 : 1)} />
              <label className="number-box">End that stays
                <select value={still} onChange={(e) => setStill(Number(e.target.value) as 0 | 1)}>
                  <option value={0}>{isDown(walls[picked[0]]) ? 'Top' : 'Left'}</option><option value={1}>{isDown(walls[picked[0]]) ? 'Bottom' : 'Right'}</option>
                </select>
              </label>
              {(() => {
                const n = picked[0], k = isDown(walls[n]) ? 0 : 1, from = Math.round((walls[n][k] - corner[k]) * 100) / 100
                return from > 0 && <SizeBox key={`f${n}`} label={k ? 'From the top wall' : 'From the left wall'} value={from} low={0.1} high={WIDEST} onChange={(v) => fit(moveWalls(walls, [n], k ? 0 : v - from, k ? v - from : 0), `Moved a wall to ${v} m`, [n])} />
              })()}
              {walls.length > 1 && <button type="button" className="secondary" onClick={() => { setTool('select'); pick(connected(walls, picked[0])) }}>Choose all joined to it</button>}
            </>
          ) : (
            <>
              <span className="row-note">{picked.length} walls chosen</span>
              <button type="button" className="secondary" onClick={() => join(picked)}>Join</button>
            </>
          )}
          <button type="button" className="secondary danger" onClick={() => erase(picked)}>Delete</button>
        </div>
      )}
      <div className="reach-row">
        <label>Lines stop at every
          <select value={step} onChange={(e) => setStep(Number(e.target.value))}>
            <option value={1}>1 m</option><option value={0.5}>half metre</option><option value={0.1}>10 cm</option>
          </select>
        </label>
        <label className="check"><input type="checkbox" checked={dims} onChange={(e) => setDims(e.target.checked)} /> Show lengths</label>
        {!walls.length && <button type="button" className="secondary" onClick={() => put(EXAMPLE, 'Example drawing')}>Show an example</button>}
        {paper < PAPERS.length - 1 && <button type="button" className="secondary" onClick={() => setPaper(paper + 1)}>Bigger paper</button>}
        {walls.length > 0 && <button type="button" className="secondary" onClick={() => put([], 'Cleared the drawing')}>Clear</button>}
      </div>
    </>
  )
}
