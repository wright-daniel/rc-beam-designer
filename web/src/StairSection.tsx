import type { Stair, StairShape } from './api'
import { fmt } from './shared'
import { pieces } from './stairShape'

/** The stair seen from the side, with its landing, on one storey. */
export function StairSection({ stair, shape: g }: { stair: Stair; shape: StairShape }) {
  const parts = pieces(g, stair.waist, stair.side)
  const s = Math.min(300 / g.run, 200 / g.height) // points for each m
  const [ox, oy] = [44, 24 + g.height * s]
  const x = (u: number) => ox + u * s
  const y = (z: number) => oy - z * s
  const w = ox + g.run * s + 62, h = oy + 40
  const mid = g.flights[0] * g.rise
  const goes = parts.find((p) => p.flight)!
  return (
    <details className="footing-cut" open>
      <summary>Stair seen from the side</summary>
      <svg viewBox={`0 0 ${w} ${h}`} role="img" aria-label={`${g.risers} steps to climb ${fmt(g.height, 2)} m in ${fmt(g.run, 2)} m`}>
        <line className="size" x1={ox - 10} x2={x(g.run) + 12} y1={y(0)} y2={y(0)} />
        <line className="size" x1={ox - 10} x2={x(g.run) + 12} y1={y(g.height)} y2={y(g.height)} />
        {[...parts].reverse().map((p, n) => <polygon key={n} className={g.kind === 'straight' || n === parts.length - 1 || !p.flight ? 'concrete' : 'concrete far'} points={p.outline.map(([u, z]) => `${x(u)},${y(z)}`).join(' ')} />)}
        <line className="size" x1={x(g.run) + 18} x2={x(g.run) + 18} y1={y(0)} y2={y(g.height)} />
        <text x={x(g.run) + 22} y={y(g.height / 2)}>{fmt(g.height, 2)} m</text>
        <text x={x(0)} y={y(g.height) - 8}>Floor above</text>
        {g.landing > 0 && <text x={g.kind === 'dog' ? x(0) + 2 : x(g.going[0] + 0.1)} y={y(mid) - 6}>Landing {fmt(g.landing, 2)} m</text>}
        <line className="size" x1={x(goes.at[0])} x2={x(goes.at[1])} y1={y(0) + 16} y2={y(0) + 16} />
        <text x={x((goes.at[0] + goes.at[1]) / 2)} y={y(0) + 30} textAnchor="middle">{g.flights[0]} steps, {fmt(g.going[0], 2)} m</text>
      </svg>
    </details>
  )
}
