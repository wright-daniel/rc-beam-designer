import { fmt } from './shared'

export interface Diagram {
  unit: string
  /** Even loads, unfactored, drawn from the member upwards. */
  dead: number
  live: number
  ownWeight: number
  span: number
  support: 'simple' | 'cantilever'
  /** The member carries on past this end. */
  onLeft?: boolean
  onRight?: boolean
  points?: { dead: number; live: number; at: number }[]
}

const W = 340
const LEFT = 34
const RIGHT = W - 34
const BAND = 64 // height shared by the dead and live bands

/** Loads on the member, to scale with each other. Redrawn on every change. */
export function LoadDiagram({ d }: { d: Diagram }) {
  const dead = d.dead + d.ownWeight
  const total = dead + d.live
  const points = (d.points ?? []).filter((p) => p.dead + p.live > 0 && p.at > 0 && p.at <= d.span)
  const biggest = Math.max(...points.map((p) => p.dead + p.live), 0)
  const height = (v: number) => (v > 0 && total > 0 ? Math.max(14, (BAND * v) / total) : 0)
  const hDead = height(dead)
  const hLive = height(d.live)
  const rows = points.length ? 24 + 13 * (Math.min(points.length, 3) - 1) : 0
  const beamTop = 16 + rows + BAND + 22
  const beamBottom = beamTop + 11
  const deadTop = beamTop - hDead
  const liveTop = deadTop - hLive
  const cantilever = d.support === 'cantilever'
  const x = (m: number) => LEFT + ((RIGHT - LEFT) * m) / (d.span || 1)
  const n = 9
  const xs = Array.from({ length: n }, (_, i) => LEFT + ((RIGHT - LEFT) * i) / (n - 1))
  const dimY = beamBottom + 36
  const spoken = [
    `Dead load ${fmt(dead, 2)} ${d.unit} including own weight`, `live load ${fmt(d.live, 2)} ${d.unit}`,
    ...points.map((p) => `point load ${fmt(p.dead + p.live, 2)} kN at ${fmt(p.at, 2)} m`), `span ${fmt(d.span, 2)} m`,
  ].join(', ')

  const band = (kind: string, top: number, h: number) => h > 0 && (
    <g className={kind}>
      <rect x={LEFT} y={top} width={RIGHT - LEFT} height={h} className="band" />
      {xs.map((v) => (
        <g key={v}>
          <line x1={v} y1={top} x2={v} y2={top + h - 2} />
          <path d={`M${v - 3} ${top + h - 6} L${v} ${top + h - 1} L${v + 3} ${top + h - 6} Z`} />
        </g>
      ))}
    </g>
  )
  const support = (at: number) => <path className="support" d={`M${at} ${beamBottom} l-9 15 h18 Z`} />

  return (
    <figure className="wide load-diagram">
      <svg viewBox={`0 0 ${W} ${dimY + 10}`} role="img" aria-label={spoken}>
        {band('dead', deadTop, hDead)}
        {band('live', liveTop, hLive)}
        {points.map((p, i) => {
          const v = p.dead + p.live
          const foot = beamTop - 1
          const top = liveTop - 8 - 13 * (i % 3) - (6 * v) / biggest
          const at = x(p.at)
          return (
            <g key={i} className="point-load">
              <line x1={at} y1={top} x2={at} y2={foot - 6} />
              <path d={`M${at - 5} ${foot - 8} L${at} ${foot} L${at + 5} ${foot - 8} Z`} />
              <text x={Math.min(Math.max(at, 40), W - 40)} y={top - 3} textAnchor="middle">{fmt(v, 2)} kN</text>
            </g>
          )
        })}
        <rect className="member" x={LEFT} y={beamTop} width={RIGHT - LEFT} height={beamBottom - beamTop} />
        {d.onLeft && <rect className="member on" x={LEFT - 20} y={beamTop} width={20} height={beamBottom - beamTop} />}
        {d.onRight && <rect className="member on" x={RIGHT} y={beamTop} width={20} height={beamBottom - beamTop} />}
        {cantilever ? <rect className="support" x={LEFT - 12} y={beamTop - 18} width={12} height={47} /> : <>{support(LEFT)}{support(RIGHT)}</>}
        <g className="dim">
          <line x1={LEFT} y1={dimY - 10} x2={RIGHT} y2={dimY - 10} />
          <line x1={LEFT} y1={dimY - 14} x2={LEFT} y2={dimY - 6} />
          <line x1={RIGHT} y1={dimY - 14} x2={RIGHT} y2={dimY - 6} />
          <text x={W / 2} y={dimY + 4} textAnchor="middle">{d.span > 0 ? `${fmt(d.span, 2)} m` : 'Enter the span'}</text>
        </g>
      </svg>
      <figcaption>
        <span className="key live">Live {fmt(d.live, 2)} {d.unit}</span>
        <span className="key dead">
          Dead {fmt(dead, 2)} {d.unit}{d.ownWeight > 0 && ` (${fmt(d.dead, 2)} + own weight ${fmt(d.ownWeight, 2)})`}
        </span>
        <span>Total {fmt(total, 2)} {d.unit}. Designed for 1.5 times this: {fmt(1.5 * total, 2)} {d.unit}</span>
      </figcaption>
    </figure>
  )
}
