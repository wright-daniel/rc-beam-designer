import { useState } from 'react'
import type { BuildingDesign, ReportMeta } from './api'
import { KIND_NAMES, RATES, RATE_FIELDS, amounts, costRows, ratesOf } from './quantities'
import { fmt } from './shared'
import type { Form } from './shared'
import { NumberBox } from './ui'

const money = (v: number) => `₹${Math.round(v).toLocaleString('en-IN')}`

/** What the frame of the building takes to build, and what that costs. */
export function QuantitiesCard({ design, form, set, meta }: { design: BuildingDesign; form: Form; set: (field: string, value: string) => void; meta: ReportMeta }) {
  const [file, setFile] = useState<'busy' | string | null>(null)
  const q = design.loads.quantities
  if (!q) return null
  const rates = ratesOf(form, q.rates)
  const t = amounts(q, rates)
  const { area } = design.loads.total
  const bad = design.parts.some((p) => p.state !== 'ok')
  const notes = ['Slabs are measured over the whole floor, beams below the slab and between columns, columns from the footing to the roof. The levelling concrete under footings is 100 mm thick, at the same rate.',
    'Not counted: digging, walls, stairs, tie beams, plaster, flooring, doors, pipes and wiring.']
  async function excel() {
    setFile('busy')
    try {
      const [{ buildQuantitiesXlsx }, { saveFile }] = await Promise.all([import('./quantities'), import('./engine')])
      const made = await buildQuantitiesXlsx(q!, rates, area, notes, meta)
      await saveFile(made.filename, made.bytes)
      setFile(null)
    } catch (e) { setFile(e instanceof Error ? e.message : 'The file could not be made. Try again.') }
  }
  return (
    <section className="card quantities-card">
      <h2>Quantities and cost</h2>
      <p className="big-cost"><strong>{money(t.cost)}</strong> for the concrete frame, floors and footings. That is {money(t.cost / area)} for each m² of floor.</p>
      {bad && <p className="notice">Some parts still fail. Put them right first, because their sizes will change this.</p>}
      <div className="table-wrap">
        <table>
          <thead><tr><th>Part</th><th className="num">Concrete</th><th className="num">Shuttering</th><th className="num">Steel</th></tr></thead>
          <tbody>
            {t.kinds.map((k) => <tr key={k.kind}><td>{KIND_NAMES[k.kind]}</td><td className="num">{fmt(k.concrete, 1)} m³</td><td className="num">{fmt(k.form, 0)} m²</td><td className="num">{fmt(k.steel, 0)} kg</td></tr>)}
            <tr className="total"><td>Total</td><td className="num">{fmt(t.concrete, 1)} m³</td><td className="num">{fmt(t.form, 0)} m²</td><td className="num">{fmt(t.steel, 0)} kg</td></tr>
          </tbody>
        </table>
      </div>
      <div className="table-wrap">
        <table>
          <thead><tr><th>To buy</th><th className="num">Amount</th><th className="num">Rate</th><th className="num">Cost</th></tr></thead>
          <tbody>{costRows(t, rates).map((c) => <tr key={c.unit}><td>{c.name}</td><td className="num">{fmt(c.amount, c.digits)} {c.unit}</td><td className="num">₹{fmt(c.rate, 0)}</td><td className="num">{money(c.cost)}</td></tr>)}</tbody>
        </table>
      </div>
      <h3>Your rates</h3>
      <div className="rates">
        {RATES.map((r) => {
          const { field, label, unit, low, high } = RATE_FIELDS[r]
          return <NumberBox key={r} label={label} unit={unit} low={low} high={high} value={form[field] ? Number(form[field]) : null} placeholder={String(q.rates[r])} onChange={(v) => set(field, v === null ? '' : String(v))} />
        })}
      </div>
      <p className="row-note">{rates.own ? 'Clear a box to go back to the usual rate.' : 'The grey numbers are rough usual rates. Ask a local builder for theirs and type them here.'}</p>
      <details>
        <summary>Steel by bar size</summary>
        <div className="table-wrap"><table>
          <thead><tr><th>Bar</th><th className="num">Weight</th><th className="num">With {rates.laps}% extra</th></tr></thead>
          <tbody>{t.byDia.map((d) => <tr key={d.dia}><td>{d.dia} mm</td><td className="num">{fmt(d.kg, 0)} kg</td><td className="num">{fmt(d.kg * (1 + rates.laps / 100), 0)} kg</td></tr>)}</tbody>
        </table></div>
      </details>
      <p className="row-note">{notes.join(' ')}{q.missing ? ` The steel of ${q.missing} part${q.missing > 1 ? 's' : ''} without a working design is missing too.` : ''}</p>
      <div className="export-buttons"><button type="button" disabled={file === 'busy'} onClick={() => void excel()}>{file === 'busy' ? 'Making the file…' : 'Download the quantities (Excel)'}</button></div>
      {file && file !== 'busy' && <p className="error-text" role="alert">{file}</p>}
    </section>
  )
}
