import { useState } from 'react'
import type { AdviceRow, BuildingDesign } from './api'
import { NAMES, bestOf, compareKinds, passes, verdict } from './foundationRow'
import type { Kind, Row } from './foundationRow'
import { fmt } from './shared'

const KIND = { single: 'Separate footings', shared: 'Shared footings', raft: 'Raft', pile: 'Piles' }
const FOUND = { ok: 'Fine', look: 'Look at it', bad: 'A problem', open: 'Not sure yet' }

/** Things that were looked at, with what was found. */
export function Found({ rows }: { rows: AdviceRow[] }) {
  return (
    <ul className="ground-checks">
      {rows.map((x) => <li key={x.what}><strong>{x.what}</strong><span className={`state ${x.state === 'ok' ? 'is-ok' : x.state === 'bad' ? 'is-fails' : 'is-open'}`}>{FOUND[x.state]}</span><p>{x.text}{x.clause && <small> {x.clause}</small>}</p></li>)}
    </ul>
  )
}

/** Kinds of foundation for this building side by side, each designed with the whole building. */
export function Foundations({ now, chosen, design, cost, onChoose, settlement }: {
  now: BuildingDesign | null; chosen: string; settlement: string
  design: (foot: Kind, live: () => boolean) => Promise<BuildingDesign | null>; cost: (d: BuildingDesign) => number; onChoose: (k: Kind) => void
}) {
  const [rows, setRows] = useState<Row[] | null>(null)
  const [busy, setBusy] = useState<Kind | null>(null)
  const [left, setLeft] = useState<string[]>([])
  const view = now?.loads.groundView
  const walls = !!now?.loads.lifts.some((l) => l.core)
  async function go() {
    setRows([])
    const got = await compareKinds({ now, chosen, settlement, cost, design: (kind) => design(kind, () => true), step: (kind, found) => { setBusy(kind); setRows(found) } })
    setRows(got.rows)
    setLeft(got.left)
    setBusy(null)
  }
  const advice = now?.loads.advice
  const worth = view && (
    <>
      {advice && <details><summary>What decides it here {advice.factors.some((x) => x.state !== 'ok') && `(${advice.factors.filter((x) => x.state !== 'ok').length} to look at)`}</summary><Found rows={advice.factors} /></details>}
      {advice && <details><summary>Digging the pit safely</summary><Found rows={advice.digging} /><p className="row-note">From the soil and water you gave, at the depth of this foundation. The one in charge on site must look at the sides every day, and after rain.</p></details>}
      <ul className="ground-checks">
        {view.options.map((o) => <li key={o.kind}><strong>{KIND[o.kind]}</strong><span className={`state ${o.look ? 'is-ok' : ''}`}>{o.look ? 'worth a look' : 'not first choice'}</span><p>{o.why}</p></li>)}
      </ul>
      {view.differ.map((t) => <p key={t} className="assumed">{t}</p>)}
    </>
  )
  if (!rows) return <>{worth}<button type="button" className="secondary" disabled={!now} onClick={() => void go()}>Compare foundations</button></>
  const best = busy ? null : bestOf(rows)
  const base = best?.cost ?? 0
  const single = rows.find((r) => r.kind === 'single')
  const why = [single?.touch ? `${single.touch} separate footings would touch or overlap` : '', single?.soft ? `${single.soft} would press too hard on the soil` : '', single?.settle === 'over' ? 'they would sink more than is allowed' : '', walls ? 'the concrete lift walls need one slab to stand on' : ''].filter(Boolean)
  return (
    <>
      {worth}
      <ul className="kinds">
        {rows.map((r) => (
          <li key={r.kind} className={chosen === r.kind ? 'now' : ''}>
            <div className="kind-head">
              <button type="button" className="link" disabled={!!busy} aria-pressed={chosen === r.kind} onClick={() => onChoose(r.kind)}>{NAMES[r.kind]}</button>
              {best === r && <span className="tag">{r.doubt ? 'Test the clay first' : r.settle === 'ok' ? 'Recommended' : 'Cheapest that passes so far'}</span>}
              {base > 0 && best !== r && <span className="kind-cost">{r.cost >= base ? '+' : '−'}₹{fmt(Math.abs(r.cost - base), 0)}</span>}
            </div>
            <p className={passes(r) && !r.doubt ? 'kind-ok' : 'too-small'}>{r.bad ? `${r.bad} of ${r.count} do not pass${r.touch ? `; ${r.touch === r.bad ? 'they' : r.touch} touch or overlap` : ''}${r.soft ? '; the soil is pressed too hard' : ''}` : r.estimate ? 'Estimate only' : r.settle === 'over' ? 'Strong enough, but it sinks too much' : r.doubt ? 'Strong enough, but it may sink too much' : 'All checks pass'}</p>
            {!busy && <p>{verdict(r, best)}</p>}
            <dl>
              <div><dt>How many</dt><dd>{r.units}</dd></div>
              <div><dt>Size</dt><dd>{r.size}</dd></div>
              <div><dt>Concrete, steel</dt><dd>{fmt(r.concrete, 0)} m³, {fmt(r.steel, 0)} kg</dd></div>
              <div><dt>Sinks</dt><dd className={r.settle === 'over' ? 'too-small' : ''}>{r.sinks}</dd></div>
              <div><dt>{r.kind === 'pile' ? 'Load on a pile' : 'Soil pressure'}</dt><dd>{r.press}</dd></div>
            </dl>
          </li>
        ))}
        {busy && <li role="status">Working out: {NAMES[busy].toLowerCase()}…</li>}
      </ul>
      {!busy && (
        <>
          {why.length > 0 && <p>Why not one footing under each column: {why.join(', ')}.{best?.kind === 'raft' ? ' One slab spreads the load over the whole area.' : ''}</p>}
          {!best && <p className="too-small">None of these passes on this soil. “Fix recommended issues” looks for other changes.</p>}
          <ul className="notes small">
            <li><strong>Sinking:</strong> {rows.some((r) => r.settle !== 'none') ? 'estimated from your soil layers, and the kinds that sink too much are not recommended. A soil engineer must confirm it.' : 'not worked out, because the app has no soil layers. Passing the pressure check does not show how much the building sinks.'}{settlement && ` Your soil report expects ${settlement} mm.`}</li>
            {[...new Set(rows.flatMap((r) => r.open))].map((t) => <li key={t}>{t}</li>)}
            {[...new Set(rows.flatMap((r) => r.limits))].map((t) => <li key={t}>{t}</li>)}
            {left.map((t) => <li key={t}>{t}</li>)}
          </ul>
          <p className="row-note">Tap a name to use it. Costs are for the whole building at your prices, compared with the cheapest that passes. Raft and footing checks cover pressure, bending, shear, punching and the way the column load gets in; open the footing to see each one.</p>
        </>
      )}
    </>
  )
}
