import { useEffect, useState } from 'react'
import { useFormHistory } from './keys'
import type { FormEvent } from 'react'
import { designSlab } from './api'
import type { Changes, ReportMeta, SlabInput, SlabResponse } from './api'
import { Learn } from './Learn'
import { LoadDiagram } from './LoadDiagram'
import { PassOnCard } from './PassOn'
import { SaveRow } from './Project'
import { Economy, Suggestions } from './Suggestions'
import { CONCRETE, EXPOSURE, LIMITS, STEEL, fmt, readErrors } from './shared'
import type { Form, PageProps } from './shared'
import { BbsTable, ChecksTable, Exports, Notes, NumberField, SelectField, Verdict, ViewSwitch } from './ui'

const SLAB_BARS = [8, 10, 12, 16]

const DEFAULTS: Form = {
  type: 'panel', lx: '4', ly: '5', D: '150', cover: '20', exposure: 'mild', barDia: '8', distBarDia: '8', fck: '25', fy: '500',
  floorFinish: '1.5', edgeLoad: '', shake: '', liveLoad: '3', longEdges: '1', shortEdges: '1', cornersFree: '', supportWidth: '230',
}

const META_DEFAULTS: ReportMeta = { project: '', member: 'S1', preparedBy: '' }

const EDGES: Record<string, string> = { 0: 'None', 1: 'One of the two', 2: 'Both' }

const KIND = { 'one-way': 'One-way slab', 'two-way': 'Two-way slab', cantilever: 'Cantilever slab' }

function toInput(f: Form): SlabInput {
  const cantilever = f.type === 'cantilever'
  const optional = (k: string) => (f[k] === '' ? undefined : Number(f[k]))
  return {
    lx: Number(f.lx), ly: optional('ly'), D: Number(f.D), cover: Number(f.cover), barDia: Number(f.barDia),
    distBarDia: Number(f.distBarDia), fck: Number(f.fck), fy: Number(f.fy), floorFinish: Number(f.floorFinish),
    liveLoad: Number(f.liveLoad), supportWidth: optional('supportWidth'),
    exposure: (f.exposure || undefined) as SlabInput['exposure'],
    ...(cantilever ? { cantilever, edgeLoad: optional('edgeLoad'), shake: optional('shake') } : {
      longEdges: Number(f.longEdges), shortEdges: Number(f.shortEdges),
      cornersFree: f.cornersFree === 'yes' && f.longEdges === '0' && f.shortEdges === '0',
    }),
  }
}

/** A strip of the slab along its short span, as the form has it now. */
function diagram(f: Form) {
  const n = (k: string) => Number(f[k]) || 0
  const cantilever = f.type === 'cantilever'
  return {
    unit: 'kN/m²', dead: n('floorFinish'), live: n('liveLoad'), ownWeight: (25 * n('D')) / 1000, span: n('lx'),
    support: cantilever ? 'cantilever' as const : 'simple' as const,
    onLeft: !cantilever && f.longEdges !== '0', onRight: !cantilever && f.longEdges === '2',
  }
}

function Results({ data, meta, setMeta, onUse, onSend, busy }: {
  data: SlabResponse; meta: ReportMeta; setMeta: (m: ReportMeta) => void; onUse: (c: Changes) => void; busy: boolean; onSend: PageProps['onSend']
}) {
  const r = data.result
  const cs = r.cornerSteel
  return (
    <div className="results">
      <Verdict r={r} />
      <Suggestions data={data.suggestions} onUse={onUse} busy={busy} />
      <Economy data={data.economy} onUse={onUse} busy={busy} />
      <section className="card">
        <h2>Design summary</h2>
        <dl className="summary">
          <div><dt>Type</dt><dd>{KIND[r.kind]}{r.coefficients?.name ? `, ${r.coefficients.name}` : r.coefficients?.span ? `, ${r.coefficients.span}` : ''}</dd></div>
          <div><dt>Thickness / effective depth</dt><dd>{fmt(data.input.D, 0)} / {fmt(r.d, 0)} mm</dd></div>
          <div><dt>Factored load</dt><dd>{fmt(r.loads.wu, 2)} kN/m²</dd></div>
          <div><dt>Shear at the support</dt><dd>{fmt(r.vu)} kN/m</dd></div>
          {r.crack && <div><dt>Estimated crack width</dt><dd>{fmt(r.crack.width, 2)} mm</dd></div>}
        </dl>
      </section>
      <section className="card">
        <h2>Bars</h2>
        <div className="table-wrap">
          <table>
            <thead><tr><th>Where</th><th>Bars</th><th className="num">Moment</th><th className="num">Steel needed / given</th></tr></thead>
            <tbody>
              {r.strips.map((s) => (
                <tr key={s.key}>
                  <td><div>{s.label}</div>{s.note && <div className="row-note">{s.note}</div>}</td>
                  <td>{s.notation}</td>
                  <td className="num">{s.mu > 0 ? <>{fmt(s.mu)} <span className="unit">kN·m/m</span></> : '—'}</td>
                  <td className="num">{fmt(s.astRequired, 0)} / {fmt(s.astProvided, 0)} <span className="unit">mm²/m</span></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {cs && (
          <p className="row-note">
            Corner mesh, {fmt(cs.size, 2)} m each way, top and bottom:
            {cs.both && ` ${cs.both.notation} at ${cs.both.corners} corner(s) where both edges end.`}
            {cs.one && ` ${cs.one.notation} at ${cs.one.corners} corner(s) where one edge ends.`}
          </p>
        )}
      </section>
      <PassOnCard key={data.passOn?.ways[0].label} data={data.passOn} from={meta.member || 'the slab'} onSend={onSend} />
      <Exports member="slab" data={data} meta={meta} setMeta={setMeta} />
      {data.svg && (
        <section className="card">
          <h2>Section</h2>
          <img className="section-svg wide-svg" alt="Section through the slab showing the bars"
            src={`data:image/svg+xml;charset=utf-8,${encodeURIComponent(data.svg)}`} />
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
      <Notes data={data} />
    </div>
  )
}

export function SlabPage({ saved, onChange, loadingEngine, active, note, onSave, onSend }: PageProps) {
  const [form, setForm] = useState<Form>(() => ({ ...DEFAULTS, ...saved?.form }))
  const [data, setData] = useState<SlabResponse | null>(null)
  const [errors, setErrors] = useState<Record<string, string>>({})
  const [general, setGeneral] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [runs, setRuns] = useState(0)
  const [view, setView] = useState<'design' | 'learn'>('design')
  const [meta, setMeta] = useState<ReportMeta>(() => ({ ...META_DEFAULTS, ...saved?.meta }))
  useEffect(() => { onChange({ form, meta }) }, [form, meta, onChange])

  useFormHistory(form, setForm, active)
  const set = (k: string, v: string) => setForm((f) => ({ ...f, [k]: v }))
  const cantilever = form.type === 'cantilever'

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

  async function design(form: Form) {
    setBusy(true)
    setErrors({})
    setGeneral(null)
    try {
      setData(await designSlab(toInput(form)))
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

  const fieldProps = { form, set, limits: LIMITS.slab }
  return (
    <main>
      <form className="card form" onSubmit={onSubmit}>
        <SaveRow meta={meta} setMeta={setMeta} onSave={onSave} note={note} />
        <fieldset>
          <legend>Slab</legend>
          <div className="wide">
            <SelectField name="type" label="Type" options={['panel', 'cantilever']}
              render={(o) => (o === 'panel' ? 'Panel supported on its edges' : 'Cantilever (balcony, sunshade)')} {...fieldProps} />
          </div>
          <NumberField name="lx" label={cantilever ? 'Projection' : 'Short span'} unit="m"
            hint={cantilever ? 'From the support face' : 'Centre to centre of supports'} error={errors.lx} {...fieldProps} />
          <NumberField name="ly" label={cantilever ? 'Length along the support' : 'Long span'} unit="m" optional={cantilever} error={errors.ly} {...fieldProps} />
          <NumberField name="D" label="Thickness" unit="mm" error={errors.D} {...fieldProps} />
          <NumberField name="cover" label="Nominal cover" unit="mm" error={errors.cover} {...fieldProps} />
          <NumberField name="supportWidth" label="Support width" unit="mm" optional hint="Wall or beam" error={errors.supportWidth} {...fieldProps} />
        </fieldset>

        {!cantilever && (
          <fieldset>
            <legend>Edges that carry on into the next slab</legend>
            <SelectField name="longEdges" label="Long edges" options={[0, 1, 2]} render={(o) => EDGES[o]} error={errors.longEdges} {...fieldProps} />
            <SelectField name="shortEdges" label="Short edges" options={[0, 1, 2]} render={(o) => EDGES[o]} error={errors.shortEdges} {...fieldProps} />
            {form.longEdges === '0' && form.shortEdges === '0' && (
              <label className="check wide">
                <input type="checkbox" checked={form.cornersFree === 'yes'} onChange={(e) => set('cornersFree', e.target.checked ? 'yes' : '')} />
                <span>Corners can lift <span className="hint">The slab just rests on walls, with nothing built on top</span></span>
              </label>
            )}
          </fieldset>
        )}

        <fieldset>
          <legend>Loads (unfactored)</legend>
          <LoadDiagram d={diagram(form)} />
          <NumberField name="floorFinish" label="Finishes and partitions" unit="kN/m²" hint="Own weight is added for you" error={errors.floorFinish} {...fieldProps} />
          {cantilever && <NumberField name="edgeLoad" label="Wall or railing at the free edge" unit="kN/m" optional hint="A railing is about 1, a brick wall 3 m high about 15" error={errors.edgeLoad} {...fieldProps} />}
          {cantilever && <NumberField name="shake" label="Earthquake, up and down" unit="× its weight" optional hint="Homes: 0.14 in zone II, 0.13 in III, 0.2 in IV, 0.3 in V" error={errors.shake} {...fieldProps} />}
          <NumberField name="liveLoad" label="Live load" unit="kN/m²" hint="Homes 2, balconies and offices 3 or more" error={errors.liveLoad} {...fieldProps} />
        </fieldset>

        <fieldset>
          <legend>Materials and bars</legend>
          <SelectField name="fck" label="Concrete" options={CONCRETE} render={(o) => `M${o}`} error={errors.fck} {...fieldProps} />
          <SelectField name="fy" label="Steel" options={STEEL} render={(o) => `Fe${o}`} error={errors.fy} {...fieldProps} />
          <SelectField name="barDia" label={cantilever ? 'Main bars' : 'Short-span bars'} options={SLAB_BARS} unit="mm" error={errors.barDia} {...fieldProps} />
          <SelectField name="distBarDia" label={cantilever ? 'Distribution bars' : 'Long-span bars'} options={SLAB_BARS} unit="mm" error={errors.distBarDia} {...fieldProps} />
          <div className="wide">
            <SelectField name="exposure" label="Surroundings (exposure)" options={Object.keys(EXPOSURE)} allowBlank="Do not check cover"
              render={(o) => EXPOSURE[o as string]} error={errors.exposure} {...fieldProps} />
          </div>
        </fieldset>

        {general && <div className="form-error">{general}</div>}
        <button type="submit" disabled={busy}>{busy ? (loadingEngine ? 'Loading engine…' : 'Designing…') : 'Design slab'}</button>
      </form>

      <div className="output">
        <ViewSwitch view={view} setView={setView} />
        {data ? (view === 'learn' ? <Learn key={runs} data={data} /> : <Results data={data} meta={meta} setMeta={setMeta} onUse={useSuggestion} onSend={onSend} busy={busy} />) : (
          <div className="card empty">
            <h2>Enter the slab and press Design</h2>
            <p>{view === 'learn'
              ? 'Learn mode then walks through the whole design of your slab, with the reason, formula and code clause for each step.'
              : "You'll get the bars for each part of the slab, every IS 456 check with its clause, a section drawing, a bar bending schedule and a PDF calculation report."}</p>
          </div>
        )}
      </div>
    </main>
  )
}
