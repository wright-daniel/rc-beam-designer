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

/** The wall, the ground and what pushes on it, to scale; dashed where the app still chooses. */
export function WallDiagram({ f }: { f: Form }) {
  const h = Math.max(num(f, 'height'), 0.5)
  const depth = num(f, 'depth')
  const H = h + depth
  const phi = (num(f, 'phi') * Math.PI) / 180
  const slope = Math.min((num(f, 'slope') * Math.PI) / 180, phi)
  const c = Math.cos(slope), root = Math.sqrt(Math.max(c * c - Math.cos(phi) ** 2, 0))
  const ka = (c * c * (c - root)) / (c + root)
  const water = Math.min(num(f, 'water'), H)
  const load = num(f, 'surcharge')
  const g = num(f, 'gamma')
  const foot = ka * (g * H - 8 * water + load) + 10 * water
  const push = ka * (0.5 * g * H * H + load * H) - 0.5 * ka * 8 * water * water + 5 * water * water
  const chosen = !(f.stem && f.base && f.B)
  const stem = num(f, 'stem') / 1000 || H / 12
  const base = Math.min(num(f, 'base') / 1000 || H / 12, depth || H / 12)
  const B = num(f, 'B') / 1000 || 0.6 * H
  const toe = f.toe ? num(f, 'toe') / 1000 : 0.15 * B
  const key = num(f, 'key') / 1000
  const k = Math.min(150 / (H + key), 150 / Math.max(B, 1))
  const x0 = 62
  const kind = f.kind
  const strip = num(f, 'strip') > 0 && num(f, 'stripWidth') > 0
  const ground = 34 + (slope ? 14 : 0)
  const y = (v: number) => ground + v * k
  const back = x0 + (toe + stem) * k
  const front = back - Math.min(stem, 0.2) * k
  const right = Math.max(x0 + B * k + 8, back + 50)
  const wide = Math.min(foot > 0 ? 70 : 0, 330 - right)
  const p = (v: number) => (foot > 0 ? (ka * (g * v + load) + Math.max(v - (H - water), 0) * (10 - ka * 8)) / foot : 0) * wide
  const levels = Array.from({ length: 6 }, (_, n) => (H * (n + 1)) / 6)
  return (
    <figure className="wide load-diagram">
      <svg viewBox="0 0 340 226" role="img" aria-label={`Wall holding ${fmt(h, 2)} m of earth, base ${fmt(depth, 2)} m deep, push ${fmt(push, 0)} kN on every metre`}>
        <rect className="earth" x={back} y={ground} width={right - back} height={H * k} />
        <rect className="earth" x={8} y={y(h)} width={back - 8} height={depth * k} />
        {slope > 0 && <path className="earth" d={`M${back} ${ground} H${right} V${ground - Math.min((right - back) * Math.tan(slope), 42)} Z`} />}
        <line className="ground" x1={back} y1={ground} x2={right} y2={ground - Math.min((right - back) * Math.tan(slope), 42)} />
        <line className="ground" x1={8} y1={y(h)} x2={back} y2={y(h)} />
        {load > 0 && !slope && Array.from({ length: 4 }, (_, n) => <Down key={n} x={back + 8 + ((right - back - 16) * n) / 3} y1={ground - 20} y2={ground - 1} kind="live" />)}
        {water > 0 && <line className="water" x1={back} y1={y(H - water)} x2={right} y2={y(H - water)} />}
        {strip && <rect className="strip" x={Math.min(back + num(f, 'stripFrom') * k, right - 8)} y={ground - 8 - (slope ? 10 : 0)} width={Math.max(Math.min(num(f, 'stripWidth') * k, right - Math.min(back + num(f, 'stripFrom') * k, right - 8)), 6)} height={6} />}
        {kind === 'counterfort' && <path className="shape" strokeDasharray="4 3" d={`M${back} ${ground} L${x0 + B * k} ${y(H - base)} H${back} Z`} />}
        <path className="shape" strokeDasharray={chosen || kind ? '4 3' : undefined}
          d={kind === 'gravity' ? `M${back - 0.3 * k} ${ground} H${back} L${x0 + B * k} ${y(H)} H${x0} Z` : `M${front} ${ground} H${back} V${y(H - base)} H${x0 + B * k} V${y(H)} ${key ? `H${back} V${y(H + key)} H${back - stem * k} V${y(H)}` : ''} H${x0} V${y(H - base)} H${back - stem * k} Z`} />
        {wide > 0 && (
          <g className="push">
            <path className="band" d={`M${right + 4} ${ground} H${right + 4 + p(0)} ${water > 0 ? `L${right + 4 + p(H - water)} ${y(H - water)}` : ''} L${right + 4 + p(H)} ${y(H)} H${right + 4} Z`} />
            {levels.map((v) => (p(v) > 9 ? (
              <g key={v}><line x1={right + 4 + p(v)} y1={y(v)} x2={right + 12} y2={y(v)} /><path className="tip" d={`M${right + 13} ${y(v) - 3} L${right + 6} ${y(v)} L${right + 13} ${y(v) + 3} Z`} /></g>
            ) : null))}
          </g>
        )}
        <g className="dim">
          <line x1={14} y1={ground} x2={14} y2={y(H)} />
          {[0, h, H].map((v) => <line key={v} x1={10} y1={y(v)} x2={18} y2={y(v)} />)}
          <text x={20} y={y(h / 2) + 4}>{fmt(h, 2)} m</text>
          <text x={20} y={y(h + depth / 2) + 4}>{fmt(depth, 2)} m</text>
          <text x={170} y={y(H + key) + 20} textAnchor="middle">pushed forward by {fmt(push, 0)} kN on every metre</text>
        </g>
      </svg>
      <figcaption>
        {strip && <span className="live"><span className="key">Road or footing behind {fmt(num(f, 'strip'), 1)} kN/m², not in the push shown here</span></span>}
        {load > 0 && <span className="live"><span className="key">Load on the ground behind {fmt(load, 1)} kN/m²</span></span>}
        <span className="push"><span className="key">Push of the earth{water > 0 ? ' and water' : ''}, strongest at the bottom</span></span>
        {(chosen || kind) && <span>Dashed: a first guess. The app works out the real sizes.</span>}
      </figcaption>
    </figure>
  )
}
