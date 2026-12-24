import { designFooting } from './api'
import type { FootingInput, FootingResponse } from './api'
import { FootingDiagram } from './Diagrams'
import { MemberPage } from './MemberPage'
import type { FieldsProps } from './MemberPage'
import { BARS, EXPOSURE, LIMITS, STEEL, fmt, withs } from './shared'
import type { Form, PageProps } from './shared'
import { NumberField, SelectField } from './ui'

const DEFAULTS: Form = {
  colShape: 'rect', colB: '300', colD: '450', colFck: '25', colBarDia: '16', colBars: '8', pDead: '600', pLive: '250', mxDead: '', mxLive: '',
  myDead: '', myLive: '', sbc: '200', depth: '1.5', L: '', B: '', D: '', offL: '', offB: '', fck: '25', fy: '500', cover: '50', exposure: 'moderate',
  quake: '', eqBoth: 'yes', eqAxial: '', eqMx: '', eqMy: '', eqMxWith: '', eqMyWith: '',
}

const GRADES = [20, 25, 30, 35, 40]

function toInput(f: Form): FootingInput {
  const num = (k: string) => (f[k] === '' ? undefined : Number(f[k]))
  const round = f.colShape === 'circ'
  return {
    colShape: f.colShape as FootingInput['colShape'], ...(round ? {} : { colB: Number(f.colB) }), colD: Number(f.colD), colFck: Number(f.colFck),
    colBarDia: Number(f.colBarDia), colBars: Number(f.colBars), pDead: Number(f.pDead), pLive: Number(f.pLive), mxDead: num('mxDead'),
    mxLive: num('mxLive'), myDead: num('myDead'), myLive: num('myLive'), sbc: Number(f.sbc), depth: Number(f.depth), L: num('L'), B: num('B'), D: num('D'), offL: num('offL'), offB: num('offB'),
    fck: Number(f.fck), fy: Number(f.fy), cover: Number(f.cover), exposure: (f.exposure || undefined) as FootingInput['exposure'],
    ...(f.quake === 'yes' ? { earthquake: { axial: Number(f.eqAxial), mx: Number(f.eqMx), my: Number(f.eqMy), ...withs(f), both: f.eqBoth === 'yes' } } : {}),
  }
}

function Fields({ form, set, errors }: FieldsProps) {
  const p = { form, set, limits: LIMITS.footing }
  const round = form.colShape === 'circ'
  return (
    <>
      <fieldset>
        <legend>Column on the footing</legend>
        <div className="wide">
          <SelectField name="colShape" label="Shape" options={['rect', 'circ']} render={(o) => (o === 'rect' ? 'Rectangular or square' : 'Round')} {...p} />
        </div>
        {!round && <NumberField name="colB" label="Column width" unit="mm" error={errors.colB} {...p} />}
        <NumberField name="colD" label={round ? 'Column diameter' : 'Column depth'} unit="mm" error={errors.colD} {...p} />
        <SelectField name="colFck" label="Column concrete" options={[...GRADES, 45, 50]} render={(o) => `M${o}`} error={errors.colFck} {...p} />
        <NumberField name="colBars" label="Number of column bars" unit="" error={errors.colBars} {...p} />
        <SelectField name="colBarDia" label="Column bar size" options={BARS.filter((x) => x >= 12)} unit="mm" error={errors.colBarDia} {...p} />
      </fieldset>
      <fieldset>
        <legend>Loads from the column (unfactored)</legend>
        <FootingDiagram f={form} />
        <NumberField name="pDead" label="Dead load" unit="kN" hint="With the column's own weight" error={errors.pDead} {...p} />
        <NumberField name="pLive" label="Live load" unit="kN" error={errors.pLive} {...p} />
        <NumberField name="mxDead" label={round ? 'Dead load moment' : 'Dead moment, along depth'} unit="kN·m" optional error={errors.mxDead} {...p} />
        <NumberField name="mxLive" label={round ? 'Live load moment' : 'Live moment, along depth'} unit="kN·m" optional error={errors.mxLive} {...p} />
        {!round && <NumberField name="myDead" label="Dead moment, along width" unit="kN·m" optional error={errors.myDead} {...p} />}
        {!round && <NumberField name="myLive" label="Live moment, along width" unit="kN·m" optional error={errors.myLive} {...p} />}
        <label className="check wide">
          <input type="checkbox" checked={form.quake === 'yes'} onChange={(e) => set('quake', e.target.checked ? 'yes' : '')} />
          <span>Add earthquake forces <span className="hint">From the Column page or a frame analysis, before load factors</span></span>
        </label>
        {form.quake === 'yes' && (
          <>
            <NumberField name="eqAxial" label="Push or pull" unit="kN" optional error={errors.eqAxial} {...p} />
            <NumberField name="eqMx" label="Moment, along depth" unit="kN·m" optional error={errors.eqMx} {...p} />
            <NumberField name="eqMy" label="Moment, along width" unit="kN·m" optional error={errors.eqMy} {...p} />
            {form.eqBoth === 'yes' && form.eqMxWith !== '' && <NumberField name="eqMxWith" label="Along depth, while shaking along width" unit="kN·m" optional hint="Empty: 30% is taken" error={errors.eqMxWith} {...p} />}
            {form.eqBoth === 'yes' && form.eqMyWith !== '' && <NumberField name="eqMyWith" label="Along width, while shaking along depth" unit="kN·m" optional hint="Empty: 30% is taken" error={errors.eqMyWith} {...p} />}
            <div className="wide">
              <SelectField name="eqBoth" label="Direction of shaking" options={['yes', '']}
                render={(o) => (o ? 'Both sides at once (100% + 30%)' : 'One side at a time (regular buildings only)')} {...p} />
            </div>
          </>
        )}
      </fieldset>
      <fieldset>
        <legend>Soil</legend>
        <NumberField name="sbc" label="Safe bearing capacity" unit="kN/m²" hint="From the soil report" error={errors.sbc} {...p} />
        <NumberField name="depth" label="Depth below ground" unit="m" hint="To the underside" error={errors.depth} {...p} />
      </fieldset>
      <fieldset>
        <legend>Size (leave empty and the app chooses)</legend>
        <NumberField name="L" label="Length" unit="mm" optional hint="Along the column depth" error={errors.L} {...p} />
        <NumberField name="B" label="Width" unit="mm" optional error={errors.B} {...p} />
        <NumberField name="D" label="Thickness" unit="mm" optional error={errors.D} {...p} />
        <NumberField name="offL" label="Column off the middle, along the length" unit="mm" optional hint="Then give the moments about the middle" error={errors.offL} {...p} />
        <NumberField name="offB" label="Column off the middle, along the width" unit="mm" optional error={errors.offB} {...p} />
      </fieldset>
      <fieldset>
        <legend>Materials</legend>
        <SelectField name="fck" label="Concrete" options={GRADES} render={(o) => `M${o}`} error={errors.fck} {...p} />
        <SelectField name="fy" label="Steel" options={STEEL} render={(o) => `Fe${o}`} error={errors.fy} {...p} />
        <NumberField name="cover" label="Nominal cover" unit="mm" hint="50 or more" error={errors.cover} {...p} />
        <div className="wide">
          <SelectField name="exposure" label="Surroundings (exposure)" options={Object.keys(EXPOSURE)} allowBlank="Do not check cover for this"
            render={(o) => EXPOSURE[o as string]} error={errors.exposure} {...p} />
        </div>
      </fieldset>
    </>
  )
}

function Summary({ data }: { data: FootingResponse }) {
  const r = data.result
  return (
    <section className="card">
      <h2>Design summary</h2>
      <dl className="summary">
        <div><dt>Size (length × width)</dt><dd>{fmt(r.L, 0)} × {fmt(r.B, 0)} mm</dd></div>
        <div><dt>Thickness</dt><dd>{fmt(r.D, 0)} mm</dd></div>
        <div><dt>Bars along the length</dt><dd>{r.alongL.notation}</dd></div>
        <div><dt>Bars along the width</dt><dd>{r.alongB.notation}</dd></div>
        <div><dt>Highest soil pressure</dt><dd>{fmt(r.soil.high, 0)} of {fmt(data.input.sbc, 0)} kN/m²</dd></div>
        <div><dt>Extra dowels at the column</dt><dd>{r.transfer.extra ? `${r.transfer.extra}-${data.input.colBarDia}Ø` : 'None needed'}</dd></div>
      </dl>
    </section>
  )
}

export function FootingPage(page: PageProps) {
  return (
    <MemberPage<FootingResponse> {...page} member="footing" name="footing" mark="F1" code="IS 456" defaults={DEFAULTS}
      design={(f) => designFooting(toInput(f))} fields={(p) => <Fields {...p} />} summary={(data) => <Summary data={data} />}
      promise="The app picks the cheapest size that works for the soil and the column. You'll get the size, thickness and bars, every IS 456 check with its clause, a drawing, a bar bending schedule and a PDF calculation report." />
  )
}
