import { Suspense, lazy, useEffect, useMemo, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { ApiError, buildingIdeas, buildingLoads, describeBuilding, sketchBuilding } from './api'
import type { BuildingInput, BuildingLoads, Idea, Changes, Member, ReportMeta } from './api'
import { MAX_FLOORS, floorName, gridOf, gridText, isRoom, listOf, repeatUp, setFloors, wallsOf } from './grid'
import type { Grid, Pick } from './grid'
import { Plan } from './Plan'
import type { Edit, Tool } from './Plan'
import { SaveRow } from './Project'
import { Sketch } from './Sketch'
import { LIMITS, fmt, readErrors } from './shared'
import type { Form, PageProps } from './shared'
import { NumberField, SelectField } from './ui'

const Scene = lazy(() => import('./Scene'))

const DEFAULTS: Form = {
  text: '', xs: '4,3.5,4', ys: '4,4.5', off: '', open: '', splits: '', partitions: '', balconies: '', sizes: '', sketch: '', sketchAt: '', footDepth: '1.5', floors: '2', storeyHeight: '3', use: 'home', walls: 'brick', zone: 'III', soil: 'medium', sbc: '200',
}

const USES: Record<string, string> = { home: 'Home', office: 'Office', shop: 'Shop', school: 'School', hospital: 'Hospital wards' }
const WALLS: Record<string, string> = { brick: 'Brick (230 outside, 115 inside)', block: 'Light blocks (200 outside, 100 inside)', none: 'No walls' }
const SOIL: Record<string, string> = { hard: 'Rock or hard', medium: 'Medium', soft: 'Soft' }

function toInput(f: Form): BuildingInput {
  const n = (k: string) => Number(f[k])
  const g = gridOf(f), t = gridText(g)
  const list = (k: string) => listOf(t, k) as number[][]
  return {
    xs: g.xs, ys: g.ys, sizes: g.sizes, off: list('off'), open: list('open'), splits: listOf(t, 'splits'), partitions: list('partitions'), balconies: listOf(t, 'balconies'),
    footDepth: n('footDepth'), floors: n('floors'), storeyHeight: n('storeyHeight'), sbc: n('sbc'), use: f.use, walls: f.walls, zone: f.zone, soil: f.soil,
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
function Part({ loads, grid, picked, level, open, onSize, onGrid }: {
  loads: BuildingLoads; grid: Grid; picked: Pick | null; level: number; open: (to: Member, send: Changes, name: string) => void
  onSize: (id: string, size: number[] | null) => void; onGrid: Edit
}) {
  const balcony = picked?.kind === 'balcony' ? loads.balconies.find((b) => b.id === picked.id && b.storey === level) : undefined
  const slab = picked?.kind === 'slab' ? loads.slabs.find((s) => s.id === picked.id) : undefined
  const beam = picked?.kind === 'beam' ? loads.beams.find((b) => b.id === picked.id) : undefined
  const column = picked?.kind === 'column' ? loads.columns.find((c) => c.id === picked.id) : undefined
  if (balcony) {
    const name = balcony.id.replace('/b', '')
    const [i, j] = balcony.from
    const key = `${j === balcony.to[1] ? 'x' : 'y'},${i},${j},${level}`
    return (
      <section className="card part">
        <h2>Balcony at {name}</h2>
        <p className="row-note">{fmt(balcony.length, 2)} m long, {balcony.D} mm thick, on the {floorName(level).toLowerCase()} floor. It hangs from beam {name}, with no columns.</p>
        <div className="size-boxes">
          <label>How far it sticks out
            <select value={balcony.out} onChange={(e) => onGrid({ ...grid, balconies: { ...grid.balconies, [key]: Number(e.target.value) } }, `Balcony ${name}: ${e.target.value} m out`)}>
              {[0.6, 0.8, 1, 1.2, 1.5, 1.8, 2].map((o) => <option key={o} value={o}>{o} m</option>)}
            </select>
          </label>
        </div>
        <div className="table-wrap">
          <table>
            <thead><tr><th /><th className="num">Dead</th><th className="num">Live</th><th className="num">Together</th></tr></thead>
            <tbody><Row name="With its railing" dead={balcony.dead} live={balcony.live} unit="kN/m²" /></tbody>
          </table>
        </div>
        <div className="export-buttons"><button type="button" onClick={() => open('slab', balcony.send, `balcony ${name}`)}>Design this balcony</button></div>
        <p className="row-note">Its main bars go at the top and run back into the room.</p>
      </section>
    )
  }
  const inner = beam && 'bay' in beam ? beam : undefined
  const room = inner?.id.replace('/s', '')
  const cutKey = inner ? `${inner.bay.join(',')},${level}` : ''
  const cut = inner && grid.splits[cutKey]
  const reach = inner && cut ? (cut.dir === 'x' ? grid.ys[inner.bay[1]] : grid.xs[inner.bay[0]]) : 0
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
      <h2>{slab ? `Slab ${slab.id}` : inner ? `Extra beam in room ${room}` : beam ? `Beam ${beam.id}` : `Column ${column!.id}`}</h2>
      <p className="row-note">
        {slab && `${slab.cut ? 'Larger half ' : ''}${fmt(slab.lx, 2)} × ${fmt(slab.ly, 2)} m, ${loads.slab} mm thick`}
        {beam && `${fmt(beam.span, 2)} m long${inner ? '. It rests on the beams at its ends, not on columns.' : ''}`}
        {column && `On a footing of about ${fmt(column.footing.side / 1000, 2)} m square`}
      </p>
      {beam && <SizeRow id={beam.id} lists={[WIDTHS, DEPTHS]} names={['Width', 'Depth']} size={[beam.b, beam.D]} auto={beam.auto} mine={beam.mine} small={beam.small} onSize={onSize} />}
      {column && <SizeRow id={column.id} lists={[SIDES]} names={['Each side']} size={[column.size]} auto={[column.auto]} mine={column.mine} small={column.small} onSize={onSize} />}
      {inner && cut && (
        <div className="size-boxes">
          <label>{cut.dir === 'x' ? 'From the top wall' : 'From the left wall'}
            <select value={cut.at} onChange={(e) => onGrid({ ...grid, splits: { ...grid.splits, [cutKey]: { ...cut, at: Number(e.target.value) } } }, `Moved the extra beam in ${room}`)}>
              {[...new Set([0.2, 0.25, 0.3, 0.35, 0.4, 0.45, 0.5, 0.55, 0.6, 0.65, 0.7, 0.75, 0.8, cut.at])].sort((a, b) => a - b).map((o) => <option key={o} value={o}>{fmt(o * reach, 2)} m</option>)}
            </select>
          </label>
          <button type="button" className="secondary" onClick={() => onGrid({ ...grid, splits: { ...grid.splits, [cutKey]: { ...cut, dir: cut.dir === 'x' ? 'y' : 'x' } } }, `Turned the extra beam in ${room}`)}>Turn it</button>
        </div>
      )}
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
      {beam && beam.levels.some((l) => l.points.length > 0) && <p className="row-note">It also holds the end of an extra beam, which reaches its design page as a point load.</p>}
      {!inner && beam?.send.supportType === 'simply_supported' && (
        <p className="row-note">This line has fewer than three similar spans, which the tables in IS 456 do not cover. The beam opens as simply supported, so it still needs top bars at its ends and an earthquake check.</p>
      )}
    </section>
  )
}

const TOOLS: Record<Tool, string> = { loads: 'See loads', rooms: 'Rooms', split: 'Split', balcony: 'Balcony' }
const HELP: Record<Tool, string> = {
  loads: 'Tap a part to see its load. Type a size in the boxes, or drag a circle to move that line of columns.',
  rooms: 'Tap + to add a room, inside or outside the plan. Tap × to remove one.',
  split: 'Tap a room to split it. Tap it again to join the halves.',
  balcony: 'Tap + on an outer wall to hang a balcony there. No columns are added.',
}

/** What a change reaches: this floor, or the others as well. */
const REACH: Record<Exclude<Tool, 'loads'>, string> = { rooms: 'With floors below or above', split: 'Every floor', balcony: 'Every floor' }

const FIELD: Record<string, string> = {
  storeyHeight: 'Floor to floor', footDepth: 'Footing depth', sbc: 'Safe bearing capacity', use: 'Used as', walls: 'Walls', zone: 'Earthquake zone', soil: 'Soil',
}
const SHOWN: Record<string, Record<string, string>> = { use: USES, walls: WALLS, soil: SOIL }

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
  const [wide, setWide] = useState(false)
  const [wholeLine, setWholeLine] = useState(false)
  const [way, setWay] = useState<'words' | 'sketch'>('words')
  const [why, setWhy] = useState<string[]>([])
  const [ideas, setIdeas] = useState<Idea[]>([])
  const [{ steps, now }, setHistory] = useState<{ steps: Step[]; now: number }>(() => ({ steps: [{ label: 'Start', form }], now: 0 }))
  const planCard = useRef<HTMLElement>(null)
  const [walls, setWalls] = useState(true)
  const [heard, setHeard] = useState<string | null>(null)
  const turn = useRef(0)
  useEffect(() => { onChange({ form, meta }) }, [form, meta, onChange])

  const { text: words, sketch: _sketch, sketchAt: _at, ...shape } = form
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
    setGrid({ ...grid, sizes: size ? { ...rest, [id]: size } : rest }, `${name}: ${size ? `${size.join(' × ')} mm` : 'automatic size'}`)
  }
  function floors(n: number) {
    const more = n > grid.floors
    setGrid(setFloors(grid, n), more ? `Added the ${floorName(n).toLowerCase()} floor` : `Removed the ${floorName(grid.floors).toLowerCase()} floor`)
    setLevel(Math.min(more ? n : level, n))
    say(more ? `${floorName(n)} floor added, the same as the one below.` : 'Top floor removed.')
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
  const height = Math.min(Math.max(Number(form.storeyHeight) || 3, 2.4), 6)
  // The walls that were drawn, over the plan made from them. Once the plan has another size they no longer match.
  const [ox, oy] = (form.sketchAt || 'none').split(',').map(Number)
  const moved = Number.isNaN(ox) ? [] : wallsOf(form.sketch).map(([x1, y1, x2, y2]) => [x1 - ox, y1 - oy, x2 - ox, y2 - oy])
  const fits = (gaps: number[], ends: number[]) => Math.abs(Math.max(...ends) - gaps.reduce((a, b) => a + b, 0)) < 0.35
  const drawn = moved.length && fits(grid.xs, moved.flatMap((w) => [w[0], w[2]])) && fits(grid.ys, moved.flatMap((w) => [w[1], w[3]])) ? moved : []
  const likeness = (s: number) => JSON.stringify([grid.xs.map((_, i) => grid.ys.map((_, j) => isRoom(grid, i, j, s))),
    [grid.splits, grid.partitions, grid.balconies].map((r) => Object.entries(r).filter(([k]) => k.endsWith(`,${s}`)).map(([k, v]) => [k.slice(0, k.lastIndexOf(',')), v]).sort())])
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
              </div>
            )}
            <Plan grid={grid} level={level} loads={loads} picked={picked} onPick={setPicked} onGrid={setGrid} tool={tool} wide={wide} wholeLine={wholeLine} sketch={drawn} say={say} />
            <p className="row-note" role="status">{said ?? (tool === 'balcony' && level === 1 ? 'Balconies start on the 1st floor. Open a higher floor first.'
              : tool === 'split' && wholeLine ? 'Tap a room to put a line of columns through it. Tap an × in a circle to take that line out.' : HELP[tool])}</p>
            <div className="plan-extras">
              <NumberField name="storeyHeight" label="Floor to floor" unit="m" error={errors.storeyHeight} {...p} />
              <NumberField name="footDepth" label="Footing depth" unit="m" hint="Below the ground" error={errors.footDepth} {...p} />
              {differs && (
                <button type="button" className="secondary" onClick={() => { setGrid(repeatUp(grid, level), `Copied the ${floorName(level).toLowerCase()} floor to all above`); say('Every floor above is now the same as this one.') }}>Copy this floor to all above</button>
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
                <Scene grid={grid} storeyHeight={height} footDepth={Math.min(Math.max(Number(form.footDepth) || 1.5, 0.5), 5)} level={level} below={open3d} loads={loads} picked={picked} walls={walls}
                  onPick={(part, on) => { setLevel(on); if (part) { setPicked(part); setTool('loads'); say(null) } }} />
              </Suspense>
            ) : <div className="scene waiting">Getting ready…</div>}
            <p className="row-note">Drag sideways to turn, pinch or scroll to zoom. Tap a floor to open its plan; its slab is blue. Columns go from green to red as their load grows.</p>
          </section>
          {loads && <Part loads={loads} grid={grid} picked={picked} level={level} open={open} onSize={onSize} onGrid={setGrid} />}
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
