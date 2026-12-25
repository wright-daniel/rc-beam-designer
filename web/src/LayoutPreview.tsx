import { useState } from 'react'
import type { BuildingDesign, Spacing } from './api'
import { SPACINGS, bestOf, checksOf, rowOf, useSpacings } from './layoutRows'
import type { Row } from './layoutRows'
import { TINTS, differences } from './preview'
import type { Difference, Shown } from './preview'
import { css } from './impact'
import { fmt } from './shared'

export type Seen = { shown: Shown; diff: Difference } | null
type Choice = Spacing | 'now'
const SHORT: Record<Choice, string> = { now: 'Now', usual: 'Balanced', fewer: 'Fewer', closer: 'More' }
const LONG: Record<Spacing, string> = { usual: 'Balanced', fewer: 'Fewer columns', closer: 'More columns' }
const count = (n: number, what: string) => `${n} ${what}${n === 1 ? '' : 's'}`
const counts = ({ columns, beams }: { columns: number; beams: number }) => [columns && count(columns, 'column'), beams && count(beams, 'beam')].filter(Boolean).join(' and ')

/** Other columns for the same rooms: a tap on a heading shows that building in the 3D view above. Nothing changes until it is used. */
export function LayoutPreview({ of, now, design, cost, onSee, onUse, onClose }: {
  of: string; now: Shown
  design: (s: Spacing, live: () => boolean) => Promise<Shown | null>
  cost: (d: BuildingDesign) => number
  onSee: (seen: Seen) => void; onUse: (s: Spacing) => Promise<void>; onClose: () => void
}) {
  const got = useSpacings(of, design)
  const [chosen, setChosen] = useState<Choice>('now')
  const [diff, setDiff] = useState<Difference | null>(null)
  const [busy, setBusy] = useState(false)
  const rows: { s: Choice; r: Row | 'none' | undefined }[] = [{ s: 'now', r: rowOf(now.design, cost(now.design)) }, ...SPACINGS.map((s) => { const d = got[s]; return { s, r: d && d !== 'none' ? rowOf(d.design, cost(d.design)) : d } })]
  const known = rows.flatMap(({ s, r }) => (r && r !== 'none' ? [{ s, r }] : []))
  const done = rows.every(({ r }) => r)
  const best = done ? bestOf(known) : null
  const [mine, picked] = [known[0].r, known.find(({ s }) => s === chosen)?.r]
  function see(s: Choice) {
    const d = s !== 'now' && got[s]
    const next = d && d !== 'none' ? { shown: d, diff: differences(now, d) } : null
    setChosen(next ? s : 'now')
    setDiff(next?.diff ?? null)
    onSee(next)
  }
  const saved = picked ? mine.cost - picked.cost : 0
  const line = (name: string, of: (r: Row) => string | number, bad?: (r: Row) => boolean) => (
    <tr><th scope="row">{name}</th>{rows.map(({ s, r }) => <td key={s} className={`${s === chosen ? 'seen' : ''} ${r && r !== 'none' && bad?.(r) ? 'too-small' : ''}`}>{!r ? '…' : r === 'none' ? '–' : of(r)}</td>)}</tr>
  )
  return (
    <div className="previews">
      <table>
        <thead><tr><td />{rows.map(({ s, r }) => (
          <th scope="col" key={s} className={s === chosen ? 'seen' : ''}>
            <button type="button" className="link" aria-pressed={s === chosen} disabled={busy || !r || r === 'none'} title={s === 'now' ? 'Your design' : LONG[s]} onClick={() => see(s)}>{SHORT[s]}</button>
          </th>
        ))}</tr></thead>
        <tbody>
          {line('Cost, ₹ lakh', (r) => (r.cost / 1e5).toFixed(1))}
          {line('Checks', (r) => (r.bad ? `${r.bad} to fix` : r.unproven ? 'Estimate' : 'All pass'), (r) => r.bad > 0)}
          {line('Columns', (r) => r.columns)}
          {line('Beams', (r) => r.beams)}
          {line('Concrete, m³', (r) => fmt(r.concrete, 0))}
          {line('Steel, t', (r) => fmt(r.steel / 1000, 1))}
        </tbody>
      </table>
      {!done && <p className="row-note" role="status">Designing each layout in full. Those that are ready can be looked at.</p>}
      {best && <p className="row-note"><strong>{best.s === 'now' ? 'Your design is the best of these' : `Recommended: ${LONG[best.s]}`}.</strong> Fewest problems first, then the lowest cost with footings.</p>}
      {chosen !== 'now' && picked && diff && (
        <>
          <p className="keys">
            <span style={{ '--c': css(TINTS.new) } as React.CSSProperties}>New</span><span style={{ '--c': css(TINTS.size) } as React.CSSProperties}>Another size</span>
            <span className="outline">Taken away</span>{picked.bad > 0 && <span style={{ '--c': css(TINTS.fail) } as React.CSSProperties}>Does not pass</span>}
          </p>
          <p role="status"><strong>{LONG[chosen]}:</strong> {[counts(diff.taken) && `${counts(diff.taken)} taken away`, counts(diff.added) && `${counts(diff.added)} new`].filter(Boolean).join(', ') || 'the columns stand where they are now'}.
            {' '}{Math.abs(saved) < 5000 ? 'Costs about the same' : `Costs ₹${fmt(Math.abs(saved) / 1e5, 1)} lakh ${saved > 0 ? 'less' : 'more'}`}. {checksOf(picked)}. Stands on: {picked.foot.charAt(0).toLowerCase() + picked.foot.slice(1)}.</p>
          {picked.why && <p className={`row-note ${picked.bad ? 'too-small' : ''}`}>{picked.why}</p>}
          <p className="row-note">If you use it, sizes, extra beams and inner walls you placed by hand are worked out again.</p>
        </>
      )}
      <div className="picks">
        {chosen !== 'now' && <button type="button" className="keep use" disabled={busy} onClick={async () => { setBusy(true); try { await onUse(chosen) } finally { setBusy(false) } }}>Use this layout</button>}
        {chosen !== 'now' && <button type="button" className="keep" disabled={busy} onClick={() => see('now')}>Back to my design</button>}
        <button type="button" className="keep" disabled={busy} onClick={onClose}>Close comparison</button>
      </div>
    </div>
  )
}
