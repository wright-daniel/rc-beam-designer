import { useRef, useState } from 'react'
import type { KeyboardEvent, PointerEvent } from 'react'
import type { BuildingLoads } from './api'
import { HIGH, LOW, addRoom, canAdd, joinAt, nodeName, removeRoom, splitRoom, storeys } from './grid'
import type { Grid, Pick } from './grid'

const PAD = 34
const FOOT = 40 // room for the size boxes below the plan and to its right
const SIDE = 62
const SNAP = 0.1
const RING = 1.6 // m, the strip outside the plan where a new room can go

export type Tool = 'loads' | 'rooms' | 'split'

/** One gap between column lines, typed in place. */
function Gap({ value, label, style, onChange }: { value: number; label: string; style: { left: string; top: string }; onChange: (v: number) => void }) {
  const [draft, setDraft] = useState<string | null>(null)
  const ok = (v: number) => v >= LOW && v <= HIGH
  return (
    <input className="gap" type="number" inputMode="decimal" step={SNAP} min={LOW} max={HIGH} aria-label={label} style={style} value={draft ?? String(value)}
      aria-invalid={draft !== null && !ok(Number(draft))} title={`${LOW} to ${HIGH} m`} onFocus={(e) => e.target.select()} onBlur={() => setDraft(null)}
      onKeyDown={(e) => { if (e.key === 'Enter') e.currentTarget.blur() }}
      onChange={(e) => { setDraft(e.target.value); if (ok(Number(e.target.value))) onChange(Math.round(Number(e.target.value) * 100) / 100) }} />
  )
}

/** The plan of one floor: type or drag its sizes, tap a part to see its loads, add, remove or split rooms. */
export function Plan({ grid, level, loads, picked, onPick, onGrid, tool, say }: {
  grid: Grid; level: number; loads: BuildingLoads | null; picked: Pick | null; onPick: (p: Pick) => void; onGrid: (g: Grid, step?: boolean) => void; tool: Tool; say: (s: string) => void
}) {
  const svg = useRef<SVGSVGElement>(null)
  const [drag, setDrag] = useState<{ axis: 'xs' | 'ys'; line: number } | null>(null)
  const at = (gaps: number[]) => gaps.reduce((out, g) => [...out, out[out.length - 1] + g], [0])
  const X = at(grid.xs), Y = at(grid.ys)
  const W = X[X.length - 1], H = Y[Y.length - 1]
  const ring = tool === 'rooms' ? RING : 0
  const k = Math.min(440 / (W + 2 * ring), 440 / (H + 2 * ring))
  const x = (v: number) => PAD + (v + ring) * k, y = (v: number) => PAD + (v + ring) * k
  const width = x(W + ring) + SIDE, height = y(H + ring) + FOOT
  const here = (i: number, j: number) => storeys(grid, i, j) >= level
  const is = (kind: Pick['kind'], id: string) => picked?.kind === kind && picked.id === id

  function setGap(axis: 'xs' | 'ys', i: number, v: number) {
    onGrid({ ...grid, [axis]: grid[axis].map((g, n) => (n === i ? v : g)) })
  }

  /** Move one line; an inner line keeps the building's size, the last one changes it. */
  function move(axis: 'xs' | 'ys', line: number, to: number) {
    const gaps = [...grid[axis]]
    const before = at(gaps)[line - 1]
    const last = line === gaps.length
    const both = gaps[line - 1] + (gaps[line] ?? 0)
    let gap = Math.min(Math.max(Math.round((to - before) / SNAP) * SNAP, LOW), HIGH)
    if (!last) gap = Math.min(Math.max(gap, both - HIGH), both - LOW)
    gap = Math.round(gap * 100) / 100
    if (gap === gaps[line - 1] || gap < LOW) return
    gaps[line - 1] = gap
    if (!last) gaps[line] = Math.round((both - gap) * 100) / 100
    onGrid({ ...grid, [axis]: gaps })
  }

  function onMove(e: PointerEvent) {
    if (!drag || !svg.current) return
    const p = new DOMPoint(e.clientX, e.clientY).matrixTransform(svg.current.getScreenCTM()!.inverse())
    move(drag.axis, drag.line, ((drag.axis === 'xs' ? p.x : p.y) - PAD) / k - ring)
  }

  function tap(i: number, j: number, id: string) {
    if (tool === 'loads') return onPick({ kind: 'slab', id })
    if (tool === 'split') {
      const next = splitRoom(grid, i, j)
      if (!next) return say(`A room must be at least ${2 * LOW} m long to split.`)
      onGrid(next, true)
      return say('Split in two. The new line of columns runs through the whole building.')
    }
    if (here(i, j)) {
      const next = removeRoom(grid, i, j, level)
      if (!next) return say('A building needs at least one room.')
      onGrid(next, true)
      return say(storeys(grid, i, j) > level ? 'Removed here and on the floors above.' : 'Room removed.')
    }
    onGrid(addRoom(grid, i, j, level), true)
    say(storeys(grid, i, j) < level - 1 ? 'Room added here and on the floors below, so it has something to stand on.' : 'Room added.')
  }

  function join(axis: 'xs' | 'ys', line: number) {
    const next = joinAt(grid, axis, line)
    if (!next) return say(`Joined rooms would be longer than ${HIGH} m.`)
    onGrid(next, true)
    const area = (g: Grid) => g.xs.reduce((sum, gx, i) => sum + g.ys.reduce((s, gy, j) => s + gx * gy * storeys(g, i, j), 0), 0)
    say(area(next) > area(grid) + 0.01 ? 'Line of columns taken out. Where only one side had a room, that room now fills both sides.' : 'Line of columns taken out.')
  }

  const press = (act: () => void) => ({ role: 'button', tabIndex: 0, onClick: act, onKeyDown: (e: KeyboardEvent) => { if (e.key === 'Enter') act() } })

  const bubble = (axis: 'xs' | 'ys', line: number) => {
    const v = axis === 'xs' ? X[line] : Y[line]
    const [cx, cy] = axis === 'xs' ? [x(v), 13] : [13, y(v)]
    const name = axis === 'xs' ? String.fromCharCode(65 + line) : String(line + 1)
    const inner = line > 0 && line < grid[axis].length
    const keys = (e: KeyboardEvent) => {
      const step = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[e.key]
      if (!step) return
      e.preventDefault()
      move(axis, line, v + step * SNAP)
    }
    const act = tool === 'split' ? (inner ? { ...press(() => join(axis, line)), 'aria-label': `Take out line ${name}` } : {}) : line ? {
      role: 'slider', tabIndex: 0, 'aria-label': `Line ${name}`, 'aria-valuenow': Math.round(v * 100) / 100, 'aria-valuetext': `${v.toFixed(2)} m`, onKeyDown: keys,
      onPointerDown: (e: PointerEvent) => { svg.current?.setPointerCapture(e.pointerId); setDrag({ axis, line }) },
    } : {}
    return (
      <g key={axis + line} className={tool === 'split' ? (inner ? 'bubble cut' : 'bubble') : line ? 'bubble moves' : 'bubble'} {...act}>
        <circle cx={cx} cy={cy} r={20} className="hit" />
        <circle cx={cx} cy={cy} r={11} />
        <text x={cx} y={cy + 4} textAnchor="middle">{tool === 'split' && inner ? '×' : name}</text>
      </g>
    )
  }

  const cells = []
  for (let i = ring ? -1 : 0; i < grid.xs.length + (ring ? 1 : 0); i++) {
    for (let j = ring ? -1 : 0; j < grid.ys.length + (ring ? 1 : 0); j++) {
      const room = here(i, j)
      const add = tool === 'rooms' && !room && canAdd(grid, i, j)
      const outside = i < 0 || j < 0 || i === grid.xs.length || j === grid.ys.length
      if (outside && !add) continue
      const id = `${nodeName(i, j)}-${nodeName(i + 1, j + 1)}`
      const [x1, x2] = [i < 0 ? -ring : X[i], i < 0 ? 0 : X[i + 1] ?? W + ring]
      const [y1, y2] = [j < 0 ? -ring : Y[j], j < 0 ? 0 : Y[j + 1] ?? H + ring]
      const gapped = outside ? 3 : 0
      const active = room || add
      const name = tool === 'rooms' ? `${room ? 'Remove' : 'Add'} room ${outside ? `outside, ${i},${j}` : id}` : tool === 'split' ? `Split room ${id}` : `Slab ${id}`
      cells.push(
        <g key={`${i},${j}`} {...(active ? { ...press(() => tap(i, j, id)), 'aria-label': name } : {})}>
          <rect className={`room ${room ? '' : 'gone'} ${add ? 'add' : ''} ${is('slab', id) ? 'picked' : ''}`} x={x(x1) + gapped} y={y(y1) + gapped}
            width={(x2 - x1) * k - 2 * gapped} height={(y2 - y1) * k - 2 * gapped} rx={gapped} />
          {active && <text className={tool === 'loads' ? 'soft-text' : 'sign'} x={x((x1 + x2) / 2)} y={y((y1 + y2) / 2) + (tool === 'loads' ? 4 : 8)} textAnchor="middle">
            {add ? '+' : tool === 'rooms' ? '×' : tool === 'split' ? '÷' : `${grid.xs[i]} × ${grid.ys[j]}`}</text>}
        </g>,
      )
    }
  }

  // Shown for the newest grid only: names move when a line is added.
  const known = (s: [number, number]) => s[0] < X.length && s[1] < Y.length
  const beams = loads?.beams.filter((b) => known(b.from) && known(b.to) && b.levels.some((l) => l.level === level)) ?? []
  const columns = loads?.columns.filter((c) => known(c.at) && c.storeys.length >= level) ?? []
  const pc = (v: number, of: number) => `${(100 * v) / of}%`
  return (
    <div className="plan-box" style={{ aspectRatio: `${width} / ${height}`, maxWidth: Math.min(620, (560 * width) / height) }}>
      <svg ref={svg} className="plan" viewBox={`0 0 ${width} ${height}`} role="group" aria-label="Floor plan"
        onPointerMove={onMove} onPointerUp={() => setDrag(null)} onPointerCancel={() => setDrag(null)}>
        {X.map((v, i) => <line key={`x${i}`} className="grid-line" x1={x(v)} x2={x(v)} y1={24} y2={y(H)} />)}
        {Y.map((v, j) => <line key={`y${j}`} className="grid-line" x1={24} x2={x(W)} y1={y(v)} y2={y(v)} />)}
        {cells}
        {beams.map((b) => {
          const line = { x1: x(X[b.from[0]]), y1: y(Y[b.from[1]]), x2: x(X[b.to[0]]), y2: y(Y[b.to[1]]) }
          const look = `beam ${b.small ? 'small' : ''} ${is('beam', b.id) ? 'picked' : ''}`
          // Drawn thicker as it gets deeper, so heavy beams stand out.
          const beam = <line {...line} className={look} strokeWidth={2 + b.D / 130} />
          return tool === 'loads' ? (
            <g key={b.id} {...press(() => onPick({ kind: 'beam', id: b.id }))} aria-label={`Beam ${b.id}`}><line {...line} className="hit" />{beam}</g>
          ) : <g key={b.id} className="still">{beam}</g>
        })}
        {columns.map((c) => {
          const box = <rect className={`column ${c.small ? 'small' : ''} ${is('column', c.id) ? 'picked' : ''}`} x={x(X[c.at[0]]) - 6} y={y(Y[c.at[1]]) - 6} width={12} height={12} />
          return tool === 'loads' ? (
            <g key={c.id} {...press(() => onPick({ kind: 'column', id: c.id }))} aria-label={`Column ${c.id}`}>
              <circle className="hit" cx={x(X[c.at[0]])} cy={y(Y[c.at[1]])} r={15} />{box}
            </g>
          ) : <g key={c.id} className="still">{box}</g>
        })}
        {X.map((_, i) => bubble('xs', i))}
        {Y.map((_, j) => bubble('ys', j))}
      </svg>
      {grid.xs.map((g, i) => <Gap key={`x${i}`} value={g} label={`Width between ${nodeName(i, 0)[0]} and ${nodeName(i + 1, 0)[0]}, m`}
        style={{ left: pc(x(X[i] + g / 2), width), top: pc(y(H + ring) + FOOT / 2 + 2, height) }} onChange={(v) => setGap('xs', i, v)} />)}
      {grid.ys.map((g, j) => <Gap key={`y${j}`} value={g} label={`Length between ${j + 1} and ${j + 2}, m`}
        style={{ left: pc(x(W + ring) + SIDE / 2 + 2, width), top: pc(y(Y[j] + g / 2), height) }} onChange={(v) => setGap('ys', j, v)} />)}
    </div>
  )
}
