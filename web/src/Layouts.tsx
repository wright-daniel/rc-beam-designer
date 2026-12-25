import type { BuildingDesign, Spacing } from './api'
import { NAMES, SPACINGS, bestOf, checksOf, rowOf, useSpacings } from './layoutRows'
import type { Row } from './layoutRows'
import { fmt } from './shared'

/** A drawn building on other columns, each designed in full, before one of them is used. */
export function Layouts({ of, design, chosen, onChoose, busy, cost }: {
  /** Rupees for a whole design, at the user's prices. */
  cost: (d: BuildingDesign) => number
  /** Changes when the rooms do: everything is worked out again. */
  of: string
  design: (s: Spacing, live: () => boolean) => Promise<BuildingDesign | null>
  chosen: Spacing; onChoose: (s: Spacing) => void; busy?: boolean
}) {
  const got = useSpacings(of, design)
  const rows = Object.fromEntries(SPACINGS.map((s) => { const d = got[s]; return [s, d && d !== 'none' ? rowOf(d, cost(d)) : d] })) as Partial<Record<Spacing, Row | 'none'>>
  const known = SPACINGS.flatMap((s) => { const r = rows[s]; return r && r !== 'none' ? [{ s, r }] : [] })
  const best = SPACINGS.every((s) => rows[s]) ? bestOf(known) : null
  const cheapest = best?.r.cost || 0
  const cells = (r: Row | undefined | 'none') => (!r ? <td colSpan={7}>Working it out…</td> : r === 'none' ? <td colSpan={7}>Does not fit these rooms</td> : (
    <>
      <td className={r.bad ? 'too-small' : ''}>{checksOf(r)}</td>
      <td>{r.foot}</td>
      <td className="num">{r.columns}</td><td className="num">{r.beams}</td><td className="num">{r.slab} mm</td><td className="num">{fmt(r.concrete, 0)} m³</td>
      <td className="num">{cheapest ? (Math.abs(r.cost / cheapest - 1) < 0.005 ? 'same' : `${r.cost > cheapest ? '+' : '−'}${fmt(100 * Math.abs(r.cost / cheapest - 1), 0)}%`) : ''}</td>
    </>
  ))
  return (
    <>
      <div className="table-wrap">
        <table className="layouts">
          <thead><tr><th>Layout</th><th>Checks</th><th>Stands on</th><th className="num">Columns</th><th className="num">Beams</th><th className="num">Slab</th><th className="num">Concrete</th><th className="num">Cost</th></tr></thead>
          <tbody>
            {SPACINGS.map((s) => (
              <tr key={s} className={chosen === s ? 'now' : ''}>
                <td><button type="button" className="link" disabled={busy || rows[s] === 'none'} aria-pressed={chosen === s} onClick={() => onChoose(s)}>{NAMES[s]}</button>{best?.s === s && <span className="tag">Recommended</span>}</td>
                {cells(rows[s])}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {[...new Set(known.map(({ r }) => r.why))].filter(Boolean).map((why) => {
        const same = known.filter(({ r }) => r.why === why)
        return <p key={why} className={`row-note ${same[0].r.bad ? 'too-small' : ''}`}><strong>{same.length === known.length && known.length > 1 ? 'Every layout' : same.map(({ s }) => NAMES[s]).join('; ')}:</strong> {why}</p>
      })}
      <p className="row-note">Tap a name to see it on the drawing. Recommended: the fewest problems first, then the lowest construction cost at the prices you chose, footings included. Costs are compared with the recommended one.</p>
    </>
  )
}
