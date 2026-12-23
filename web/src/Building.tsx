import { Suspense, lazy, useEffect, useMemo, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { buildingLoads, describeBuilding } from './api'
import type { BuildingInput, BuildingLoads, Changes, Member, ReportMeta } from './api'
import { MAX_FLOORS, floorName, gridOf, gridText, offList, repeatUp, setFloors } from './grid'
import type { Grid, Pick } from './grid'
import { Plan } from './Plan'
import type { Tool } from './Plan'
import { SaveRow } from './Project'
import { LIMITS, fmt, readErrors } from './shared'
import type { Form, PageProps } from './shared'
import { NumberField, SelectField } from './ui'

const Scene = lazy(() => import('./Scene'))

const DEFAULTS: Form = {
  text: '', xs: '4,3.5,4', ys: '4,4.5', off: '', sizes: '', floors: '2', storeyHeight: '3', use: 'home', walls: 'brick', zone: 'III', soil: 'medium', sbc: '200',
}

const USES: Record<string, string> = { home: 'Home', office: 'Office', shop: 'Shop', school: 'School', hospital: 'Hospital wards' }
const WALLS: Record<string, string> = { brick: 'Brick (230 outside, 115 inside)', block: 'Light blocks (200 outside, 100 inside)', none: 'No walls' }
const SOIL: Record<string, string> = { hard: 'Rock or hard', medium: 'Medium', soft: 'Soft' }

function toInput(f: Form): BuildingInput {
  const n = (k: string) => Number(f[k])
  const { tall: _, ...grid } = gridOf(f)
  return { ...grid, off: offList(gridOf(f)), storeyHeight: n('storeyHeight'), sbc: n('sbc'), use: f.use, walls: f.walls, zone: f.zone, soil: f.soil }
}

const text = (c: Changes): Form => Object.fromEntries(Object.entries(c).map(([k, v]) => [k, String(v)]))

function Row({ name, dead, live, unit, look }: { name: string; dead: number; live: number; unit: string; look?: string }) {
  return (
    <tr className={look}>
      <td>{name}</td>
      <td className="num">{fmt(dead)}</td>
      <td className="num">{fmt(live)}</td>
      <td className="num">{fmt(dead + live)} <span className="unit">{unit}</span></td>
    </tr>
  )
}

const range = (from: number, to: number, step: number) => Array.from({ length: Math.floor((to - from) / step) + 1 }, (_, k) => from + k * step)
const WIDTHS = [230, 300, 350, 400, 450, 500, 600]
const DEPTHS = range(300, 1200, 50)
const SIDES = range(300, 1200, 50)

/** Sizes in mm: the automatic one, or one chosen by hand. */
function SizeRow({ id, lists, names, size, auto, mine, small, onSize }: {
  id: string; lists: number[][]; names: string[]; size: number[]; auto: number[]; mine: boolean; small: boolean; onSize: (id: string, size: number[] | null) => void
}) {
  return (
    <div className="size-row">
      <div className="size-boxes">
        {lists.map((list, k) => (
          <label key={names[k]}>{names[k]}
            <select value={size[k]} onChange={(e) => onSize(id, size.map((s, n) => (n === k ? Number(e.target.value) : s)))}>
              {[...new Set([...list, size[k]])].sort((a, b) => a - b).map((o) => <option key={o} value={o}>{o} mm</option>)}
            </select>
          </label>
        ))}
        {mine && <button type="button" className="secondary" onClick={() => onSize(id, null)}>Use automatic</button>}
      </div>
      <p className={`row-note ${small ? 'too-small' : ''}`}>
        {small ? `Too small for this load. It needs about ${auto.join(' × ')} mm.`
          : mine ? `Your size. The load needs about ${auto.join(' × ')} mm.` : 'Automatic size: it grows and shrinks with the load.'}
      </p>
    </div>
  )
}

/** The loads on the chosen part, its size, and the way to its design page. */
function Part({ loads, picked, level, open, onSize }: {
  loads: BuildingLoads; picked: Pick | null; level: number; open: (to: Member, send: Changes, name: string) => void; onSize: (id: string, size: number[] | null) => void
}) {
  const slab = picked?.kind === 'slab' ? loads.slabs.find((s) => s.id === picked.id) : undefined
  const beam = picked?.kind === 'beam' ? loads.beams.find((b) => b.id === picked.id) : undefined
  const column = picked?.kind === 'column' ? loads.columns.find((c) => c.id === picked.id) : undefined
  if (!slab && !beam && !column) {
    return (
      <section className="card empty part">
        <h2>Tap any part</h2>
        <p>Tap a slab, beam or column on the plan or in 3D to see its load, change its size and design it.</p>
      </section>
    )
  }
  const over = (n: number, roof: boolean) => `Over ${floorName(n).toLowerCase()} floor${roof ? ', roof' : ''}`
  const mark = (n: number) => (n === level ? 'now' : undefined)
  return (
    <section className="card part">
      <h2>{slab ? `Slab ${slab.id}` : beam ? `Beam ${beam.id}` : `Column ${column!.id}`}</h2>
      <p className="row-note">
        {slab && `${fmt(slab.lx, 2)} × ${fmt(slab.ly, 2)} m, ${loads.slab} mm thick`}
        {beam && `${fmt(beam.span, 2)} m long`}
        {column && `On a footing of about ${fmt(column.footing.side / 1000, 2)} m square`}
      </p>
      {beam && <SizeRow id={beam.id} lists={[WIDTHS, DEPTHS]} names={['Width', 'Depth']} size={[beam.b, beam.D]} auto={beam.auto} mine={beam.mine} small={beam.small} onSize={onSize} />}
      {column && <SizeRow id={column.id} lists={[SIDES]} names={['Each side']} size={[column.size]} auto={[column.auto]} mine={column.mine} small={column.small} onSize={onSize} />}
      <div className="table-wrap">
        <table>
          <thead><tr><th /><th className="num">Dead</th><th className="num">Live</th><th className="num">Together</th></tr></thead>
          <tbody>
            {slab && <Row name="Roof" {...slab.roof} unit="kN/m²" />}
            {slab?.floor && <Row name="Floors below it" {...slab.floor} unit="kN/m²" />}
            {beam && [...beam.levels].reverse().map((l) => <Row key={l.level} look={mark(l.level)} name={over(l.level, l.roof)} {...l} unit="kN" />)}
            {column && [...column.storeys].reverse().map((s) => <Row key={s.level} look={mark(s.level)} name={`${floorName(s.level)} floor`} {...s} unit="kN" />)}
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
      {beam && beam.levels.length > 1 && <p className="row-note">The beam has one size on every floor, set by the floor with the most load.</p>}
      {column && <p className="row-note">Earthquake forces reach the footing only from the column page: design the column, then press Fill in the footing page.</p>}
      {beam?.send.supportType === 'simply_supported' && (
        <p className="row-note">This line has fewer than three similar spans, which the tables in IS 456 do not cover. The beam opens as simply supported, so it still needs top bars at its ends and an earthquake check.</p>
      )}
    </section>
  )
}

const TOOLS: Record<Tool, string> = { loads: 'See loads', rooms: 'Edit rooms', split: 'Split or join' }
const HELP: Record<Tool, string> = {
  loads: 'Tap a part to see its load. Type a size in the boxes, or drag a circle to move that line of columns.',
  rooms: 'Tap + to add a room, inside or outside the plan. Tap × to remove one. This changes the floor you have open and what stands on it.',
  split: 'Tap a room to split it. Tap an × in a circle to take that line of columns out and join the rooms.',
}

export function BuildingPage({ saved, onChange, note, onSave, onSend }: PageProps) {
  const [form, setForm] = useState<Form>(() => ({ ...DEFAULTS, ...saved?.form }))
  const [meta, setMeta] = useState<ReportMeta>(() => ({ member: 'House 1', ...saved?.meta }))
  const [loads, setLoads] = useState<BuildingLoads | null>(null)
  const [errors, setErrors] = useState<Record<string, string>>({})
  const [general, setGeneral] = useState<string | null>(null)
  const [picked, setPicked] = useState<Pick | null>(null)
  const [tool, setTool] = useState<Tool>('loads')
  const [open3d, setBelow] = useState(false)
  const [at, setLevel] = useState(1)
  const [said, say] = useState<string | null>(null)
  const [past, setPast] = useState<Form[]>([])
  const edited = useRef(0)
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
  const level = Math.min(at, grid.floors)
  function setGrid(g: Grid, step = false) {
    // Every tap is one step back; so is a whole drag or a typed number.
    const now = Date.now()
    if (step || now - edited.current > 700) setPast((p) => [...p.slice(-29), gridText(grid)])
    edited.current = step ? 0 : now
    setForm((f) => ({ ...f, ...gridText(g) }))
    // Rooms and lines change names when the plan changes shape.
    if (g.xs.length !== grid.xs.length || g.ys.length !== grid.ys.length) setPicked(null)
  }
  function undo() {
    setForm((f) => ({ ...f, ...past[past.length - 1] }))
    setPast((p) => p.slice(0, -1))
    setPicked(null)
    say('Last change undone.')
  }
  function onSize(id: string, size: number[] | null) {
    const { [id]: _, ...rest } = grid.sizes
    setGrid({ ...grid, sizes: size ? { ...rest, [id]: size } : rest }, true)
  }
  function floors(n: number) {
    setGrid(setFloors(grid, n), true)
    setLevel(Math.min(n > grid.floors ? n : level, n))
    say(n > grid.floors ? `${floorName(n)} floor added, with the same rooms as the one below.` : 'Top floor removed.')
  }

  async function describe(e: FormEvent) {
    e.preventDefault()
    try {
      const { changes, understood } = await describeBuilding(words)
      const { xs, ys, off, floors: count, ...rest } = changes
      const next = setFloors(grid, count ?? grid.floors)
      setGrid(xs && ys ? { xs, ys, floors: next.floors, sizes: {}, tall: Object.fromEntries((off ?? []).map(([i, j]) => [`${i},${j}`, 0])) } : next, true)
      setForm((f) => ({ ...f, ...text(rest as Changes) }))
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
  const height = Math.min(Math.max(Number(form.storeyHeight) || 3, 2.4), 6)
  const floorTabs = (
    <div className="floors" role="group" aria-label="Floor">
      {Array.from({ length: grid.floors }, (_, k) => k + 1).map((n) => <button key={n} type="button" aria-pressed={n === level} onClick={() => { setLevel(n); say(null) }}>{floorName(n)}</button>)}
      <button type="button" className="step" aria-label="Add a floor" disabled={grid.floors >= MAX_FLOORS} onClick={() => floors(grid.floors + 1)}>+</button>
      <button type="button" className="step" aria-label="Remove the top floor" disabled={grid.floors <= 1} onClick={() => floors(grid.floors - 1)}>−</button>
    </div>
  )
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
              <button type="button" className="secondary undo" disabled={!past.length} onClick={undo}>Undo</button>
            </div>
            {floorTabs}
            <div className="view-switch small" role="group" aria-label="What a tap does">
              {(Object.keys(TOOLS) as Tool[]).map((t) => <button key={t} type="button" aria-pressed={tool === t} onClick={() => { setTool(t); say(null) }}>{TOOLS[t]}</button>)}
            </div>
            <Plan grid={grid} level={level} loads={loads} picked={picked} onPick={setPicked} onGrid={setGrid} tool={tool} say={say} />
            <p className="row-note" role="status">{said ?? HELP[tool]}</p>
            <div className="plan-extras">
              <NumberField name="storeyHeight" label="Floor to floor" unit="m" error={errors.storeyHeight} {...p} />
              {level < grid.floors && Object.values(grid.tall).some((h) => h >= level && h < grid.floors) && (
                <button type="button" className="secondary" onClick={() => { setGrid(repeatUp(grid, level), true); say('Every floor above now has these rooms.') }}>Copy this floor to all above</button>
              )}
            </div>
          </section>
          <div className="card form">
            <SaveRow meta={meta} setMeta={setMeta} onSave={onSave} note={note} />
            <fieldset>
              <legend>Building</legend>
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
              <div className="checks">
                <label className="check"><input type="checkbox" checked={open3d} onChange={(e) => setBelow(e.target.checked)} /><span>Hide floors above</span></label>
                <label className="check"><input type="checkbox" checked={walls} onChange={(e) => setWalls(e.target.checked)} /><span>Walls</span></label>
              </div>
            </div>
            {floorTabs}
            {loads ? (
              <Suspense fallback={<div className="scene" />}>
                <Scene grid={grid} storeyHeight={height} level={level} below={open3d} loads={loads} picked={picked} walls={walls}
                  onPick={(part, on) => { setLevel(on); if (part) { setPicked(part); setTool('loads'); say(null) } }} />
              </Suspense>
            ) : <div className="scene waiting">Getting ready…</div>}
            <p className="row-note">Drag sideways to turn, pinch or scroll to zoom. Tap a floor to open its plan; its slab is blue. Columns go from green to red as their load grows.</p>
          </section>
          {loads && <Part loads={loads} picked={picked} level={level} open={open} onSize={onSize} />}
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
