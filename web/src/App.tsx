import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { ApiError, IN_BROWSER, designBeam, downloadExport } from './api'
import type { Bbs, BeamInput, BeamResponse, Check, ReportMeta, Status } from './api'
import { Learn } from './Learn'
import './App.css'

const BARS = [8, 10, 12, 16, 20, 25, 32]
const CONCRETE = [15, 20, 25, 30, 35, 40, 45, 50]
const STEEL = [250, 415, 500, 550]

type Form = Record<string, string>

const DEFAULTS: Form = {
  b: '230', D: '450', cover: '30', exposure: 'moderate', mainBarDia: '16', fck: '25', fy: '500', mu: '95',
  vu: '80', tu: '', torsion: '', stirrupDia: '8', stirrupLegs: '2', stirrupFy: '',
  span: '5', supportType: 'simply_supported', supportWidth: '230', dPrime: '',
  ductile: '', sectionType: 'rectangular', Df: '125', bf: '',
  from: 'loads', dead: '12', live: '8', selfWeight: 'yes', spanPosition: 'end',
}

const META_DEFAULTS: ReportMeta = { project: '', member: 'B1', preparedBy: '' }

const EXPOSURE: Record<string, string> = {
  mild: 'Mild (dry, indoors)',
  moderate: 'Moderate (sheltered from heavy rain)',
  severe: 'Severe (heavy rain, wetting and drying)',
  very_severe: 'Very severe (sea spray)',
  extreme: 'Extreme (tidal zone, chemicals)',
}

const STATUS_LABEL: Record<Status, string> = {
  SAFE: 'Safe',
  UNSAFE: 'Unsafe',
  'DETAILING REQUIRED': 'Detailing required',
  'NOT EVALUATED': 'Not evaluated',
}

function statusClass(s: Status) {
  return s === 'SAFE' ? 'ok' : s === 'UNSAFE' ? 'bad' : s === 'DETAILING REQUIRED' ? 'warn' : 'muted'
}

function fmt(n: number | null | undefined, digits = 1) {
  if (n === null || n === undefined || Number.isNaN(n)) return '—'
  return n.toLocaleString('en-IN', { maximumFractionDigits: digits, minimumFractionDigits: 0 })
}

function toInput(f: Form): BeamInput {
  const num = (k: string) => (f[k] === '' ? undefined : Number(f[k]))
  const input: BeamInput = {
    b: Number(f.b), D: Number(f.D), cover: Number(f.cover), mainBarDia: Number(f.mainBarDia),
    fck: Number(f.fck), fy: Number(f.fy),
    stirrupDia: num('stirrupDia'), stirrupLegs: num('stirrupLegs'), stirrupFy: num('stirrupFy'),
    span: num('span'), supportWidth: num('supportWidth'), dPrime: num('dPrime'),
  }
  if (input.span !== undefined) input.supportType = f.supportType as BeamInput['supportType']
  if (f.ductile === 'yes') input.ductile = true
  if (f.exposure) input.exposure = f.exposure as BeamInput['exposure']
  if (f.from === 'loads') {
    input.loads = { dead: num('dead') ?? 0, live: num('live') ?? 0, selfWeight: f.selfWeight === 'yes', torsion: num('torsion') }
    if (f.supportType === 'continuous') input.loads.spanPosition = f.spanPosition as 'end' | 'interior'
  } else {
    input.mu = num('mu')
    input.vu = num('vu')
    input.tu = num('tu')
  }
  if (f.sectionType !== 'rectangular') {
    input.sectionType = f.sectionType as BeamInput['sectionType']
    input.Df = num('Df')
    input.bf = num('bf')
  }
  return input
}

function NumberField(props: {
  name: string; label: string; unit: string; form: Form; set: (k: string, v: string) => void
  error?: string; optional?: boolean; hint?: string
}) {
  const { name, label, unit, form, set, error, optional, hint } = props
  return (
    <label className={`field ${error ? 'has-error' : ''}`}>
      <span className="field-label">
        {label} {optional && <em>optional</em>}
      </span>
      <span className="field-input">
        <input
          type="number" inputMode="decimal" step="any" name={name} value={form[name]}
          onChange={(e) => set(name, e.target.value)} required={!optional}
        />
        <span className="unit">{unit}</span>
      </span>
      {hint && !error && <span className="hint">{hint}</span>}
      {error && <span className="error-text">{error}</span>}
    </label>
  )
}

function SelectField(props: {
  name: string; label: string; options: (number | string)[]; form: Form; set: (k: string, v: string) => void
  render?: (o: number | string) => string; unit?: string; allowBlank?: string; error?: string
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

function Badge({ status }: { status: Status }) {
  return <span className={`badge ${statusClass(status)}`}>{STATUS_LABEL[status] ?? status}</span>
}

function ChecksTable({ checks }: { checks: Record<string, Check> }) {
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

function BbsTable({ bbs }: { bbs: Bbs }) {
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

function Exports(props: { data: BeamResponse; meta: ReportMeta; setMeta: (m: ReportMeta) => void }) {
  const { data, meta, setMeta } = props
  const [busy, setBusy] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  async function go(kind: 'report.pdf' | 'bbs.xlsx') {
    setBusy(kind)
    setError(null)
    try {
      await downloadExport(kind, data.input, meta, data)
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
        {field('member', 'Beam mark', 'e.g. B12')}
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

function Results({ data, meta, setMeta }: { data: BeamResponse; meta: ReportMeta; setMeta: (m: ReportMeta) => void }) {
  const r = data.result
  const ps = r.providedSection
  const mu = r.torsion?.me1 ?? data.input.mu
  const utilisation = ps && ps.muR && mu ? (mu / ps.muR) * 100 : null
  const lo = r.loads
  const sup = r.supportSection
  return (
    <div className="results">
      <section className={`verdict ${statusClass(r.verdict)}`}>
        <div className="verdict-title">{STATUS_LABEL[r.verdict]}</div>
        <div>{r.verdictReason}</div>
        <div className="chips">
          {r.verdictBreakdown.map((v) => (
            <span key={v.label} className={`chip ${statusClass(v.status)}`}>{v.label}</span>
          ))}
        </div>
      </section>

      <section className="card">
        <h2>Design summary</h2>
        <dl className="summary">
          <div><dt>Section</dt><dd>{r.flange ? `${r.flange.type}-beam, web ${data.input.b} × ${data.input.D} mm, flange ${fmt(r.flange.bf, 0)} × ${fmt(r.flange.Df, 0)} mm` : `${data.input.b} × ${data.input.D} mm`}, {r.isDoubly ? 'doubly' : 'singly'} reinforced</dd></div>
          <div><dt>Bottom bars</dt><dd>{r.tensionBars?.notation ?? 'No arrangement found'}</dd></div>
          <div><dt>Top bars</dt><dd>{r.compressionBars?.notation ?? r.topBars?.notation ?? (r.isDoubly ? 'No arrangement found' : 'Nominal hanger bars')}</dd></div>
          <div><dt>{r.ductile ? 'Hoops (IS 13920)' : 'Stirrups'}</dt><dd>{r.ductile?.notation ?? r.shear?.notation ?? 'Not designed (no Vu given)'}</dd></div>
          {r.torsion && <div><dt>Twisting Tu / shear with twisting Ve</dt><dd>{fmt(r.torsion.tu)} kN·m / {fmt(r.torsion.ve)} kN</dd></div>}
          {r.sideFaceBars && <div><dt>Side-face bars</dt><dd>{r.sideFaceBars.notation}</dd></div>}
          <div><dt>Ast required / provided</dt><dd>{fmt(r.astTotal, 0)} / {fmt(r.tensionBars?.totalArea, 0)} mm²</dd></div>
          <div><dt>Effective depth</dt><dd>{fmt(ps?.dProvided ?? r.d, 0)} mm</dd></div>
          <div><dt>Moment {r.torsion ? 'with twisting' : 'Mu'} / Mu,R</dt><dd>{fmt(mu)} / {fmt(ps?.muR)} kN·m{utilisation !== null && ` (${fmt(utilisation, 0)}% used)`}</dd></div>
          <div><dt>Neutral axis xu / xu,max</dt><dd>{fmt(ps?.xu ?? r.xu, 0)} / {fmt(ps?.xuMax ?? r.xuMax, 0)} mm</dd></div>
        </dl>
        {r.tensionBars?.selectionNote && <p className="row-note">{r.tensionBars.selectionNote}</p>}
        {r.compressionBars?.selectionNote && <p className="row-note">{r.compressionBars.selectionNote}</p>}
      </section>

      {lo && (
        <section className="card">
          <h2>Loads and design forces</h2>
          <dl className="summary">
            <div><dt>Dead load (incl. self-weight)</dt><dd>{fmt(lo.gk, 2)} kN/m</dd></div>
            <div><dt>Live load</dt><dd>{fmt(lo.qk, 2)} kN/m</dd></div>
            <div><dt>Factored load 1.5(DL + LL)</dt><dd>{fmt(lo.wu, 2)} kN/m</dd></div>
            {lo.muSagging > 0 && <div><dt>Span moment (sagging)</dt><dd>{fmt(lo.muSagging)} kN·m</dd></div>}
            {lo.muHogging > 0 && <div><dt>Support moment (hogging)</dt><dd>{fmt(lo.muHogging)} kN·m</dd></div>}
            <div><dt>Shear at support</dt><dd>{fmt(lo.vu)} kN</dd></div>
            {lo.capacityShear && <div><dt>Capacity-design shear (IS 13920)</dt><dd>{fmt(lo.capacityShear.vu)} kN</dd></div>}
          </dl>
          {lo.capacityShear && <p className="row-note">Stirrups and hoops are designed for {fmt(lo.designShear)} kN.</p>}
        </section>
      )}

      {sup && (
        <section className="card">
          <h2>Support section <Badge status={sup.verdict} /></h2>
          <dl className="summary">
            <div><dt>Moment</dt><dd>{fmt(sup.mu)} kN·m hogging ({sup.label})</dd></div>
            <div><dt>Top bars at support</dt><dd>{sup.topBars?.notation ?? 'No arrangement found'}</dd></div>
            <div><dt>Bottom bars at support</dt><dd>{sup.bottomBars?.notation ?? 'Bottom bars carried through'}</dd></div>
            <div><dt>{sup.torsion ? 'With twisting' : 'Mu'} / Mu,R</dt><dd>{fmt(sup.torsion?.me1 ?? sup.mu)} / {fmt(sup.providedSection?.muR)} kN·m</dd></div>
          </dl>
          {sup.verdict !== 'SAFE' && sup.verdictReason && <p className="row-note">{sup.verdictReason}</p>}
        </section>
      )}

      <Exports data={data} meta={meta} setMeta={setMeta} />

      {data.svg && (
        <section className="card">
          <h2>Cross-section</h2>
          <img
            className="section-svg" alt="Beam cross-section showing bars and stirrups"
            src={`data:image/svg+xml;charset=utf-8,${encodeURIComponent(data.svg)}`}
          />
        </section>
      )}

      <section className="card">
        <h2>IS 456 checks</h2>
        <ChecksTable checks={r.checks} />
      </section>

      {data.bbs && (
        <section className="card">
          <h2>Bar bending schedule</h2>
          <BbsTable bbs={data.bbs} />
        </section>
      )}

      {r.ductile && (
        <section className="card">
          <h2>Seismic detailing reminders (IS 13920)</h2>
          <ul className="notes">{r.ductile.advisories.map((a, i) => <li key={i}>{a}</li>)}</ul>
        </section>
      )}

      {data.recommendations.length > 0 && (
        <section className="card">
          <h2>What to change</h2>
          {data.recommendations.map((rec, i) => (
            <div key={i} className="rec">
              <div className="rec-title"><Badge status={rec.status} /> {rec.title}</div>
              {rec.detail && <p>{rec.detail}</p>}
              {rec.actions && (
                <ul>{rec.actions.map(([text, prio], j) => <li key={j}>{text} <span className="prio">{prio}</span></li>)}</ul>
              )}
            </div>
          ))}
        </section>
      )}

      {data.notes.length > 0 && (
        <section className="card">
          <h2>Engineering notes</h2>
          <ul className="notes">
            {data.notes.map((n, i) => <li key={i}><strong>{n.category}:</strong> {n.text}</li>)}
          </ul>
        </section>
      )}
    </div>
  )
}

type EngineState = 'loading' | 'ready' | 'failed'

const ENGINE_LABEL: Record<EngineState, string> = {
  loading: 'Loading the design engine…',
  ready: 'Engine ready · runs in your browser',
  failed: 'The design engine could not load. Reload the page to try again.',
}

/** In the in-browser build, start loading the engine at once and report its state. */
function useEngineStatus(): { state: EngineState; detail?: string } | null {
  const [status, setStatus] = useState<{ state: EngineState; detail?: string } | null>(
    IN_BROWSER ? { state: 'loading' } : null)
  useEffect(() => {
    if (!IN_BROWSER) return
    let live = true
    import('./engine')
      .then((m) => m.loadEngine())
      .then(
        () => live && setStatus({ state: 'ready' }),
        (err) => live && setStatus({ state: 'failed', detail: err instanceof Error ? err.message : String(err) }),
      )
    return () => { live = false }
  }, [])
  return status
}

/** What the page keeps across a reload inside Claude: the form and the report details. */
export interface Saved {
  form?: Form
  meta?: ReportMeta
}

export default function App(props: { saved?: Saved; onChange?: (s: Saved) => void } = {}) {
  const { saved, onChange } = props
  const [form, setForm] = useState<Form>(() => ({ ...DEFAULTS, ...saved?.form }))
  const [data, setData] = useState<BeamResponse | null>(null)
  const [errors, setErrors] = useState<Record<string, string>>({})
  const [general, setGeneral] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [runs, setRuns] = useState(0)
  const [view, setView] = useState<'design' | 'learn'>('design')
  const [meta, setMeta] = useState<ReportMeta>(() => ({ ...META_DEFAULTS, ...saved?.meta }))
  useEffect(() => { onChange?.({ form, meta }) }, [form, meta, onChange])

  const engine = useEngineStatus()

  const set = (k: string, v: string) => setForm((f) => ({ ...f, [k]: v }))

  async function onSubmit(e: FormEvent) {
    e.preventDefault()
    setBusy(true)
    setErrors({})
    setGeneral(null)
    try {
      setData(await designBeam(toInput(form)))
      setRuns((n) => n + 1)
    } catch (err) {
      setData(null)
      if (err instanceof ApiError) {
        const byField: Record<string, string> = {}
        const other: string[] = []
        for (const f of err.fields) {
          if (f.field && f.field in DEFAULTS) byField[f.field] = f.message
          else other.push(f.message)
        }
        setErrors(byField)
        setGeneral(other.length ? other.join(' ') : null)
      } else {
        setGeneral(IN_BROWSER
          ? 'The design engine could not start in this browser. Reload the page to try again.'
          : 'Could not reach the design server. Is the API running?')
      }
    } finally {
      setBusy(false)
    }
  }

  const fieldProps = { form, set }
  return (
    <div className="app">
      <header>
        <div>
          <h1>RC Design Suite</h1>
          <p className="subtitle">Beam design (rectangular, T and L) · IS 456:2000 · IS 13920:2016</p>
        </div>
        {engine && (
          <div className={`engine-status ${engine.state}`} role="status">
            <p>{ENGINE_LABEL[engine.state]}</p>
            {engine.detail && <p className="engine-detail">Details: {engine.detail}</p>}
          </div>
        )}
      </header>

      <main>
        <form className="card form" onSubmit={onSubmit}>
          <fieldset>
            <legend>Section</legend>
            <SelectField
              name="sectionType" label="Shape" options={['rectangular', 'T', 'L']}
              render={(o) => ({ rectangular: 'Rectangular', T: 'T-beam (slab on both sides)', L: 'L-beam (slab on one side)' })[o as string] ?? String(o)}
              error={errors.sectionType} {...fieldProps}
            />
            <NumberField name="b" label={form.sectionType === 'rectangular' ? 'Width b' : 'Web width bw'} unit="mm" error={errors.b} {...fieldProps} />
            <NumberField name="D" label="Overall depth D" unit="mm" error={errors.D} {...fieldProps} />
            <NumberField name="cover" label="Nominal cover" unit="mm" hint="To the stirrup" error={errors.cover} {...fieldProps} />
            <SelectField name="mainBarDia" label="Main bar (assumed)" options={BARS} unit="mm" error={errors.mainBarDia} {...fieldProps} />
            {form.sectionType !== 'rectangular' && (
              <>
                <NumberField name="Df" label="Slab thickness Df" unit="mm" error={errors.Df} {...fieldProps} />
                <NumberField name="bf" label="Flange width available" unit="mm" optional
                  hint="Web + half the gap to the next beam each side. Blank: use the code width from the span"
                  error={errors.bf} {...fieldProps} />
              </>
            )}
          </fieldset>

          <fieldset>
            <legend>Materials</legend>
            <SelectField name="fck" label="Concrete" options={CONCRETE} render={(o) => `M${o}`} error={errors.fck} {...fieldProps} />
            <SelectField name="fy" label="Main steel" options={STEEL} render={(o) => `Fe${o}`} error={errors.fy} {...fieldProps} />
            <div className="wide">
              <SelectField name="exposure" label="Surroundings (exposure)" options={Object.keys(EXPOSURE)} allowBlank="Do not check cover"
                render={(o) => EXPOSURE[o as string]} error={errors.exposure} {...fieldProps} />
            </div>
          </fieldset>

          <fieldset>
            <legend>{form.from === 'loads' ? 'Loads on the beam (unfactored)' : 'Design forces (factored)'}</legend>
            <SelectField
              name="from" label="Design from" options={['loads', 'forces']}
              render={(o) => (o === 'loads' ? 'Loads (kN/m)' : 'Mu and Vu')} {...fieldProps}
            />
            {form.from === 'loads' ? (
              <>
                <NumberField name="dead" label="Dead load" unit="kN/m" hint="Slab share, finishes, walls" error={errors.loads} {...fieldProps} />
                <NumberField name="live" label="Live load" unit="kN/m" {...fieldProps} />
                <NumberField name="torsion" label="Twisting moment" unit="kN·m/m" optional
                  hint="Balcony on one side: load per m² × (balcony width)² ÷ 2" error={errors.torsion} {...fieldProps} />
                <label className="check">
                  <input type="checkbox" checked={form.selfWeight === 'yes'} onChange={(e) => set('selfWeight', e.target.checked ? 'yes' : '')} />
                  <span>Add the beam's own weight</span>
                </label>
              </>
            ) : (
              <>
                <NumberField name="mu" label="Moment Mu" unit="kN·m" error={errors.mu} {...fieldProps} />
                <NumberField name="vu" label="Shear Vu" unit="kN" optional hint="Leave blank to skip shear" error={errors.vu} {...fieldProps} />
                <NumberField name="tu" label="Twisting Tu" unit="kN·m" optional hint="For a slab or balcony on one side" error={errors.tu} {...fieldProps} />
              </>
            )}
          </fieldset>

          <fieldset>
            <legend>Stirrups</legend>
            <SelectField name="stirrupDia" label="Diameter" options={BARS.filter((b) => b <= 12)} unit="mm" error={errors.stirrupDia} {...fieldProps} />
            <SelectField name="stirrupLegs" label="Legs" options={[2, 4, 6]} error={errors.stirrupLegs} {...fieldProps} />
            <SelectField name="stirrupFy" label="Stirrup steel" options={STEEL} allowBlank="Same as main" render={(o) => `Fe${o}`} {...fieldProps} />
          </fieldset>

          <fieldset>
            <legend>Span and supports</legend>
            <NumberField name="span" label="Effective span" unit="m" optional={form.from !== 'loads'}
              hint={form.from === 'loads' ? 'Centre to centre of supports' : 'Leave blank to skip deflection'} error={errors.span} {...fieldProps} />
            <SelectField
              name="supportType" label="Support" options={['simply_supported', 'continuous', 'cantilever']}
              render={(o) => ({ simply_supported: 'Simply supported', continuous: 'Continuous', cantilever: 'Cantilever' })[o as string] ?? String(o)}
              error={errors.supportType} {...fieldProps}
            />
            {form.supportType === 'continuous' && form.from === 'loads' && (
              <SelectField
                name="spanPosition" label="Span" options={['end', 'interior']}
                render={(o) => (o === 'end' ? 'End span' : 'Interior span')} {...fieldProps}
              />
            )}
            <NumberField name="supportWidth" label="Support width" unit="mm" optional hint="For anchorage check" error={errors.supportWidth} {...fieldProps} />
            <NumberField name="dPrime" label="Top steel cover d′" unit="mm" optional hint="Doubly reinforced only" error={errors.dPrime} {...fieldProps} />
          </fieldset>

          <fieldset className="single">
            <legend>Earthquake design</legend>
            <label className="check">
              <input type="checkbox" checked={form.ductile === 'yes'} onChange={(e) => set('ductile', e.target.checked ? 'yes' : '')} />
              <span>
                Beam is part of an earthquake-resisting frame: apply IS 13920 ductile detailing
                <span className="hint">Needed in seismic zones III, IV and V</span>
              </span>
            </label>
          </fieldset>

          {general && <div className="form-error">{general}</div>}
          <button type="submit" disabled={busy}>{busy ? (engine?.state === 'loading' ? 'Loading engine…' : 'Designing…') : 'Design beam'}</button>
        </form>

        <div className="output">
          <div className="view-switch" role="group" aria-label="View">
            <button type="button" aria-pressed={view === 'design'} onClick={() => setView('design')}>Design results</button>
            <button type="button" aria-pressed={view === 'learn'} onClick={() => setView('learn')}>Learn step by step</button>
          </div>
          {data ? (view === 'learn' ? <Learn key={runs} data={data} /> : <Results data={data} meta={meta} setMeta={setMeta} />) : view === 'learn' ? (
            <div className="card empty">
              <h2>Enter a beam and press Design</h2>
              <p>Learn mode then walks through the whole design of your beam: what each step is for, the formula, your numbers in it, and the code clause. You can also hide the answers and work them out yourself.</p>
            </div>
          ) : (
            <div className="card empty">
              <h2>Enter the beam and press Design</h2>
              <p>You'll get the bars, stirrups, every IS 456 check with its clause, a cross-section drawing, a bar bending schedule, what to change if it fails, and a PDF calculation report to download.</p>
            </div>
          )}
        </div>
      </main>

      <footer>
        Preliminary design aid. Results must be checked and signed by a qualified structural engineer.
        Open source under AGPL-3.0.
      </footer>
    </div>
  )
}
