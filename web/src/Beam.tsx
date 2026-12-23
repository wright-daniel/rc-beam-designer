import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { designBeam } from './api'
import type { BeamInput, BeamResponse, ReportMeta } from './api'
import { Learn } from './Learn'
import { BARS, CONCRETE, EXPOSURE, STEEL, fmt, readErrors } from './shared'
import type { Form, PageProps } from './shared'
import { Badge, BbsTable, ChecksTable, Exports, Notes, NumberField, SelectField, Verdict, ViewSwitch } from './ui'

const DEFAULTS: Form = {
  b: '230', D: '450', cover: '30', exposure: 'moderate', mainBarDia: '16', fck: '25', fy: '500', mu: '95',
  vu: '80', tu: '', torsion: '', stirrupDia: '8', stirrupLegs: '2', stirrupFy: '',
  span: '5', supportType: 'simply_supported', supportWidth: '230', dPrime: '',
  ductile: '', sectionType: 'rectangular', Df: '125', bf: '',
  from: 'loads', dead: '12', live: '8', selfWeight: 'yes', spanPosition: 'end',
  points: '0', ...Object.fromEntries([1, 2, 3, 4].flatMap((n) => [[`p${n}Dead`, ''], [`p${n}Live`, ''], [`p${n}At`, '']])),
}

const MAX_POINTS = 4

const META_DEFAULTS: ReportMeta = { project: '', member: 'B1', preparedBy: '' }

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
    const points = Number(f.points)
    if (points) {
      input.loads.points = Array.from({ length: points }, (_, k) => k + 1).map((n) => ({
        dead: num(`p${n}Dead`) ?? 0, live: num(`p${n}Live`) ?? 0, at: Number(f[`p${n}At`]),
      }))
    }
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

/** Loads at one spot, such as another beam resting on this one. */
function PointLoads({ form, set, error }: { form: Form; set: (k: string, v: string) => void; error?: string }) {
  const n = Number(form.points)
  const from = form.supportType === 'cantilever' ? 'the support' : form.supportType === 'continuous' && form.spanPosition === 'end'
    ? 'the outer support' : 'the left support'
  function remove(k: number) {
    // Move the later loads up one row.
    for (let i = k; i <= n; i++) {
      for (const part of ['Dead', 'Live', 'At']) set(`p${i}${part}`, i < n ? form[`p${i + 1}${part}`] : '')
    }
    set('points', String(n - 1))
  }
  return (
    <div className="wide points">
      {Array.from({ length: n }, (_, i) => i + 1).map((k) => (
        <div key={k} className="point" role="group" aria-label={`Point load ${k}`}>
          <NumberField name={`p${k}Dead`} label={`Point load ${k}, dead`} unit="kN" optional form={form} set={set} />
          <NumberField name={`p${k}Live`} label="Live" unit="kN" optional form={form} set={set} />
          <NumberField name={`p${k}At`} label="Distance" unit="m" hint={`From ${from}`} form={form} set={set} />
          <button type="button" className="secondary" onClick={() => remove(k)}>Remove</button>
        </div>
      ))}
      {error && <p className="error-text" role="alert">{error}</p>}
      {n < MAX_POINTS && (
        <button type="button" className="secondary" onClick={() => set('points', String(n + 1))}>Add a point load</button>
      )}
      {n === 0 && <span className="hint">For another beam or a column resting on this one</span>}
    </div>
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
      <Verdict r={r} />

      <section className="card">
        <h2>Design summary</h2>
        <dl className="summary">
          <div><dt>Section</dt><dd>{r.flange ? `${r.flange.type}-beam, web ${data.input.b} × ${data.input.D} mm, flange ${fmt(r.flange.bf, 0)} × ${fmt(r.flange.Df, 0)} mm` : `${data.input.b} × ${data.input.D} mm`}, {r.isDoubly ? 'doubly' : 'singly'} reinforced</dd></div>
          <div><dt>Bottom bars</dt><dd>{r.tensionBars?.notation ?? 'No arrangement found'}</dd></div>
          <div><dt>Top bars</dt><dd>{r.compressionBars?.notation ?? r.topBars?.notation ?? (r.isDoubly ? 'No arrangement found' : 'Nominal hanger bars')}</dd></div>
          <div><dt>{r.ductile ? 'Hoops (IS 13920)' : 'Stirrups'}</dt><dd>{r.ductile?.notation ?? r.shear?.notation ?? 'Not designed (no Vu given)'}</dd></div>
          {r.torsion && <div><dt>Twisting Tu / shear with twisting Ve</dt><dd>{fmt(r.torsion.tu)} kN·m / {fmt(r.torsion.ve)} kN</dd></div>}
          {r.crack && <div><dt>Estimated crack width</dt><dd>{fmt(r.crack.width, 2)} mm</dd></div>}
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
            {lo.points?.map((p, k) => <div key={k}><dt>Point load {k + 1} at {fmt(p.at, 2)} m, factored</dt><dd>{fmt(p.pu)} kN</dd></div>)}
            {lo.muSagging > 0 && <div><dt>Span moment (sagging)</dt><dd>{fmt(lo.muSagging)} kN·m</dd></div>}
            {lo.muHogging > 0 && <div><dt>Support moment (hogging)</dt><dd>{fmt(lo.muHogging)} kN·m</dd></div>}
            <div><dt>Shear at support</dt><dd>{fmt(lo.vu)} kN</dd></div>
            {lo.capacityShear && <div><dt>Capacity-design shear (IS 13920)</dt><dd>{fmt(lo.capacityShear.vu)} kN</dd></div>}
          </dl>
          {lo.points && data.input.supportType === 'continuous' && (
            <p className="row-note">With point loads, a continuous beam is worked out as five equal spans that all carry these loads.</p>
          )}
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

      <Exports member="beam" data={data} meta={meta} setMeta={setMeta} />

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

      <Notes data={data} />
    </div>
  )
}

export function BeamPage({ saved, onChange, loadingEngine }: PageProps) {
  const [form, setForm] = useState<Form>(() => ({ ...DEFAULTS, ...saved?.form }))
  const [data, setData] = useState<BeamResponse | null>(null)
  const [errors, setErrors] = useState<Record<string, string>>({})
  const [general, setGeneral] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [runs, setRuns] = useState(0)
  const [view, setView] = useState<'design' | 'learn'>('design')
  const [meta, setMeta] = useState<ReportMeta>(() => ({ ...META_DEFAULTS, ...saved?.meta }))
  useEffect(() => { onChange?.({ form, meta }) }, [form, meta, onChange])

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
      const { fields, general: message } = readErrors(err, DEFAULTS)
      setErrors(fields)
      setGeneral(message)
    } finally {
      setBusy(false)
    }
  }

  const fieldProps = { form, set }
  return (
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
                <PointLoads form={form} set={set} error={errors.points} />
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
          <button type="submit" disabled={busy}>{busy ? (loadingEngine ? 'Loading engine…' : 'Designing…') : 'Design beam'}</button>
        </form>

        <div className="output">
          <ViewSwitch view={view} setView={setView} />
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
  )
}
