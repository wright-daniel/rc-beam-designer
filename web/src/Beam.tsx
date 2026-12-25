import { useEffect, useState } from 'react'
import { useFormHistory } from './keys'
import type { FormEvent } from 'react'
import { designBeam } from './api'
import type { BeamInput, BeamResponse, Changes, ReportMeta } from './api'
import { Learn } from './Learn'
import { LoadDiagram } from './LoadDiagram'
import { PassOnCard } from './PassOn'
import { SaveRow } from './Project'
import { Economy, Suggestions } from './Suggestions'
import { BarsCard } from './BarDrawing'
import { beamPageDrawing } from './barDrawing'
import { BARS, CONCRETE, EXPOSURE, LIMITS, STEEL, fmt, readErrors } from './shared'
import type { Form, PageProps } from './shared'
import { Badge, BbsTable, ChecksTable, Exports, Notes, NumberField, SelectField, Verdict, ViewSwitch } from './ui'

const DEFAULTS: Form = {
  b: '230', D: '450', cover: '30', exposure: 'moderate', mainBarDia: '16', fck: '25', fy: '500', mu: '95',
  vu: '80', tu: '', torsion: '', stirrupDia: '8', stirrupLegs: '2', stirrupFy: '', maxBarDia: '',
  span: '5', supportType: 'simply_supported', supportWidth: '230', dPrime: '',
  ductile: '', sectionType: 'rectangular', Df: '125', bf: '',
  from: 'loads', dead: '12', live: '8', selfWeight: 'yes', spanPosition: 'end',
  eqMode: 'estimate', eqMoment: '', eqZone: 'III', eqSoil: 'medium', eqImportance: '1', eqStoreys: '3', eqStoreyHeight: '3',
  eqBays: '3', eqFrameSpacing: '4', eqFloorWeight: '12',
  moments: 'tables', frSag: '', frHog: '', frV: '', frSagG: '', frHogG: '', frVG: '', frReach: '', frMe: '',
  points: '0', ...Object.fromEntries([1, 2, 3, 4].flatMap((n) => [[`p${n}Dead`, ''], [`p${n}Live`, ''], [`p${n}At`, '']])),
}

const MAX_POINTS = 4

const META_DEFAULTS: ReportMeta = { project: '', member: 'B1', preparedBy: '' }

function toInput(f: Form): BeamInput {
  const num = (k: string) => (f[k] === '' ? undefined : Number(f[k]))
  const input: BeamInput = {
    b: Number(f.b), D: Number(f.D), cover: Number(f.cover), mainBarDia: Number(f.mainBarDia),
    fck: Number(f.fck), fy: Number(f.fy),
    stirrupDia: num('stirrupDia'), stirrupLegs: num('stirrupLegs'), stirrupFy: num('stirrupFy'), maxBarDia: num('maxBarDia'),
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
    if (f.supportType === 'continuous') {
      input.loads.spanPosition = f.spanPosition as 'end' | 'interior'
      if (f.moments === 'frame') {
        // The part without the earthquake, never more than the whole.
        const gravity = (k: string) => Math.min(Number(f[`${k}G`] || f[k]), Number(f[k]))
        input.loads.analysis = {
          sagging: Number(f.frSag), hogging: Number(f.frHog), shear: Number(f.frV), gravitySagging: gravity('frSag'), gravityHogging: gravity('frHog'),
          gravityShear: gravity('frV'), reach: Number(f.frReach), me: Number(f.frMe),
        }
      } else if (f.ductile === 'yes' && f.eqMode === 'given') input.loads.earthquake = { mode: 'given', moment: num('eqMoment') }
      if (f.moments !== 'frame' && f.ductile === 'yes' && f.eqMode === 'estimate') {
        input.loads.earthquake = {
          mode: 'estimate', zone: f.eqZone, soil: f.eqSoil, importance: num('eqImportance'), storeys: num('eqStoreys'),
          storeyHeight: num('eqStoreyHeight'), bays: num('eqBays'), frameSpacing: num('eqFrameSpacing'), floorWeight: num('eqFloorWeight'),
        }
      }
    }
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

/** What the form's loads look like on the beam. */
function diagram(f: Form) {
  const n = (k: string) => Number(f[k]) || 0
  const depth = n('D') - (f.sectionType !== 'rectangular' ? n('Df') : 0) // the slab's weight is in its own load
  const continuous = f.supportType === 'continuous'
  return {
    unit: 'kN/m', dead: n('dead'), live: n('live'), ownWeight: f.selfWeight === 'yes' ? (25 * n('b') * Math.max(depth, 0)) / 1e6 : 0,
    span: n('span'), support: f.supportType === 'cantilever' ? 'cantilever' as const : 'simple' as const,
    onLeft: continuous && f.spanPosition === 'interior', onRight: continuous,
    points: Array.from({ length: n('points') }, (_, k) => ({ dead: n(`p${k + 1}Dead`), live: n(`p${k + 1}Live`), at: n(`p${k + 1}At`) })),
  }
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

function Results({ data, meta, setMeta, onUse, onSend, busy }: {
  data: BeamResponse; meta: ReportMeta; setMeta: (m: ReportMeta) => void; onUse: (c: Changes) => void; busy: boolean; onSend: PageProps['onSend']
}) {
  const r = data.result
  const ps = r.providedSection
  const mu = r.torsion?.me1 ?? data.input.mu
  const utilisation = ps && ps.muR && mu ? (mu / ps.muR) * 100 : null
  const lo = r.loads
  const sup = r.supportSection
  return (
    <div className="results">
      <Verdict r={r} />
      <Suggestions data={data.suggestions} onUse={onUse} busy={busy} />
      <Economy data={data.economy} onUse={onUse} busy={busy} />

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
          {lo.earthquake && (
            <>
              <h3>With the earthquake</h3>
              <p className="row-note">
                The earthquake bends each end of the beam by ±{fmt(lo.earthquake.me)} kN·m
                {lo.earthquake.source === 'estimate' ? `, estimated for zone ${lo.earthquake.zone}. Confirm it with a frame analysis.` : ', from the frame analysis.'}
              </p>
              {lo.earthquake.combinations.length > 0 && <div className="table-wrap">
                <table>
                  <thead><tr><th>Combination</th><th className="num">Sagging</th><th className="num">Hogging</th><th className="num">Shear</th></tr></thead>
                  <tbody>
                    {[{ name: '1.5 (DL + LL)', sagging: lo.earthquake.gravity.muSagging, hogging: lo.earthquake.gravity.muHogging, shear: lo.earthquake.gravity.vu },
                      ...lo.earthquake.combinations].map((c) => (
                      <tr key={c.name}>
                        <td>{c.name}</td>
                        <td className="num">{fmt(c.sagging)} <span className="unit">kN·m</span></td>
                        <td className="num">{fmt(c.hogging)} <span className="unit">kN·m</span></td>
                        <td className="num">{fmt(c.shear)} <span className="unit">kN</span></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>}
              <p className="row-note">{lo.earthquake.combinations.length > 0 ? 'DL: dead load, LL: live load, EL: earthquake. The beam is designed for the largest in each column.' : 'The moments and shear above are the largest with the earthquake.'}</p>
            </>
          )}
          {lo.points && data.input.supportType === 'continuous' && !data.input.loads?.analysis && (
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

      <PassOnCard key={data.passOn?.ways[0].label} data={data.passOn} from={meta.member || 'the beam'} onSend={onSend} />
      <Exports member="beam" data={data} meta={meta} setMeta={setMeta} />

      <BarsCard drawing={beamPageDrawing(data)} />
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

      <Notes data={data} />
    </div>
  )
}

export function BeamPage({ saved, onChange, loadingEngine, active, note, onSave, onSend }: PageProps) {
  const [form, setForm] = useState<Form>(() => ({ ...DEFAULTS, ...saved?.form }))
  const [data, setData] = useState<BeamResponse | null>(null)
  const [errors, setErrors] = useState<Record<string, string>>({})
  const [general, setGeneral] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [runs, setRuns] = useState(0)
  const [view, setView] = useState<'design' | 'learn'>('design')
  const [meta, setMeta] = useState<ReportMeta>(() => ({ ...META_DEFAULTS, ...saved?.meta }))
  useEffect(() => { onChange?.({ form, meta }) }, [form, meta, onChange])

  useFormHistory(form, setForm, active)
  const set = (k: string, v: string) => setForm((f) => ({ ...f, [k]: v }))

  function onSubmit(e: FormEvent) {
    e.preventDefault()
    void design(form)
  }

  function useSuggestion(changes: Changes) {
    const next = { ...form, ...Object.fromEntries(Object.entries(changes).map(([k, v]) => [k, String(v)])) }
    setForm(next)
    void design(next)
    window.scrollTo({ top: 0, behavior: 'smooth' })
  }

  function setDuctile(on: boolean) {
    // Frame beams are joined to their columns, so they are continuous.
    setForm((f) => ({ ...f, ductile: on ? 'yes' : '', ...(on && f.supportType === 'simply_supported' ? { supportType: 'continuous' } : {}) }))
  }

  async function design(form: Form) {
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

  const fieldProps = { form, set, limits: LIMITS.beam }
  const framed = form.moments === 'frame' && form.supportType === 'continuous' && form.from === 'loads'
  return (
    <main>
        <form className="card form" onSubmit={onSubmit}>
        <SaveRow meta={meta} setMeta={setMeta} onSave={onSave} note={note} />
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
            <SelectField name="maxBarDia" label="Largest bar allowed" options={BARS.filter((b) => b >= 12)} unit="mm" allowBlank="Any" error={errors.maxBarDia} {...fieldProps} />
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
                <LoadDiagram d={diagram(form)} />
                <NumberField name="dead" label="Dead load" unit="kN/m" hint="Slab share, finishes, walls" error={errors.dead} {...fieldProps} />
                <NumberField name="live" label="Live load" unit="kN/m" error={errors.live} {...fieldProps} />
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
              <SelectField name="moments" label="Moments from" options={['tables', 'frame']}
                render={(o) => (o === 'tables' ? 'IS 456 tables' : 'Frame analysis')} {...fieldProps} />
            )}
            {framed && (
              <>
                <NumberField name="frSag" label="Moment in the span" unit="kN·m" hint="Largest, with load factors" error={errors.frSag} {...fieldProps} />
                <NumberField name="frHog" label="Moment at the column" unit="kN·m" hint="Largest, with load factors" error={errors.frHog} {...fieldProps} />
                <NumberField name="frV" label="Shear" unit="kN" hint="Largest, with load factors" error={errors.frV} {...fieldProps} />
                <NumberField name="frMe" label="Earthquake end moment" unit="kN·m" optional hint="On its own, no load factor" error={errors.frMe} {...fieldProps} />
                <NumberField name="frReach" label="Top bars needed up to" unit="m" optional hint="From the column centre" error={errors.frReach} {...fieldProps} />
                <span className="hint wide">These belong to one size and one set of loads. After a big change, run the frame analysis again on the Building page.</span>
              </>
            )}
            {form.supportType === 'continuous' && form.from === 'loads' && (
              <SelectField
                name="spanPosition" label="Span" options={['end', 'interior']}
                render={(o) => (o === 'end' ? 'End span' : 'Interior span')} {...fieldProps}
              />
            )}
            <NumberField name="supportWidth" label="Support width" unit="mm" optional hint="For anchorage check" error={errors.supportWidth} {...fieldProps} />
            <NumberField name="dPrime" label="Top steel cover d′" unit="mm" optional hint="Doubly reinforced only" error={errors.dPrime} {...fieldProps} />
          </fieldset>

          <fieldset>
            <legend>Earthquake design</legend>
            <label className="check wide">
              <input type="checkbox" checked={form.ductile === 'yes'} onChange={(e) => setDuctile(e.target.checked)} />
              <span>
                Beam is part of an earthquake-resisting frame: apply IS 13920 ductile detailing
                <span className="hint">Needed in seismic zones III, IV and V</span>
              </span>
            </label>
            {form.ductile === 'yes' && form.from === 'loads' && !framed && (form.supportType === 'continuous' ? (
              <>
                <div className="wide">
                  <SelectField name="eqMode" label="Earthquake moments" options={['estimate', 'given', 'none']}
                    render={(o) => ({ estimate: 'Estimate from the building', given: 'From my frame analysis', none: 'Leave out' })[o as string] ?? ''}
                    {...fieldProps} />
                </div>
                {form.eqMode === 'given' && (
                  <NumberField name="eqMoment" label="Moment at beam ends" unit="kN·m" hint="Earthquake only, before load factors" error={errors.eqMoment} {...fieldProps} />
                )}
                {form.eqMode === 'estimate' && (
                  <>
                    <SelectField name="eqZone" label="Seismic zone" options={['II', 'III', 'IV', 'V']} {...fieldProps} />
                    <SelectField name="eqSoil" label="Soil" options={['hard', 'medium', 'soft']}
                      render={(o) => ({ hard: 'Rock or hard', medium: 'Medium', soft: 'Soft' })[o as string] ?? ''} {...fieldProps} />
                    <div className="wide">
                      <SelectField name="eqImportance" label="Building use" options={['1', '1.2', '1.5']}
                        render={(o) => ({ 1: 'Ordinary (I = 1.0)', 1.2: 'Many people inside (I = 1.2)', 1.5: 'Hospital, school, emergency (I = 1.5)' })[o] ?? ''}
                        {...fieldProps} />
                    </div>
                    <NumberField name="eqStoreys" label="Storeys" unit="" error={errors.eqStoreys} {...fieldProps} />
                    <NumberField name="eqStoreyHeight" label="Storey height" unit="m" error={errors.eqStoreyHeight} {...fieldProps} />
                    <NumberField name="eqBays" label="Spans in the frame" unit="" hint="Beams in one line" error={errors.eqBays} {...fieldProps} />
                    <NumberField name="eqFrameSpacing" label="Gap between frames" unit="m" error={errors.eqFrameSpacing} {...fieldProps} />
                    <NumberField name="eqFloorWeight" label="Floor weight" unit="kN/m²" hint="With walls and frame, 10 to 15 is usual" error={errors.eqFloorWeight} {...fieldProps} />
                  </>
                )}
              </>
            ) : <span className="hint wide">Choose Continuous support to include earthquake moments.</span>)}
          </fieldset>

          {general && <div className="form-error">{general}</div>}
          <button type="submit" disabled={busy}>{busy ? (loadingEngine ? 'Loading engine…' : 'Designing…') : 'Design beam'}</button>
        </form>

        <div className="output">
          <ViewSwitch view={view} setView={setView} />
          {data ? (view === 'learn' ? <Learn key={runs} data={data} /> : <Results data={data} meta={meta} setMeta={setMeta} onUse={useSuggestion} onSend={onSend} busy={busy} />) : view === 'learn' ? (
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
