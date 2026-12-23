import type { ReactNode } from 'react'
import { fmt } from './shared'
import type { Form } from './shared'

const num = (f: Form, k: string) => Number(f[k]) || 0

/** An arrow pointing down, ending at y2. */
function Down({ x, y1, y2, kind }: { x: number; y1: number; y2: number; kind: string }) {
  return (
    <g className={kind}>
      <line x1={x} y1={y1} x2={x} y2={y2 - 6} strokeWidth={3} />
      <path d={`M${x - 5} ${y2 - 9} L${x} ${y2} L${x + 5} ${y2 - 9} Z`} />
    </g>
  )
}

/** A curved arrow for a moment, over the point (x, y). */
function Turn({ x, y, text }: { x: number; y: number; text: string }) {
  return (
    <g className="turn">
      <path className="arc" d={`M${x - 20} ${y + 8} A 21 21 0 1 1 ${x + 20} ${y + 8}`} />
      <path d={`M${x + 14} ${y + 5} L${x + 19} ${y + 15} L${x + 25} ${y + 5} Z`} />
      <text x={x + 30} y={y}>{text}</text>
    </g>
  )
}

function Key({ dead, live, unit, children }: { dead: number; live: number; unit: string; children?: ReactNode }) {
  return (
    <figcaption>
      <span className="key live">Live {fmt(live, 2)} {unit}</span>
      <span className="key dead">Dead {fmt(dead, 2)} {unit}</span>
      <span>Total {fmt(dead + live, 2)} {unit}. Designed for 1.5 times this: {fmt(1.5 * (dead + live), 2)} {unit}</span>
      {children}
    </figcaption>
  )
}

function Arrows({ x, foot, dead, live }: { x: number; foot: number; dead: number; live: number }) {
  const most = Math.max(dead, live)
  const long = (v: number) => (v > 0 && most > 0 ? Math.max(16, (44 * v) / most) : 0)
  return (
    <>
      {dead > 0 && <Down x={x - 7} y1={foot - long(dead)} y2={foot} kind="dead" />}
      {live > 0 && <Down x={x + 7} y1={foot - long(live)} y2={foot} kind="live" />}
    </>
  )
}

/** Loads on the column and its shape, redrawn on every change. */
export function ColumnDiagram({ f }: { f: Form }) {
  const round = f.shape === 'circ'
  const D = num(f, 'D')
  const b = round ? D : num(f, 'b')
  const height = num(f, 'height')
  const dead = num(f, 'pDead') + (25 * (round ? (Math.PI / 4) * D * D : b * D) * height) / 1e6
  const live = num(f, 'pLive')
  const mx = num(f, 'mxDead') + num(f, 'mxLive')
  const my = num(f, 'myDead') + num(f, 'myLive')
  const [top, bottom, cx] = [72, 190, 92]
  // width of the column in the same scale as its height, within reason
  const w = Math.min(Math.max(height > 0 ? ((D / 1000) * (bottom - top)) / height : 14, 10), 60)
  const k = 84 / Math.max(b, D, 1)
  const sx = 262
  const sy = 124
  const spoken = `Dead load ${fmt(dead, 1)} kN with own weight, live load ${fmt(live, 1)} kN, moments ${fmt(mx, 1)} and ${fmt(my, 1)} kN·m, height ${fmt(height, 2)} m`
  return (
    <figure className="wide load-diagram">
      <svg viewBox="0 0 340 218" role="img" aria-label={spoken}>
        <Arrows x={cx} foot={top - 2} dead={dead} live={live} />
        {mx > 0 && <Turn x={cx} y={34} text={`${fmt(mx, 1)} kN·m`} />}
        <rect className="member on" x={cx - w / 2} y={top} width={w} height={bottom - top} />
        {f.ends !== 'free' && <rect className="support" x={cx - 48} y={top - 1} width={96} height={7} />}
        <rect className="support" x={cx - 48} y={bottom} width={96} height={9} />
        <g className="dim">
          <line x1={24} y1={top} x2={24} y2={bottom} /><line x1={19} y1={top} x2={29} y2={top} /><line x1={19} y1={bottom} x2={29} y2={bottom} />
          <text x={4} y={bottom + 22}>{height > 0 ? `${fmt(height, 2)} m high` : 'Enter the height'}</text>
        </g>
        {b > 0 && D > 0 && (round
          ? <circle className="shape" cx={sx} cy={sy} r={(D * k) / 2} />
          : <rect className="shape" x={sx - (b * k) / 2} y={sy - (D * k) / 2} width={b * k} height={D * k} />)}
        {b > 0 && D > 0 && <text x={sx} y={sy + (D * k) / 2 + 16} textAnchor="middle">{round ? `${fmt(D, 0)} mm round` : `${fmt(b, 0)} × ${fmt(D, 0)} mm`}</text>}
        <text x={sx} y={72} textAnchor="middle" className="soft">From above</text>
      </svg>
      <Key dead={dead} live={live} unit="kN">{(mx > 0 || my > 0) && <span>Moment along the depth {fmt(mx, 1)} kN·m, along the width {fmt(my, 1)} kN·m</span>}</Key>
    </figure>
  )
}

/** Loads on the footing and a first guess of its size and soil pressure. */
export function FootingDiagram({ f }: { f: Form }) {
  const dead = num(f, 'pDead')
  const live = num(f, 'pLive')
  const mx = num(f, 'mxDead') + num(f, 'mxLive')
  const depth = num(f, 'depth')
  const sbc = num(f, 'sbc')
  const load = dead + live
  // First guess of the base, before the design: load over what the soil has left after the footing and earth
  const spare = sbc - 21 * depth
  const guess = spare > 0 ? Math.sqrt(load / spare) : 0
  const L = num(f, 'L') / 1000 || (num(f, 'B') && spare > 0 ? load / spare / (num(f, 'B') / 1000) : guess)
  const B = num(f, 'B') / 1000 || (L > 0 && spare > 0 ? load / spare / L : 0)
  const pressure = L > 0 && B > 0 ? load / (L * B) + 21 * depth : 0
  const over = pressure > sbc * 1.001
  const k = 230 / Math.max(L, 2.5)
  const w = Math.max(L * k, 40)
  const cw = Math.max((num(f, 'colD') / 1000) * k, 12)
  const cx = 160
  const [ground, top, base] = [84, 124, 150]
  const xs = Array.from({ length: 9 }, (_, i) => cx - w / 2 + 6 + ((w - 12) * i) / 8)
  return (
    <figure className="wide load-diagram">
      <svg viewBox="0 0 340 208" role="img" aria-label={`Dead load ${fmt(dead, 1)} kN, live load ${fmt(live, 1)} kN on a footing about ${fmt(L, 1)} by ${fmt(B, 1)} m, soil pressure about ${fmt(pressure, 0)} kN/m²`}>
        <rect className="earth" x={8} y={ground} width={324} height={base - ground} />
        <line className="ground" x1={8} y1={ground} x2={332} y2={ground} />
        <Arrows x={cx} foot={58} dead={dead} live={live} />
        {mx > 0 && <Turn x={cx} y={28} text={`${fmt(mx, 1)} kN·m`} />}
        <rect className="shape" x={cx - cw / 2} y={60} width={cw} height={top - 60} />
        <rect className="shape" x={cx - w / 2} y={top} width={w} height={base - top} />
        <g className={over ? 'soil over' : 'soil'}>
          {xs.map((x) => (
            <g key={x}><line x1={x} y1={base + 22} x2={x} y2={base + 7} /><path d={`M${x - 3} ${base + 8} L${x} ${base + 2} L${x + 3} ${base + 8} Z`} /></g>
          ))}
        </g>
        <g className="dim">
          <line x1={318} y1={ground} x2={318} y2={base} /><line x1={313} y1={base} x2={323} y2={base} />
          <text x={312} y={(ground + base) / 2 + 4} textAnchor="end">{fmt(depth, 2)} m</text>
          <text x={cx} y={base + 38} textAnchor="middle">{L > 0 ? `${f.L && f.B ? '' : 'about '}${fmt(L, 1)} × ${fmt(B, 1)} m` : 'Enter the load and soil'}</text>
          {pressure > 0 && <text x={cx} y={base + 53} textAnchor="middle">soil pressure about {fmt(pressure, 0)} of {fmt(sbc, 0)} kN/m²</text>}
        </g>
      </svg>
      <Key dead={dead} live={live} unit="kN">{over && <span className="error-text">The soil cannot take this. Make the footing larger.</span>}</Key>
    </figure>
  )
}
