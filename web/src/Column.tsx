import { designColumn } from './api'
import type { ColumnInput, ColumnResponse } from './api'
import { BarsCard } from './BarDrawing'
import { columnPageDrawing } from './barDrawing'
import { ColumnDiagram } from './Diagrams'
import { MemberPage } from './MemberPage'
import type { FieldsProps } from './MemberPage'
import { BARS, EXPOSURE, LIMITS, STEEL, fmt, withs } from './shared'
import type { Form, PageProps } from './shared'
import { NumberField, SelectField } from './ui'

const DEFAULTS: Form = {
  shape: 'rect', b: '300', D: '450', height: '3', ends: 'fixed', cover: '40', exposure: 'moderate', fck: '25', fy: '500',
  pDead: '600', pLive: '250', mxDead: '20', mxLive: '10', myDead: '', myLive: '',
  ductile: '', beamStrength: '', beamStrengthX: '', beamStrengthY: '', beamBarDia: '16', eqMode: 'estimate', eqBoth: 'yes', eqOrdinary: '', eqAxial: '', eqMx: '', eqMy: '', eqMxWith: '', eqMyWith: '', eqZone: 'III', eqSoil: 'medium',
  eqImportance: '1', eqStoreys: '3', eqStoreyHeight: '3', eqBays: '3', eqBeamSpan: '4', eqFrameSpacing: '4', eqFloorWeight: '12', eqPosition: 'inner',
}

const GRADES = [20, 25, 30, 35, 40, 45, 50]
const ENDS: Record<string, string> = {
  fixed: 'Held firmly by beams at both ends (0.65)',
  partial: 'Firm at one end, can turn at the other (0.80)',
  pinned: 'Can turn at both ends (1.0)',
  sway: 'Frame that can move sideways (1.2)',
  free: 'Fixed at the base, free at the top (2.0)',
}

/** From a building in zone II, where IS 13920 detailing can be left out but the earthquake cannot. */
const ordinary = (f: Form) => f.eqOrdinary === 'yes' && f.ductile !== 'yes'

function toInput(f: Form): ColumnInput {
  const num = (k: string) => (f[k] === '' ? undefined : Number(f[k]))
  const input: ColumnInput = {
    shape: f.shape as ColumnInput['shape'], D: Number(f.D), height: Number(f.height), ends: f.ends, cover: Number(f.cover), fck: Number(f.fck),
    fy: Number(f.fy), exposure: (f.exposure || undefined) as ColumnInput['exposure'], pDead: Number(f.pDead), pLive: Number(f.pLive),
    mxDead: num('mxDead'), mxLive: num('mxLive'), myDead: num('myDead'), myLive: num('myLive'),
  }
  if (f.shape === 'rect') input.b = Number(f.b)
  if (ordinary(f)) input.earthquake = { both: f.eqBoth === 'yes', ordinary: true, mode: 'given', axial: num('eqAxial'), mx: num('eqMx'), my: num('eqMy'), ...withs(f) }
  if (f.ductile === 'yes') {
    input.ductile = true
    input.beamStrength = num('beamStrength')
    if (f.shape === 'rect' && num('beamStrength') !== undefined) for (const k of ['beamStrengthX', 'beamStrengthY'] as const) input[k] = num(k)
    input.beamBarDia = num('beamBarDia')
    const both = f.eqBoth === 'yes'
    if (f.eqMode === 'given') input.earthquake = { both, mode: 'given', axial: num('eqAxial'), mx: num('eqMx'), my: num('eqMy'), ...withs(f) }
    if (f.eqMode === 'estimate') {
      input.earthquake = {
        both, mode: 'estimate', zone: f.eqZone, soil: f.eqSoil, importance: num('eqImportance'), storeys: num('eqStoreys'), storeyHeight: num('eqStoreyHeight'),
        bays: num('eqBays'), beamSpan: num('eqBeamSpan'), frameSpacing: num('eqFrameSpacing'), floorWeight: num('eqFloorWeight'), position: f.eqPosition,
      }
    }
  }
  return input
}

function Fields({ form, set, errors }: FieldsProps) {
  const p = { form, set, limits: LIMITS.column }
  const round = form.shape === 'circ'
  return (
    <>
      <fieldset>
        <legend>Column</legend>
        <div className="wide">
          <SelectField name="shape" label="Shape" options={['rect', 'circ']} render={(o) => (o === 'rect' ? 'Rectangular or square' : 'Round')} {...p} />
        </div>
        {!round && <NumberField name="b" label="Width" unit="mm" error={errors.b} {...p} />}
        <NumberField name="D" label={round ? 'Diameter' : 'Depth'} unit="mm" error={errors.D} {...p} />
        <NumberField name="height" label="Clear height" unit="m" hint="Floor to the beam above" error={errors.height} {...p} />
        <NumberField name="cover" label="Nominal cover" unit="mm" hint="40 is usual" error={errors.cover} {...p} />
        <div className="wide">
          <SelectField name="ends" label="How the ends are held" options={Object.keys(ENDS)} render={(o) => ENDS[o]} error={errors.ends} {...p} />
        </div>
      </fieldset>
      <fieldset>
        <legend>Loads (unfactored)</legend>
        <ColumnDiagram f={form} />
        <NumberField name="pDead" label="Dead load" unit="kN" hint="From all floors above. Own weight is added" error={errors.pDead} {...p} />
        <NumberField name="pLive" label="Live load" unit="kN" error={errors.pLive} {...p} />
        <NumberField name="mxDead" label={round ? 'Dead load moment' : 'Dead moment, along depth'} unit="kN·m" optional error={errors.mxDead} {...p} />
        <NumberField name="mxLive" label={round ? 'Live load moment' : 'Live moment, along depth'} unit="kN·m" optional error={errors.mxLive} {...p} />
        {!round && <NumberField name="myDead" label="Dead moment, along width" unit="kN·m" optional error={errors.myDead} {...p} />}
        {!round && <NumberField name="myLive" label="Live moment, along width" unit="kN·m" optional error={errors.myLive} {...p} />}
      </fieldset>
      <fieldset>
        <legend>Materials</legend>
        <SelectField name="fck" label="Concrete" options={GRADES} render={(o) => `M${o}`} error={errors.fck} {...p} />
        <SelectField name="fy" label="Steel" options={STEEL} render={(o) => `Fe${o}`} error={errors.fy} {...p} />
        <div className="wide">
          <SelectField name="exposure" label="Surroundings (exposure)" options={Object.keys(EXPOSURE)} allowBlank="Do not check cover for this"
            render={(o) => EXPOSURE[o as string]} error={errors.exposure} {...p} />
        </div>
      </fieldset>
      <fieldset>
        <legend>Earthquake design</legend>
        <label className="check wide">
          <input type="checkbox" checked={form.ductile === 'yes'} onChange={(e) => set('ductile', e.target.checked ? 'yes' : '')} />
          <span>Column is part of an earthquake-resisting frame: apply IS 13920
            <span className="hint">Needed in seismic zones III, IV and V</span></span>
        </label>
        {ordinary(form) && (
          <>
            <NumberField name="eqAxial" label="Push or pull" unit="kN" optional hint="From the frame analysis, zone II" error={errors.eqAxial} {...p} />
            <NumberField name="eqMx" label="End moment, along depth" unit="kN·m" optional error={errors.eqMx} {...p} />
            <NumberField name="eqMy" label="End moment, along width" unit="kN·m" optional error={errors.eqMy} {...p} />
            {form.eqBoth === 'yes' && form.eqMxWith !== '' && <NumberField name="eqMxWith" label="Along depth, while shaking along width" unit="kN·m" optional hint="Empty: 30% is taken" error={errors.eqMxWith} {...p} />}
            {form.eqBoth === 'yes' && form.eqMyWith !== '' && <NumberField name="eqMyWith" label="Along width, while shaking along depth" unit="kN·m" optional hint="Empty: 30% is taken" error={errors.eqMyWith} {...p} />}
          </>
        )}
        {form.ductile === 'yes' && (
          <>
            <SelectField name="beamBarDia" label="Largest beam bar" options={BARS.filter((x) => x >= 12)} unit="mm" error={errors.beamBarDia} {...p} />
            <NumberField name="beamStrength" label="Beam strengths at the joint" unit="kN·m" optional hint="All beams in one line, added" error={errors.beamStrength} {...p} />
            {form.beamStrengthX !== '' && <NumberField name="beamStrengthX" label="Of these, along the depth" unit="kN·m" optional hint="Empty: the number above" error={errors.beamStrengthX} {...p} />}
            {form.beamStrengthY !== '' && <NumberField name="beamStrengthY" label="Of these, along the width" unit="kN·m" optional hint="Empty: the number above" error={errors.beamStrengthY} {...p} />}
            <div className="wide">
              <SelectField name="eqMode" label="Earthquake forces" options={['estimate', 'given', 'none']}
                render={(o) => ({ estimate: 'Estimate from the building', given: 'From my frame analysis', none: 'Leave out' })[o as string] ?? ''} {...p} />
            </div>
            {form.eqMode !== 'none' && (<div className="wide">
              <SelectField name="eqBoth" label="Direction of shaking" options={['yes', '']}
                render={(o) => (o ? 'Both sides at once (100% + 30%)' : 'One side at a time (regular buildings only)')} {...p} />
            </div>)}
            {form.eqMode === 'given' && (
              <>
                <NumberField name="eqAxial" label="Push or pull" unit="kN" optional hint="Before load factors" error={errors.eqAxial} {...p} />
                <NumberField name="eqMx" label="End moment, along depth" unit="kN·m" optional error={errors.eqMx} {...p} />
                <NumberField name="eqMy" label="End moment, along width" unit="kN·m" optional error={errors.eqMy} {...p} />
                {form.eqBoth === 'yes' && form.eqMxWith !== '' && <NumberField name="eqMxWith" label="Along depth, while shaking along width" unit="kN·m" optional hint="Empty: 30% is taken" error={errors.eqMxWith} {...p} />}
                {form.eqBoth === 'yes' && form.eqMyWith !== '' && <NumberField name="eqMyWith" label="Along width, while shaking along depth" unit="kN·m" optional hint="Empty: 30% is taken" error={errors.eqMyWith} {...p} />}
              </>
            )}
            {form.eqMode === 'estimate' && (
              <>
                <SelectField name="eqZone" label="Seismic zone" options={['II', 'III', 'IV', 'V']} {...p} />
                <SelectField name="eqSoil" label="Soil" options={['hard', 'medium', 'soft']}
                  render={(o) => ({ hard: 'Rock or hard', medium: 'Medium', soft: 'Soft' })[o as string] ?? ''} {...p} />
                <div className="wide">
                  <SelectField name="eqImportance" label="Building use" options={['1', '1.2', '1.5']}
                    render={(o) => ({ 1: 'Ordinary (I = 1.0)', 1.2: 'Many people inside (I = 1.2)', 1.5: 'Hospital, school, emergency (I = 1.5)' })[o] ?? ''} {...p} />
                </div>
                <SelectField name="eqPosition" label="Where the column is" options={['inner', 'outer']}
                  render={(o) => (o === 'inner' ? 'Inside the building' : 'At the outer edge')} {...p} />
                <NumberField name="eqStoreys" label="Storeys" unit="" error={errors.eqStoreys} {...p} />
                <NumberField name="eqStoreyHeight" label="Storey height" unit="m" error={errors.eqStoreyHeight} {...p} />
                <NumberField name="eqBays" label="Spans in the frame" unit="" hint="Beams in one line" error={errors.eqBays} {...p} />
                <NumberField name="eqBeamSpan" label="Gap between columns" unit="m" error={errors.eqBeamSpan} {...p} />
                <NumberField name="eqFrameSpacing" label="Gap between frames" unit="m" error={errors.eqFrameSpacing} {...p} />
                <NumberField name="eqFloorWeight" label="Floor weight" unit="kN/m²" hint="With walls and frame, 10 to 15 is usual" error={errors.eqFloorWeight} {...p} />
              </>
            )}
          </>
        )}
      </fieldset>
    </>
  )
}

function Summary({ data }: { data: ColumnResponse }) {
  const r = data.result
  const i = data.input
  const g = r.governing
  if (!r.bars || !r.ties || !g) return null
  const eq = r.earthquake
  return (
    <section className="card">
      <h2>Design summary</h2>
      <dl className="summary">
        <div><dt>Size</dt><dd>{i.shape === 'circ' ? `${fmt(i.D, 0)} mm round` : `${fmt(i.b, 0)} × ${fmt(i.D, 0)} mm`}</dd></div>
        <div><dt>Main bars</dt><dd>{r.bars.notation} ({fmt(r.bars.pt, 2)}%)</dd></div>
        <div><dt>Ties</dt><dd>{r.ties.notation}</dd></div>
        {r.ties.confining && <div><dt>Ties at the ends</dt><dd>{r.ties.confining.notation}, over {fmt(r.ties.confining.length, 0)} mm</dd></div>}
        <div><dt>Strength used</dt><dd>{fmt(100 * (r.use ?? 0), 0)}%</dd></div>
        <div><dt>Type</dt><dd>{r.slenderness.slender ? 'Slender column' : 'Short column'}</dd></div>
        <div><dt>Worst case</dt><dd>{g.name}</dd></div>
        <div><dt>Design load / moments</dt><dd>{fmt(g.pu, 0)} kN / {fmt(g.mux)}{i.shape === 'circ' ? '' : ` and ${fmt(g.muy)}`} kN·m</dd></div>
      </dl>
      {eq && (
        <p className="row-note">
          Earthquake: ±{fmt(eq.mx)} kN·m at each end{eq.axial > 0 && ` and ±${fmt(eq.axial, 0)} kN`}
          {eq.source === 'estimate' ? `, estimated for zone ${eq.zone}. Confirm it with a frame analysis.` : ', from your frame analysis.'}
        </p>
      )}
    </section>
  )
}

export function ColumnPage(page: PageProps) {
  return (
    <MemberPage<ColumnResponse> {...page} member="column" name="column" mark="C1" code="IS 456 and IS 13920" defaults={DEFAULTS}
      design={(f) => designColumn(toInput(f))} fields={(p) => <Fields {...p} />} summary={(data) => <><Summary data={data} /><BarsCard drawing={columnPageDrawing(data)} /></>}
      promise="The app picks economical bars that work. You'll get the bars and ties, every check with its clause, a drawing with the strength curve, a bar bending schedule and a PDF calculation report." />
  )
}
