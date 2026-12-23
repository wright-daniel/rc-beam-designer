import type { BuildingDesign, Part } from './api'
import { floorName } from './grid'
import { fmt } from './shared'
import { LOOK_NAMES, lookOf } from './status'
import type { Look } from './status'

const KINDS: [string, Part['kind'][]][] = [['Slabs', ['slab', 'balcony']], ['Beams', ['beam']], ['Columns', ['column']], ['Footings', ['footing']]]
const NAME: Record<Part['kind'], string> = { slab: 'Slab', balcony: 'Balcony', beam: 'Beam', column: 'Column', footing: 'Footing of' }
const nameOf = (p: Part) => `${p.id.endsWith('/s') ? 'Extra beam' : NAME[p.kind]} ${p.id.split('/')[0]}${p.storey ? `, ${floorName(p.storey).toLowerCase()} floor` : ''}`

export function Legend({ looks }: { looks: Look[] }) {
  return <ul className="legend" aria-label="What the colours mean">{looks.map((l) => <li key={l} className={l}>{LOOK_NAMES[l]}</li>)}</ul>
}

/** The whole building at a glance: how many parts pass, which need attention, and what is still open. */
export function Checks({ design, pro, onPick, onAuto }: {
  design: BuildingDesign | null; pro: boolean; onPick: (p: Part) => void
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
                  const fails = of.filter((p) => p.state !== 'ok').length
                  return (
                    <tr key={name}><td>{name}</td><td className="num">{of.length}</td><td className="num">{of.length - fails}</td>
                      <td className={`num ${fails ? 'too-small' : ''}`}>{fails}</td><td className="num">{name === 'Footings' ? '—' : of.filter((p) => p.mine).length}</td></tr>
                  )
                })}
              </tbody>
            </table>
          </div>
          {bad.length > 0 && <><h3>Need attention</h3>{chips(bad)}
            {mine.length > 0 && <button type="button" className="secondary small-button" onClick={() => onAuto(mine)}>Let the software size {mine.length === 1 ? 'the one' : `the ${mine.length}`} you sized</button>}</>}
          {big.length > 0 && <><h3>Safe, but bigger than needed</h3>{chips(big)}</>}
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
