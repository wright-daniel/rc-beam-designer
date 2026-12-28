import { useState } from 'react'
import type { Basis, BuildingDesign, FrameAnalysis, Joint, Part, Standing, WholeCheck } from './api'
import { SOURCES, STATUS, timesSafe } from './basis'
import { floorName } from './grid'
import proof from './proof.json'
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

/** Do the footings stay where they are. */
function Stands({ stand }: { stand: Standing }) {
  const { rows } = stand, bad = rows.filter((x) => x.state !== 'ok'), held = rows.filter((x) => x.with)
  return (
    <section className="shape-checks">
      <h3>Can a footing slide or tip?</h3>
      {rows.length === 0 ? <p className="row-note">{stand.by === 'piles' ? 'The piles hold the building sideways. Their push and pull are checked with each pile.' : 'One slab lies under everything, so it slides or tips only as a whole. That is in the list above.'}</p> : (
        <>
          <p className="row-note" role="status">{bad.length ? `${bad.length} of ${rows.length} footings can move: ${bad.slice(0, 6).map((x) => x.id.split('/')[0]).join(', ')}${bad.length > 6 ? ' and more' : ''}. Tap "Fix recommended issues" to look for a change that helps.` : `All ${rows.length} footings stay in place in an earthquake and in the wind.`}
            {held.length > 0 && ` ${held.length} of them ${held.length === 1 ? 'is' : 'are'} held by the beams in the ground.`}</p>
          <details open={bad.length > 0}><summary>Safety of each footing</summary>
            <div className="table-wrap"><table><thead><tr><th>Footing</th><th className="num">Push (kN)</th><th className="num">Soil holds (kN)</th><th className="num">Against sliding</th><th className="num">Against tipping</th></tr></thead>
              <tbody>{rows.map((x) => <tr key={x.id}><td>{x.id.split('/')[0]}</td><td className="num">{fmt(x.push, 0)}</td><td className="num">{fmt(x.holds, 0)}</td>
                <td className={`num ${x.safe < x.need && !x.with ? 'too-small' : ''}`}>{timesSafe(x.safe)}, asked {x.need}{x.with ? `; ${timesSafe(x.together!)} with its neighbours` : ''}</td>
                <td className={`num ${x.tip !== null && x.tip < x.tipNeed! ? 'too-small' : ''}`}>{x.tip === null ? 'over 3' : `${timesSafe(x.tip)}, asked ${x.tipNeed}`}</td></tr>)}</tbody></table></div>
            <p className="row-note">How many times stronger the hold is than the push, and what is asked (IS 1904 Cl. 17). The soil holds by friction, {stand.friction} of the weight on it. That number is assumed for the kind of soil, so a soil engineer must confirm it. The earth beside the footing helps too, but is not counted.{stand.water ? ' Ground water makes the footings lighter, and that is counted.' : ''}{rows.some((x) => x.tip === null) ? ' "Over 3" is for a shared footing: it presses on the soil everywhere, so it is at least that far from tipping.' : ''}</p></details>
        </>)}
    </section>
  )
}

/** Where beams and columns cross: strength in an earthquake, and room for the bars. */
function Joints({ rows, onSize }: { rows: Joint[]; onSize: (id: string, size: number[]) => void }) {
  const weak = rows.filter((x) => x.use > 1.0005), full = rows.filter((x) => x.crowded.length), open = rows.filter((x) => x.open)
  const counted = rows.filter((x) => x.level !== null).sort((a, b) => b.use - a.use)
  return (
    <section className="shape-checks">
      <h3>Where beams meet columns</h3>
      <p className="row-note" role="status">{weak.length ? `${weak.length} of ${rows.length} joints are too weak for an earthquake.` : counted.length ? `All ${counted.length} joints checked are strong enough in an earthquake.` : 'In zone II the joints need no earthquake check.'}
        {full.length ? ` At ${full.length} the bars are too crowded to cast well.` : open.length ? '' : ' The bars have room to cross.'}{open.length ? ` ${open.length} ${open.length === 1 ? 'column has' : 'columns have'} to pass first.` : ''}</p>
      {full.length > 0 && <ul className="whole-checks">{full.map((x) => (
        <li key={x.id}><span className="mark check">Crowded</span><div><strong>Column {x.id}</strong><p>{x.crowded.join(' ')} {x.roomy ? '' : 'Use a wider column, or a deeper beam, which needs fewer bars.'}</p>
          {x.roomy && <button type="button" className="secondary small-button" onClick={() => onSize(x.id, x.roomy!)}>Make column {x.id} {x.roomy.join(' × ')} mm</button>}</div></li>))}</ul>}
      {counted.length > 0 && <details><summary>Strength of each joint</summary>
        <div className="table-wrap"><table><thead><tr><th>Column</th><th>Worst at</th><th className="num">Push (kN)</th><th className="num">Holds (kN)</th><th className="num">Used</th></tr></thead>
          <tbody>{counted.map((x) => <tr key={x.id}><td>{x.id}</td><td>{x.level ? `Top of ${floorName(x.level).toLowerCase()} floor` : 'Ground level'}</td><td className="num">{fmt(x.need, 0)}</td><td className="num">{fmt(x.can, 0)}</td><td className={`num ${x.use > 1.0005 ? 'too-small' : ''}`}>{fmt(100 * x.use, 0)}%</td></tr>)}</tbody></table></div>
        <p className="row-note">When the building sways, the bars of the beams pull on one side of the column and push on the other. The concrete between them must hold (IS 13920 Cl. 9.1). An engineer should confirm the clause against the printed 2016 edition.</p></details>}
    </section>
  )
}

/** Every value the design rests on and where it came from. */
function Rests({ basis }: { basis: Basis }) {
  const [only, setOnly] = useState(false)
  const ask = basis.rows.filter((x) => x.ask), shown = only ? ask : basis.rows
  return (
    <details>
      <summary>What this design rests on ({ask.length} to confirm)</summary>
      <label className="check"><input type="checkbox" checked={only} onChange={(e) => setOnly(e.target.checked)} /> Only what someone must confirm</label>
      <ul className="basis">{shown.map((x) => <li key={x.what}><strong>{x.what}</strong>: {x.value} <span className={`from ${x.from}`}>{SOURCES[x.from]}</span>
        {(x.note || x.ask) && <small>{x.note}{x.ask ? ` To confirm by a ${x.ask}.` : ''}</small>}</li>)}</ul>
      <h4>Standards used</h4>
      <p className="row-note">The app uses selected rules of these standards, not all of them. A design that passes here still needs an engineer.</p>
      <ul className="basis">{basis.codes.map((x) => <li key={x.what}><strong>{x.what}</strong>: {x.code}, {x.edition} <span className={`from ${x.status === 'confirm' ? 'assumed' : 'code'}`}>{STATUS[x.status]}</span>
        <small>Used: {x.note} Not covered: {x.left}</small></li>)}</ul>
    </details>
  )
}

const signed = (v: number) => `${v > 0 ? '+' : v < 0 ? '−' : ''}${fmt(Math.abs(v), 1)}%`
const range = ([low, high]: number[]) => `${signed(low)} to ${signed(high)}`

/** The app's results beside printed examples and another program. */
function Proof() {
  const { examples, frames, soil } = proof, off = (x: typeof examples[number]) => 100 * (x.ours / x.theirs - 1)
  return (
    <details>
      <summary>How the results compare with published examples</summary>
      <p className="row-note">{examples.length} answers from printed examples, worked out again by this app. The largest difference is {fmt(Math.max(...examples.map((x) => Math.abs(off(x)))), 1)}%. These test the method, not your building.</p>
      <div className="table-wrap tall"><table><thead><tr><th>Example</th><th className="num">Printed</th><th className="num">This app</th><th className="num">Difference</th></tr></thead>
        <tbody>{examples.map((x) => <tr key={x.what + x.source}><td>{x.group}: {x.what}<small className="from-book">{x.source}. {x.note}</small></td><td className="num">{fmt(x.theirs, x.theirs < 100 ? 1 : 0)} {x.unit}</td><td className="num">{fmt(x.ours, x.ours < 100 ? 1 : 0)} {x.unit}</td><td className="num">{signed(off(x))}</td></tr>)}</tbody></table></div>
      <h4>Safe soil values, beside four real soil reports</h4>
      <p className="row-note">The layers of the reports went into the app, which worked out the safe values by itself. It gives {fmt(Math.min(...soil.map((x) => 100 - 100 * x.ours / x.theirs)), 0)} to {fmt(Math.max(...soil.map((x) => 100 - 100 * x.ours / x.theirs)), 0)}% less than the reports work out. A soil engineer can still advise less, as two of the four do: a value from your report comes first.</p>
      <div className="table-wrap tall"><table><thead><tr><th>Site</th><th className="num">Report</th><th className="num">This app</th></tr></thead>
        <tbody>{soil.map((x) => <tr key={x.site + x.what}><td>{x.what}<small className="from-book">{x.site}. {x.note}</small></td><td className="num">{x.theirs} {x.unit}</td><td className="num">{x.ours} {x.unit}</td></tr>)}</tbody></table></div>
      <h4>Whole buildings, beside {frames.program.split(' ')[0]}</h4>
      <p className="row-note">OpenSees is the open earthquake engineering program of the University of California, Berkeley. It solved the same {frames.rows.length} buildings by itself, with the same loads. {frames.rows.every((x) => x.fits) ? 'All of them are' : `${frames.rows.filter((x) => x.fits).length} of them are`} inside the limits set for this check: {frames.limits.forces}% for the forces of an earthquake, {frames.limits.largest}% for the largest bending under weight, and at all {frames.rows.reduce((a, x) => a + x.places, 0).toLocaleString('en-IN')} places the bars must hold the bending that OpenSees finds, within 1%.</p>
      <div className="table-wrap"><table><thead><tr><th>Building</th><th>Inside the limits</th><th className="num">Strength used</th><th className="num">Time of one sway</th><th className="num">Beams, earthquake</th><th className="num">Columns, earthquake</th><th className="num">Beams, weight only</th></tr></thead>
        <tbody>{frames.rows.map((x) => <tr key={x.name}><td>{x.name}</td><td>{x.fits ? 'Yes' : 'No'}</td><td className="num">{x.bars}%</td><td className="num">{fmt(x.period[0], 2)} s and {fmt(x.period[1], 2)} s</td><td className="num">{range(x.beams)}</td><td className="num">{range(x.columns)}</td><td className="num">{range(x.steady)}</td></tr>)}</tbody></table></div>
      <p className="row-note">“Strength used” is the most that the bending found by OpenSees under 1.5 times the weight uses of any beam designed here. The other columns are how far this app is from OpenSees, at the places with the least and the most: single beams with small bending differ more, because the app takes one floor at a time, as IS 456 allows.</p>
      <p className="row-note">Columns get a little shorter under the weight, an inner one more than its neighbours. OpenSees built the same buildings floor by floor, as a real one goes up: the app is {range([Math.min(...frames.rows.map((x) => x.shortening[0])), Math.max(...frames.rows.map((x) => x.shortening[1]))])} from it at single places. Every beam is designed for the worse of with and without the shortening. Left out is that an uneven building also leans a little under its own weight; counting that, the beams are designed for at least {fmt(100 + Math.min(...frames.rows.map((x) => x.designed[0])), 0)}% of what OpenSees finds. A structural engineer should confirm that.</p>
    </details>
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
export function Checks({ design, pro, onPick, onSize, onAuto }: {
  design: BuildingDesign | null; pro: boolean; onPick: (p: Part) => void; onSize: (id: string, size: number[]) => void
  /** Let the software size these parts again. */
  onAuto: (parts: Part[]) => void
}) {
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
          {design.loads.stand && <Stands stand={design.loads.stand} />}
          {design.loads.joints && design.loads.joints.length > 0 && <Joints rows={design.loads.joints} onSize={onSize} />}
          {design.loads.frame && <Movement frame={design.loads.frame} />}
          {design.loads.frame && <Shaking frame={design.loads.frame} />}
          {design.loads.frame && <WindPush frame={design.loads.frame} />}
          {design.loads.basis && <Rests basis={design.loads.basis} />}
          <Proof />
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
