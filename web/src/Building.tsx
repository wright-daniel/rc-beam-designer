import { Suspense, lazy, useEffect, useMemo, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { ApiError, buildingIdeas, buildingLoads, describeBuilding, designBuilding, sketchBuilding } from './api'
import type { BuildingDesign, BuildingInput, BuildingLoads, Idea, Changes, Member, Part, ReportMeta } from './api'
import { Checks, Legend } from './Checks'
import { BALCONY_RANGE, MAX_FLOORS, NEW_BALCONY, floorName, gridOf, gridText, heightsOf, isRoom, listOf, repeatUp, setFloors, wallsOf } from './grid'
import type { Dir, Grid, Pick } from './grid'
import { PartCard } from './PartCard'
import type { Trial } from './PartCard'
import { Plan } from './Plan'
import type { Edit, Tool } from './Plan'
import { SaveRow } from './Project'
import { Sketch } from './Sketch'
import { CONCRETE, LIMITS, STEEL, fmt, readErrors } from './shared'
import type { Form, PageProps } from './shared'
import { partsOf } from './status'
import { NumberBox, NumberField, SelectField } from './ui'

const Scene = lazy(() => import('./Scene'))

const DEFAULTS: Form = {
  text: '', xs: '4,3.5,4', ys: '4,4.5', off: '', open: '', splits: '', partitions: '', balconies: '', sizes: '', sketch: '', sketchAt: '', footDepth: '1.5', floors: '2', storeyHeight: '3', use: 'home', walls: 'brick', zone: 'III', soil: 'auto', sbc: '',
  heights: '', goneColumns: '', goneBeams: '', wallOut: '', wallIn: '', inner: 'usual', fck: '25', fy: '500', mode: 'guided',
  soilKind: 'unknown', sbcSource: 'report', water: '', settlement: '', salts: '', slope: '', soilRef: '', soilNotes: '',
}
/** For buildings saved before these boxes existed: what was assumed then. */
const BEFORE: Form = { inner: 'beams', soilKind: '', sbcSource: 'own', soil: 'medium' }

const USES: Record<string, string> = { home: 'Home', office: 'Office', shop: 'Shop', school: 'School', hospital: 'Hospital wards' }
const WALLS: Record<string, string> = { brick: 'Brick', block: 'Light blocks (AAC)', none: 'No walls' }
const USUAL_WALLS: Record<string, [number, number]> = { brick: [230, 115], block: [200, 100] }
const INNER: Record<string, string> = { usual: 'Not decided yet (usual amount)', many: 'Many small rooms', none: 'None, open floor', beams: 'One on every inner beam' }
const SOIL_KINDS: Record<string, string> = {
  unknown: 'Not known yet', rock: 'Rock', gravel: 'Gravel', sand: 'Firm sand', looseSand: 'Loose or fine sand', stiffClay: 'Stiff clay', clay: 'Ordinary clay',
  softClay: 'Soft clay', blackCotton: 'Black cotton soil', fill: 'Filled ground',
}
const SOURCES: Record<string, string> = { report: 'A soil report', own: 'My own figure' }
const MODES: Record<string, string> = { guided: 'Guided', pro: 'Professional' }
const SOIL: Record<string, string> = { auto: 'From the kind of soil', hard: 'Rock or hard', medium: 'Medium', soft: 'Soft' }

function toInput(f: Form): BuildingInput {
  const n = (k: string) => Number(f[k])
  const maybe = (k: string) => (f[k] ? n(k) : null)
  const g = gridOf(f), t = gridText(g)
  const list = (k: string) => listOf(t, k) as number[][]
  return {
    xs: g.xs, ys: g.ys, sizes: g.sizes, off: list('off'), open: list('open'), splits: listOf(t, 'splits'), partitions: list('partitions'), balconies: listOf(t, 'balconies'),
    footDepth: n('footDepth'), floors: n('floors'), storeyHeight: n('storeyHeight'), use: f.use, walls: f.walls, zone: f.zone, soil: f.soil,
    sbc: maybe('sbc'), sbcSource: f.sbcSource || null, soilKind: f.soilKind || null, water: maybe('water'), settlement: maybe('settlement'), salts: f.salts || null, slope: f.slope || null,
    heights: list('heights'), goneColumns: list('goneColumns'), goneBeams: listOf(t, 'goneBeams'), wallOut: maybe('wallOut'), wallIn: maybe('wallIn'), inner: f.inner, fck: n('fck'), fy: n('fy'),
  }
}

/** Form text for whatever fields the engine wants to set. */
function fromEngine(set: Partial<BuildingInput>): Form {
  return Object.fromEntries(Object.entries(set).map(([k, v]) => [k,
    k === 'sizes' ? Object.entries(v as BuildingInput['sizes']).map(([id, s]) => `${id}:${s.join('x')}`).join(';')
      : Array.isArray(v) ? v.map(String).join(k === 'xs' || k === 'ys' ? ',' : ';') : String(v)]))
}

/** One thing done, and the form after it. */
interface Step { label: string; key?: string; form: Form }

const text = (c: Changes): Form => Object.fromEntries(Object.entries(c).map(([k, v]) => [k, String(v)]))

const TOOLS: Record<Tool, string> = { loads: 'Parts', rooms: 'Rooms', split: 'Split', balcony: 'Balcony' }
const HELP: Record<Tool, string> = {
  loads: 'Tap a part to see its checks, change its size or take it out. Type a size in the boxes, or drag a circle to move that line of columns. Tap a dashed part to put it back.',
  rooms: 'Tap + to add a room, inside or outside the plan. Tap × to remove one.',
  split: 'Tap a room to split it. Tap it again to join the parts. Leave the box empty for the middle.',
  balcony: 'Tap + on an outer wall to hang a balcony there. No columns are added.',
}

/** What a change reaches: this floor, or the others as well. */
const REACH: Record<Exclude<Tool, 'loads'>, string> = { rooms: 'With floors below or above', split: 'Every floor', balcony: 'Every floor' }

const FIELD: Record<string, string> = {
  storeyHeight: 'Usual floor height', footDepth: 'Footing depth', sbc: 'Safe bearing capacity', use: 'Used as', walls: 'Walls', zone: 'Earthquake zone', soil: 'Soil for earthquakes',
  wallOut: 'Outer walls', wallIn: 'Inner walls', inner: 'Inner walls', fck: 'Concrete', fy: 'Steel', mode: 'Way of working', soilKind: 'Kind of soil', sbcSource: 'Soil strength from', water: 'Ground water',
  settlement: 'Settlement', salts: 'Salts in the soil', slope: 'Slope', soilRef: 'Soil report', soilNotes: 'Soil notes',
}
const SHOWN: Record<string, Record<string, string>> = { use: USES, walls: WALLS, soil: SOIL, inner: INNER, soilKind: SOIL_KINDS, sbcSource: SOURCES, mode: MODES }

/** Everything done so far, newest first. Tapping one goes back, or forward again, to just after it. */
function Steps({ steps, at, go }: { steps: Step[]; at: number; go: (k: number) => void }) {
  return (
    <details className="steps">
      <summary>Steps ({steps.length - 1})</summary>
      <ol>
        {steps.map((s, k) => (
          <li key={k}><button type="button" aria-current={k === at ? 'step' : undefined} className={k > at ? 'later' : ''} onClick={() => go(k)}>{k ? `${k}. ` : ''}{s.label}</button></li>
        )).reverse()}
      </ol>
    </details>
  )
}

export function BuildingPage({ saved, onChange, note, onSave, onSend }: PageProps) {
  const [form, setForm] = useState<Form>(() => ({ ...DEFAULTS, ...(saved?.form && !saved.form.inner ? BEFORE : {}), ...saved?.form }))
  const [meta, setMeta] = useState<ReportMeta>(() => ({ member: 'House 1', ...saved?.meta }))
  const [loads, setLoads] = useState<BuildingLoads | null>(null)
  const [errors, setErrors] = useState<Record<string, string>>({})
  const [general, setGeneral] = useState<string | null>(null)
  const [picked, setPicked] = useState<Pick | null>(null)
  const [tool, setTool] = useState<Tool>('loads')
  const [hidden, setHidden] = useState<number[]>([])
  const [byLoad, setByLoad] = useState(false)
  const [cut, setCut] = useState<{ dir: Dir | ''; first: number | null }>({ dir: '', first: null })
  const [hangOut, setHangOut] = useState(NEW_BALCONY)
  const [designed, setDesigned] = useState<{ key: string; design: BuildingDesign } | null>(null)
  const [at, setLevel] = useState(1)
  const [said, say] = useState<string | null>(null)
  const [wide, setWide] = useState(false)
  const [wholeLine, setWholeLine] = useState(false)
  const [way, setWay] = useState<'words' | 'sketch'>('words')
  const [why, setWhy] = useState<string[]>([])
  const [ideas, setIdeas] = useState<Idea[]>([])
  const [{ steps, now }, setHistory] = useState<{ steps: Step[]; now: number }>(() => ({ steps: [{ label: 'Start', form }], now: 0 }))
  const planCard = useRef<HTMLElement>(null)
  const [walls, setWalls] = useState(false)
  const [heard, setHeard] = useState<string | null>(null)
  const turn = useRef(0)
  useEffect(() => { onChange({ form, meta }) }, [form, meta, onChange])

  const { text: words, sketch: _sketch, sketchAt: _at, mode, soilRef: _ref, soilNotes: _notes, ...shape } = form
  const pro = mode === 'pro'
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

  // Then every part is designed in full, once the changes pause.
  useEffect(() => {
    let live = true
    const wait = setTimeout(() => {
      designBuilding(toInput(JSON.parse(key)), () => live).then((design) => { if (design) setDesigned({ key, design }) }, () => {})
    }, 300)
    return () => { live = false; clearTimeout(wait) }
  }, [key])
  const design = designed?.key === key ? designed.design : null
  const parts = useMemo(() => partsOf(design?.parts ?? []), [design])

  useEffect(() => {
    let live = true
    const wait = setTimeout(() => {
      buildingIdeas(toInput(JSON.parse(key))).then((found) => { if (live) setIdeas(found) }, () => { if (live) setIdeas([]) })
    }, 500)
    return () => { live = false; clearTimeout(wait) }
  }, [key])

  /** Make a change and add it to the steps. Steps that were undone are dropped. */
  function commit(label: string, change: Form, key?: string) {
    const next = { ...form, ...change }
    setForm(next)
    setHistory(({ steps, now }) => {
      const kept = steps.slice(0, now + 1)
      if (key && kept[now].key === key) kept[now] = { label, key, form: next }
      else kept.push({ label, key, form: next })
      const list = kept.slice(-60)
      return { steps: list, now: list.length - 1 }
    })
  }
  function go(k: number) {
    setForm((f) => ({ ...steps[k].form, text: f.text }))
    setHistory({ steps, now: k })
    setPicked(null)
    say(`${k < now ? 'Went back to' : 'Went forward to'}: ${steps[k].label}.`)
  }
  const set = (k: string, v: string) => commit(`${FIELD[k] ?? k}: ${SHOWN[k]?.[v] ?? v}`, { [k]: v }, `field-${k}`)
  const level = Math.min(at, grid.floors)
  const setGrid: Edit = (g, label, key) => {
    commit(label, gridText(g), key)
    // Rooms and lines change names when the plan changes shape.
    if (g.xs.length !== grid.xs.length || g.ys.length !== grid.ys.length) setPicked(null)
  }
  function onSize(id: string, size: number[] | null) {
    const { [id]: _, ...rest } = grid.sizes
    const name = id.replace('/s', ' (extra beam)')
    setGrid({ ...grid, sizes: size ? { ...rest, [id]: size } : rest }, `${name === 'slab' ? 'All slabs' : name}: ${size ? `${size.join(' × ')} mm` : 'automatic size'}`)
  }
  function floors(n: number) {
    const more = n > grid.floors
    setGrid(setFloors(grid, n), more ? `Added the ${floorName(n).toLowerCase()} floor` : `Removed the ${floorName(grid.floors).toLowerCase()} floor`)
    setLevel(Math.min(more ? n : level, n))
    say(more ? `${floorName(n)} floor added, the same as the one below.` : 'Top floor removed.')
  }
  function onSizes(ids: string[], size: number[]) {
    setGrid({ ...grid, sizes: { ...grid.sizes, ...Object.fromEntries(ids.map((id) => [id, size])) } }, `${size.join(' × ')} mm for ${ids.length} more part${ids.length > 1 ? 's' : ''}`)
    say(`Size copied to ${ids.length} part${ids.length > 1 ? 's' : ''}. Each one is now checked with its own load; any that turn red need a bigger size.`)
  }
  function onUse({ id, size, form: more }: { id?: string; size?: number[]; form?: Form }, label: string) {
    commit(label, { ...gridText(id && size ? { ...grid, sizes: { ...grid.sizes, [id]: size } } : grid), ...more })
  }
  /** Design the building without a part, to show what that does before it is done. */
  async function onTry(without: Grid, label: string): Promise<Trial> {
    const fail = (line: string) => ({ grid: without, label, lines: [line], refused: true })
    try {
      const after = await designBuilding(toInput({ ...form, ...gridText(without) }), () => true)
      const now = design ?? await designBuilding(toInput(form), () => true)
      if (!after || !now) return fail('This could not be worked out. Try again.')
      const back = after.loads.back.filter((b) => !now.loads.back.includes(b))
      if (back.length) return { grid: without, label, lines: back.map((b) => { const why = b.slice(b.indexOf(': ') + 2); return why[0].toUpperCase() + why.slice(1) }), refused: true }
      const bigger = after.loads.beams.filter((b) => { const was = now.loads.beams.find((o) => o.id === b.id); return !was || was.b * was.D < b.b * b.D })
      const failing = after.parts.filter((p) => p.state !== 'ok' && !now.parts.some((o) => o.id === p.id && o.kind === p.kind && o.state !== 'ok'))
      const more = after.loads.total.concrete - now.loads.total.concrete
      const lines = [
        ...bigger.slice(0, 5).map((b) => `Beam ${b.id.replace('/s', ' (extra)')}: ${fmt(b.span, 2)} m long, ${b.b} × ${b.D} mm.`),
        ...(bigger.length > 5 ? [`${bigger.length - 5} more beams get bigger.`] : []),
        ...(after.loads.slab !== now.loads.slab ? [`All slabs go from ${now.loads.slab} to ${after.loads.slab} mm.`] : []),
        `Concrete above the footings: ${more >= 0 ? '+' : '−'}${fmt(Math.abs(more))} m³.`,
        ...(failing.length ? [`These would no longer pass: ${failing.slice(0, 6).map((p) => p.id.replace('/f', ' (footing)').replace('/s', ' (extra beam)')).join(', ')}${failing.length > 6 ? ' and more' : ''}.`] : ['Every other part still passes its own checks.']),
      ]
      return { grid: without, label, lines, refused: false }
    } catch {
      return fail('This could not be worked out. Check the boxes marked red, then try again.')
    }
  }
  const mainFor = (p: Part): Pick => (p.kind === 'footing' ? { kind: 'column', id: p.id.replace('/f', '') } : { kind: p.kind, id: p.id })
  function show(p: Part) {
    if (p.storey) setLevel(p.storey)
    setPicked(mainFor(p))
    setTool('loads')
    planCard.current?.scrollIntoView({ behavior: 'smooth', block: 'start' })
  }
  async function make() {
    try {
      const { changes, origin, why } = await sketchBuilding(wallsOf(form.sketch), grid.floors)
      commit('Structure from the sketch', { ...fromEngine(changes), sketchAt: origin.join(',') })
      setWhy(why)
      setPicked(null)
      setTool('loads')
      say('Made from your sketch. The dashed lines are the walls you drew.')
      planCard.current?.scrollIntoView({ behavior: 'smooth', block: 'start' })
    } catch (err) {
      setWhy([err instanceof ApiError ? err.message : 'The engine is not ready yet. Try again in a few seconds.'])
    }
  }

  async function describe(e: FormEvent) {
    e.preventDefault()
    try {
      const { changes, understood } = await describeBuilding(words)
      const { xs, ys, off, floors: count, ...rest } = changes
      const same = setFloors(grid, count ?? grid.floors)
      const fresh = { ...gridOf({}), floors: same.floors }
      const next = xs && ys ? { ...fresh, xs, ys, tall: Object.fromEntries((off ?? []).map(([i, j]) => [`${i},${j}`, 0])) } : same
      if (understood.length) commit(`Described: ${words.slice(0, 40)}`, { ...gridText(next), ...text(rest as Changes), ...(xs ? { sketchAt: '' } : {}) })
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
  const usual = Math.min(Math.max(Number(form.storeyHeight) || 3, 2.4), 6)
  const heights = useMemo(() => heightsOf(grid, usual), [grid, usual])
  const [lowest, highest] = LIMITS.building.storeyHeight as number[]
  const levels = Array.from({ length: grid.floors }, (_, k) => k + 1)
  const unseen = useMemo(() => hidden.filter((n) => n <= grid.floors), [hidden, grid.floors])
  const only = (keep: (n: number) => boolean) => setHidden(levels.filter((n) => !keep(n)))
  const bad = design?.parts.filter((x) => x.state !== 'ok').length ?? 0
  const own = Object.keys(grid.sizes).length
  const usualWalls = USUAL_WALLS[form.walls]
  const innerOptions = [...Object.keys(INNER), ...(form.inner in INNER ? [] : [form.inner])]
  // The walls that were drawn, over the plan made from them. Once the plan has another size they no longer match.
  const [ox, oy] = (form.sketchAt || 'none').split(',').map(Number)
  const moved = Number.isNaN(ox) ? [] : wallsOf(form.sketch).map(([x1, y1, x2, y2]) => [x1 - ox, y1 - oy, x2 - ox, y2 - oy])
  const fits = (gaps: number[], ends: number[]) => Math.abs(Math.max(...ends) - gaps.reduce((a, b) => a + b, 0)) < 0.35
  const drawn = moved.length && fits(grid.xs, moved.flatMap((w) => [w[0], w[2]])) && fits(grid.ys, moved.flatMap((w) => [w[1], w[3]])) ? moved : []
  const likeness = (s: number) => JSON.stringify([grid.xs.map((_, i) => grid.ys.map((_, j) => isRoom(grid, i, j, s))),
    [grid.splits, grid.partitions, grid.balconies, grid.goneBeams].map((r) => Object.entries(r).filter(([k]) => k.endsWith(`,${s}`)).map(([k, v]) => [k.slice(0, k.lastIndexOf(',')), v]).sort())])
  const differs = Array.from({ length: grid.floors - level }, (_, k) => level + 1 + k).some((s) => likeness(s) !== likeness(level))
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
      <div className="mode-row">
        <div className="view-switch small" role="group" aria-label="Way of working">
          {Object.keys(MODES).map((m) => <button key={m} type="button" aria-pressed={(mode || 'guided') === m} onClick={() => setForm((f) => ({ ...f, mode: m }))}>{MODES[m]}</button>)}
        </div>
        <p className="row-note">{pro ? 'You set sizes and materials, copy one design to similar parts, and see every result. Switch at any time; nothing is lost.'
          : own >= 3 ? 'You have sized several parts yourself. Professional lets you copy a size to similar parts in one tap.'
            : 'The software sizes everything and explains it. You can still change any part.'}</p>
      </div>
      <section className="card start">
        <div className="view-switch small" role="group" aria-label="How to start">
          <button type="button" aria-pressed={way === 'words'} onClick={() => setWay('words')}>Describe it</button>
          <button type="button" aria-pressed={way === 'sketch'} onClick={() => setWay('sketch')}>Draw the walls</button>
        </div>
        {way === 'sketch' && (
          <>
            <p className="row-note">Draw the rooms as you want them. The app then decides where the columns, beams, slabs and footings go. That replaces the floor plan below; Undo brings it back.</p>
            <Sketch value={form.sketch} busy={!loads} onMake={make} onChange={(v, label) => { setWhy([]); commit(label, { sketch: v }) }} />
            {why.length > 0 && <ul className="notes" role="status">{why.map((w) => <li key={w}>{w}</li>)}</ul>}
          </>
        )}
      <form className="describe" hidden={way !== 'words'} onSubmit={describe}>
        <label htmlFor="describe">Describe your building</label>
        <div className="describe-row">
          <input id="describe" name="text" value={words} maxLength={300} placeholder="3 floor house, 12 by 9 m, in Pune" onChange={(e) => { const text = e.target.value; setForm((f) => ({ ...f, text })) }} />
          <button type="submit" disabled={!words.trim()}>Draw it</button>
        </div>
        {heard && <p className="row-note" role="status">{heard}</p>}
      </form>
      </section>
      <main className="building">
        <div className="output">
          <section className="card plan-card" ref={planCard}>
            <div className="project-head">
              <h2>Floor plan</h2>
              <div className="history">
                <button type="button" className="secondary undo" disabled={!now} onClick={() => go(now - 1)}>Undo</button>
                <button type="button" className="secondary undo" disabled={now >= steps.length - 1} onClick={() => go(now + 1)}>Redo</button>
              </div>
            </div>
            <Steps steps={steps} at={now} go={go} />
            {floorTabs}
            <div className="view-switch small" role="group" aria-label="What a tap does">
              {(Object.keys(TOOLS) as Tool[]).map((t) => <button key={t} type="button" aria-pressed={tool === t} onClick={() => { setTool(t); say(null) }}>{TOOLS[t]}</button>)}
            </div>
            {tool !== 'loads' && (
              <div className="reach-row">
                {tool === 'split' && (
                  <label>Split
                    <select value={wholeLine ? 'line' : 'room'} onChange={(e) => { setWholeLine(e.target.value === 'line'); say(null) }}>
                      <option value="room">One room, with a beam</option>
                      <option value="line">Whole line, with columns</option>
                    </select>
                  </label>
                )}
                {!(tool === 'split' && wholeLine) && (
                  <label>Change
                    <select value={wide ? 'wide' : 'one'} onChange={(e) => { setWide(e.target.value === 'wide'); say(null) }}>
                      <option value="one">This floor only</option>
                      <option value="wide">{REACH[tool]}</option>
                    </select>
                  </label>
                )}
                {tool === 'split' && (
                  <>
                    <label>Direction
                      <select value={cut.dir} onChange={(e) => setCut({ ...cut, dir: e.target.value as Dir | '' })}>
                        <option value="">Across the longer side</option>
                        <option value="x">Left to right</option>
                        <option value="y">Top to bottom</option>
                      </select>
                    </label>
                    <NumberBox label={cut.dir === 'x' ? 'From the top wall' : cut.dir === 'y' ? 'From the left wall' : 'From the top or left wall'} value={cut.first} low={0.1} high={9} placeholder="Middle" onChange={(first) => setCut({ ...cut, first })} />
                  </>
                )}
                {tool === 'balcony' && <NumberBox label="New balconies stick out" value={hangOut} low={BALCONY_RANGE[0]} high={BALCONY_RANGE[1]} onChange={(v) => { if (v) setHangOut(v) }} />}
              </div>
            )}
            <p className={`plan-status ${!design ? '' : bad ? 'bad' : 'ok'}`} role="status">{!design ? 'Checking every part…' : bad ? `${bad} of ${design.parts.length} parts need attention` : `All ${design.parts.length} parts pass their own checks`}</p>
            <Plan grid={grid} level={level} loads={loads} picked={picked} onPick={setPicked} onGrid={setGrid} tool={tool} wide={wide} wholeLine={wholeLine} cut={cut} hangOut={hangOut} parts={parts} sketch={drawn} say={say} />
            <p className="row-note" role="status">{said ?? (tool === 'balcony' && level === 1 ? 'Balconies start on the 1st floor. Open a higher floor first.'
              : tool === 'split' && wholeLine ? 'Tap a room to put a line of columns through it. Tap an × in a circle to take that line out.' : HELP[tool])}</p>
            <div className="plan-extras">
              <NumberBox key={`${level} ${now}`} label={`Height of the ${floorName(level).toLowerCase()} floor`} value={grid.heights[level] ?? null} low={lowest} high={highest} placeholder={`${usual} (usual)`}
                onChange={(v) => {
                  const { [level]: _, ...rest } = grid.heights
                  setGrid({ ...grid, heights: v && v !== usual ? { ...rest, [level]: v } : rest }, `${floorName(level)} floor: ${v ? `${v} m high` : 'usual height'}`, `height-${level}`)
                }} />
              {grid.heights[level] && <button type="button" className="secondary" onClick={() => commit(`Every floor ${grid.heights[level]} m high`, { ...gridText({ ...grid, heights: {} }), storeyHeight: String(grid.heights[level]) })}>Use on every floor</button>}
              <NumberField name="storeyHeight" label="Usual floor height" unit="m" error={errors.storeyHeight} {...p} />
              <NumberField name="footDepth" label="Footing depth" unit="m" hint="Below the ground" error={errors.footDepth} {...p} />
              {differs && (
                <button type="button" className="secondary" onClick={() => { setGrid(repeatUp(grid, level), `Copied the ${floorName(level).toLowerCase()} floor to all above`); say('Every floor above is now the same as this one.') }}>Copy this floor to all above</button>
              )}
            </div>
            <Legend looks={['ok', 'mine', 'check', 'fail', 'wait']} />
            {level === 1 && <p className="row-note">The dotted squares are the footings.</p>}
          </section>
          <div className="card form">
            <SaveRow meta={meta} setMeta={setMeta} onSave={onSave} note={note} />
            <fieldset>
              <legend>Building</legend>
              <SelectField name="use" label="Used as" options={Object.keys(USES)} render={(o) => USES[o]} {...p} />
              {pro && <SelectField name="fck" label="Concrete" unit="N/mm²" options={CONCRETE.filter((c) => c >= 20 && c <= 40)} render={(o) => `M${o}`} {...p} />}
              {pro && <SelectField name="fy" label="Steel" unit="N/mm²" options={STEEL.filter((v) => v >= 415)} render={(o) => `Fe ${o}`} {...p} />}
            </fieldset>
            <fieldset>
              <legend>Walls, for their weight only</legend>
              <SelectField name="walls" label="Made of" options={Object.keys(WALLS)} render={(o) => WALLS[o]} {...p} />
              {usualWalls && <>
                <SelectField name="inner" label="Inner walls" options={innerOptions} render={(o) => INNER[o] ?? `As you drew them (${fmt(Number(o), 2)} m per m²)`} {...p} />
                <NumberField name="wallOut" label="Outer thickness" unit="mm" optional hint={`Empty: ${usualWalls[0]} mm`} error={errors.wallOut} {...p} />
                <NumberField name="wallIn" label="Inner thickness" unit="mm" optional hint={`Empty: ${usualWalls[1]} mm`} error={errors.wallIn} {...p} />
              </>}
              <p className="wide row-note">Inner walls do not decide where beams and columns go. Their weight is spread over the floor.</p>
            </fieldset>
            <fieldset>
              <legend>Ground</legend>
              <SelectField name="zone" label="Earthquake zone" options={['II', 'III', 'IV', 'V']} {...p} />
              <SelectField name="soilKind" label="Kind of soil" options={Object.keys(SOIL_KINDS)} render={(o) => SOIL_KINDS[o]} {...p} {...(form.soilKind ? {} : { allowBlank: 'Not given' })} />
              <NumberField name="sbc" label="Safe bearing capacity" unit="kN/m²" optional hint="Empty: a careful value is assumed" error={errors.sbc} {...p} />
              <SelectField name="sbcSource" label="That figure is from" options={Object.keys(SOURCES)} render={(o) => SOURCES[o]} {...p} />
              {loads && loads.ground.source !== 'report' && (
                <p className="wide assumed" role="status">
                  <strong>{loads.ground.source === 'assumed' ? `Assumed: ${fmt(loads.ground.sbc, 0)} kN/m². ` : 'Not from a soil report. '}</strong>
                  {loads.ground.why} The footings are only a first estimate until a soil report gives the real value.
                </p>
              )}
            </fieldset>
            <details className="ground">
              <summary>More from the soil report or survey</summary>
              <fieldset>
                <NumberField name="water" label="Ground water depth" unit="m" optional hint="Below the ground" error={errors.water} {...p} />
                <NumberField name="settlement" label="Expected settlement" unit="mm" optional error={errors.settlement} {...p} />
                <SelectField name="salts" label="Salts or chemicals found" options={['yes', 'no']} render={(o) => (o === 'yes' ? 'Yes' : 'No')} allowBlank="Not known" {...p} />
                <SelectField name="slope" label="On a slope or by a cut" options={['yes', 'no']} render={(o) => (o === 'yes' ? 'Yes' : 'No')} allowBlank="Not known" {...p} />
                <div className="wide"><SelectField name="soil" label="Soil class for earthquakes" options={Object.keys(SOIL)} render={(o) => SOIL[o]} {...p} /></div>
                <label className="field wide"><span className="field-label">Report name, number or date <em>optional</em></span>
                  <span className="field-input"><input value={form.soilRef} maxLength={120} onChange={(e) => { const soilRef = e.target.value; setForm((f) => ({ ...f, soilRef })) }} /></span></label>
                <label className="field wide"><span className="field-label">Other findings <em>optional</em></span>
                  <span className="field-input"><textarea value={form.soilNotes} maxLength={2000} placeholder="Borehole notes, levels, old wells, nearby buildings" onChange={(e) => { const soilNotes = e.target.value; setForm((f) => ({ ...f, soilNotes })) }} /></span></label>
              </fieldset>
              <p className="row-note">Water, settlement, salts and slope change the design or its warnings. The name and other findings are only kept with the building.</p>
            </details>
            {general && <div className="form-error">{general}</div>}
          </div>
        </div>
        <div className="output">
          <section className="card view-card">
            <div className="project-head">
              <h2>3D view</h2>
              <div className="checks">
                <label className="check"><input type="checkbox" checked={byLoad} onChange={(e) => setByLoad(e.target.checked)} /><span>Colour by load</span></label>
                <label className="check"><input type="checkbox" checked={walls} onChange={(e) => setWalls(e.target.checked)} /><span>Walls</span></label>
              </div>
            </div>
            <div className="picks" role="group" aria-label="Floors to show">
              {levels.map((n) => <button key={n} type="button" aria-pressed={!unseen.includes(n)} onClick={() => setHidden((h) => (h.includes(n) ? h.filter((x) => x !== n) : [...h, n]))}>{floorName(n)}</button>)}
            </div>
            <div className="picks">
              <button type="button" disabled={grid.floors < 2} onClick={() => only((n) => n === level)}>Only the {floorName(level).toLowerCase()} floor</button>
              <button type="button" disabled={level === grid.floors} onClick={() => only((n) => n <= level)}>Hide above it</button>
              <button type="button" disabled={level === 1} onClick={() => only((n) => n >= level)}>Hide below it</button>
              {unseen.length > 0 && <button type="button" onClick={() => setHidden([])}>Show all</button>}
            </div>
            {loads ? (
              <Suspense fallback={<div className="scene" />}>
                <Scene grid={grid} heights={heights} footDepth={Math.min(Math.max(Number(form.footDepth) || 1.5, 0.5), 5)} level={level} hidden={unseen} parts={byLoad ? null : parts} loads={loads} picked={picked} walls={walls}
                  onPick={(part, on) => { setLevel(on); if (part) { setPicked(part); setTool('loads'); say(null) } }} />
              </Suspense>
            ) : <div className="scene waiting">Getting ready…</div>}
            <p className="row-note">Drag sideways to turn, pinch or scroll to zoom. Tap a floor to open its plan. {byLoad ? 'Columns go from green to red as their load grows; the open floor is blue.' : 'Colours show the checks, as on the plan.'}</p>
          </section>
          {loads && <PartCard loads={loads} grid={grid} picked={picked} level={level} parts={parts} pro={pro} open={open} onSize={onSize} onSizes={onSizes} onUse={onUse} onGrid={setGrid} onTry={onTry} />}
          {loads && <Checks design={design} pro={pro} onPick={show} onAuto={(list) => {
            const ids = new Set(list.map((p) => (p.kind === 'slab' ? 'slab' : p.id)))
            setGrid({ ...grid, sizes: Object.fromEntries(Object.entries(grid.sizes).filter(([id]) => !ids.has(id))) }, `Automatic size for ${[...ids].join(', ')}`)
          }} />}
          {ideas.length > 0 && (
            <section className="card ideas">
              <h2>Suggestions</h2>
              {ideas.map((idea) => (
                <div key={idea.title} className="idea">
                  <h3>{idea.title}</h3>
                  <p>{idea.why}</p>
                  <button type="button" className="secondary" onClick={() => { commit(idea.title, fromEngine(idea.set)); setIdeas([]) }}>Apply</button>
                </div>
              ))}
            </section>
          )}
          {loads && t && eq && (
            <section className="card whole">
              <h2>Whole building</h2>
              <dl className="summary">
                <div><dt>Weight on the ground, with live load</dt><dd>{fmt(t.dead + t.live, 0)} kN ({fmt((t.dead + t.live) / 9.81, 0)} tonnes)</dd></div>
                <div><dt>Built-up area</dt><dd>{fmt(t.area, 0)} m² ({fmt(t.area * 10.764, 0)} sq ft)</dd></div>
                <div><dt>Weight per m² of floor</dt><dd>{fmt(t.perArea)} kN/m²</dd></div>
                <div><dt>Concrete above the footings</dt><dd>{fmt(t.concrete)} m³</dd></div>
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
