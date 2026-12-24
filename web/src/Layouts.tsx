import { useEffect, useState } from 'react'
import type { BuildingDesign, Spacing } from './api'
import { fmt } from './shared'

const NAMES: Record<Spacing, string> = { usual: 'Balanced', fewer: 'Fewer columns, larger beams', closer: 'More columns, shorter beams' }
const SPACINGS = Object.keys(NAMES) as Spacing[]
export type Choice = Spacing | 'now'

interface Row { columns: number; beams: number; slab: number; concrete: number; cost: number; bad: number; shared: number }
const rowOf = ({ loads, parts }: BuildingDesign, cost: number): Row => ({
  columns: loads.columns.length, beams: loads.beams.length, slab: loads.slab, concrete: loads.total.concrete + (loads.footConcrete ?? 0), cost,
  bad: parts.filter((p) => p.state !== 'ok').length, shared: parts.filter((p) => (p.columns?.length ?? 0) > 1).length,
})

/** The same rooms with other columns, each designed in full. */
export function Layouts({ of, design, now, chosen, onChoose, busy, cost }: {
  /** Rupees for a whole design, at the user's prices. */
  cost: (d: BuildingDesign) => number
  /** Changes when the rooms do: everything is worked out again. */
  of: string
  design: (s: Spacing, live: () => boolean) => Promise<BuildingDesign | null>
  now?: BuildingDesign | null; chosen: Choice; onChoose: (s: Spacing) => void; busy?: boolean
}) {
  const [got, setGot] = useState<{ of: string; rows: Partial<Record<Spacing, Row | 'none'>> }>({ of, rows: {} })
  useEffect(() => {
    let live = true
    void (async () => {
      for (const s of SPACINGS) {
        const d = await design(s, () => live).catch(() => null)
        if (!live) return
        setGot((g) => ({ of, rows: { ...(g.of === of ? g.rows : {}), [s]: d ? rowOf(d, cost(d)) : 'none' } }))
      }
    })()
    return () => { live = false }
    // The design function is new on every drawing of the page; `of` says when the answer changes.
    // oxlint-disable-next-line react-hooks/exhaustive-deps
  }, [of])
  const rows = got.of === of ? got.rows : {}
  const known = SPACINGS.flatMap((s) => { const r = rows[s]; return r && r !== 'none' ? [{ s, r }] : [] })
  const best = SPACINGS.every((s) => rows[s]) && known.length ? known.reduce((a, b) => (b.r.bad < a.r.bad || (b.r.bad === a.r.bad && b.r.cost < a.r.cost) ? b : a)) : null
  const cheapest = best?.r.cost || 0
  const cells = (r: Row | undefined | 'none') => (!r ? <td colSpan={6}>Working it out…</td> : r === 'none' ? <td colSpan={6}>Does not fit these rooms</td> : (
    <>
      <td className="num">{r.columns}</td><td className="num">{r.beams}</td><td className="num">{r.slab} mm</td><td className="num">{fmt(r.concrete, 0)} m³</td>
      <td className="num">{cheapest ? (Math.abs(r.cost / cheapest - 1) < 0.005 ? 'same' : `${r.cost > cheapest ? '+' : '−'}${fmt(100 * Math.abs(r.cost / cheapest - 1), 0)}%`) : ''}</td>
      <td className={r.bad ? 'too-small' : ''}>{r.bad ? `${r.bad} need attention` : 'All pass'}{r.shared ? `, ${r.shared} shared footing${r.shared > 1 ? 's' : ''}` : ''}</td>
    </>
  ))
  return (
    <>
      <div className="table-wrap">
        <table className="layouts">
          <thead><tr><th>Layout</th><th className="num">Columns</th><th className="num">Beams</th><th className="num">Slab</th><th className="num">Concrete</th><th className="num">Cost</th><th>Checks</th></tr></thead>
          <tbody>
            {now !== undefined && <tr><td>As it is now</td>{cells(now ? rowOf(now, cost(now)) : undefined)}</tr>}
            {SPACINGS.map((s) => (
              <tr key={s} className={chosen === s ? 'now' : ''}>
                <td><button type="button" className="link" disabled={busy || rows[s] === 'none'} aria-pressed={chosen === s} onClick={() => onChoose(s)}>{NAMES[s]}</button>{best?.s === s && <span className="tag">Recommended</span>}</td>
                {cells(rows[s])}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="row-note">Tap a name to {now === undefined ? 'see it on the drawing' : 'use it'}. Recommended: the fewest problems first, then the lowest construction cost at the prices you chose, footings included. Costs are compared with the recommended one.</p>
    </>
  )
}
