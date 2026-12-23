import { useEffect, useRef, useState } from 'react'
import type { PointerEvent, ReactNode } from 'react'
import type { Frame } from './api'
import { inBox, useKeys } from './keys'
import { addWalls, inside, isDown, lengthOf, moveWalls, nearest, resizeWall, textOf, wallsOf } from './walls'
import type { Wall } from './walls'

const PAPERS = [[14, 10], [20, 15], [30, 22], [40, 30]]
const EDGE = 0.3
type SketchTool = 'select' | 'room' | 'wall' | 'erase'

const EXAMPLE: Wall[] = [
  [1, 1, 12, 1], [12, 1, 12, 9], [12, 9, 1, 9], [1, 9, 1, 1], [5, 1, 5, 9], [9, 1, 9, 9], [1, 5, 5, 5], [9, 5, 12, 5], [5, 6.5, 9, 6.5], [10.5, 5, 10.5, 9],
]

const TOOLS: Record<SketchTool, { name: string; key: string; icon: ReactNode; help: string }> = {
  select: { name: 'Select', key: 'V', icon: <path d="M5 3l12 9-5.5 1L9 18.5z" />, help: 'Tap a wall, then drag it or press Delete. Drag a box round several.' },
  room: { name: 'Room', key: 'R', icon: <rect x="4" y="5" width="14" height="12" />, help: 'Drag from one corner of a room to the other. Rooms can share walls.' },
  wall: { name: 'Wall', key: 'W', icon: <path d="M4 17L18 5" />, help: 'Drag along a wall. Draw straight through doors and windows.' },
  erase: { name: 'Erase', key: 'E', icon: <path d="M8 18h10M4 13l8-8 6 6-7 7H8z" />, help: 'Tap a wall to rub it out.' },
}

export interface Mark { at: number[]; bad: boolean }

/** What the pointer is doing. `from` and `to` are in m. */
type Drag = { kind: 'draw' | 'box' | 'move'; from: number[]; to: number[]; picked: number[] } | { kind: 'pan'; at: number[]; centre: number[] }

/** The length of a wall. It takes effect on Enter or on leaving the box, because half a number would squash rooms. */
function LengthBox({ value, onChange }: { value: number; onChange: (v: number) => void }) {
  const [draft, setDraft] = useState<string | null>(null)
  const ok = (v: number) => v >= 0.5 && v <= 40
  return (
    <label className={`number-box ${draft && !ok(Number(draft)) ? 'has-error' : ''}`}>Length of this wall
      <span className="field-input">
        <input type="number" inputMode="decimal" step="any" min={0.5} max={40} value={draft ?? value} onChange={(e) => setDraft(e.target.value.replace('-', ''))}
          onKeyDown={(e) => { if (e.key === 'Enter') e.currentTarget.blur() }}
          onBlur={() => { if (draft !== null && ok(Number(draft)) && Number(draft) !== value) onChange(Number(draft)); setDraft(null) }} />
        <span className="unit">m</span>
      </span>
    </label>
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
  const [view, setView] = useState({ zoom: 1, centre: [W / 2, H / 2] })
  const [space, setSpace] = useState(false)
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
  const hold = (v: number, size: number, most: number) => Math.min(Math.max(v, size / 2 - EDGE), most + EDGE - size / 2)
  const [cx, cy] = [hold(view.centre[0], w, W), hold(view.centre[1], h, H)]
  function zoomTo(zoom: number, at = [cx, cy]) {
    setView((v) => {
      const next = Math.min(Math.max(zoom, 1), 8)
      const keep = v.zoom / next // the point `at` stays where it is
      return { zoom: next, centre: [at[0] + (hold(v.centre[0], (W + 2 * EDGE) / v.zoom, W) - at[0]) * keep, at[1] + (hold(v.centre[1], (H + 2 * EDGE) / v.zoom, H) - at[1]) * keep] }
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

  const erase = (ids: number[]) => put(walls.filter((_, n) => !ids.includes(n)), ids.length > 1 ? `Removed ${ids.length} walls` : 'Removed a wall')

  function down(e: PointerEvent) {
    const p = point(e)
    svg.current!.setPointerCapture(e.pointerId)
    fingers.current.set(e.pointerId, [e.clientX, e.clientY])
    if (fingers.current.size > 1) return setDrag(null) // two fingers zoom
    if (space || e.button === 1) return setDrag({ kind: 'pan', at: [e.clientX, e.clientY], centre: [cx, cy] })
    if (e.button) return
    if (tool === 'room' || tool === 'wall') return setDrag({ kind: 'draw', from: snap(p), to: snap(p), picked: [] })
    const hit = nearest(walls, p[0], p[1], 0.45 / Math.sqrt(view.zoom))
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
    if (!drag) return
    if (drag.kind === 'pan') {
      const perPx = w / svg.current!.getBoundingClientRect().width
      return setView((v) => ({ ...v, centre: [drag.centre[0] - (e.clientX - drag.at[0]) * perPx, drag.centre[1] - (e.clientY - drag.at[1]) * perPx] }))
    }
    setDrag({ ...drag, to: drag.kind === 'draw' ? snap(point(e)) : point(e) })
  }
  function up(e: PointerEvent) {
    fingers.current.delete(e.pointerId)
    if (!drag) return
    setDrag(null)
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

  function choose(t: SketchTool) { setTool(t); setDrag(null); if (t !== 'select') pick([]) }
  useKeys(active, (e) => {
    if (inBox(e.target) || e.altKey) return
    const k = e.key.toLowerCase()
    const act = (go: () => void) => { e.preventDefault(); go() }
    if (e.ctrlKey || e.metaKey) { if (k === 'a' && walls.length) act(() => { setTool('select'); pick(walls.map((_, n) => n)) }); return }
    const arrow = { arrowleft: [-step, 0], arrowright: [step, 0], arrowup: [0, -step], arrowdown: [0, step] }[k]
    const next = (Object.keys(TOOLS) as SketchTool[]).find((t) => TOOLS[t].key.toLowerCase() === k)
    if ((k === 'delete' || k === 'backspace') && picked.length) act(() => erase(picked))
    else if (arrow && picked.length) act(() => {
      const at = [0, 1].map((n) => picked.flatMap((id) => [walls[id][n] + arrow[n], walls[id][n + 2] + arrow[n]]))
      if (at.every((v, n) => Math.min(...v) >= 0 && Math.max(...v) <= [W, H][n])) put(moveWalls(walls, picked, arrow[0], arrow[1]), 'Moved walls', picked, `nudge-${picked.join()}`)
    })
    else if (k === 'escape') act(() => { if (drag) setDrag(null); else pick([]) })
    else if (k === '+' || k === '=') act(() => zoomTo(view.zoom * 1.3))
    else if (k === '-') act(() => zoomTo(view.zoom / 1.3))
    else if (k === '0') act(() => zoomTo(1))
    else if (k === ' ' && !(e.target instanceof HTMLButtonElement)) act(() => setSpace(true))
    else if (next) act(() => choose(next))
  })
  useEffect(() => {
    const off = (e: globalThis.KeyboardEvent) => { if (e.key === ' ') setSpace(false) }
    window.addEventListener('keyup', off)
    return () => window.removeEventListener('keyup', off)
  }, [])

  const shown = drag?.kind === 'move' ? moveWalls(walls, drag.picked, ...(shift(drag, drag.picked) as [number, number])) : walls
  const now = drag?.kind === 'draw' ? straight(drag.from, drag.to) : null
  const size = now && [Math.abs(now[2] - now[0]), Math.abs(now[3] - now[1])].map((v) => Math.round(v * 100) / 100)
  const letter = w / 26
  const one = picked.length === 1 ? shown[picked[0]] : null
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
        {(Object.keys(TOOLS) as SketchTool[]).map((t) => (
          <button key={t} type="button" aria-pressed={tool === t} title={`${TOOLS[t].name} (${TOOLS[t].key})`} onClick={() => choose(t)}>
            <svg viewBox="0 0 22 22" width="20" height="20" aria-hidden="true">{TOOLS[t].icon}</svg>{TOOLS[t].name}
          </button>
        ))}
        <span className="zoom">
          <button type="button" className="secondary" aria-label="Zoom out" disabled={view.zoom <= 1} onClick={() => zoomTo(view.zoom / 1.4)}>−</button>
          <button type="button" className="secondary" aria-label="Zoom in" disabled={view.zoom >= 8} onClick={() => zoomTo(view.zoom * 1.4)}>+</button>
          {view.zoom > 1 && <button type="button" className="secondary" onClick={() => zoomTo(1)}>Whole paper</button>}
        </span>
      </div>
      <svg ref={svg} className={`paper ${space ? 'pan' : tool}`} viewBox={`${cx - w / 2} ${cy - h / 2} ${w} ${h}`} role="img" aria-label="Paper for drawing walls"
        onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerCancel={(e) => { fingers.current.delete(e.pointerId); setDrag(null) }}>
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
        {drag?.kind === 'box' && <rect className="box" x={Math.min(drag.from[0], drag.to[0])} y={Math.min(drag.from[1], drag.to[1])} width={Math.abs(drag.to[0] - drag.from[0])} height={Math.abs(drag.to[1] - drag.from[1])} />}
        {marks.map(({ at: [x, y], bad }, n) => <circle key={n} className={`mark ${bad ? 'bad' : ''}`} cx={x} cy={y} r={0.55} />)}
        {now && size![0] + size![1] > 0 && label(tool === 'room' ? `${size![0]} × ${size![1]} m` : `${size![0] + size![1]} m`, (now[0] + now[2]) / 2, Math.min(now[1], now[3]) - letter * 0.5)}
        {one && label(`${lengthOf(one)} m`, (one[0] + one[2]) / 2 + (isDown(one) ? letter * 2 : 0), (one[1] + one[3]) / 2 - letter * 0.5)}
      </svg>
      <p className="row-note">{TOOLS[tool].help} One small square is 1 m.{whole && ` Your drawing is ${whole[0]} × ${whole[1]} m.`}</p>
      {picked.length > 0 && (
        <div className="size-boxes chosen">
          {picked.length === 1
            ? <LengthBox key={picked[0]} value={lengthOf(walls[picked[0]])} onChange={(v) => {
              const next = resizeWall(walls, picked[0], v)
              if (next.flatMap((a) => [a[0], a[2]]).every((x) => x >= 0 && x <= 40) && next.flatMap((a) => [a[1], a[3]]).every((y) => y >= 0 && y <= 30)) put(next, `Made a wall ${v} m long`, picked)
            }} />
            : <span className="row-note">{picked.length} walls chosen</span>}
          <button type="button" className="secondary danger" onClick={() => erase(picked)}>Delete</button>
        </div>
      )}
      <div className="reach-row">
        <label>Lines stop at every
          <select value={step} onChange={(e) => setStep(Number(e.target.value))}>
            <option value={1}>1 m</option><option value={0.5}>half metre</option><option value={0.1}>10 cm</option>
          </select>
        </label>
        {!walls.length && <button type="button" className="secondary" onClick={() => put(EXAMPLE, 'Example drawing')}>Show an example</button>}
        {paper < PAPERS.length - 1 && <button type="button" className="secondary" onClick={() => setPaper(paper + 1)}>Bigger paper</button>}
        {walls.length > 0 && <button type="button" className="secondary" onClick={() => put([], 'Cleared the drawing')}>Clear</button>}
      </div>
    </>
  )
}
