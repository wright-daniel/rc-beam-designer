import { useState } from 'react'
import { ApiError, IN_BROWSER, downloadExport } from './api'
import type { Bbs, Check, DesignResponse, Member, ReportMeta, Status } from './api'
import { STATUS_LABEL, fmt, statusClass } from './shared'
import type { Form, Limits } from './shared'

export function NumberField(props: {
  name: string; label: string; unit: string; form: Form; set: (k: string, v: string) => void
  error?: string; optional?: boolean; hint?: string; limits?: Limits
}) {
  const { name, label, unit, form, set, optional, hint, limits } = props
  // Point load fields p1Dead, p2Dead... share the limits of pointDead.
  const [low, high] = limits?.[name.replace(/^p\d/, 'point')] ?? []
  const value = form[name]
  const outside = value !== '' && low !== undefined && (Number(value) < Number(low) || Number(value) > Number(high))
  const error = outside ? `Must be between ${low} and ${high} ${unit}` : props.error
  return (
    <label className={`field ${error ? 'has-error' : ''}`}>
      <span className="field-label">
        {label} {optional && <em>optional</em>}
      </span>
      <span className="field-input">
        <input
          type="number" inputMode="decimal" step="any" name={name} value={value} min={low ?? 0} max={high}
          onKeyDown={(e) => { if (['-', '+', 'e', 'E'].includes(e.key)) e.preventDefault() }}
          onChange={(e) => set(name, e.target.value.replace('-', ''))} required={!optional}
        />
        <span className="unit">{unit}</span>
      </span>
      {hint && !error && <span className="hint">{hint}</span>}
      {error && <span className="error-text">{error}</span>}
    </label>
  )
}

/** A number that takes effect as soon as it is inside its limits; until then it says what they are. */
export function NumberBox({ label, value, low, high, unit = 'm', placeholder, onChange }: {
  label: string; value: number | null; low: number; high: number; unit?: string; placeholder?: string; onChange: (v: number | null) => void
}) {
  const [draft, setDraft] = useState<string | null>(null)
  const bad = draft !== null && draft !== '' && !(Number(draft) >= low && Number(draft) <= high)
  const blank = placeholder !== undefined
  return (
    <label className={`number-box ${bad ? 'has-error' : ''}`}>{label}
      <span className="field-input">
        <input type="number" inputMode="decimal" step="any" min={low} max={high} value={draft ?? value ?? ''} placeholder={placeholder} aria-invalid={bad}
          onBlur={() => { if (!bad) setDraft(null) }} onKeyDown={(e) => { if (['-', '+', 'e', 'E'].includes(e.key)) e.preventDefault() }}
          onChange={(e) => {
            const v = e.target.value.replace('-', '')
            setDraft(v)
            if (v === '') { if (blank) onChange(null) } else if (Number(v) >= low && Number(v) <= high) onChange(Math.round(Number(v) * 100) / 100)
          }} />
        <span className="unit">{unit}</span>
      </span>
      {bad && <span className="error-text" role="alert">{Number(draft) > high ? 'At most' : 'At least'} {Number(draft) > high ? high : low} {unit} here</span>}
    </label>
  )
}

export function SelectField(props: {
  name: string; label: string; options: (number | string)[]; form: Form; set: (k: string, v: string) => void
  render?: (o: number | string) => string; unit?: string; allowBlank?: string; error?: string; limits?: Limits
}) {
  const { name, label, options, form, set, render, unit, allowBlank, error } = props
  return (
    <label className={`field ${error ? 'has-error' : ''}`}>
      <span className="field-label">{label}</span>
      <span className="field-input">
        <select name={name} value={form[name]} onChange={(e) => set(name, e.target.value)}>
          {allowBlank !== undefined && <option value="">{allowBlank}</option>}
          {options.map((o) => (
            <option key={o} value={String(o)}>{render ? render(o) : String(o)}</option>
          ))}
        </select>
        {unit && <span className="unit">{unit}</span>}
      </span>
      {error && <span className="error-text">{error}</span>}
    </label>
  )
}

export function Badge({ status }: { status: Status }) {
  return <span className={`badge ${statusClass(status)}`}>{STATUS_LABEL[status] ?? status}</span>
}

export function ChecksTable({ checks }: { checks: Record<string, Check> }) {
  return (
    <div className="table-wrap">
      <table>
        <thead>
          <tr><th>Check</th><th className="num">Required</th><th className="num">Provided</th><th>Status</th></tr>
        </thead>
        <tbody>
          {Object.entries(checks).map(([key, c]) => (
            <tr key={key}>
              <td>
                <div>{c.name}</div>
                {(c.note || c.message || c.recommendation) && (
                  <div className="row-note">{c.recommendation ?? c.message ?? c.note}</div>
                )}
              </td>
              <td className="num">{fmt(c.required, 2)} <span className="unit">{c.unit}</span></td>
              <td className="num">{fmt(c.provided, 2)} <span className="unit">{c.unit}</span></td>
              <td><Badge status={c.status} /></td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

export function BbsTable({ bbs }: { bbs: Bbs }) {
  return (
    <>
      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Mark</th><th>Description</th><th className="num">Dia</th><th className="num">No.</th>
              <th className="num">Cut length</th><th className="num">Weight</th>
            </tr>
          </thead>
          <tbody>
            {bbs.rows.map((r) => (
              <tr key={r.mark}>
                <td>{r.mark}</td>
                <td><div>{r.description}</div><div className="row-note">{r.shapeDims}</div></td>
                <td className="num">{r.dia} <span className="unit">mm</span></td>
                <td className="num">{r.count}</td>
                <td className="num">{fmt(r.cuttingLength, 0)} <span className="unit">mm</span></td>
                <td className="num">{fmt(r.weight, 2)} <span className="unit">kg</span></td>
              </tr>
            ))}
            <tr className="total-row">
              <td></td><td>Total steel</td><td></td><td></td><td></td>
              <td className="num">{fmt(bbs.totalWeight, 2)} <span className="unit">kg</span></td>
            </tr>
          </tbody>
        </table>
      </div>
      <p className="row-note">{bbs.assumptions.join(' ')}</p>
    </>
  )
}

const MARKS: Record<Member, [string, string]> = {
  beam: ['Beam mark', 'e.g. B12'], slab: ['Slab mark', 'e.g. S3'], column: ['Column mark', 'e.g. C4'], footing: ['Footing mark', 'e.g. F2'], wall: ['Wall mark', 'e.g. W1'],
}

export function Exports(props: { member: Member; data: DesignResponse; meta: ReportMeta; setMeta: (m: ReportMeta) => void }) {
  const { member, data, meta, setMeta } = props
  const [busy, setBusy] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  async function go(kind: 'report.pdf' | 'bbs.xlsx') {
    setBusy(kind)
    setError(null)
    try {
      await downloadExport(member, kind, meta, data)
    } catch (err) {
      if (err instanceof ApiError || IN_BROWSER) setError(err instanceof Error ? err.message : 'Download failed.')
      else setError('Download failed. Is the API running?')
    } finally {
      setBusy(null)
    }
  }
  const field = (k: keyof ReportMeta, label: string, placeholder: string) => (
    <label className="field">
      <span className="field-label">{label}</span>
      <span className="field-input">
        <input value={meta[k] ?? ''} placeholder={placeholder} maxLength={k === 'member' ? 40 : 120}
          onChange={(e) => setMeta({ ...meta, [k]: e.target.value })} />
      </span>
    </label>
  )
  return (
    <section className="card">
      <h2>Download</h2>
      <div className="meta-grid">
        {field('project', 'Project', 'e.g. G+2 Residence, Pune')}
        {field('member', ...MARKS[member])}
        {field('preparedBy', 'Prepared by', 'Your name')}
      </div>
      <div className="export-buttons">
        <button type="button" onClick={() => go('report.pdf')} disabled={busy !== null}>
          {busy === 'report.pdf' ? 'Preparing…' : 'Calculation report (PDF)'}
        </button>
        <button type="button" className="secondary" onClick={() => go('bbs.xlsx')} disabled={busy !== null || !data.bbs}
          title={data.bbs ? '' : 'Enter the span to get a bar bending schedule'}>
          {busy === 'bbs.xlsx' ? 'Preparing…' : 'Bar bending schedule (Excel)'}
        </button>
      </div>
      {!data.bbs && <p className="row-note">Enter the effective span to get a bar bending schedule.</p>}
      {error && <div className="form-error">{error}</div>}
    </section>
  )
}

export function Verdict({ r }: { r: { verdict: Status; verdictReason: string; verdictBreakdown: { label: string; status: Status }[] } }) {
  return (
    <section className={`verdict ${statusClass(r.verdict)}`}>
      <div className="verdict-title">{STATUS_LABEL[r.verdict]}</div>
      <div>{r.verdictReason}</div>
      <div className="chips">
        {r.verdictBreakdown.map((v) => (
          <span key={v.label} className={`chip ${statusClass(v.status)}`}>{v.label}</span>
        ))}
      </div>
    </section>
  )
}

/** The engineering notes, shown the same way for every member. */
export function Notes({ data }: { data: DesignResponse }) {
  if (data.notes.length === 0) return null
  return (
    <section className="card">
      <h2>Engineering notes</h2>
      <ul className="notes">
        {data.notes.map((n, i) => <li key={i}><strong>{n.category}:</strong> {n.text}</li>)}
      </ul>
    </section>
  )
}

export function ViewSwitch({ view, setView }: { view: 'design' | 'learn'; setView: (v: 'design' | 'learn') => void }) {
  return (
    <div className="view-switch" role="group" aria-label="View">
      <button type="button" aria-pressed={view === 'design'} onClick={() => setView('design')}>Design results</button>
      <button type="button" aria-pressed={view === 'learn'} onClick={() => setView('learn')}>Learn step by step</button>
    </div>
  )
}
