import { useMemo, useState } from 'react'
import type { BuildingDesign, ReportMeta } from './api'
import { NOTES, STOCK, buildBarListXlsx, kindName, levels, onFloor, placeName, toBuy } from './barList'
import { fmt } from './shared'

/** Every bar of the building: what to buy, and how many of which length on each floor. */
export function BarList({ design, meta }: { design: BuildingDesign; meta: ReportMeta }) {
  const list = design.loads.barList
  const [open, setOpen] = useState(0)
  const [file, setFile] = useState<'busy' | string | null>(null)
  const buy = useMemo(() => (list ? toBuy(list).sizes : []), [list])
  if (!list?.length) return null
  const floors = levels(list), level = floors.includes(open) ? open : floors[0]
  const kg = buy.reduce((t, s) => t + s.kg, 0), all = buy.reduce((t, s) => t + s.buy, 0)
  const bad = design.parts.filter((p) => p.state !== 'ok').length
  async function excel() {
    setFile('busy')
    try {
      const { saveFile } = await import('./engine')
      const made = await buildBarListXlsx(list!, meta)
      await saveFile(made.filename, made.bytes)
      setFile(null)
    } catch (err) { setFile(err instanceof Error ? err.message : 'The file could not be made. Try again.') }
  }
  return (
    <section className="card quantities-card">
      <p>Every bar of the building, floor by floor: how many, how long and how bent. The Excel file also says how to cut them from {STOCK} m bars with little left over.</p>
      {bad > 0 && <p className="error-text">{bad} part{bad > 1 ? 's do' : ' does'} not pass yet, so do not order from this list.</p>}
      <div className="export-buttons"><button type="button" disabled={file === 'busy'} onClick={() => void excel()}>{file === 'busy' ? 'Making the file…' : 'Download the bar list (Excel)'}</button></div>
      {file && file !== 'busy' && <p className="error-text" role="alert">{file}</p>}
      <h3>Steel to buy</h3>
      <div className="table-wrap"><table>
        <thead><tr><th>Bar</th><th className="num">In the building</th><th className="num">{STOCK} m bars</th><th className="num">To buy</th></tr></thead>
        <tbody>
          {buy.map((s) => <tr key={s.dia}><td>{s.dia} mm</td><td className="num">{fmt(s.kg, 0)} kg</td><td className="num">{s.bars === null ? 'coil' : fmt(s.bars, 0)}</td><td className="num">{fmt(s.buy, 0)} kg</td></tr>)}
          <tr className="total"><td>Total</td><td className="num">{fmt(kg, 0)} kg</td><td /><td className="num">{fmt(all, 0)} kg</td></tr>
        </tbody>
      </table></div>
      <p className="row-note">{fmt(100 * (all / kg - 1), 1)}% more than the building needs, for short ends and for joining long bars. Bars are cut floor by floor, so short ends of one floor are not kept for the next.</p>
      <h3>Bars on each floor</h3>
      <div className="floors" role="group" aria-label="Floor of the bar list">
        {floors.map((k) => <button key={k} type="button" aria-pressed={k === level} onClick={() => setOpen(k)}>{placeName(k).replace(' floor', '')}</button>)}
      </div>
      <div className="table-wrap"><table className="bar-list">
        <thead><tr><th>Bars</th><th className="num">Bar</th><th className="num">Number</th><th className="num">Length</th><th className="num">Weight</th></tr></thead>
        {onFloor(list, level).map((x) => (
          <tbody key={x.mark}>
            <tr className="total"><td colSpan={5}>{x.mark} · {kindName(x.kind)} {x.members.join(', ')}</td></tr>
            {x.rows.map((r, k) => <tr key={k}><td>{r.what}<span className="row-note">{r.shape}{r.dims ? `, ${r.dims}` : ''}</span></td><td className="num">{r.dia} mm</td><td className="num">{r.count === null ? 'lapped' : fmt(r.count, 0)}</td><td className="num">{r.length === null ? `${fmt(r.metres, 0)} m in all` : `${fmt(r.length / 1000, 2)} m`}</td><td className="num">{fmt(r.kg, r.kg < 10 ? 1 : 0)} kg</td></tr>)}
          </tbody>
        ))}
      </table></div>
      <details><summary>How the list is counted</summary><ul className="notes">{NOTES.map((x) => <li key={x}>{x}</li>)}</ul></details>
    </section>
  )
}
