import { useRef, useState } from 'react'
import type { PointerEvent } from 'react'
import { wallsOf } from './grid'

const SNAP = 0.5
const PAPERS = [[14, 10], [20, 15], [30, 22]]
type Wall = number[]
type SketchTool = 'room' | 'wall' | 'erase'

const EXAMPLE: Wall[] = [
  [1, 1, 12, 1], [12, 1, 12, 9], [12, 9, 1, 9], [1, 9, 1, 1], [5, 1, 5, 9], [9, 1, 9, 9], [1, 5, 5, 5], [9, 5, 12, 5], [5, 6.5, 9, 6.5], [10.5, 5, 10.5, 9],
]

const textOf = (walls: Wall[]) => walls.map((w) => w.join(',')).join(';')

const TOOLS: Record<SketchTool, string> = { room: 'Draw a room', wall: 'Draw a wall', erase: 'Erase' }
const HELP: Record<SketchTool, string> = {
  room: 'Drag from one corner of a room to the other. Rooms can share walls.',
  wall: 'Drag along a wall. Draw straight through doors and windows.',
  erase: 'Tap a wall to rub it out.',
}

/** A sheet of squared paper, half a metre to the square, for drawing walls. */
export function Sketch({ value, onChange, onMake, busy }: { value: string; onChange: (v: string, label: string) => void; onMake: () => void; busy: boolean }) {
  const walls = wallsOf(value)
  const far = [Math.max(0, ...walls.flatMap((w) => [w[0], w[2]])), Math.max(0, ...walls.flatMap((w) => [w[1], w[3]]))]
  const fits = PAPERS.findIndex(([w, h]) => far[0] <= w && far[1] <= h)
  const [chosen, setPaper] = useState(0)
  const paper = Math.max(chosen, fits < 0 ? PAPERS.length - 1 : fits)
  const [W, H] = PAPERS[paper]
  const [tool, setTool] = useState<SketchTool>('room')
  const [line, setLine] = useState<Wall | null>(null)
  const svg = useRef<SVGSVGElement>(null)

  const spot = (e: PointerEvent) => {
    const p = new DOMPoint(e.clientX, e.clientY).matrixTransform(svg.current!.getScreenCTM()!.inverse())
    const snap = (v: number, most: number) => Math.min(Math.max(Math.round(v / SNAP) * SNAP, 0), most)
    return [snap(p.x, W), snap(p.y, H)]
  }
  /** A wall keeps to the direction it is dragged furthest in. */
  const straight = ([x1, y1, x2, y2]: Wall): Wall => (tool === 'room' ? [x1, y1, x2, y2] : Math.abs(x2 - x1) >= Math.abs(y2 - y1) ? [x1, y1, x2, y1] : [x1, y1, x1, y2])

  function down(e: PointerEvent) {
    if (tool === 'erase') return
    svg.current!.setPointerCapture(e.pointerId)
    const [x, y] = spot(e)
    setLine([x, y, x, y])
  }
  function up() {
    if (!line) return
    const [x1, y1, x2, y2] = straight(line)
    setLine(null)
    const [w, h] = [Math.abs(x2 - x1), Math.abs(y2 - y1)]
    if (tool === 'room' ? !w || !h : !w && !h) return
    const drawn = tool === 'wall' ? [[x1, y1, x2, y2]] : [[x1, y1, x2, y1], [x2, y1, x2, y2], [x1, y2, x2, y2], [x1, y1, x1, y2]]
    onChange(textOf([...walls, ...drawn]), tool === 'wall' ? `Drew a wall, ${w + h} m` : `Drew a room, ${w} × ${h} m`)
  }

  const now = line && straight(line)
  const size = now && [Math.abs(now[2] - now[0]), Math.abs(now[3] - now[1])]
  return (
    <>
      <div className="view-switch small" role="group" aria-label="Pencil">
        {(Object.keys(TOOLS) as SketchTool[]).map((t) => <button key={t} type="button" aria-pressed={tool === t} onClick={() => setTool(t)}>{TOOLS[t]}</button>)}
      </div>
      <svg ref={svg} className={`paper ${tool}`} viewBox={`-0.3 -0.3 ${W + 0.6} ${H + 0.6}`} role="img" aria-label="Paper for drawing walls"
        onPointerDown={down} onPointerMove={(e) => { if (line) { const [x, y] = spot(e); setLine([line[0], line[1], x, y]) } }} onPointerUp={up} onPointerCancel={() => setLine(null)}>
        {Array.from({ length: W + 1 }, (_, n) => <line key={`v${n}`} className={n % 5 ? 'square' : 'square five'} x1={n} x2={n} y1={0} y2={H} />)}
        {Array.from({ length: H + 1 }, (_, n) => <line key={`h${n}`} className={n % 5 ? 'square' : 'square five'} y1={n} y2={n} x1={0} x2={W} />)}
        {walls.map(([x1, y1, x2, y2], n) => (
          <g key={n} {...(tool === 'erase' ? {
            role: 'button', tabIndex: 0, 'aria-label': `Rub out wall ${n + 1}`, onClick: () => onChange(textOf(walls.filter((_, k) => k !== n)), 'Rubbed out a wall'),
          } : {})}>
            <line className="reach" x1={x1} y1={y1} x2={x2} y2={y2} />
            <line className="wall" x1={x1} y1={y1} x2={x2} y2={y2} />
          </g>
        ))}
        {now && (tool === 'room' ? <rect className="fresh" x={Math.min(now[0], now[2])} y={Math.min(now[1], now[3])} width={size![0]} height={size![1]} />
          : <line className="wall fresh" x1={now[0]} y1={now[1]} x2={now[2]} y2={now[3]} />)}
        {now && size![0] + size![1] > 0 && (
          <text className="length" x={Math.min(Math.max((now[0] + now[2]) / 2, 1.5), W - 1.5)} y={Math.max(Math.min(now[1], now[3]) - 0.4, 0.8)} textAnchor="middle" fontSize={W / 22}>
            {tool === 'room' ? `${size![0]} × ${size![1]} m` : `${size![0] + size![1]} m`}</text>
        )}
      </svg>
      <p className="row-note">{HELP[tool]} One small square is 1 m. You can type exact sizes on the floor plan afterwards.</p>
      <div className="sketch-buttons">
        <button type="button" disabled={walls.length < 4 || busy} onClick={onMake}>Place columns, beams, slabs and footings</button>
        {!walls.length && <button type="button" className="secondary" onClick={() => onChange(textOf(EXAMPLE), 'Example sketch')}>Show an example</button>}
        {paper < PAPERS.length - 1 && <button type="button" className="secondary" onClick={() => setPaper(paper + 1)}>Bigger paper</button>}
        {walls.length > 0 && <button type="button" className="secondary" onClick={() => onChange('', 'Cleared the sketch')}>Clear</button>}
      </div>
    </>
  )
}
