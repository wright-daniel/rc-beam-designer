import { useRef, useState } from 'react'
import type { KeyboardEvent, PointerEvent } from 'react'
import type { BuildingLoads } from './api'
import { nodeName } from './grid'
import type { Grid, Pick } from './grid'

const PAD = 34
const SNAP = 0.1
const [LOW, HIGH] = [2, 10]

/** The floor plan: drag a lettered or numbered line, tap a part to see its loads, or tap rooms to add and remove them. */
export function Plan({ grid, loads, picked, onPick, onGrid, rooms }: {
  grid: Grid; loads: BuildingLoads | null; picked: Pick | null; onPick: (p: Pick) => void; onGrid: (g: Grid) => void; rooms: boolean
}) {
  const svg = useRef<SVGSVGElement>(null)
  const [drag, setDrag] = useState<{ axis: 'xs' | 'ys'; line: number } | null>(null)
  const at = (gaps: number[]) => gaps.reduce((out, g) => [...out, out[out.length - 1] + g], [0])
  const X = at(grid.xs), Y = at(grid.ys)
  const W = X[X.length - 1], H = Y[Y.length - 1]
  const k = Math.min(440 / W, 440 / H)
  const x = (v: number) => PAD + v * k, y = (v: number) => PAD + v * k
  const off = new Set(grid.off.map(String))
  const on = (i: number, j: number) => i >= 0 && j >= 0 && i < grid.xs.length && j < grid.ys.length && !off.has(`${i},${j}`)
  const is = (kind: Pick['kind'], id: string) => picked?.kind === kind && picked.id === id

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
    move(drag.axis, drag.line, ((drag.axis === 'xs' ? p.x : p.y) - PAD) / k)
  }

  function toggle(i: number, j: number) {
    const key = `${i},${j}`
    if (on(i, j) && off.size + 1 >= grid.xs.length * grid.ys.length) return // keep one room
    onGrid({ ...grid, off: on(i, j) ? [...grid.off, [i, j]] : grid.off.filter((o) => String(o) !== key) })
  }

  const bubble = (axis: 'xs' | 'ys', line: number) => {
    const v = axis === 'xs' ? X[line] : Y[line]
    const [cx, cy] = axis === 'xs' ? [x(v), 13] : [13, y(v)]
    const keys = (e: KeyboardEvent) => {
      const step = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[e.key]
      if (!step || !line) return
      e.preventDefault()
      move(axis, line, v + step * SNAP)
    }
    const name = axis === 'xs' ? String.fromCharCode(65 + line) : String(line + 1)
    return (
      <g key={axis + line} className={line ? 'bubble moves' : 'bubble'} {...(line ? {
        role: 'slider', tabIndex: 0, 'aria-label': `Line ${name}`, 'aria-valuenow': Math.round(v * 100) / 100, 'aria-valuetext': `${v.toFixed(2)} m`, onKeyDown: keys,
        onPointerDown: (e: PointerEvent) => { svg.current?.setPointerCapture(e.pointerId); setDrag({ axis, line }) },
      } : {})}>
        <circle cx={cx} cy={cy} r={20} className="hit" />
        <circle cx={cx} cy={cy} r={11} />
        <text x={cx} y={cy + 4} textAnchor="middle">{name}</text>
      </g>
    )
  }

  return (
    <svg ref={svg} className={`plan ${rooms ? 'rooms' : ''}`} viewBox={`0 0 ${W * k + PAD + 40} ${H * k + PAD + 26}`} role="group" aria-label="Floor plan"
      onPointerMove={onMove} onPointerUp={() => setDrag(null)} onPointerCancel={() => setDrag(null)}>
      {X.map((v, i) => <line key={`x${i}`} className="grid-line" x1={x(v)} x2={x(v)} y1={24} y2={y(H)} />)}
      {Y.map((v, j) => <line key={`y${j}`} className="grid-line" x1={24} x2={x(W)} y1={y(v)} y2={y(v)} />)}
      {grid.xs.flatMap((gx, i) => grid.ys.map((gy, j) => {
        const id = `${nodeName(i, j)}-${nodeName(i + 1, j + 1)}`
        const here = on(i, j)
        const act = () => (rooms ? toggle(i, j) : here && onPick({ kind: 'slab', id }))
        return (
          <g key={id} {...(here || rooms ? { role: 'button', tabIndex: 0, 'aria-label': rooms ? `${here ? 'Remove' : 'Add'} room ${id}` : `Slab ${id}` } : {})}
            onClick={act} onKeyDown={(e) => { if (e.key === 'Enter') act() }}>
            <rect className={`room ${here ? '' : 'gone'} ${is('slab', id) ? 'picked' : ''}`} x={x(X[i])} y={y(Y[j])} width={gx * k} height={gy * k} />
            {(here || rooms) && <text className="soft-text" x={x(X[i] + gx / 2)} y={y(Y[j] + gy / 2) + 4} textAnchor="middle">
              {here ? (rooms ? '×' : `${gx} × ${gy}`) : '+'}</text>}
          </g>
        )
      }))}
      {!rooms && loads?.beams.map((b) => {
        const line = { x1: x(X[b.from[0]]), y1: y(Y[b.from[1]]), x2: x(X[b.to[0]]), y2: y(Y[b.to[1]]) }
        return (
          <g key={b.id} role="button" tabIndex={0} aria-label={`Beam ${b.id}`} onClick={() => onPick({ kind: 'beam', id: b.id })}
            onKeyDown={(e) => { if (e.key === 'Enter') onPick({ kind: 'beam', id: b.id }) }}>
            <line {...line} className="hit" />
            <line {...line} className={`beam ${is('beam', b.id) ? 'picked' : ''}`} />
          </g>
        )
      })}
      {!rooms && loads?.columns.map((c) => (
        <g key={c.id} role="button" tabIndex={0} aria-label={`Column ${c.id}`} onClick={() => onPick({ kind: 'column', id: c.id })}
          onKeyDown={(e) => { if (e.key === 'Enter') onPick({ kind: 'column', id: c.id }) }}>
          <circle className="hit" cx={x(X[c.at[0]])} cy={y(Y[c.at[1]])} r={15} />
          <rect className={`column ${is('column', c.id) ? 'picked' : ''}`} x={x(X[c.at[0]]) - 6} y={y(Y[c.at[1]]) - 6} width={12} height={12} />
        </g>
      ))}
      {grid.xs.map((g, i) => <text key={i} className="soft-text" x={x(X[i] + g / 2)} y={y(H) + 20} textAnchor="middle">{g} m</text>)}
      {grid.ys.map((g, j) => <text key={j} className="soft-text" x={x(W) + 8} y={y(Y[j] + g / 2) + 4}>{g} m</text>)}
      {X.map((_, i) => bubble('xs', i))}
      {Y.map((_, j) => bubble('ys', j))}
    </svg>
  )
}
