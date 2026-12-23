import { useRef, useState } from 'react'
import type { KeyboardEvent, PointerEvent } from 'react'
import type { BuildingBeam, BuildingLoads } from './api'
import { HIGH, LOW, NEW_BALCONY, addRoom, beside, canAdd, canHang, cutRange, floorName, isRoom, joinAt, nodeName, removeRoom, splitOne, splitRoom, storeys, toggleBalcony, usualDir } from './grid'
import type { Dir, Grid, Pick } from './grid'
import { footingSide, lookOf, partKey } from './status'
import type { Parts } from './status'

const PAD = 34
const FOOT = 40 // room for the size boxes below the plan and to its right
const SIDE = 62
const SNAP = 0.1
const RING = 1.6 // m, the strip outside the plan where a new room or balcony can go

export type Tool = 'loads' | 'rooms' | 'split' | 'balcony'
type Axis = 'xs' | 'ys'

/** Every change says what it did, for the list of steps. Changes with the same key in a row are one step. */
export type Edit = (g: Grid, label: string, key?: string) => void

let drags = 0

const lineName = (axis: Axis, n: number) => (axis === 'xs' ? String.fromCharCode(65 + n) : String(n + 1))
const area = (g: Grid) => g.xs.reduce((sum, gx, i) => sum + g.ys.reduce((s, gy, j) => s + gx * gy * storeys(g, i, j), 0), 0)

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

/** The plan of one floor: type or drag its sizes, tap a part to see its loads, or change rooms and balconies. */
export function Plan({ grid, level, loads, picked, onPick, onGrid, tool, wide, wholeLine, cut: want, hangOut, parts, sketch, say }: {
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
}) {
  const svg = useRef<SVGSVGElement>(null)
  const [drag, setDrag] = useState<{ axis: Axis; line: number; key: string } | null>(null)
  const at = (gaps: number[]) => gaps.reduce((out, g) => [...out, out[out.length - 1] + g], [0])
  const X = at(grid.xs), Y = at(grid.ys)
  const W = X[X.length - 1], H = Y[Y.length - 1]
  const hung = Object.entries(grid.balconies).filter(([key]) => key.endsWith(`,${level}`)).map(([, out]) => out)
  const ring = tool === 'rooms' || tool === 'balcony' ? RING : hung.length ? Math.max(...hung) + 0.2 : 0
  const k = Math.min(440 / (W + 2 * ring), 440 / (H + 2 * ring))
  const x = (v: number) => PAD + (v + ring) * k, y = (v: number) => PAD + (v + ring) * k
  const width = x(W + ring) + SIDE, height = y(H + ring) + FOOT
  const floor = `${floorName(level).toLowerCase()} floor`
  const cutting = tool === 'split' && wholeLine
  const is = (kind: Pick['kind'], id: string) => picked?.kind === kind && picked.id === id

  function setGap(axis: Axis, i: number, v: number) {
    onGrid({ ...grid, [axis]: grid[axis].map((g, n) => (n === i ? v : g)) }, `${lineName(axis, i)} to ${lineName(axis, i + 1)}: ${v} m`, `gap-${axis}-${i}`)
  }

  /** Move one line; an inner line keeps the building's size, the last one changes it. */
  function move(axis: Axis, line: number, to: number, key: string) {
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
    onGrid({ ...grid, [axis]: gaps }, `Moved line ${lineName(axis, line)}`, key)
  }

  function onMove(e: PointerEvent) {
    if (!drag || !svg.current) return
    const p = new DOMPoint(e.clientX, e.clientY).matrixTransform(svg.current.getScreenCTM()!.inverse())
    move(drag.axis, drag.line, ((drag.axis === 'xs' ? p.x : p.y) - PAD) / k - ring, drag.key)
  }

  function split(i: number, j: number, id: string) {
    const dir = want.dir || (wholeLine && want.first === null ? undefined : wholeLine ? (grid.xs[i] >= grid.ys[j] ? 'y' : 'x') : usualDir(grid, i, j))
    const first = want.first ?? undefined
    if (first !== undefined && dir && (wholeLine || !grid.splits[`${i},${j},${level}`])) {
      const [low, high] = cutRange(dir === 'x' ? grid.ys[j] : grid.xs[i], wholeLine)
      if (first < low || first > high) {
        return say(high < low ? `This room is too small to split that way.` : `In this room the first part can be ${low} to ${high} m, not ${first} m.`)
      }
    }
    if (wholeLine) {
      const next = splitRoom(grid, i, j, dir, first)
      if (!next) return say(`A room must be at least ${2 * LOW} m long to split.`)
      onGrid(next, `New column line through ${id}`)
      return say('Split in two. The new line of columns runs through the whole building.')
    }
    const next = splitOne(grid, i, j, level, wide, dir, first)
    if (!next) return say('This room is too small to split.')
    const joined = !!grid.splits[`${i},${j},${level}`]
    onGrid(next, `${joined ? 'Joined' : 'Split'} room ${id}, ${wide ? 'every floor' : floor}`)
    say(joined ? 'The two halves are one room again.'
      : 'Only this room is split. The new beam rests on the beams at its ends, so it needs no columns. Under Parts, tap it to move or turn it.')
  }

  function room(i: number, j: number, id: string) {
    const had = storeys(grid, i, j)
    if (isRoom(grid, i, j, level)) {
      const next = removeRoom(grid, i, j, level, wide)
      if (!next) return say('A building needs at least one room.')
      onGrid(next, `Removed room ${id}, ${floor}${wide && had > level ? ' and above' : ''}`)
      return say(had === level ? 'Room removed.' : wide ? 'Removed here and on the floors above.'
        : 'Room removed on this floor only. Its columns and beams stay, because they hold up the floors above.')
    }
    onGrid(addRoom(grid, i, j, level, wide), `Added a room, ${floor}${wide && had < level - 1 ? ' and below' : ''}`)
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
    const [cx, cy] = axis === 'xs' ? [x(v), 13] : [13, y(v)]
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

  const cells = []
  const rim = tool === 'rooms' ? 1 : 0
  for (let i = -rim; i < grid.xs.length + rim; i++) {
    for (let j = -rim; j < grid.ys.length + rim; j++) {
      const here = isRoom(grid, i, j, level)
      const open = !here && storeys(grid, i, j) >= level // columns only
      const add = tool === 'rooms' && !here && (open || canAdd(grid, i, j))
      const outside = i < 0 || j < 0 || i === grid.xs.length || j === grid.ys.length
      if (outside && !add) continue
      const id = `${nodeName(i, j)}-${nodeName(i + 1, j + 1)}`
      const cut = !!grid.splits[`${i},${j},${level}`]
      const [x1, x2] = [i < 0 ? -ring : X[i], i < 0 ? 0 : X[i + 1] ?? W + ring]
      const [y1, y2] = [j < 0 ? -ring : Y[j], j < 0 ? 0 : Y[j + 1] ?? H + ring]
      const gapped = outside ? 3 : 0
      const act = {
        loads: here || open ? { name: `Slab ${id}`, sign: open ? 'open' : cut ? '' : `${grid.xs[i]} × ${grid.ys[j]}`, go: () => onPick({ kind: 'slab', id }) } : null,
        rooms: here ? { name: `Remove room ${id}`, sign: '×', go: () => room(i, j, id) }
          : add ? { name: `Add room ${outside ? `outside, ${i},${j}` : id}`, sign: '+', go: () => room(i, j, id) } : null,
        split: here || open ? { name: `${cut && !wholeLine ? 'Join' : 'Split'} room ${id}`, sign: cut && !wholeLine ? '×' : '÷', go: () => split(i, j, id) } : null,
        balcony: null,
      }[tool]
      const small = tool === 'loads'
      cells.push(
        <g key={`${i},${j}`} {...(act ? { ...press(act.go), 'aria-label': act.name } : {})}>
          <rect className={`room ${here && tool === 'loads' ? lookOf(parts.get(partKey('slab', id))) : ''} ${here ? '' : open ? 'open' : 'gone'} ${add ? 'add' : ''} ${is('slab', id) ? 'picked' : ''}`} x={x(x1) + gapped} y={y(y1) + gapped}
            width={(x2 - x1) * k - 2 * gapped} height={(y2 - y1) * k - 2 * gapped} rx={gapped} />
          {act?.sign && <text className={small ? 'soft-text' : 'sign'} x={x((x1 + x2) / 2)} y={y((y1 + y2) / 2) + (small ? 4 : cut && tool === 'split' ? 26 : 8)} textAnchor="middle">{act.sign}</text>}
        </g>,
      )
    }
  }

  // Shown for the newest grid only: names move when a line is added.
  const known = (s: [number, number]) => s[0] < X.length && s[1] < Y.length
  const beams = (loads?.beams ?? []).flatMap((b): { b: BuildingBeam; x1: number; y1: number; x2: number; y2: number }[] => {
    if ('from' in b) {
      if (!known(b.from) || !known(b.to) || !b.levels.some((l) => l.level === level)) return []
      return [{ b, x1: x(X[b.from[0]]), y1: y(Y[b.from[1]]), x2: x(X[b.to[0]]), y2: y(Y[b.to[1]]) }]
    }
    const [i, j] = b.bay
    const cut = grid.splits[`${i},${j},${level}`] // from the grid, so it follows at once
    if (!cut || i >= grid.xs.length || j >= grid.ys.length) return []
    const [cx, cy] = [x(X[i] + grid.xs[i] * cut.at), y(Y[j] + grid.ys[j] * cut.at)]
    return [cut.dir === 'x' ? { b, x1: x(X[i]), y1: cy, x2: x(X[i + 1]), y2: cy } : { b, x1: cx, y1: y(Y[j]), x2: cx, y2: y(Y[j + 1]) }]
  })
  const columns = loads?.columns.filter((c) => known(c.at) && c.storeys.length >= level) ?? []
  // Outer edges where a balcony hangs or could hang.
  const edges = [
    ...grid.xs.flatMap((_, i) => Y.map((_, j) => ({ dir: 'x' as const, i, j }))), ...grid.ys.flatMap((_, j) => X.map((_, i) => ({ dir: 'y' as const, i, j }))),
  ].filter((e) => canHang(grid, e.dir, e.i, e.j, level) && (tool === 'balcony' || grid.balconies[`${e.dir},${e.i},${e.j},${level}`]))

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

  // Where a column or beam was taken out: tap to put it back.
  const there = new Set(columns.map((c) => c.at.join(',')))
  const goneColumns = Object.entries(grid.goneColumns).filter(([at, from]) => from <= level && !there.has(at)).map(([at]) => at.split(',').map(Number))
  const goneBeams = Object.keys(grid.goneBeams).filter((k2) => k2.endsWith(`,${level}`)).map((k2) => k2.split(',')).filter(([d, i, j]) =>
    !loads?.beams.some((b) => 'from' in b && b.from.join() === `${i},${j}` && (b.from[1] === b.to[1]) === (d === 'x') && b.levels.some((l) => l.level === level)))
  function restore(name: string, next: Grid) {
    onGrid(next, `Put back ${name}`)
    say(`${name[0].toUpperCase()}${name.slice(1)} is back.`)
  }
  const without = <T,>(r: Record<string, T>, key: string) => Object.fromEntries(Object.entries(r).filter(([k2]) => k2 !== key)) as Record<string, T>
  const flag = (cx: number, cy: number, look: string) => (look === 'fail' || look === 'check' ? <text className={`flag ${look}`} x={cx} y={cy + 5} textAnchor="middle">!</text>
    : look === 'mine' ? <circle className="flag-dot" cx={cx} cy={cy} r={2.6} /> : null)

  const pc = (v: number, of: number) => `${(100 * v) / of}%`
  return (
    <div className="plan-box" style={{ aspectRatio: `${width} / ${height}`, maxWidth: Math.min(620, (560 * width) / height) }}>
      <svg ref={svg} className="plan" viewBox={`0 0 ${width} ${height}`} role="group" aria-label="Floor plan"
        onPointerMove={onMove} onPointerUp={() => setDrag(null)} onPointerCancel={() => setDrag(null)}>
        {X.map((v, i) => <line key={`x${i}`} className="grid-line" x1={x(v)} x2={x(v)} y1={24} y2={y(H)} />)}
        {Y.map((v, j) => <line key={`y${j}`} className="grid-line" x1={24} x2={x(W)} y1={y(v)} y2={y(v)} />)}
        {cells}
        {edges.map(balcony)}
        {beams.map(({ b, ...line }) => {
          const state = lookOf(parts.get(partKey('beam', b.id)))
          const look = `beam ${'bay' in b ? 'extra' : ''} ${state} ${is('beam', b.id) ? 'picked' : ''}`
          // Drawn thicker as it gets deeper, so heavy beams stand out.
          const beam = <line {...line} className={look} strokeWidth={2 + b.D / 130} />
          return tool === 'loads' ? (
            <g key={b.id} {...press(() => onPick({ kind: 'beam', id: b.id }))} aria-label={`Beam ${b.id}`}><line {...line} className="hit" />{beam}{flag((line.x1 + line.x2) / 2, (line.y1 + line.y2) / 2, state)}</g>
          ) : <g key={b.id} className="still">{beam}</g>
        })}
        {sketch.map(([x1, y1, x2, y2], n) => <line key={n} className="drawn" x1={x(x1)} y1={y(y1)} x2={x(x2)} y2={y(y2)} />)}
        {tool === 'loads' && goneBeams.map(([d, i, j]) => {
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
        {columns.map((c) => {
          const state = lookOf(parts.get(partKey('column', c.id)))
          const base = parts.get(partKey('footing', `${c.id}/f`)), foot = lookOf(base)
          const half = (footingSide(base, c.footing.side) / 2) * k
          const box = <rect className={`column ${state} ${is('column', c.id) ? 'picked' : ''}`} x={x(X[c.at[0]]) - 6} y={y(Y[c.at[1]]) - 6} width={12} height={12} />
          return tool === 'loads' ? (
            <g key={c.id} {...press(() => onPick({ kind: 'column', id: c.id }))} aria-label={`Column ${c.id}`}>
              {level === 1 && <rect className={`footing ${foot}`} x={x(X[c.at[0]]) - half} y={y(Y[c.at[1]]) - half} width={2 * half} height={2 * half} />}
              <circle className="hit" cx={x(X[c.at[0]])} cy={y(Y[c.at[1]])} r={15} />{box}{flag(x(X[c.at[0]]), y(Y[c.at[1]]), state)}
            </g>
          ) : <g key={c.id} className="still">{box}</g>
        })}
        {X.map((_, i) => bubble('xs', i))}
        {Y.map((_, j) => bubble('ys', j))}
      </svg>
      {grid.xs.map((g, i) => <Gap key={`x${i}`} value={g} label={`Width between ${lineName('xs', i)} and ${lineName('xs', i + 1)}, m`}
        style={{ left: pc(x(X[i] + g / 2), width), top: pc(y(H + ring) + FOOT / 2 + 2, height) }} onChange={(v) => setGap('xs', i, v)} />)}
      {grid.ys.map((g, j) => <Gap key={`y${j}`} value={g} label={`Length between ${j + 1} and ${j + 2}, m`}
        style={{ left: pc(x(W + ring) + SIDE / 2 + 2, width), top: pc(y(Y[j] + g / 2), height) }} onChange={(v) => setGap('ys', j, v)} />)}
    </div>
  )
}
