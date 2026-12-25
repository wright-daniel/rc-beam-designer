import { useState } from 'react'
import type { BuildingDesign, FrameAnalysis, Part, WholeCheck } from './api'
import { floorName } from './grid'
import { fmt } from './shared'
import { shakes } from './shakes'
import { LOOK_NAMES, lookOf } from './status'
import type { Look } from './status'

const KINDS: [string, Part['kind'][]][] = [['Slabs', ['slab', 'balcony']], ['Beams', ['beam']], ['Columns', ['column']], ['Footings', ['footing']], ['Beams in the ground', ['tie']], ['Stairs', ['stair']], ['Lifts', ['lift']], ['Concrete lift walls', ['core']], ['Water tanks', ['tank']]]
const NAME: Record<Part['kind'], string> = { slab: 'Slab', balcony: 'Balcony', beam: 'Beam', column: 'Column', footing: 'Footing of', tie: 'Beam in the ground', stair: 'Stair', lift: 'Lift', core: 'Lift walls', tank: 'Water tank' }
const nameOf = (p: Part) => p.shape ? 'Raft under the whole building' : `${p.id.endsWith('/s') ? 'Extra beam' : p.title ?? NAME[p.kind]} ${p.id.split('/')[0]}${p.storey ? `, ${floorName(p.storey).toLowerCase()} floor` : ''}`

export function Legend({ looks }: { looks: Look[] }) {
  return <ul className="legend" aria-label="What the colours mean">{looks.map((l) => <li key={l} className={l}>{LOOK_NAMES[l]}</li>)}</ul>
}

const MARK: Record<WholeCheck['state'], [string, string]> = { ok: ['ok', 'Met'], look: ['check', 'Look at it'], bad: ['fail', 'Not met'] }

/** Shape and stability of the building as a whole. */
function Whole({ rows }: { rows: WholeCheck[] }) {
  const open = rows.filter((x) => x.state !== 'ok')
  const list = (some: WholeCheck[]) => <ul className="whole-checks">{some.map((x) => <li key={x.name}><span className={`mark ${MARK[x.state][0]}`}>{MARK[x.state][1]}</span><div><strong>{x.name}</strong><p>{x.text} {x.do}</p><small>{x.clause}</small></div></li>)}</ul>
  return (
    <section className="shape-checks">
      <h3>The building as a whole</h3>
      <p className="row-note" role="status">{open.length ? `${open.length} of ${rows.length} checks need a look. Parts can all pass while the whole shape is still weak.` : `All ${rows.length} checks of shape and stability are met.`}</p>
      {open.length > 0 && list(open)}
      <details><summary>{open.length ? `The ${rows.length - open.length} that are met` : 'See them'}</summary>{list(rows.filter((x) => x.state === 'ok'))}
        <p className="row-note">Limits from the 2002 edition of IS 1893, read from the print, and the stricter ones of 2016, which an engineer should confirm.</p></details>
    </section>
  )
}

/** How far each floor moves in an earthquake. */
function Movement({ frame }: { frame: FrameAnalysis }) {
  const { x, y } = frame.sway.directions
  return (
    <details>
      <summary>How far it moves in an earthquake</summary>
      <div className="table-wrap">
        <table>
          <thead><tr><th>Floor</th><th className="num">Across</th><th className="num">Down the plan</th><th className="num">Of the limit</th></tr></thead>
          <tbody>
            {x.storeys.map((s, k) => (
              <tr key={s.level}><td>{floorName(s.level)}</td><td className="num">{fmt(s.move, 1)} mm</td><td className="num">{fmt(y.storeys[k].move, 1)} mm</td>
                <td className="num">{fmt((100 * Math.max(s.ratio, y.storeys[k].ratio)) / frame.sway.limit, 0)}%</td></tr>
            )).reverse()}
          </tbody>
        </table>
      </div>
      <p className="row-note">How much further the top of each floor moves than its foot, from the frame analysis. The limit is 4 mm for every metre of height (IS 1893 Cl. 7.11.1).</p>
    </details>
  )
}

/** The building's own ways of swaying and twisting. */
function Shaking({ frame }: { frame: FrameAnalysis }) {
  const { x, y } = frame.sway.directions
  if (!x.modes || !y.modes) return null
  const rows = x.modes.map((m, k) => ({ ...m, down: y.modes![k].share })).filter((m, k) => k < 3 || Math.max(m.share, m.down) >= 0.01).slice(0, 8)
  return (
    <details>
      <summary>How it shakes in an earthquake</summary>
      <div className="table-wrap">
        <table>
          <thead><tr><th>What it does</th><th className="num">Time</th><th className="num">Weight</th></tr></thead>
          <tbody>
            {rows.map((m, k) => (
              <tr key={k}><td>{shakes(m.share, m.down, m.turns)}</td><td className="num">{fmt(m.period, 2)} s</td><td className="num">{fmt(100 * Math.max(m.share, m.down), 0)}%</td></tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="row-note">Time is how long one sway takes, and weight is how much of the building moves with it. The app works out the force of each way of shaking and puts them together, which the code asks for in all but low, regular buildings in zone II (IS 1893 Cl. 7.7). The total push is never less than the simple method gives.</p>
    </details>
  )
}

/** What the wind pushes with, beside the earthquake. */
function WindPush({ frame }: { frame: FrameAnalysis }) {
  const { wind, directions } = frame.sway
  const { x, y } = wind.directions
  return (
    <details>
      <summary>How hard the wind pushes</summary>
      <div className="table-wrap">
        <table>
          <thead><tr><th></th><th className="num">Across</th><th className="num">Down the plan</th></tr></thead>
          <tbody>
            <tr><td>Wind</td><td className="num">{fmt(x.total, 0)} kN</td><td className="num">{fmt(y.total, 0)} kN</td></tr>
            <tr><td>Earthquake</td><td className="num">{fmt(directions.x.base, 0)} kN</td><td className="num">{fmt(directions.y.base, 0)} kN</td></tr>
            <tr><td>The top moves in the wind</td><td className="num">{fmt(1000 * x.sway * wind.height, 1)} mm</td><td className="num">{fmt(1000 * y.sway * wind.height, 1)} mm</td></tr>
          </tbody>
        </table>
      </div>
      <p className="row-note">For {wind.basic} m/s{wind.assumed ? ' (assumed)' : ''}, by IS 875-3. The two never act together, so each part is designed for the worse one. The top may move {fmt(2 * wind.height, 0)} mm in the wind (1/500 of the height, IS 456 Cl. 20.5).</p>
    </details>
  )
}

/** The whole building at a glance: how many parts pass, which need attention, and what is still open. */
export function Checks({ design, pro, onPick, onAuto, onReport, onDrawing }: {
  design: BuildingDesign | null; pro: boolean; onPick: (p: Part) => void
  /** Let the software size these parts again. */
  onAuto: (parts: Part[]) => void
  onReport: () => Promise<void>
  onDrawing: () => Promise<void>
}) {
  const [busy, setBusy] = useState<'report' | 'drawing' | null>(null)
  const [failed, setFailed] = useState<string | null>(null)
  function make(what: 'report' | 'drawing') {
    setBusy(what)
    setFailed(null)
    const work = what === 'report' ? onReport() : onDrawing()
    work.catch((e: unknown) => setFailed(e instanceof Error ? e.message : 'The file could not be made. Try again.')).finally(() => setBusy(null))
  }
  const parts = design?.parts ?? []
  const bad = parts.filter((p) => p.state !== 'ok')
  const mine = bad.filter((p) => p.mine)
  const big = parts.filter((p) => p.big)
  const chips = (list: Part[]) => <div className="picks">{list.map((p) => <button key={`${p.kind}${p.id}${p.storey ?? ''}`} type="button" className={lookOf(p)} onClick={() => onPick(p)}>{nameOf(p)}</button>)}</div>
  return (
    <section className="card checks-card">
      <h2>Design of the whole building</h2>
      {!design ? <p role="status">Checking every part…</p> : (
        <>
          <div className="table-wrap">
            <table className="counts">
              <thead><tr><th>Part</th><th className="num">Total</th><th className="num">Pass</th><th className="num">Need attention</th><th className="num">Sized by you</th></tr></thead>
              <tbody>
                {KINDS.map(([name, kinds]) => {
                  const of = parts.filter((p) => kinds.includes(p.kind))
                  if (!of.length && ['tie', 'stair', 'lift', 'core', 'tank'].includes(kinds[0])) return null
                  const fails = of.filter((p) => p.state !== 'ok').length
                  return (
                    <tr key={name}><td>{name}</td><td className="num">{of.length}</td><td className="num">{of.length - fails}</td>
                      <td className={`num ${fails ? 'too-small' : ''}`}>{fails}</td><td className="num">{['Footings', 'Stairs', 'Lifts', 'Concrete lift walls', 'Water tanks'].includes(name) ? '—' : of.filter((p) => p.mine).length}</td></tr>
                  )
                })}
              </tbody>
            </table>
          </div>
          {bad.length > 0 && <><h3>Need attention</h3>{chips(bad)}
            {mine.length > 0 && <button type="button" className="secondary small-button" onClick={() => onAuto(mine)}>Let the software size {mine.length === 1 ? 'the one' : `the ${mine.length}`} you sized</button>}</>}
          {big.length > 0 && <><h3>Safe, but bigger than needed</h3>{chips(big)}</>}
          {design.loads.whole && <Whole rows={design.loads.whole} />}
          <div className="export-buttons">
            <button type="button" disabled={busy !== null} onClick={() => make('report')}>{busy === 'report' ? 'Making the report…' : 'Download the building report (PDF)'}</button>
            <button type="button" className="secondary" disabled={busy !== null} onClick={() => make('drawing')}>{busy === 'drawing' ? 'Making the drawings…' : 'Download the drawings for AutoCAD (DXF)'}</button>
          </div>
          <p className="row-note">The drawings have the plans, sections and bar schedules, in millimetres. AutoCAD and most free CAD programs open them.</p>
          {failed && <p className="error-text" role="alert">{failed}</p>}
          {design.loads.frame && <Movement frame={design.loads.frame} />}
          {design.loads.frame && <Shaking frame={design.loads.frame} />}
          {design.loads.frame && <WindPush frame={design.loads.frame} />}
          <h3>Still to do before building</h3>
          <ul className="todo">{design.todo.map((t) => <li key={t.name} className={t.done ? 'done' : ''}><strong>{t.name}</strong>: {t.text}</li>)}</ul>
          {pro && (
            <details>
              <summary>Every part, with how much of its strength it uses</summary>
              <div className="table-wrap tall">
                <table>
                  <thead><tr><th>Part</th><th>Size</th><th className="num">Used</th><th>Result</th></tr></thead>
                  <tbody>
                    {parts.map((p) => (
                      <tr key={`${p.kind}${p.id}${p.storey ?? ''}`}>
                        <td><button type="button" className="link" onClick={() => onPick(p)}>{nameOf(p)}</button></td><td>{p.size}</td>
                        <td className="num">{p.use === null ? '—' : `${fmt(100 * p.use, 0)}%`}</td><td><span className={`look ${lookOf(p)}`}>{LOOK_NAMES[lookOf(p)]}</span></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </details>
          )}
        </>
      )}
    </section>
  )
}
