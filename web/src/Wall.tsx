import { designWall } from './api'
import type { WallInput, WallResponse } from './api'
import { WallDiagram } from './Diagrams'
import { MemberPage } from './MemberPage'
import type { FieldsProps } from './MemberPage'
import { CompareWalls, GroundChecks } from './WallKinds'
import { EXPOSURE, LIMITS, STEEL, fmt } from './shared'
import type { Form, PageProps } from './shared'
import { NumberField, SelectField } from './ui'

const DEFAULTS: Form = {
  kind: '', slope: '', strip: '', stripFrom: '', stripWidth: '',
  height: '3', depth: '1', earth: 'sand', gamma: '18', phi: '30', mu: '0.5', sbc: '200', surcharge: '5', water: '', drain: '', zone: '', length: '',
  stem: '', base: '', B: '', toe: '', key: '', fck: '25', fy: '500', cover: '50', exposure: 'moderate',
}

const KINDS: Record<string, string> = { gravity: 'Gravity: heavy, no bars', counterfort: 'Counterfort: thin slabs with ribs' }

/** Usual values for the earth behind, until there is a soil report. */
const EARTH: Record<string, { label: string; gamma: string; phi: string; mu: string }> = {
  gravel: { label: 'Gravel or coarse sand', gamma: '19', phi: '34', mu: '0.55' },
  sand: { label: 'Ordinary sand', gamma: '18', phi: '30', mu: '0.5' },
  silty: { label: 'Silty or fine sand', gamma: '18', phi: '27', mu: '0.4' },
  own: { label: 'From my soil report', gamma: '', phi: '', mu: '' },
}

function toInput(f: Form): WallInput {
  const num = (k: string) => (f[k] === '' ? undefined : Number(f[k]))
  return {
    height: Number(f.height), depth: Number(f.depth), gamma: Number(f.gamma), phi: Number(f.phi), mu: Number(f.mu), sbc: Number(f.sbc),
    surcharge: num('surcharge'), water: num('water'), drain: f.water && f.drain === 'yes' ? 'yes' : undefined, earth: f.earth, zone: f.zone || undefined, slope: num('slope'),
    kind: (f.kind || undefined) as WallInput['kind'], ...(f.strip && Number(f.strip) ? { strip: num('strip'), stripFrom: num('stripFrom'), stripWidth: num('stripWidth') } : {}), length: num('length'),
    ...(f.kind ? {} : { stem: num('stem'), base: num('base'), B: num('B'), toe: num('toe'), key: num('key') }),
    fck: Number(f.fck), fy: Number(f.fy), cover: Number(f.cover), exposure: (f.exposure || undefined) as WallInput['exposure'],
  }
}

function Fields({ form, set, errors }: FieldsProps) {
  const p = { form, set, limits: LIMITS.wall }
  function pick(_: string, v: string) {
    set('earth', v)
    const e = EARTH[v]
    if (e?.gamma) for (const k of ['gamma', 'phi', 'mu'] as const) set(k, e[k])
  }
  const own = (k: string, v: string) => { set(k, v); set('earth', 'own') }
  return (
    <>
      <fieldset>
        <legend>The wall</legend>
        <WallDiagram f={form} />
        <div className="wide">
          <SelectField name="kind" label="Kind of wall" options={['gravity', 'counterfort']} render={(o) => KINDS[o as string]} allowBlank="Cantilever: a slab on a wide base" error={errors.kind} {...p} />
        </div>
        <NumberField name="height" label="Height of earth to hold" unit="m" hint="From the ground in front to the ground behind" error={errors.height} {...p} />
        <NumberField name="depth" label="Depth of the base" unit="m" hint="From the ground in front to the underside" error={errors.depth} {...p} />
        <NumberField name="length" label="Length of the wall" unit="m" optional hint="For the full bar list" error={errors.length} {...p} />
      </fieldset>
      <fieldset>
        <legend>Ground</legend>
        <div className="wide">
          <SelectField name="earth" label="Earth behind the wall" options={Object.keys(EARTH)} render={(o) => EARTH[o as string].label} form={form} set={pick} />
        </div>
        <NumberField name="gamma" label="Weight of the earth" unit="kN/m³" error={errors.gamma} {...p} set={own} />
        <NumberField name="phi" label="Friction angle of the earth" unit="°" error={errors.phi} {...p} set={own} />
        <NumberField name="mu" label="Friction under the base" unit="" error={errors.mu} {...p} set={own} />
        <NumberField name="sbc" label="Safe bearing capacity" unit="kN/m²" hint="From the soil report" error={errors.sbc} {...p} />
      </fieldset>
      <fieldset>
        <legend>What pushes on it</legend>
        <NumberField name="surcharge" label="Load on the ground behind" unit="kN/m²" optional hint="5 for people, 10 or more for vehicles" error={errors.surcharge} {...p} />
        <NumberField name="slope" label="Slope of the ground behind" unit="°" optional hint="Empty if it is level" error={errors.slope} {...p} />
        <NumberField name="strip" label="Road or footing behind" unit="kN/m²" optional hint="A strip of load along the wall" error={errors.strip} {...p} />
        {Number(form.strip) > 0 && (
          <>
            <NumberField name="stripFrom" label="From the wall to it" unit="m" optional hint="0 if it starts at the wall" error={errors.stripFrom} {...p} />
            <NumberField name="stripWidth" label="How wide it is" unit="m" error={errors.stripWidth} {...p} />
          </>
        )}
        <NumberField name="water" label="Water behind the wall" unit="m" optional hint="Height above the underside. Empty if none can collect" error={errors.water} {...p} />
        {form.water && (
          <SelectField name="drain" label="Drains behind the wall" options={['yes']} render={() => 'Gravel, cloth and weep holes'} allowBlank="None" error={errors.drain} {...p} />
        )}
        <div className="wide">
          <SelectField name="zone" label="Earthquake zone" options={['II', 'III', 'IV', 'V']} render={(o) => `Zone ${o}`} allowBlank="Leave earthquakes out" error={errors.zone} {...p} />
        </div>
      </fieldset>
      {!form.kind && (
        <fieldset>
          <legend>Size (leave empty and the app chooses)</legend>
          <NumberField name="stem" label="Wall thickness at the foot" unit="mm" optional error={errors.stem} {...p} />
          <NumberField name="base" label="Base thickness" unit="mm" optional error={errors.base} {...p} />
          <NumberField name="B" label="Base width" unit="mm" optional error={errors.B} {...p} />
          <NumberField name="toe" label="Base in front of the wall" unit="mm" optional error={errors.toe} {...p} />
          <NumberField name="key" label="Key under the wall" unit="mm" optional hint="0 for none" error={errors.key} {...p} />
        </fieldset>
      )}
      <fieldset>
        <legend>Materials</legend>
        <SelectField name="fck" label="Concrete" options={[20, 25, 30, 35, 40]} render={(o) => `M${o}`} error={errors.fck} {...p} />
        {form.kind !== 'gravity' && <SelectField name="fy" label="Steel" options={STEEL} render={(o) => `Fe${o}`} error={errors.fy} {...p} />}
        {form.kind !== 'gravity' && <NumberField name="cover" label="Nominal cover" unit="mm" hint="50 or more against earth" error={errors.cover} {...p} />}
        <div className="wide">
          <SelectField name="exposure" label="Surroundings (exposure)" options={Object.keys(EXPOSURE)} allowBlank="Do not check cover for this"
            render={(o) => EXPOSURE[o as string]} error={errors.exposure} {...p} />
        </div>
      </fieldset>
    </>
  )
}

/** The rows that a kind of wall has of its own. */
function sizesOf(r: WallResponse['result']): [string, string][] {
  if (r.kind === 'gravity') return [['At the top / at the bottom', `${fmt(r.top, 0)} / ${fmt(r.B, 0)} mm`], ['Leans back on the front by', `${fmt(Number(r.front), 0)} mm`], ['Grows towards the earth by', `${fmt(r.back ?? 0, 0)} mm`], ['Bars', 'None: plain concrete']]
  return [['Upright slab', `${fmt(r.stem, 0)} mm thick`], ['Ribs', `${fmt(r.rib ?? 0, 0)} mm thick, every ${fmt((r.span ?? 0) / 1000, 1)} m`], ['Base (width × thickness)', `${fmt(r.B, 0)} × ${fmt(r.base, 0)} mm`],
    ['In front / behind the wall', `${fmt(r.toe, 0)} / ${fmt(r.heel, 0)} mm`], ['Key under the wall', r.key ? `${fmt(r.key, 0)} mm deep` : 'None needed'], ['Rib bars, sloping back', r.ribBars?.notation ?? 'Do not fit'],
    ['Along the wall, both faces', r.stemBars.notation], ['Along the heel, top and bottom', r.heelBars.notation], ['Toe bars, bottom', r.toeBars.notation]]
}

function Summary({ data }: { data: WallResponse }) {
  const r = data.result
  const { overturning: tip, sliding: slide } = r.checks
  return (
    <section className="card">
      <h2>Design summary</h2>
      <dl className="summary">
        {r.kind ? sizesOf(r).map(([a, b]) => <div key={a}><dt>{a}</dt><dd>{b}</dd></div>) : <>
        <div><dt>Wall thickness</dt><dd>{r.top === r.stem ? `${fmt(r.stem, 0)} mm` : `${fmt(r.stem, 0)} mm at the foot, ${fmt(r.top, 0)} at the top`}</dd></div>
        <div><dt>Base (width × thickness)</dt><dd>{fmt(r.B, 0)} × {fmt(r.base, 0)} mm</dd></div>
        <div><dt>In front / behind the wall</dt><dd>{fmt(r.toe, 0)} / {fmt(r.heel, 0)} mm</dd></div>
        <div><dt>Key under the wall</dt><dd>{r.key ? `${fmt(r.key, 0)} mm deep` : 'None needed'}</dd></div>
        <div><dt>Main bars, earth side</dt><dd>{r.stemBars.notation}{r.stemBars.stop ? `, every second one stops ${fmt(r.stemBars.stop, 0)} mm up` : ''}</dd></div>
        <div><dt>Toe bars, bottom</dt><dd>{r.toeBars.notation}</dd></div>
        <div><dt>Heel bars, top</dt><dd>{r.heelBars.notation}</dd></div>
        </>}
        <div><dt>Safety against tipping</dt><dd>{fmt(tip.provided, 2)} times (at least {fmt(tip.required, 2)})</dd></div>
        <div><dt>Safety against sliding</dt><dd>{fmt(slide.provided, 2)} times (at least {fmt(slide.required, 2)})</dd></div>
        <div><dt>Highest soil pressure</dt><dd>{fmt(r.pressure.high, 0)} of {fmt(data.input.sbc, 0)} kN/m²</dd></div>
        {data.input.drain === 'yes' && <div><dt>Water left by the drains</dt><dd>{fmt(r.water, 2)} m of {fmt(data.input.water ?? 0, 2)} m, and the wall holds it</dd></div>}
        <div><dt>For every metre of wall</dt><dd>{fmt(r.concrete, 2)} m³ concrete, {r.steel ? `about ${fmt(r.steel, 0)} kg steel` : 'no steel'}</dd></div>
      </dl>
    </section>
  )
}

export function WallPage(page: PageProps) {
  return (
    <MemberPage<WallResponse> {...page} member="wall" name="retaining wall" mark="W1" code="IS 456" defaults={DEFAULTS}
      design={(f) => designWall(toInput(f))} fields={(p) => <Fields {...p} />} summary={(data) => <Summary data={data} />}
      more={(data, use) => <><GroundChecks rows={data.ground} /><CompareWalls key={JSON.stringify({ ...data.input, kind: 0 })} input={data.input} onUse={(kind) => use({ kind: kind === 'cantilever' ? '' : kind })} /></>}
      promise="The app picks the cheapest wall that cannot tip over, slide or press too hard on the ground. You'll get the sizes, bars and drainage, every check with its clause, a drawing, a bar bending schedule and a PDF calculation report." />
  )
}
