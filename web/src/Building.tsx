import { Suspense, lazy, useEffect, useMemo, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { buildingLoads, describeBuilding } from './api'
import type { BuildingInput, BuildingLoads, Changes, Member, ReportMeta } from './api'
import { MAX_BAYS, gridOf, gridText } from './grid'
import type { Grid, Pick } from './grid'
import { Plan } from './Plan'
import { SaveRow } from './Project'
import { LIMITS, fmt, readErrors } from './shared'
import type { Form, PageProps } from './shared'
import { NumberField, SelectField } from './ui'

const Scene = lazy(() => import('./Scene'))

const DEFAULTS: Form = {
  text: '', xs: '4,3.5,4', ys: '4,4.5', off: '', floors: '2', storeyHeight: '3', use: 'home', walls: 'brick', zone: 'III', soil: 'medium', sbc: '200',
}

const USES: Record<string, string> = { home: 'Home', office: 'Office', shop: 'Shop', school: 'School', hospital: 'Hospital wards' }
const WALLS: Record<string, string> = { brick: 'Brick (230 outside, 115 inside)', block: 'Light blocks (200 outside, 100 inside)', none: 'No walls' }
const SOIL: Record<string, string> = { hard: 'Rock or hard', medium: 'Medium', soft: 'Soft' }

function toInput(f: Form): BuildingInput {
  const n = (k: string) => Number(f[k])
  return { ...gridOf(f), floors: n('floors'), storeyHeight: n('storeyHeight'), sbc: n('sbc'), use: f.use, walls: f.walls, zone: f.zone, soil: f.soil }
}

const text = (c: Changes): Form => Object.fromEntries(Object.entries(c).map(([k, v]) => [k, String(v)]))

/** Gaps between the column lines as boxes, for exact numbers. */
function Gaps({ label, gaps, onChange }: { label: string; gaps: number[]; onChange: (g: number[]) => void }) {
  const [low, high] = LIMITS.building.gap as number[]
  return (
    <div className="wide">
      <span className="field-label">{label}</span>
      <div className="gaps">
        {gaps.map((g, i) => (
          <input key={i} type="number" inputMode="decimal" step={0.1} min={low} max={high} defaultValue={g} aria-label={`${label} ${i + 1}`}
            ref={(el) => { if (el && el !== document.activeElement) el.value = String(g) }}
            onChange={(e) => { const v = Number(e.target.value); if (v >= low && v <= high) onChange(gaps.map((x, k) => (k === i ? v : x))) }} />
        ))}
        <button type="button" className="secondary" disabled={gaps.length >= MAX_BAYS} aria-label={`Add one: ${label}`} onClick={() => onChange([...gaps, gaps[gaps.length - 1]])}>+</button>
        <button type="button" className="secondary" disabled={gaps.length <= 1} aria-label={`Remove last: ${label}`} onClick={() => onChange(gaps.slice(0, -1))}>−</button>
      </div>
    </div>
  )
}

function Row({ name, dead, live, unit }: { name: string; dead: number; live: number; unit: string }) {
  return (
    <tr>
      <td>{name}</td>
      <td className="num">{fmt(dead)}</td>
      <td className="num">{fmt(live)}</td>
      <td className="num">{fmt(dead + live)} <span className="unit">{unit}</span></td>
    </tr>
  )
}

/** The loads on the chosen part, and the way to its design page. */
function Part({ loads, picked, open }: { loads: BuildingLoads; picked: Pick | null; open: (to: Member, send: Changes, name: string) => void }) {
  const slab = picked?.kind === 'slab' ? loads.slabs.find((s) => s.id === picked.id) : undefined
  const beam = picked?.kind === 'beam' ? loads.beams.find((b) => b.id === picked.id) : undefined
  const column = picked?.kind === 'column' ? loads.columns.find((c) => c.id === picked.id) : undefined
  if (!slab && !beam && !column) {
    return (
      <section className="card empty part">
        <h2>Tap any part</h2>
        <p>Tap a slab, beam or column on the plan or in 3D to see its load and design it.</p>
      </section>
    )
  }
  const head = <thead><tr><th /><th className="num">Dead</th><th className="num">Live</th><th className="num">Together</th></tr></thead>
  const area = slab ?? beam
  return (
    <section className="card part">
      <h2>{slab ? `Slab ${slab.id}` : beam ? `Beam ${beam.id}` : `Column ${column!.id}`}</h2>
      <p className="row-note">
        {slab && `${fmt(slab.lx, 2)} × ${fmt(slab.ly, 2)} m, ${loads.sizes.slab} mm thick`}
        {beam && `${fmt(beam.span, 2)} m long, ${loads.sizes.beamB} × ${loads.sizes.beamD} mm`}
        {column && `About ${column.size} × ${column.size} mm, on a footing of about ${fmt(column.footing.side / 1000, 2)} m square`}
      </p>
      <div className="table-wrap">
        <table>
          {head}
          <tbody>
            {area?.floor && <Row name={beam ? 'Whole beam, each floor' : 'Each floor'} {...area.floor} unit={slab ? 'kN/m²' : 'kN'} />}
            {area && <Row name={beam ? 'Whole beam, roof' : 'Roof'} {...area.roof} unit={slab ? 'kN/m²' : 'kN'} />}
            {column && [...column.storeys].reverse().map((s) => <Row key={s.level} name={s.level === 1 ? 'Ground floor column' : `Column on floor ${s.level - 1}`} {...s} unit="kN" />)}
            {column && <Row name="Footing" {...column.footing} unit="kN" />}
          </tbody>
        </table>
      </div>
      <div className="export-buttons">
        {slab && <button type="button" onClick={() => open('slab', slab.send, `slab ${slab.id}`)}>Design this slab</button>}
        {beam && <button type="button" onClick={() => open('beam', beam.send, `beam ${beam.id}`)}>Design this beam</button>}
        {column && <button type="button" onClick={() => open('column', column.send, `column ${column.id}`)}>Design this column</button>}
        {column && <button type="button" className="secondary" onClick={() => open('footing', column.footing.send, `column ${column.id}`)}>Design its footing</button>}
      </div>
      {column && <p className="row-note">Earthquake forces reach the footing only from the column page: design the column, then press Fill in the footing page.</p>}
      {beam?.send.supportType === 'simply_supported' && (
        <p className="row-note">This line has fewer than three similar spans, which the tables in IS 456 do not cover. The beam opens as simply supported, so it still needs top bars at its ends and an earthquake check.</p>
      )}
    </section>
  )
}

export function BuildingPage({ saved, onChange, note, onSave, onSend }: PageProps) {
  const [form, setForm] = useState<Form>(() => ({ ...DEFAULTS, ...saved?.form }))
  const [meta, setMeta] = useState<ReportMeta>(() => ({ member: 'House 1', ...saved?.meta }))
  const [loads, setLoads] = useState<BuildingLoads | null>(null)
  const [errors, setErrors] = useState<Record<string, string>>({})
  const [general, setGeneral] = useState<string | null>(null)
  const [picked, setPicked] = useState<Pick | null>(null)
  const [rooms, setRooms] = useState(false)
  const [walls, setWalls] = useState(true)
  const [heard, setHeard] = useState<string | null>(null)
  const turn = useRef(0)
  useEffect(() => { onChange({ form, meta }) }, [form, meta, onChange])

  const { text: words, ...shape } = form
  const key = JSON.stringify(shape)
  const grid = useMemo(() => gridOf(JSON.parse(key)), [key])
  // Every change is worked out again; only the newest answer is shown.
  useEffect(() => {
    const mine = ++turn.current
    const wait = setTimeout(() => {
      buildingLoads(toInput(JSON.parse(key))).then(
        (r) => { if (mine === turn.current) { setLoads(r); setErrors({}); setGeneral(null) } },
        (err) => {
          if (mine !== turn.current) return
          const { fields, general } = readErrors(err, DEFAULTS)
          setErrors(fields)
          setGeneral(general)
        })
    }, 40)
    return () => clearTimeout(wait)
  }, [key])

  const set = (k: string, v: string) => setForm((f) => ({ ...f, [k]: v }))
  const setGrid = (g: Grid) => setForm((f) => ({ ...f, ...gridText(gridOf(gridText(g))) }))

  async function describe(e: FormEvent) {
    e.preventDefault()
    try {
      const { changes, understood } = await describeBuilding(words)
      const { xs, ys, off, ...rest } = changes
      setForm((f) => ({ ...f, ...text(rest as Changes), ...(xs && ys ? gridText({ xs, ys, off: off ?? [] }) : {}) }))
      if (xs) setPicked(null)
      setHeard(understood.length ? `Understood: ${understood.join(', ')}. Everything else stays as it was.`
        : 'Nothing in that was clear. Give the number of floors and the size, such as “2 floor house, 10 by 8 m”.')
    } catch {
      setHeard('The engine is not ready yet. Try again in a few seconds.')
    }
  }

  function open(to: Member, send: Changes, name: string) {
    onSend(to, (f) => ({ ...f, ...text(send) }), `Loads filled in from ${meta.member || 'the building'}: ${name}. Check the other boxes, then press Design.`, true)
  }

  const p = { form, set, limits: LIMITS.building }
  const floors = Math.min(Math.max(Math.round(Number(form.floors)) || 1, 1), 10)
  const height = Math.min(Math.max(Number(form.storeyHeight) || 3, 2.4), 6)
  const t = loads?.total
  const eq = loads?.earthquake
  return (
    <>
      <form className="card describe" onSubmit={describe}>
        <label htmlFor="describe">Describe your building</label>
        <div className="describe-row">
          <input id="describe" name="text" value={words} maxLength={300} placeholder="3 floor house, 12 by 9 m, in Pune" onChange={(e) => set('text', e.target.value)} />
          <button type="submit" disabled={!words.trim()}>Draw it</button>
        </div>
        {heard && <p className="row-note" role="status">{heard}</p>}
      </form>
      <main className="building">
        <div className="output">
          <section className="card plan-card">
            <div className="project-head">
              <h2>Floor plan</h2>
              <div className="view-switch small" role="group" aria-label="What a tap does">
                <button type="button" aria-pressed={!rooms} onClick={() => setRooms(false)}>See loads</button>
                <button type="button" aria-pressed={rooms} onClick={() => setRooms(true)}>Add or remove rooms</button>
              </div>
            </div>
            <Plan grid={grid} loads={loads} picked={picked} onPick={setPicked} onGrid={setGrid} rooms={rooms} />
            <p className="row-note">Drag a lettered or numbered circle to move that line of columns. The plan is the same on every floor.</p>
          </section>
          <div className="card form">
            <SaveRow meta={meta} setMeta={setMeta} onSave={onSave} note={note} />
            <fieldset>
              <legend>Building</legend>
              <Gaps label="Gaps across, m" gaps={grid.xs} onChange={(xs) => setGrid({ ...grid, xs })} />
              <Gaps label="Gaps down, m" gaps={grid.ys} onChange={(ys) => setGrid({ ...grid, ys })} />
              <NumberField name="floors" label="Floors" unit="" hint="With the ground floor" error={errors.floors} {...p} />
              <NumberField name="storeyHeight" label="Floor to floor" unit="m" error={errors.storeyHeight} {...p} />
              <SelectField name="use" label="Used as" options={Object.keys(USES)} render={(o) => USES[o]} {...p} />
              <SelectField name="walls" label="Walls" options={Object.keys(WALLS)} render={(o) => WALLS[o]} {...p} />
            </fieldset>
            <fieldset>
              <legend>Ground</legend>
              <SelectField name="zone" label="Earthquake zone" options={['II', 'III', 'IV', 'V']} {...p} />
              <SelectField name="soil" label="Soil" options={Object.keys(SOIL)} render={(o) => SOIL[o]} {...p} />
              <div className="wide"><NumberField name="sbc" label="Safe bearing capacity" unit="kN/m²" hint="From the soil report" error={errors.sbc} {...p} /></div>
            </fieldset>
            {general && <div className="form-error">{general}</div>}
          </div>
        </div>
        <div className="output">
          <section className="card view-card">
            <div className="project-head">
              <h2>3D view</h2>
              <label className="check"><input type="checkbox" checked={walls} onChange={(e) => setWalls(e.target.checked)} /><span>Walls</span></label>
            </div>
            {loads ? (
              <Suspense fallback={<div className="scene" />}>
                <Scene grid={grid} storeyHeight={height} floors={floors} loads={loads} picked={picked} onPick={setPicked} walls={walls} />
              </Suspense>
            ) : <div className="scene waiting">Getting ready…</div>}
            <p className="row-note">Drag sideways to turn, pinch or scroll to zoom. Columns go from green to red as their load grows.</p>
          </section>
          {loads && <Part loads={loads} picked={picked} open={open} />}
          {loads && t && eq && (
            <section className="card whole">
              <h2>Whole building</h2>
              <dl className="summary">
                <div><dt>Weight on the ground, with live load</dt><dd>{fmt(t.dead + t.live, 0)} kN ({fmt((t.dead + t.live) / 9.81, 0)} tonnes)</dd></div>
                <div><dt>Built-up area</dt><dd>{fmt(t.area, 0)} m² ({fmt(t.area * 10.764, 0)} sq ft)</dd></div>
                <div><dt>Weight per m² of floor</dt><dd>{fmt(t.perArea)} kN/m²</dd></div>
                <div><dt>Heaviest column</dt><dd>{(() => { const c = loads.columns.reduce((a, b) => (a.footing.dead + a.footing.live >= b.footing.dead + b.footing.live ? a : b)); return `${c.id}, ${fmt(c.footing.dead + c.footing.live, 0)} kN` })()}</dd></div>
                <div><dt>Earthquake push, across</dt><dd>{fmt(eq.x.force, 0)} kN ({fmt(100 * eq.x.share)}% of the weight)</dd></div>
                <div><dt>Earthquake push, down the plan</dt><dd>{fmt(eq.y.force, 0)} kN ({fmt(100 * eq.y.share)}% of the weight)</dd></div>
              </dl>
              {loads.warnings.length > 0 && <><h3>Look out for</h3><ul className="notes warn-notes">{loads.warnings.map((w) => <li key={w}>{w}</li>)}</ul></>}
              <h3>What this is based on</h3>
              <ul className="notes">{loads.assumptions.map((a) => <li key={a}>{a}</li>)}</ul>
            </section>
          )}
        </div>
      </main>
    </>
  )
}
