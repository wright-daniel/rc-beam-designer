import { Suspense, lazy, useCallback, useEffect, useMemo, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { flushSync } from 'react-dom'
import { ApiError, buildingIdeas, buildingLoads, describeBuilding, designBuilding, earthquakeImpact, findFixes, isDesigned, rearrangeBuilding, rehouse, sketchBuilding } from './api'
import type { BuildingDesign, BuildingInput, BuildingLoads, Fixes as Fixed, FixProgress, Idea, Impacts, Changes, Member, Part, ReportMeta, Sketched, Spacing } from './api'
import { Checks, Legend } from './Checks'
import { Fixes } from './Fixes'
import { Cheaper } from './Cheaper'
import { statusOf } from './stage'
import { ColumnRange } from './ColumnRange'
import { LayoutPreview } from './LayoutPreview'
import type { Seen } from './LayoutPreview'
import { Layouts } from './Layouts'
import { shownOf, tinted } from './preview'
import { Downloads, Facts, Fold, PanelHead, StatusLine, Tabs } from './Dash'
import { LEVELS, about, facts, heaviest, levelOf, panel } from './dashboard'
import type { Known, Level, Tab } from './dashboard'
import { BALCONY_RANGE, MAX_FLOORS, NEW_BALCONY, floorName, gridOf, gridText, piecesOf, heightsOf, isRoom, listOf, removeRooms, repeatUp, roomAt, roomName, liftIn, liftWishes, setFloors, setLift, setStair, setTank, slantsOf, spots, stairIn, stairStoreys, stairWishes, storeys, tankIn } from './grid'
import type { Dir, Grid, LiftWish, Pick, Room, StairWish, TankWish } from './grid'
import { MOST_LIFTS, isLift, keptAt, roomOf, turns } from './placing'
import type { Drop, Standing } from './placing'
import { Borehole } from './Borehole'
import { Foundations } from './Foundations'
import { failing, freshFoundation, ordinary, pitDepth, standsOn, underPits, whyFails, whyPiles } from './fresh'
import { boresInput, layersInput } from './layers'
import { Inspector } from './Inspector'
import { litOf, route } from './loadPath'
import { PartCard } from './PartCard'
import type { Trial } from './PartCard'
import { Plan } from './Plan'
import type { Edit, Tool } from './Plan'
import { SITES, SOIL_KINDS, USES, WALLS } from './names'
import { SaveRow } from './Project'
import { inBox, undoKey, useKeys } from './keys'
import { Sketch } from './Sketch'
import type { Mark } from './Sketch'
import { CONCRETE, LIMITS, STEEL, fmt, readErrors } from './shared'
import type { Form, PageProps } from './shared'
import { partsOf } from './status'
import { toast } from './toast'
import { NumberBox, NumberField, SelectField } from './ui'
import { floorsOf, floorsText, planOf, wallsOf } from './walls'
import { designOnly } from './versions'

import type { View3d } from './Scene'
import { BarList } from './BarList'
import { ConstructionCost } from './ConstructionCost'
import { Versions } from './Versions'
import { ALL_IN, CITIES, COST_FIELDS, ELSEWHERE, placeOf, PERCENTS, estimate, todayText } from './cost'

const ShakeView = lazy(() => import('./ShakeView'))

const DEFAULTS: Form = {
  text: '', xs: '4,3.5,4', ys: '4,4.5', off: '', open: '', splits: '', partitions: '', balconies: '', bumps: '', slants: '', sizes: '', sketch: '', sketchFloors: '', sketchAt: '', sketchUsed: '', footDepth: '1.5', floors: '2', storeyHeight: '3', use: 'home', walls: 'brick', zone: 'III', soil: 'auto', sbc: '',
  heights: '', goneColumns: '', goneBeams: '', stairs: '', lifts: '', tanks: '', wind: '', site: 'few', cyclone: 'no', ties: 'auto', feet: 'held', footSizes: 'own', tieSet: '', foot: 'auto', pileDia: '', pileLength: '', pileSafe: '', pilePull: '', pilePush: '', layers: '', bores: '', boreName: '', borePlace: '', boreDate: '', boreFile: '', boreRead: '', layersOk: '', wallOut: '', wallIn: '', inner: 'usual', fck: '25', fy: '500', mode: 'guided',
  edgeLeft: '', edgeTop: '', edgeRight: '', edgeBottom: '',
  soilKind: 'unknown', sbcSource: 'report', sbcNet: '', water: '', settlement: '', salts: '', slope: '', soilRef: '', soilNotes: '',
  rateConcrete: '', rateSteel: '', rateForm: '', rateSpill: '', rateLaps: '',
  quotes: '', city: '', town: '', nearCity: '', mix: '', delivery: '', overhead: '', tax: '', contingency: '',
}
/** For buildings saved before these boxes existed: what was assumed then. */
const BEFORE: Form = { inner: 'beams', soilKind: '', sbcSource: 'own', soil: 'medium' }

const USUAL_WALLS: Record<string, [number, number]> = { brick: [230, 115], block: [200, 100] }
const INNER: Record<string, string> = { usual: 'Not decided yet (usual amount)', many: 'Many small rooms', none: 'None, open floor', beams: 'One on every inner beam' }
const SOURCES: Record<string, string> = { report: 'A soil report', own: 'My own figure', layers: 'Worked out from the soil layers' }
/** Free ground up to the plot line, in the order the engine wants. */
const EDGES = [['edgeLeft', 'Left side'], ['edgeTop', 'Top side'], ['edgeRight', 'Right side'], ['edgeBottom', 'Bottom side']] as const
const FEET_HELD: Record<string, string> = { held: 'Held firmly', soil: 'Also on soil that gives way' }
const FOOT_SIZES: Record<string, string> = { own: 'Each as small as it can be', few: 'Three sizes at most: easier to build' }
const NETS: Record<string, string> = { yes: 'Net: on top of the soil’s own weight', no: 'Gross: everything together' }
const FEET: Record<string, string> = { auto: 'Automatic: join them, or a raft if needed', raft: 'Raft: one slab under everything', pile: 'Piles: deep posts, for very weak soil', aim: 'Piles to firmer ground: an estimate to prove', x: 'Join across the plan only', y: 'Join down the plan only', single: 'Keep one under each column' }
const TIES: Record<string, string> = { auto: 'Where they are needed', all: 'Between all columns', own: 'Only the ones I place' }
const WINDS = [33, 39, 44, 47, 50, 55].map(String)
const SOIL: Record<string, string> = { auto: 'From the kind of soil', hard: 'Rock or hard', medium: 'Medium', soft: 'Soft' }

const markOf = (s: string) => { let h = 5381; for (let n = 0; n < s.length; n += 1) h = (h * 33 + s.charCodeAt(n)) >>> 0; return h.toString(36) }

type Pick2 = { kind: Part['kind']; id: string; storey?: number }

function toInput(f: Form): BuildingInput {
  const n = (k: string) => Number(f[k])
  const maybe = (k: string) => (f[k] ? n(k) : null)
  const g = gridOf(f), t = gridText(g)
  const list = (k: string) => listOf(t, k) as number[][]
  return {
    xs: g.xs, ys: g.ys, sizes: g.sizes, off: list('off'), open: list('open'), splits: listOf(t, 'splits'), partitions: list('partitions'), balconies: listOf(t, 'balconies'), bumps: listOf(t, 'bumps'), slants: listOf(t, 'slants'),
    footDepth: n('footDepth'), floors: n('floors'), storeyHeight: n('storeyHeight'), use: f.use, walls: f.walls, zone: f.zone, soil: f.soil,
    sbc: maybe('sbc'), sbcSource: f.sbcSource || null, sbcNet: f.sbcNet || null, soilKind: f.soilKind || null, water: maybe('water'), settlement: maybe('settlement'), salts: f.salts || null, slope: f.slope || null,
    heights: list('heights'), goneColumns: list('goneColumns'), goneBeams: listOf(t, 'goneBeams'), stairs: listOf(t, 'stairs'), lifts: listOf(t, 'lifts'), tanks: listOf(t, 'tanks'), wind: maybe('wind'), site: f.site || null, cyclone: f.cyclone || null, ties: f.ties || 'auto', feet: f.feet === 'soil' ? 'soil' : null, footSizes: f.footSizes === 'few' ? 'few' : null, tieSet: listOf(t, 'tieSet'), wallOut: maybe('wallOut'), wallIn: maybe('wallIn'), inner: f.inner, fck: n('fck'), fy: n('fy'), foot: f.foot || 'auto', pileDia: maybe('pileDia'), pileLength: maybe('pileLength'), pileSafe: maybe('pileSafe'), pilePull: maybe('pilePull'), pilePush: maybe('pilePush'), layers: f.layersOk === 'yes' ? layersInput(f.layers) : [], boreName: f.layersOk === 'yes' ? f.boreName || null : null, borePlace: f.layersOk === 'yes' ? f.borePlace || null : null, bores: f.layersOk === 'yes' ? boresInput(f) : [], edges: EDGES.map(([k]) => maybe(k)),
  }
}

/** Form text for whatever fields the engine wants to set. */
function fromEngine(set: Partial<BuildingInput>): Form {
  return Object.fromEntries(Object.entries(set).map(([k, v]) => [k,
    k === 'sizes' ? Object.entries(v as BuildingInput['sizes']).map(([id, s]) => `${id}:${s.join('x')}`).join(';')
      : Array.isArray(v) ? v.map(String).join(k === 'xs' || k === 'ys' ? ',' : ';') : String(v)]))
}

/** One thing done, and the form after it. */
interface Step { label: string; key?: string; form: Form
  /** A version was kept or opened here. */
  base?: true }

const text = (c: Changes): Form => Object.fromEntries(Object.entries(c).map(([k, v]) => [k, String(v)]))

const VIEWS: Record<View3d, string> = { all: 'Everything', frame: 'Structure', ground: 'Foundations', problems: 'Problems' }
const TOOLS: Record<Tool, string> = { loads: 'Parts', rooms: 'Rooms', split: 'Split', balcony: 'Balcony', stair: 'Stairs', lift: 'Lift', tank: 'Tank' }
const HELP: Record<Tool, string> = {
  loads: 'Tap a part to see its checks, change its size or take it out. Type a size in the boxes, or drag a circle to move that line of columns. Press Delete to take out the chosen part, and tap a dashed part to put it back. Drag a stair or lift to move it.',
  rooms: 'Tap + to add a room, inside or outside the plan. Tap × to remove one.',
  split: 'Tap a room to split it. Tap it again to join the parts. Leave the box empty for the middle.',
  balcony: 'Tap + on an outer wall to hang a balcony there. No columns are added.',
  stair: 'Tap a room to put a stair in it. The steps, landing and opening are worked out for you. Tap × to remove one.',
  lift: 'Tap a room to put a lift in it, from the ground to the top floor. The well, pit and weight are worked out for you. Tap × to remove it.',
  tank: 'Tap a room with no floor above it to put a water tank on its roof. It gets enough for one day, and stands on the beams. Tap × to remove it.',
}

/** What a change reaches: this floor, or the others as well. */
const REACH: Record<Exclude<Tool, 'loads'>, string> = { rooms: 'With floors below or above', split: 'Every floor', balcony: 'Every floor', stair: 'All the way up', lift: '', tank: '' }

const FIELD: Record<string, string> = {
  storeyHeight: 'Usual floor height', footDepth: 'Footing depth', sbc: 'Safe bearing capacity', use: 'Used as', walls: 'Walls', zone: 'Earthquake zone', wind: 'Wind speed', site: 'Around the building', cyclone: 'Cyclone coast', soil: 'Soil for earthquakes',
  wallOut: 'Outer walls', wallIn: 'Inner walls', inner: 'Inner walls', fck: 'Concrete', fy: 'Steel', mode: 'Way of working', soilKind: 'Kind of soil', sbcSource: 'Soil strength from', sbcNet: 'What the soil strength counts', water: 'Ground water',
  settlement: 'Settlement', foot: 'Kind of footings', pileDia: 'Pile width', pileLength: 'Pile length', pileSafe: 'Safe load of a pile', pilePull: 'Safe pull on a pile', pilePush: 'Safe sideways push on a pile', layersOk: 'Borehole layers used', ties: 'Beams in the ground', feet: 'Column feet in an earthquake', footSizes: 'Sizes of the footings', ...Object.fromEntries(EDGES.map(([k, name]) => [k, `Room outside, ${name.toLowerCase()}`])), salts: 'Salts in the soil', slope: 'Slope', soilRef: 'Soil report', soilNotes: 'Soil notes',
  ...Object.fromEntries([...Object.values(ALL_IN), ...Object.values(PERCENTS)].map((r) => [r.field, r.label])),
  quotes: 'My prices', city: 'Where you build', town: 'Your town', nearCity: 'Nearest price list', mix: 'How concrete is made', delivery: 'Delivery',
}
/** Boxes that hold a list, for the comparison of versions. */
const LISTS: Record<string, string> = { xs: 'Gaps across, m', ys: 'Gaps down, m', heights: 'Floors with their own height', sizes: 'Parts sized by hand', splits: 'Rooms split by a beam', open: 'Openings in floors', off: 'Rooms left out', partitions: 'Inner walls drawn', balconies: 'Balconies', slants: 'Slanted walls', stairs: 'Stairs', lifts: 'Lifts', tanks: 'Water tanks', goneColumns: 'Columns taken out', goneBeams: 'Beams taken out', tieSet: 'Beams in the ground set by hand' }
const NO_SAY = ['mode', 'soilNotes']
/** A box of the form and what is in it, in words. */
function says(k: string, v: string): [string, string] | null {
  if (k === 'floors') return ['Floors', v]
  if (k === 'xs' || k === 'ys') return [LISTS[k], v.replaceAll(',', ', ')]
  if (LISTS[k]) return [LISTS[k], v ? `${v.split(';').filter(Boolean).length}` : 'none']
  return FIELD[k] && !NO_SAY.includes(k) ? [FIELD[k], SHOWN[k]?.[v] ?? v] : null
}
const SHOWN: Record<string, Record<string, string>> = { use: USES, walls: WALLS, soil: SOIL, inner: INNER, soilKind: SOIL_KINDS, sbcSource: SOURCES, sbcNet: NETS, foot: FEET, ties: TIES, feet: FEET_HELD, footSizes: FOOT_SIZES, mode: LEVELS }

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

export function BuildingPage({ saved, onChange, note, active, onSave, onSend }: PageProps) {
  const [form, setForm] = useState<Form>(() => ({ ...DEFAULTS, ...(saved?.form && !saved.form.inner ? BEFORE : {}), ...saved?.form }))
  const [meta, setMeta] = useState<ReportMeta>(() => ({ member: 'House 1', ...saved?.meta }))
  const [first, setLoads] = useState<BuildingLoads | null>(null)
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
  const [ground, setGround] = useState(false)
  /** A new stair goes from the ground to the top floor, not only up from the open floor. */
  const [allUp, setAllUp] = useState(true)
  const [wholeLine, setWholeLine] = useState(false)
  const [way, setWay] = useState<'words' | 'sketch'>('words')
  /** Storey being drawn; 0 is the drawing that every floor follows. */
  const [drawing, setDrawing] = useState(0)
  const [spacing, setSpacing] = useState<Spacing>('usual')
  /** What the app made of the drawing, until it is used or the drawing changes. */
  const [offer, setOffer] = useState<{ of: string; made?: Sketched; failed?: { message: string; marks: number[][]; storey: number | null } } | null>(null)
  const [onPaper, setOnPaper] = useState(false)
  const [ideas, setIdeas] = useState<Idea[]>([])
  const [{ steps, now }, setHistory] = useState<{ steps: Step[]; now: number }>(() => ({ steps: [{ label: 'Start', form }], now: 0 }))
  const planCard = useRef<HTMLElement>(null)
  const inspector = useRef<HTMLDivElement>(null)
  const [walls, setWalls] = useState(false)
  const [show3d, setShow3d] = useState<View3d>('all')
  const [compare, setCompare] = useState(false)
  /** Another column layout in the 3D view, for the design it is compared with. Only looked at, not used. */
  const [seen, setSeen] = useState<{ of: string; look: NonNullable<Seen> } | null>(null)
  const [quake, setQuake] = useState(false)
  const [tab, setTab] = useState<Tab>('design')
  /** The 3D view is made when it is first looked at, and then kept. */
  const [been3d, setBeen3d] = useState(false)
  const view3d = useRef<HTMLElement>(null)
  useEffect(() => {
    if (been3d || !view3d.current) return
    const near = new IntersectionObserver((seen) => { if (seen.some((x) => x.isIntersecting)) setBeen3d(true) }, { rootMargin: '150px' })
    near.observe(view3d.current)
    return () => near.disconnect()
  }, [been3d])
  /** What the earthquake asks of each part, for the design it was worked out from. */
  const [impact, setImpact] = useState<{ of: BuildingDesign; got: Impacts } | null>(null)
  /** Follow the load of the chosen part down to the soil. */
  const [follow, setFollow] = useState(false)
  const [heard, setHeard] = useState<string | null>(null)
  /** Turns left in which the footings may still go deeper by themselves, because a change put them in the way of a lift pit. */
  const deepen = useRef(0)
  /** Structures from the drawing that are worked out already, by drawing, choices and spacing. */
  const ready = useRef(new Map<string, { set: Partial<BuildingInput>; lost: number; design: BuildingDesign }>())
  const [taking, setTaking] = useState(false)
  const turn = useRef(0)
  useEffect(() => { onChange({ form, meta }) }, [form, meta, onChange])

  const { text: words, sketch: _sketch, sketchFloors: _own, sketchAt: _at, sketchUsed: _used, mode, soilRef: _ref, soilNotes: _notes, boreDate: _date, boreFile: _file, boreRead: _read, ...rest } = form
  const shape = Object.fromEntries(Object.entries(rest).filter(([k]) => !COST_FIELDS.includes(k)))
  const who = levelOf(mode)
  const pro = who === 'engineer'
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
    }, isDesigned(toInput(JSON.parse(key))) ? 0 : 300)
    return () => { live = false; clearTimeout(wait) }
  }, [key])
  const design = designed?.key === key ? designed.design : null
  // The design makes some parts bigger and finds the strap beams, so its loads are the final ones.
  const loads = design?.loads ?? first
  const parts = useMemo(() => partsOf(design?.parts ?? []), [design])

  useEffect(() => {
    let live = true
    const wait = setTimeout(() => {
      buildingIdeas(toInput(JSON.parse(key))).then((found) => { if (live) setIdeas(found) }, () => { if (live) setIdeas([]) })
    }, 500)
    return () => { live = false; clearTimeout(wait) }
  }, [key])

  /** Make a change and add it to the steps. Steps that were undone are dropped. */
  function commit(label: string, change: Form, key?: string, base?: true) {
    const next = { ...form, ...change }
    deepen.current = 'footDepth' in change ? 0 : 3
    setForm(next)
    setHistory(({ steps, now }) => {
      const kept = steps.slice(0, now + 1)
      if (key && kept[now].key === key) kept[now] = { label, key, form: next }
      else kept.push({ label, key, form: next, base })
      const list = kept.slice(-60)
      return { steps: list, now: list.length - 1 }
    })
  }
  function go(k: number) {
    deepen.current = 0
    setForm((f) => ({ ...steps[k].form, text: f.text }))
    setHistory({ steps, now: k })
    setPicked(null)
    say(`${k < now ? 'Went back to' : 'Went forward to'}: ${steps[k].label}.`)
  }
  const lastBase = steps.slice(0, now + 1).findLastIndex((s) => s.base)
  const stepsSince = steps.slice(Math.max(lastBase, 0) + 1, now + 1).map((s) => s.label)
  const set = (k: string, v: string) => commit(`${FIELD[k] ?? k}: ${SHOWN[k]?.[v] ?? v}`, { [k]: v }, `field-${k}`)
  const level = Math.min(at, grid.floors)
  const setGrid: Edit = (g, label, key) => {
    commit(label, gridText(g), key)
    // Rooms and lines change names when the plan changes shape.
    if (g.xs.length !== grid.xs.length || g.ys.length !== grid.ys.length) setPicked(null)
  }
  function onSize(id: string, size: number[] | null) {
    const { [id]: _, ...rest } = grid.sizes
    const name = id.replace('/s', ' (extra beam)').replace(/\/[te]$/, ' (in the ground)')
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
  /** Fixes, and then each one designed in full, so that applying it shows its result at once. */
  const findFor = useCallback(async (live: () => boolean, show: (f: Fixed) => void, onTurn: (p: FixProgress) => void) => {
    const now = JSON.parse(key) as Form
    const found = await findFixes(toInput(now), live, onTurn)
    if (!found) return
    show(found)
    for (const set of [found.plan?.set, ...found.issues.map((i) => i.options[0]?.set)]) {
      if (set && live()) await designBuilding(toInput({ ...now, ...fromEngine(set) }), live, 'ahead')
    }
  }, [key])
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
  const mainFor = (p: Pick2): Pick => (p.kind === 'footing' ? { kind: 'column', id: p.id.split('/')[0].split('-')[0] } : p.kind === 'core' ? { kind: 'lift', id: p.id.replace(/w$/, 'e') } : { kind: p.kind, id: p.id })
  function show(p: Pick2) {
    const stair = p.kind === 'stair' && loads?.stairs.find((s) => s.id === p.id)
    if (stair && !stair.levels.some((l) => l.level === level)) setLevel(stair.levels[0].level)
    if (p.storey) setLevel(p.storey)
    setGround(p.kind === 'tie' || p.kind === 'footing')
    setPicked(mainFor(p))
    setTool('loads')
    goTo('design', 'design')
  }
  // The drawings: one for every floor, and those of floors that differ.
  const ownPlans = floorsOf(form.sketchFloors)
  const planFor = (n: number) => planOf(form.sketch, ownPlans, n)
  const drawnFloor = Math.min(drawing, grid.floors)
  const paper = drawnFloor ? planFor(drawnFloor) : form.sketch
  const drawings = JSON.stringify([form.sketch, form.sketchFloors, grid.floors])
  // The drawing the structure was made from, as a short mark.
  const drawnMark = markOf(JSON.stringify([form.sketch, form.sketchFloors]))
  const outdated = !!form.sketchUsed && !!form.sketchAt && form.sketchUsed !== drawnMark && !!(form.sketch || form.sketchFloors)
  const offered = offer?.of === drawings ? offer : null
  function draw(v: string, label: string, key?: string) {
    if (!drawnFloor) return commit(label, { sketch: v }, key)
    commit(`${label}, ${floorName(drawnFloor).toLowerCase()} floor`, { sketchFloors: floorsText({ ...ownPlans, [drawnFloor]: v }) }, key && `${key}-${drawnFloor}`)
  }
  /** The same rooms on other columns, designed in full. */
  async function spaced(s: Spacing | number[], live: () => boolean) {
    const set = await rearrangeBuilding(toInput(form), s)
    return set && underPits(toInput(form), set, (b) => designBuilding(b, live, 'ahead'))
  }
  const designSpaced = async (s: Spacing | number[], live: () => boolean) => (await spaced(s, live))?.design ?? null
  /** Opens the comparison under the 3D view. */
  function compareLayouts() {
    setCompare(true)
    setQuake(false)
    setPicked(null)
    setFollow(false)
    goTo('explore', 'explore')
  }
  function endCompare() {
    setCompare(false)
    setSeen(null)
  }
  async function takeSpaced(s: Spacing | number[]) {
    const set = await rearrangeBuilding(toInput(form), s)
    if (!set) return
    commit('Columns set out again', fromEngine(set))
    setPicked(null)
    endCompare()
    toast('Columns set out again.', { label: 'Undo', go: () => back.current() })
  }
  function openTab(to: Tab) {
    setTab(to)
    if (to === 'design') setQuake(false)
    if (to === 'design' || to === 'review') endCompare()
  }
  /** Open a step, and one of its folds. */
  function goTo(to: Tab, id: string) {
    flushSync(() => openTab(to))
    const at = document.getElementById(id)
    if (at instanceof HTMLDetailsElement) at.open = true
    at?.scrollIntoView({ behavior: 'smooth', block: 'start' })
  }
  /** One part with another size, in the whole building. */
  const tryOne = (id: string, size: number[], live: () => boolean) =>
    designBuilding(toInput({ ...form, ...gridText({ ...grid, sizes: { ...grid.sizes, [id]: size } }) }), live, 'ahead')
  const priced = (d: BuildingDesign) => estimate(d.loads.quantities!, form, todayText()).total
  const drawnPlans = () => Array.from({ length: grid.floors }, (_, k) => wallsOf(planFor(k + 1)))
  // Everything but the layout that decides how the choices compare.
  const basis = JSON.stringify([form.storeyHeight, form.heights, form.footDepth, form.use, form.walls, form.wallOut, form.wallIn, form.zone, form.wind, form.site, form.cyclone, form.soil, form.sbc, form.soilKind, form.water, form.fck, form.fy, form.lifts, form.stairs, form.tanks, form.foot, form.feet, form.footSizes, form.pileDia, form.pileLength, form.pileSafe, form.pilePull, form.pilePush, form.layersOk && [form.layers, form.bores], ...EDGES.map(([k]) => form[k])])
  async function make(spacing: Spacing) {
    setSpacing(spacing)
    try {
      const made = await sketchBuilding(drawnPlans(), spacing)
      setOffer({ of: drawings, made })
    } catch (err) {
      const e = err instanceof ApiError ? err.fields[0] : null
      const storey = e?.storey ?? null
      setOffer({ of: drawings, failed: { message: e?.message ?? 'The engine is not ready yet. Try again in a few seconds.', marks: e?.marks ?? [], storey } })
      if (storey && storey in ownPlans) setDrawing(storey)
    }
  }
  /** The changes of a drawing with the stairs and lifts that are there now, and how many of those have no room in it. */
  async function withStairs({ changes, origin }: Sketched): Promise<{ set: Partial<BuildingInput>; lost: number }> {
    if (!form.stairs && !form.lifts && !form.tanks) return { set: changes, lost: 0 }
    const was = form.sketchAt.split(',').map(Number)
    const shift: [number, number] = was.length === 2 ? [origin[0] - was[0], origin[1] - was[1]] : [0, 0]
    const { set, lost } = await rehouse(toInput(form), changes, shift).catch(() => ({ set: { stairs: [], lifts: [], tanks: [] }, lost: -1 }))
    return { set: { ...changes, ...set }, lost }
  }
  /** A drawn structure on its own foundation, designed in full. The table and "Use this structure" share the answer. */
  async function founded(s: Spacing, live: () => boolean) {
    const of = `${drawings}${basis}${s}`
    const had = ready.current.get(of)
    if (had) return had
    const { set, lost } = await withStairs(await sketchBuilding(drawnPlans(), s))
    const input = toInput({ ...form, ...fromEngine(set) })
    const got = await freshFoundation(input, (b) => designBuilding(b, live, 'ahead'))
    if (!got) return null
    const all = { set: { ...set, ...got.set }, lost, design: got.design }
    ready.current.set(of, all)
    return all
  }
  async function accept(made: Sketched) {
    setTaking(true)
    const got = await founded(spacing, () => true).catch(() => null)
    setTaking(false)
    if (!got) return toast('This could not be worked out. Try again.')
    const { set, lost } = got
    const origin = made.origin
    const foot = set.foot ?? form.foot
    const said = [
      foot === 'pile' ? whyPiles(got.design) : foot !== form.foot ? `This building has its own foundation now: ${standsOn(got.design).toLowerCase()}.` : '',
      set.footDepth && set.footDepth !== Number(form.footDepth) ? `The footings are ${set.footDepth} m deep, under the lift pit.` : '',
      !lost ? '' : lost < 0 ? 'The stairs, lifts and tanks could not be carried over. Put them in again.' : `${lost === 1 ? 'A stair, lift or tank fits' : `${lost} stairs, lifts or tanks fit`} in no room of the new plan. Put ${lost === 1 ? 'it' : 'them'} in again where you want.`,
    ].filter(Boolean)
    if (said.length) toast(said.join(' '), { label: 'Undo', go: () => back.current() })
    commit('Structure from the drawing', { ...fromEngine(set), sketchAt: origin.join(','), sketchUsed: drawnMark })
    setOffer(null)
    setPicked(null)
    setTool('loads')
    setLevel(Math.max(drawnFloor, 1))
    say('Made from your drawing. The dashed lines are the walls you drew.')
    planCard.current?.scrollIntoView({ behavior: 'smooth', block: 'start' })
  }
  // The drawing for every floor is read once, as storey 1; circles show on the floor they belong to.
  const marks: Mark[] = offered?.failed ? offered.failed.marks.map((at) => ({ at, bad: true }))
    : (offered?.made?.marks ?? []).filter((m) => m.storey === Math.max(drawnFloor, 1) || (m.storey === 1 && planFor(1) === paper)).map(({ at }) => ({ at, bad: false }))

  /** Put a stair in a room, or change it, if the engine finds that it fits. Says why if not. */
  async function tryStair(r: Room, on: number[], wishes: StairWish[], label: string, done?: string, from = grid): Promise<boolean> {
    let why: string | undefined
    try {
      for (const wish of wishes) {
        const next = setStair(from, r, on, wish)
        const { back } = await buildingLoads(toInput({ ...form, ...gridText(next) }))
        const no = back.find((b) => /^The (stair in|lift in|tank on) /.test(b) && !loads?.back.includes(b))
        if (!no) {
          setGrid(next, label)
          if (done) say(done)
          return true
        }
        why ??= no.slice(no.indexOf(': ') + 2)
      }
    } catch {
      why = 'this could not be worked out. Check the boxes marked red, then try again.'
    }
    toast(`That stair does not fit here: ${why ?? 'the room is too small.'}`)
    return false
  }
  function onStair(r: Room) {
    const name = roomName(r)
    const had = stairIn(grid, r, level)
    if (had) {
      const on = levels.filter((s) => (allUp ? stairIn(grid, roomAt(grid, r.i, r.j, s), s) : s === level))
      setGrid(on.reduce((g, s) => setStair(g, roomAt(g, r.i, r.j, s), [s], null), grid), `Removed the stair in ${name}`)
      return say('Stair removed. The floor is whole again.')
    }
    const on = allUp ? stairStoreys(grid, r).filter((s) => JSON.stringify(roomAt(grid, r.i, r.j, s)) === JSON.stringify(r)) : [level]
    if (!on.length) return say('Another floor has a room of a different size here. Choose “Only from this floor”.')
    void tryStair(r, on, stairWishes(grid, r, on[0]), `Stair in ${name}`, 'Stair added, with its opening in the floor above. Under Parts, drag it to where you want it, or tap it to turn or change it.')
  }

  /** Put a lift in a room, or change it, if the engine finds that it fits. Says why if not. */
  async function tryLift(r: Room, wishes: LiftWish[], label: string, done?: string, from = grid): Promise<boolean> {
    let why: string | undefined
    try {
      for (const wish of wishes) {
        const next = setLift(from, r, wish)
        const { back } = await buildingLoads(toInput({ ...form, ...gridText(next) }))
        const no = back.find((b) => /^The (stair in|lift in|tank on) /.test(b) && !loads?.back.includes(b))
        if (!no) {
          setGrid(next, label)
          if (done) say(done)
          return true
        }
        why ??= no.slice(no.indexOf(': ') + 2)
      }
    } catch {
      why = 'this could not be worked out. Check the boxes marked red, then try again.'
    }
    toast(`That lift does not fit here: ${why ?? 'the room is too small.'}`)
    return false
  }
  function onLift(r: Room) {
    const name = roomName(r)
    if (liftIn(grid, r)) {
      setGrid(setLift(grid, r, null), `Removed the lift in ${name}`)
      return say('Lift removed. The floors are whole again.')
    }
    void tryLift(r, liftWishes(grid, roomAt(grid, r.i, r.j, 1)), `Lift in ${name}`, 'Lift added on every floor. Under Parts, drag it to where you want it, or tap it to turn it or to put more lifts beside it. If its pit meets a footing, the footings go deeper.')
  }

  const wishFor = (s: Standing) => grid[isLift(s) ? 'lifts' : 'stairs'][isLift(s) ? s.bay.join(',') : `${s.bay.join(',')},${s.levels[0].level}`]
  /** Give a stair or lift that stands already another place, here or in another room. */
  async function onPlace(s: Standing, to: Drop) {
    const was = wishFor(s)
    if (!was) return
    const old = roomOf(s), r = to.room, name = roomName(r)
    const same = old.i === r.i && old.j === r.j
    const at = keptAt(to.start, to.zone, to.across)
    if (same && to.end === s.end && Math.abs(to.start - s.start) < 0.01) return say('It stays where it was.')
    let ok: boolean
    if (isLift(s)) {
      const without = setLift(grid, old, null)
      const there = to.joins ? grid.lifts[liftIn(grid, r)!] : null
      const count = (there?.count ?? 1) + (s.count ?? 1)
      if (there && count > MOST_LIFTS) return say(`At most ${MOST_LIFTS} lifts stand side by side.`)
      ok = there ? await tryLift(r, [{ ...there, count }], `${count} lifts side by side in ${name}`, `Now ${count} lifts stand side by side in one well.`, without)
        : await tryLift(r, [{ ...(was as LiftWish), end: to.end, at }], `Moved the lift in ${name}`, 'Lift moved. The building is being checked again.', without)
    } else {
      const on = s.levels.map((l) => l.level)
      ok = await tryStair(r, on, [{ ...(was as StairWish), end: to.end, at }], `Moved the stair in ${name}`, 'Stair moved. The building is being checked again.', setStair(grid, old, on, null))
    }
    if (ok) setPicked({ kind: isLift(s) ? 'lift' : 'stair', id: `${name}/${isLift(s) ? 'e' : 'u'}` })
  }
  /** A quarter turn, or more if the next wall has no room for it. */
  async function onTurn(s: Standing): Promise<boolean> {
    const was = wishFor(s)
    if (!was) return false
    const r = roomOf(s), wishes = turns(grid, s).map((t) => ({ ...was, ...t }))
    const label = `Turned the ${isLift(s) ? 'lift' : 'stair'} in ${roomName(r)}`
    return isLift(s) ? tryLift(r, wishes as LiftWish[], label, 'Turned.') : tryStair(r, s.levels.map((l) => l.level), wishes as StairWish[], label, 'Turned.')
  }
  const standing = picked && (picked.kind === 'lift' ? loads?.lifts.find((l) => l.id === picked.id) : picked.kind === 'stair' ? loads?.stairs.find((l) => l.id === picked.id) : undefined)

  /** Put a water tank on a roof, or change it, if the engine finds that it fits. Says why if not. */
  async function tryTank(r: Room, wishes: TankWish[], label: string, done?: string): Promise<boolean> {
    let why: string | undefined
    try {
      for (const wish of wishes) {
        const next = setTank(grid, r, wish)
        const { back } = await buildingLoads(toInput({ ...form, ...gridText(next) }))
        const no = back.find((b) => /^The tank on /.test(b) && !loads?.back.includes(b))
        if (!no) {
          setGrid(next, label)
          if (done) say(done)
          return true
        }
        why ??= no.slice(no.indexOf(': ') + 2)
      }
    } catch {
      why = 'this could not be worked out. Check the boxes marked red, then try again.'
    }
    toast(`That tank does not fit here: ${why ?? 'the room is too small.'}`)
    return false
  }
  function onTank(r: Room) {
    const name = roomName(r)
    if (tankIn(grid, r)) {
      setGrid(setTank(grid, r, null), `Removed the water tank on ${name}`)
      return say('Water tank removed.')
    }
    void tryTank(r, [0, 1000, 500].map((litres) => ({ litres, kind: 'plastic' })), `Water tank on ${name}`, 'Water tank added on the roof. Under Parts, tap it to change its size or to make it of concrete.')
  }

  /** Take out the chosen part at once. Undo brings it back. */
  async function takeOut() {
    if (!picked) return
    const { kind, id } = picked
    const undo = { label: 'Undo', go: () => back.current() }
    const floor = `${floorName(level).toLowerCase()} floor`
    const done = (next: Grid, label: string, text: string) => { setGrid(next, label); setPicked(null); toast(text, undo) }
    const without = <T,>(r: Record<string, T>, key: string) => Object.fromEntries(Object.entries(r).filter(([k]) => k !== key)) as Record<string, T>
    const at = (name: string) => [name.charCodeAt(0) - 65, Number(name.slice(1)) - 1]
    const ends = id.replace(/\/.*/, '').split('-').map(at)
    const [i, j] = ends[0]
    if (kind === 'tie') {
      const tie = loads?.ties.find((t) => t.id === id)
      if (tie && !tie.at) return say('This strap beam holds the footing at the plot line. It goes away if you give that side more room under Ground.')
      return tie?.at && done({ ...grid, tieSet: { ...grid.tieSet, [tie.at.join(',')]: 0 } }, `Took out beam ${id.replace('/t', '')} in the ground`, 'Beam in the ground taken out. Tap its dashed line to put it back.')
    }
    if (kind === 'stair') {
      const stair = loads?.stairs.find((s) => s.id === id)
      return stair && done(setStair(grid, roomAt(grid, i, j, stair.levels[0].level), stair.levels.map((l) => l.level), null), `Removed the stair in ${id.replace('/u', '')}`, 'Stair removed. The floor is whole again.')
    }
    if (kind === 'lift') return done(setLift(grid, roomAt(grid, i, j, 1), null), `Removed the lift in ${id.replace('/e', '')}`, 'Lift removed. The floors are whole again.')
    if (kind === 'tank') return done(setTank(grid, roomAt(grid, i, j, level), null), `Removed the water tank on ${id.replace('/w', '')}`, 'Water tank removed.')
    if (kind === 'beam' && id.endsWith('/s') && !grid.splits[`${i},${j},${level}`]) return toast('This beam holds the stair or lift, so it has to stay. Remove the stair or lift instead.')
    if (id.endsWith('/d') || id.endsWith('/v')) return done({ ...grid, slants: Object.fromEntries(slantsOf(grid).filter((t) => t.beam !== id && t.slab !== id).map((t) => [t.key, true as const])) }, `Took out the slanted wall ${id.slice(0, -2)}`, 'The floor now ends at the straight beams behind it.')
    if (kind === 'slab') {
      const next = removeRooms(grid, roomAt(grid, i, j, level), level, false)
      return next ? done(next, `Removed room ${id}, ${floor}`, `Room ${id} removed on the ${floor}.`) : toast('A building needs at least one room.')
    }
    const past = `${ends[1]?.[1] === j ? 'x' : 'y'},${i},${j},${level}`
    if (kind === 'balcony' && grid.bumps[past]) return done({ ...grid, bumps: without(grid.bumps, past) }, `Took the floor back to the beam, ${floor}`, 'The floor now ends at the beam here.')
    if (kind === 'balcony') return done({ ...grid, balconies: without(grid.balconies, `${ends[1][1] === j ? 'x' : 'y'},${i},${j},${level}`) }, `Removed a balcony, ${floor}`, 'Balcony removed.')
    if (kind === 'beam' && id.endsWith('/s')) return done({ ...grid, splits: without(grid.splits, `${i},${j},${level}`) }, `Removed the extra beam in ${id.replace('/s', '')}, ${floor}`, 'Extra beam removed. The room is one slab again.')
    const beam = loads?.beams.find((b) => b.id === id)
    const next: Grid = kind === 'column' ? { ...grid, goneColumns: { ...grid.goneColumns, [`${i},${j}`]: 1 } }
      : { ...grid, goneBeams: { ...grid.goneBeams, ...piecesOf(i, j, ends[1][0], ends[1][1], level) } }
    if (beam && 'from' in beam && beam.long) return toast(`Beam ${id} holds up other beams, so it has to stay.`)
    try {
      const why = (await buildingLoads(toInput({ ...form, ...gridText(next) }))).back.find((b) => !loads?.back.includes(b))
      if (why) return toast(`This ${kind} has to stay: ${why.slice(why.indexOf(': ') + 2)}`)
    } catch {
      return toast('This could not be worked out. Check the boxes marked red, then try again.')
    }
    done(next, `Took out ${kind} ${id}${kind === 'beam' ? `, ${floor}` : ''}`, kind === 'column' ? `Column ${id} taken out. The beams beside it now span further; any part that turns red needs attention.`
      : `Beam ${id} taken out on the ${floor}. The slabs beside it are now one.`)
  }
  /** Tanks stand on roofs, so their tool opens the top floor. */
  function chooseTool(t: Tool) {
    setTool(t)
    if (t === 'tank' && !spots(grid).some(([i, j]) => storeys(grid, i, j) === level)) setLevel(grid.floors)
  }
  function step(way: -1 | 1) {
    if (!steps[now + way]) return toast(way < 0 ? 'Nothing more to undo.' : 'Nothing to redo.')
    toast(way < 0 ? `Undone: ${steps[now].label}.` : `Redone: ${steps[now + 1].label}.`)
    go(now + way)
  }
  const startCard = useRef<HTMLElement>(null)
  const back = useRef(() => {})
  useEffect(() => { back.current = () => step(-1) })
  // A change can put the footings in the way of a lift pit. They then go under it, unless their depth was just typed.
  useEffect(() => {
    if (!design || !deepen.current) return
    const deep = pitDepth(design), turns = deepen.current - 1
    deepen.current = 0
    if (!deep) return
    // oxlint-disable-next-line react/set-state-in-effect
    commit(`Footings ${deep} m deep, under the lift pit`, { footDepth: String(deep) })
    deepen.current = turns
    toast(`Footings are now ${deep} m deep, so that they lie under the lift pit.`, { label: 'Undo', go: () => back.current() })
  // Only a new design can ask for it.
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [design])
  const paperKeys = way === 'sketch' && onPaper
  useKeys(active, (e) => {
    const way = undoKey(e)
    if (way) return step(way)
    if (paperKeys || inBox(e.target) || e.ctrlKey || e.metaKey || e.altKey) return
    const k = e.key.toLowerCase()
    const to = ({ p: 'loads', r: 'rooms', s: 'split', b: 'balcony', t: 'stair', l: 'lift', w: 'tank' } as Record<string, Tool>)[k]
    if ((k === 'delete' || k === 'backspace') && picked) { e.preventDefault(); void takeOut() }
    else if (k === 'escape') { setPicked(null); setTool('loads') }
    else if (to) { chooseTool(to); setGround(false); say(null) }
    else if (k === '[' || k === ']') { setLevel(Math.min(Math.max(level + (k === ']' ? 1 : -1), 1), grid.floors)); say(null) }
  })

  async function describe(e: FormEvent) {
    e.preventDefault()
    try {
      const { changes, understood } = await describeBuilding(words)
      const { xs, ys, off, floors: count, ...rest } = changes
      const same = setFloors(grid, count ?? grid.floors)
      const fresh = { ...gridOf({}), floors: same.floors }
      const next = xs && ys ? { ...fresh, xs, ys, tall: Object.fromEntries((off ?? []).map(([i, j]) => [`${i},${j}`, 0])) } : same
      let change: Form = { ...gridText(next), ...text(rest as Changes), ...(xs ? { sketchAt: '' } : {}) }
      if (xs) {
        setHeard('Working out the foundation…')
        const got = await freshFoundation(toInput({ ...form, ...change }), (b) => designBuilding(b, () => true, 'ahead')).catch(() => null)
        change = { ...change, ...fromEngine(got ? got.set : ordinary(toInput({ ...form, ...change }))) }
        if (got?.set.foot === 'pile') toast(whyPiles(got.design))
      }
      if (understood.length) commit(`Described: ${words.slice(0, 40)}`, change)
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
  /** Another column layout, as the 3D view needs it. */
  async function lookSpaced(s: Spacing, live: () => boolean) {
    const got = await spaced(s, live)
    return got && shownOf(gridOf({ ...form, ...fromEngine(got.set) }), usual, got.design)
  }
  const [lowest, highest] = LIMITS.building.storeyHeight as number[]
  const levels = Array.from({ length: grid.floors }, (_, k) => k + 1)
  const unseen = useMemo(() => hidden.filter((n) => n <= grid.floors), [hidden, grid.floors])
  const only = (keep: (n: number) => boolean) => setHidden(levels.filter((n) => !keep(n)))
  const bad = design ? failing(design).length : 0
  const unproven = design?.parts.find((x) => x.estimate)
  const chosenFoot = ['raft', 'pile', 'aim'].includes(form.foot) || loads?.raft === 'walls'
  /** Back to footings under the columns, if they pass here. */
  async function goOrdinary() {
    setTaking(true)
    const got = await underPits(toInput(form), ordinary(toInput(form)), (b) => designBuilding(b, () => true, 'ahead')).catch(() => null)
    setTaking(false)
    if (!got) return toast('This could not be worked out. Try again.')
    if (failing(got.design).length > bad) return toast(`Ordinary footings do not pass here, so nothing was changed. ${whyFails(got.design)}`)
    commit('Ordinary footings', fromEngine(got.set))
    toast(`Now on: ${standsOn(got.design).toLowerCase()}.`, { label: 'Undo', go: () => back.current() })
  }
  const costs = useMemo(() => (design?.loads.quantities ? estimate(design.loads.quantities, form, todayText()) : null), [design, form])
  const known: Known = { form, loads, design, cost: costs }
  const status = statusOf(design, { missing: !!general || Object.keys(errors).length > 0, wind: !!form.wind })
  // A box with a mistake is never left inside a closed fold.
  useEffect(() => {
    for (const box of document.querySelectorAll('.fold .has-error')) for (let e = box.closest('details'); e; e = e.parentElement?.closest('details') ?? null) e.open = true
  }, [errors])
  const way3d = useMemo(() => (follow && picked && loads ? route(loads, parts, picked, level) : null), [follow, picked, loads, parts, level])
  const lit = useMemo(() => way3d && litOf(way3d), [way3d])
  const other = compare && seen?.of === key ? seen.look : null
  const otherParts = useMemo(() => other && partsOf(other.shown.design.parts), [other])
  const otherHeat = useMemo(() => other && tinted(other.diff, other.shown.design), [other])
  const shaking = quake && !!design?.loads.frame?.sway.directions.x.picture
  useEffect(() => {
    if (!shaking || !design || impact?.of === design) return
    let live = true
    earthquakeImpact(toInput(form), () => live).then((got) => { if (live && got) setImpact({ of: design, got }) }).catch(() => { if (live) toast('The effect on each part could not be worked out. Stop the earthquake and start it again.') })
    return () => { live = false }
  // The form belongs to the design that is shown: a change empties the design first.
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [shaking, design, impact])
  const hits = shaking && impact?.of === design ? impact!.got : null
  const usualWalls = USUAL_WALLS[form.walls]
  const innerOptions = [...Object.keys(INNER), ...(form.inner in INNER ? [] : [form.inner])]
  // The walls that were drawn, over the plan made from them. Once the plan has another size they no longer match.
  const [ox, oy] = (form.sketchAt || 'none').split(',').map(Number)
  const onSheet = (s: string) => Number.isNaN(ox) ? [] : wallsOf(s).map(([x1, y1, x2, y2]) => [x1 - ox, y1 - oy, x2 - ox, y2 - oy])
  const fits = (gaps: number[], ends: number[]) => Math.abs(Math.max(...ends) - gaps.reduce((a, b) => a + b, 0)) < 1.05
  const everyWall = Array.from({ length: grid.floors }, (_, k) => onSheet(planFor(k + 1))).flat()
  const drawn = everyWall.length && fits(grid.xs, everyWall.flatMap((w) => [w[0], w[2]])) && fits(grid.ys, everyWall.flatMap((w) => [w[1], w[3]])) ? onSheet(planFor(level)) : []
  const likeness = (s: number) => JSON.stringify([grid.xs.map((_, i) => grid.ys.map((_, j) => isRoom(grid, i, j, s))),
    [grid.splits, grid.partitions, grid.balconies, grid.bumps, grid.slants, grid.goneBeams].map((r) => Object.entries(r).filter(([k]) => k.endsWith(`,${s}`)).map(([k, v]) => [k.slice(0, k.lastIndexOf(',')), v]).sort())])
  const differs = Array.from({ length: grid.floors - level }, (_, k) => level + 1 + k).some((s) => likeness(s) !== likeness(level))
  const floorTabs = (
    <div className="floors" role="group" aria-label="Floor">
      <button type="button" aria-pressed={ground} onClick={() => { setGround(true); setLevel(1); setTool('loads'); setPicked(null); say(null) }}>In the ground</button>
      {Array.from({ length: grid.floors }, (_, k) => k + 1).map((n) => <button key={n} type="button" aria-pressed={n === level && !ground} onClick={() => { setLevel(n); setGround(false); say(null) }}>{floorName(n)}</button>)}
      <button type="button" className="step" aria-label="Add a floor" disabled={grid.floors >= MAX_FLOORS} onClick={() => floors(grid.floors + 1)}>+</button>
      <button type="button" className="step" aria-label="Remove the top floor" disabled={grid.floors <= 1} onClick={() => floors(grid.floors - 1)}>−</button>
    </div>
  )
  const t = loads?.total
  const eq = loads?.earthquake
  const saveReport = async () => {
            if (!design) return
            const [{ buildBuildingPdf }, { saveFile }] = await Promise.all([import('./buildingReport'), import('./engine')])
            const file = await buildBuildingPdf(design, toInput(JSON.parse(key)), meta, { soilRef: form.soilRef, soilNotes: form.soilNotes }, estimate(design.loads.quantities!, form, todayText()))
            await saveFile(file.filename, file.bytes)
          }
  const saveDrawing = async () => {
            if (!design) return
            const [{ buildingDrawing }, { saveFile }] = await Promise.all([import('./dxf'), import('./engine')])
            const file = buildingDrawing(design, toInput(JSON.parse(key)), meta)
            await saveFile(file.filename, file.bytes)
          }
  async function saveSummary() {
    if (!design) return
    const [{ buildSummaryPdf }, { saveFile }] = await Promise.all([import('./summaryPdf'), import('./engine')])
    const file = await buildSummaryPdf(design, toInput(JSON.parse(key)), meta, known, estimate(design.loads.quantities!, form, todayText()))
    await saveFile(file.filename, file.bytes)
  }
  async function saveGround() {
    if (!design) return
    const [{ buildGroundPdf }, { compareKinds }, { saveFile }] = await Promise.all([import('./groundReport'), import('./foundationRow'), import('./engine')])
    const compared = await compareKinds({ now: design, chosen: form.foot, settlement: form.settlement, cost: priced, design: (foot) => designBuilding(toInput({ ...form, foot }), () => true, 'ahead') })
    const file = await buildGroundPdf(design, toInput(JSON.parse(key)), form, meta, compared)
    await saveFile(file.filename, file.bytes)
  }
  return (
    <>
      <div className="dash-head">
        <div className="card form dash-name">
          <SaveRow meta={meta} setMeta={setMeta} onSave={onSave} note={note} />
          <p className="row-note">{about(known, placeOf(form))}</p>
        </div>
        <div className="dash-level">
          <span id="show-for">Show it for</span>
          <div className="view-switch small" role="group" aria-labelledby="show-for">
            {(Object.keys(LEVELS) as Level[]).map((l) => <button key={l} type="button" aria-pressed={who === l} onClick={() => setForm((f) => ({ ...f, mode: l }))}>{LEVELS[l]}</button>)}
          </div>
        </div>
      </div>
      <Facts rows={facts(who, known)} />
      <StatusLine of={status} onGo={(t, id) => goTo(t, id)} />
      <Tabs tab={tab} onTab={openTab} bad={bad} />
      <section className="card start" ref={startCard} hidden={tab !== 'design'}>
        <div className="view-switch small" role="group" aria-label="How to start">
          <button type="button" aria-pressed={way === 'words'} onClick={() => setWay('words')}>Describe it</button>
          <button type="button" aria-pressed={way === 'sketch'} onClick={() => { setWay('sketch'); setOnPaper(true) }}>Draw the walls</button>
        </div>
        {way === 'sketch' && (
          <div onPointerDown={() => setOnPaper(true)} onFocus={() => setOnPaper(true)}>
            <p className="row-note">Draw the rooms as you want them; rough is fine. The app then shows where the columns, beams, slabs and footings go, and you decide whether to use it.</p>
            <h3>Which floor are you drawing?</h3>
            <div className="floors" role="group" aria-label="Floor to draw">
              <button type="button" aria-pressed={!drawnFloor} onClick={() => setDrawing(0)}>Every floor</button>
              {levels.map((n) => <button key={n} type="button" aria-pressed={n === drawnFloor} onClick={() => setDrawing(n)}>{floorName(n)}{n in ownPlans ? ' ✎' : ''}</button>)}
              <button type="button" className="step" aria-label="Add a floor" disabled={grid.floors >= MAX_FLOORS} onClick={() => floors(grid.floors + 1)}>+</button>
              <button type="button" className="step" aria-label="Remove the top floor" disabled={grid.floors <= 1} onClick={() => floors(grid.floors - 1)}>−</button>
            </div>
            <p className="row-note" role="status">
              {!drawnFloor ? `This drawing is used on all ${grid.floors > 1 ? `${grid.floors} floors` : 'floors'}${levels.some((n) => n in ownPlans) ? `, except the ${levels.filter((n) => n in ownPlans).map((n) => floorName(n).toLowerCase()).join(', ')} floor, drawn separately` : ''}. To make one floor different, choose it above.`
                : drawnFloor in ownPlans ? `Only the ${floorName(drawnFloor).toLowerCase()} floor. ${drawnFloor > 1 ? 'The grey lines are the floor below. ' : ''}`
                  : `The ${floorName(drawnFloor).toLowerCase()} floor follows the drawing for every floor. Change anything here and it becomes a drawing for this floor only.`}
              {drawnFloor > 0 && drawnFloor in ownPlans && <button type="button" className="link" onClick={() => {
                const { [drawnFloor]: _, ...rest } = ownPlans
                commit(`${floorName(drawnFloor)} floor follows the drawing for every floor`, { sketchFloors: floorsText(rest) })
              }}>Use the drawing for every floor instead</button>}
            </p>
            <Sketch value={paper} below={drawnFloor > 1 && drawnFloor in ownPlans ? planFor(drawnFloor - 1) : ''} marks={marks} frame={offered?.made?.frame ?? null} storey={Math.max(drawnFloor, 1)}
              active={active && paperKeys} onChange={draw} />
            {!offered?.made && <button type="button" className="make" disabled={!loads || !levels.some((n) => planFor(n))} onClick={() => make(spacing)}>{outdated ? 'Update the structure' : 'Place columns, beams, slabs and footings'}</button>}
            {outdated && !offered && <p className="row-note">Your drawing has changed since the structure below was made from it.</p>}
            {offered?.failed && <p className="too-small" role="alert">{offered.failed.message} Your drawing is kept as it is.</p>}
            {offered?.made && (
              <div className="offer" role="status">
                <h3>Your structure is ready to look at</h3>
                <p className="row-note">Squares are columns. Blue lines are beams. {levels.some((n) => n in ownPlans) ? 'Choose a floor above to see its part. ' : ''}Nothing has changed yet.</p>
                <Layouts cost={priced} of={`${drawings}${basis}`} chosen={spacing} onChoose={make} design={async (s, live) => (await founded(s, live))?.design ?? null} />
                <ul className="notes">{offered.made.why.map((w) => <li key={w}>{w}</li>)}</ul>
                <div className="size-boxes">
                  <button type="button" disabled={taking} onClick={() => void accept(offered.made!)}>{taking ? 'Working out the foundation…' : 'Use this structure'}</button>
                  <button type="button" className="secondary" onClick={() => setOffer(null)}>Keep drawing</button>
                </div>
                <p className="row-note">Using it replaces the floor plan below. Undo brings the old one back.</p>
              </div>
            )}
          </div>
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
      <main className={tab === 'design' ? 'building both' : 'building'} onPointerDown={() => setOnPaper(false)} onFocus={() => setOnPaper(false)}>
        <div className="output">
          <section className="card plan-card" id="design" ref={planCard} hidden={tab !== 'design'}>
            <div className="project-head">
              <h2>Floor plan</h2>
              <div className="history">
                <button type="button" className="secondary undo" title="Undo (Ctrl + Z)" disabled={!now} onClick={() => step(-1)}>Undo</button>
                <button type="button" className="secondary undo" title="Redo (Ctrl + Y)" disabled={now >= steps.length - 1} onClick={() => step(1)}>Redo</button>
              </div>
            </div>
            <div className="picks jump">
              <button type="button" onClick={() => view3d.current?.scrollIntoView({ behavior: 'smooth', block: 'start' })}>See it in 3D</button>
              <button type="button" onClick={() => document.getElementById('settings')?.scrollIntoView({ behavior: 'smooth', block: 'start' })}>Settings</button>
            </div>
            <Steps steps={steps} at={now} go={go} />
            {floorTabs}
            {ground ? (
              <div className="reach-row">
                <label>Beams in the ground
                  <select value={form.ties} onChange={(e) => set('ties', e.target.value)}>{Object.entries(TIES).map(([v, name]) => <option key={v} value={v}>{name}</option>)}</select>
                </label>
              </div>
            ) : <div className="view-switch small" role="group" aria-label="What a tap does">
              {(Object.keys(TOOLS) as Tool[]).map((t) => <button key={t} type="button" aria-pressed={tool === t} onClick={() => { chooseTool(t); say(null) }}>{TOOLS[t]}</button>)}
            </div>}
            {tool !== 'loads' && tool !== 'lift' && tool !== 'tank' && (
              <div className="reach-row">
                {tool === 'split' && (
                  <label>Split
                    <select value={wholeLine ? 'line' : 'room'} onChange={(e) => { setWholeLine(e.target.value === 'line'); say(null) }}>
                      <option value="room">One room, with a beam</option>
                      <option value="line">Whole line, with columns</option>
                    </select>
                  </label>
                )}
                {tool === 'stair' && (
                  <label>Go
                    <select value={allUp ? 'all' : 'one'} onChange={(e) => { setAllUp(e.target.value === 'all'); say(null) }}>
                      <option value="all">From the ground to the top floor</option>
                      <option value="one">Only up from this floor</option>
                    </select>
                  </label>
                )}
                {tool !== 'stair' && !(tool === 'split' && wholeLine) && (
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
            <p className={`plan-status ${!design ? '' : bad ? 'bad' : 'ok'}`} role="status">{!design ? (general || Object.keys(errors).length ? 'Not checked yet: a box marked red needs a value' : 'Checking every part…') : bad ? `${bad} of ${design.parts.length} parts need attention` : `All ${design.parts.length} parts pass their own checks`}</p>
            {outdated && (
              <div className="changed" role="status">
                <span>Your drawing has changed since this structure was made from it.</span>
                <button type="button" onClick={() => { setWay('sketch'); setOnPaper(true); void make(spacing); startCard.current?.scrollIntoView({ behavior: 'smooth', block: 'start' }) }}>Update the structure</button>
              </div>
            )}
            <Plan grid={grid} level={level} loads={loads} picked={picked} onPick={setPicked} onGrid={setGrid} tool={tool} wide={wide} wholeLine={wholeLine} cut={cut} hangOut={hangOut} parts={parts} sketch={drawn} say={say} ground={ground} onStair={onStair} onLift={onLift} onTank={onTank} onPlace={(s, to) => void onPlace(s, to)} />
            <p className="row-note" role="status">{said ?? (ground ? 'Tap a beam or column to see its design and its footing. Tap a dashed line to put a beam there. Plinth beams carry the ground floor walls; foundation tie beams hold the footings together.' : tool === 'balcony' && level === 1 ? 'Balconies start on the 1st floor. Open a higher floor first.'
              : tool === 'split' && wholeLine ? 'Tap a room to put a line of columns through it. Tap an × in a circle to take that line out.' : HELP[tool])}</p>
            {picked && tool === 'loads' && (
              <div className="picked-row">
                <strong>{{ slab: 'Room', beam: picked.id.endsWith('/s') ? 'Extra beam in' : 'Beam', column: 'Column', balcony: 'Balcony', stair: 'Stair in', lift: 'Lift in', tank: 'Water tank on', tie: 'Beam in the ground' }[picked.kind]} {picked.id.replace(/\/.*/, '')}</strong>
                {standing && <button type="button" className="secondary" onClick={() => void onTurn(standing)}>Turn</button>}
                <button type="button" className="secondary danger" title="Delete key" onClick={() => takeOut()}>Delete</button>
                <button type="button" className="secondary" onClick={() => setPicked(null)}>Close</button>
              </div>
            )}
            <div className="plan-extras">
              {!ground && <NumberBox key={`${level} ${now}`} label={`Height of the ${floorName(level).toLowerCase()} floor`} value={grid.heights[level] ?? null} low={lowest} high={highest} placeholder={`${usual} (usual)`}
                onChange={(v) => {
                  const { [level]: _, ...rest } = grid.heights
                  setGrid({ ...grid, heights: v && v !== usual ? { ...rest, [level]: v } : rest }, `${floorName(level)} floor: ${v ? `${v} m high` : 'usual height'}`, `height-${level}`)
                }} />}
              {!ground && grid.heights[level] && <button type="button" className="secondary" onClick={() => commit(`Every floor ${grid.heights[level]} m high`, { ...gridText({ ...grid, heights: {} }), storeyHeight: String(grid.heights[level]) })}>Use on every floor</button>}
              {!ground && <NumberField name="storeyHeight" label="Usual floor height" unit="m" error={errors.storeyHeight} {...p} />}
              <NumberField name="footDepth" label="Footing depth" unit="m" hint="Ground to its underside" error={errors.footDepth} {...p} />
              {!ground && differs && (
                <button type="button" className="secondary" onClick={() => { setGrid(repeatUp(grid, level), `Copied the ${floorName(level).toLowerCase()} floor to all above`); say('Every floor above is now the same as this one.') }}>Copy this floor to all above</button>
              )}
            </div>
            <Legend looks={['ok', 'mine', 'check', 'fail', 'wait']} />
            {(level === 1 || ground) && <p className="row-note">{loads?.raft === 'piles' ? 'The dotted outline is one slab under the whole building, and the circles are the piles it stands on.' : loads?.raft === 'needed' || loads?.raft === 'asked' || loads?.raft === 'walls' ? 'The dotted outline is the raft, one slab under the whole building.' : loads?.piles ? 'The dotted squares are the caps, and the circles in them are the piles.' : 'The dotted squares are the footings.'}{EDGES.some(([k]) => form[k]) && ' The long dashes are your plot line.'} Tap a column to see why its footing stands where it does.</p>}
          </section>
          <section className="card view-card" id="explore" ref={view3d}>
            <div className="project-head">
              <h2>3D view</h2>
              <div className="checks">
                <label className="check"><input type="checkbox" checked={byLoad} onChange={(e) => setByLoad(e.target.checked)} /><span>Colour by load</span></label>
                <label className="check"><input type="checkbox" checked={walls} onChange={(e) => setWalls(e.target.checked)} /><span>Walls</span></label>
              </div>
            </div>
            <div className="view-switch small" role="group" aria-label="What to show in 3D">
              {(Object.keys(VIEWS) as View3d[]).map((v) => <button key={v} type="button" aria-pressed={show3d === v} onClick={() => { setShow3d(v); if (v === 'problems') setByLoad(false) }}>{VIEWS[v]}</button>)}
            </div>
            <details className="which">
              <summary>{unseen.length ? `${levels.length - unseen.length} of ${levels.length} floors shown` : 'Choose floors'}</summary>
              <div className="picks" role="group" aria-label="Floors to show">
                {levels.map((n) => <button key={n} type="button" aria-pressed={!unseen.includes(n)} onClick={() => setHidden((h) => (h.includes(n) ? h.filter((x) => x !== n) : [...h, n]))}>{floorName(n)}</button>)}
              </div>
              <div className="picks">
                <button type="button" disabled={grid.floors < 2} onClick={() => only((n) => n === level)}>Only the {floorName(level).toLowerCase()} floor</button>
                <button type="button" disabled={level === grid.floors} onClick={() => only((n) => n <= level)}>Hide above it</button>
                <button type="button" disabled={level === 1} onClick={() => only((n) => n >= level)}>Hide below it</button>
                {unseen.length > 0 && <button type="button" onClick={() => setHidden([])}>Show all</button>}
              </div>
            </details>
            <div className="picks">
              <button type="button" aria-pressed={quake} className="keep" onClick={() => { endCompare(); setQuake(!quake) }}>{quake ? 'Stop the earthquake' : 'Show it in an earthquake'}</button>
              {quake && !shaking && <span className="row-note" role="status">Working out the movement…</span>}
              {!compare && <button type="button" className="keep" onClick={compareLayouts}>Compare column layouts</button>}
            </div>
            {loads && been3d ? (
              <Suspense fallback={<div className="scene" />}>
                <ShakeView design={shaking ? design : null} impact={hits} input={() => toInput(form)}
                  onFeet={(feet) => { commit(`Column feet: ${FEET_HELD[feet]}`, { feet }); toast('The whole building is being checked again.', { label: 'Undo', go: () => back.current() }) }} onShow={(p, on) => { setLevel(on); setGround(false); setPicked(p); setTool('loads'); requestAnimationFrame(() => inspector.current?.scrollIntoView({ behavior: 'smooth', block: 'nearest' })) }} grid={other?.shown.grid ?? grid} heights={other?.shown.heights ?? heights} footDepth={Math.min(Math.max(Number(form.footDepth) || 1.5, 0.5), 5)} level={level} hidden={unseen} parts={other ? otherParts : byLoad ? null : parts} loads={other?.shown.design.loads ?? loads} picked={other ? null : picked} walls={walls} show={show3d} lit={other ? null : lit}
                  heat={otherHeat} gone={other?.diff.gone ?? null}
                  onPick={(part, on) => { if (other) return; setLevel(on); setGround(part?.kind === 'tie'); if (part) { setPicked(part); setTool('loads'); say(null) } }} />
              </Suspense>
            ) : <div className="scene waiting">Getting ready…</div>}
            <p className="row-note">Drag sideways to turn, pinch or scroll to zoom. {other ? 'You are looking at another layout; your own design has not changed.' : <>Tap a floor to open its plan. {byLoad ? 'Columns go from green to red as their load grows; the open floor is blue.' : 'Colours show the checks, as on the plan.'}</>}</p>
          </section>
        </div>
        <section className="card panel" id="settings" aria-label="Details">
          {design && chosenFoot && (tab === 'design' || tab === 'improve') && (
            <p className="row-note" role="status">This building stands on {loads?.raft === 'walls' ? 'a raft, because of the concrete lift walls' : `${standsOn(design).toLowerCase()}, as set under “Footings”`}. <button type="button" className="link" disabled={taking} onClick={() => void goOrdinary()}>{taking ? 'Trying ordinary footings…' : 'Use ordinary footings'}</button></p>
          )}
          {design && unproven && (tab === 'improve' || tab === 'review') && loads?.piles?.aim && (
            <section className="card estimate" role="status">
              <h2>The foundation is an estimate</h2>
              <p>The soil as it is known now cannot carry this building, so the piles are sized for firmer ground further down. It holds only once this is confirmed:</p>
              <ul className="notes">
                <li>A soil engineer bores deep enough, finds the firm ground and sets the length of the piles.</li>
                <li>A test on one pile shows that it safely carries {fmt(loads.piles.aim, 0)} kN. The soil known now gives about {fmt(loads.piles.known ?? 0, 0)} kN.</li>
                <li>A structural engineer checks the design with those results.</li>
              </ul>
              <p className="row-note">Then choose “Piles” under Ground and weather and type the tested load, and the building is checked with it. <button type="button" className="link" onClick={() => show({ kind: 'footing', id: unproven.id })}>Show it</button></p>
            </section>
          )}
          {tab !== 'design' && (<>
            {compare && <div id="compare">{design ? <LayoutPreview key={key} of={key} now={shownOf(grid, usual, design)} design={lookSpaced} cost={priced} onSee={(look) => setSeen(look && { of: key, look })} onUse={takeSpaced} onClose={endCompare} /> : <p className="row-note" role="status">Working out your design first…</p>}</div>}
            {loads && picked && (
              <div ref={inspector}><Inspector key={`${picked.kind} ${picked.id}`} impact={hits} loads={loads} design={design} parts={parts} picked={picked} level={level} way={way3d} following={follow} onFollow={setFollow} cost={priced} tryOne={tryOne}
                onPick={(p, on) => { if (on) setLevel(on); setPicked(p); setTool('loads') }} onClose={() => { setPicked(null); setFollow(false) }}
                onSize={(id, size) => { onSize(id, size); toast('Applied. The whole building is being checked again.', { label: 'Undo', go: () => back.current() }) }}
                onFull={() => goTo(tab, 'f-part')} /></div>
            )}
          </>)}
          {tab !== 'design' && loads && picked && (
            <Fold id="f-part" title="Change this part, and its full design">
              <PartCard loads={loads} grid={grid} picked={picked} level={level} parts={parts} pro={pro} open={open} onSize={onSize} onSizes={onSizes} onUse={onUse} onGrid={setGrid} onTry={onTry}
            onStair={(st, on, wish, label) => tryStair({ i: st.room[0][0], j: st.room[0][1], p: st.room[1][0], q: st.room[1][1] }, on, [wish], label)} onDelete={() => takeOut()} onTurn={onTurn}
            onTank={(t, wish, label) => tryTank({ i: t.room[0][0], j: t.room[0][1], p: t.room[1][0], q: t.room[1][1] }, [wish], label)}
            onLift={(l, wish, label) => tryLift({ i: l.room[0][0], j: l.room[0][1], p: l.room[1][0], q: l.room[1][1] }, [wish], label)} onDeep={(m) => { commit(`Footings ${m} m deep, under the lift pit`, { footDepth: String(m) }); toast(`Footings are now ${m} m deep. The whole building is being checked again.`, { label: 'Undo', go: () => back.current() }) }} />
            </Fold>
          )}
          {tab === 'design' && loads && picked && <PartCard loads={loads} grid={grid} picked={picked} level={level} parts={parts} pro={pro} open={open} onSize={onSize} onSizes={onSizes} onUse={onUse} onGrid={setGrid} onTry={onTry}
            onStair={(st, on, wish, label) => tryStair({ i: st.room[0][0], j: st.room[0][1], p: st.room[1][0], q: st.room[1][1] }, on, [wish], label)} onDelete={() => takeOut()} onTurn={onTurn}
            onTank={(t, wish, label) => tryTank({ i: t.room[0][0], j: t.room[0][1], p: t.room[1][0], q: t.room[1][1] }, [wish], label)}
            onLift={(l, wish, label) => tryLift({ i: l.room[0][0], j: l.room[0][1], p: l.room[1][0], q: l.room[1][1] }, [wish], label)} onDeep={(m) => { commit(`Footings ${m} m deep, under the lift pit`, { footDepth: String(m) }); toast(`Footings are now ${m} m deep. The whole building is being checked again.`, { label: 'Undo', go: () => back.current() }) }} />}
          <PanelHead of={panel(who, tab, known)}>
            {tab === 'explore' ? <>
              {who === 'home' && <button type="button" onClick={() => goTo('review', 'f-cost')}>See the cost</button>}
              {who === 'student' && loads && <button type="button" onClick={() => { setPicked({ kind: 'column', id: heaviest(loads).id }); setFollow(true) }}>Follow this load in 3D</button>}
              {who === 'engineer' && <button type="button" onClick={() => goTo('review', 'f-checks')}>Every part and its use</button>}
            </> : tab === 'review' && design ? (
              <Downloads files={who === 'home' ? [
                { name: 'Download a 2-page summary', make: saveSummary }, { name: 'Full report for your engineer', make: saveReport }, { name: 'Soil and foundation report', make: saveGround }, { name: 'Drawings for AutoCAD', make: saveDrawing },
              ] : [
                { name: 'Report (PDF)', make: saveReport }, { name: 'Soil and foundation report (PDF)', make: saveGround }, { name: 'Drawings (DXF)', make: saveDrawing }, { name: '2-page summary', make: saveSummary },
              ]} />
            ) : null}
          </PanelHead>

          <div hidden={tab !== 'design'} className="form">
            {who === 'home' && (
              <fieldset>
                <SelectField name="use" label="Used as" options={Object.keys(USES)} render={(o) => USES[o]} {...p} />
                <SelectField name="walls" label="Walls" options={Object.keys(WALLS)} render={(o) => WALLS[o]} {...p} />
                <SelectField name="city" label="Prices for" options={[...CITIES, ELSEWHERE]} {...p} form={{ ...form, city: form.city || CITIES[0] }} />
                <SelectField name="zone" label="Earthquake zone" options={['II', 'III', 'IV', 'V']} {...p} />
                <SelectField name="soilKind" label="Kind of soil" options={Object.keys(SOIL_KINDS)} render={(o) => SOIL_KINDS[o]} {...p} {...(form.soilKind ? {} : { allowBlank: 'Not given' })} />
                <SelectField name="foot" label="Stands on" options={Object.keys(FEET)} render={(o) => FEET[o]} {...p} />
              </fieldset>
            )}
            {who === 'home' && <div className="panel-buttons"><button type="button" className="secondary" onClick={() => setForm((f) => ({ ...f, mode: 'engineer' }))}>Show every setting</button></div>}
            {general && <div className="form-error">{general}</div>}
            {who !== 'home' && (
              <Fold id="f-building" title="Use and materials" open>
              <fieldset>
                <legend>Building</legend>
                <SelectField name="use" label="Used as" options={Object.keys(USES)} render={(o) => USES[o]} {...p} />
                {pro && <SelectField name="fck" label="Concrete" unit="N/mm²" options={CONCRETE.filter((c) => c >= 20 && c <= 40)} render={(o) => `M${o}`} {...p} />}
                {pro && <SelectField name="fy" label="Steel" unit="N/mm²" options={STEEL.filter((v) => v >= 415)} render={(o) => `Fe ${o}`} {...p} />}
              </fieldset>
              </Fold>
            )}
            <Fold id="f-walls" title="Walls" open={who !== 'home'}>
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
            </Fold>
            <Fold id="f-ground" title="Ground and weather" open={who !== 'home'}>
              <fieldset>
                <legend>Ground and weather</legend>
                <SelectField name="zone" label="Earthquake zone" options={['II', 'III', 'IV', 'V']} {...p} />
                <SelectField name="wind" label="Wind speed" unit="m/s" options={WINDS} allowBlank="Not known (50 assumed)" {...p} />
                <SelectField name="site" label="Around the building" options={Object.keys(SITES)} render={(o) => SITES[o]} {...p} />
                <SelectField name="cyclone" label="Within 60 km of a cyclone coast" options={['no', 'yes']} render={(o) => (o === 'yes' ? 'Yes' : 'No')} {...p} />
                <SelectField name="soilKind" label="Kind of soil" options={Object.keys(SOIL_KINDS)} render={(o) => SOIL_KINDS[o]} {...p} {...(form.soilKind ? {} : { allowBlank: 'Not given' })} />
                <NumberField name="sbc" label="Safe bearing capacity" unit="kN/m²" optional hint={form.sbcSource === 'layers' ? 'Kept, but not used now' : 'Empty: a careful value is assumed'} error={errors.sbc} {...p} />
                <SelectField name="foot" label="Footings" options={Object.keys(FEET)} render={(o) => FEET[o]} {...p} />
                {!['raft', 'pile', 'aim'].includes(form.foot) && <SelectField name="footSizes" label="Sizes of separate footings" options={Object.keys(FOOT_SIZES)} render={(o) => FOOT_SIZES[o]} {...p} />}
                {(form.foot === 'pile' || form.foot === 'aim') && <>
                  <NumberField name="pileDia" label="Pile width" unit="mm" optional hint="Empty: chosen for you" error={errors.pileDia} {...p} />
                  <NumberField name="pileLength" label="Pile length" unit="m" optional hint="Below the cap. Empty: chosen" error={errors.pileLength} {...p} />
                  {form.foot === 'pile' && <NumberField name="pileSafe" label="Safe load of one pile" unit="kN" optional hint="From the soil report, for this size" error={errors.pileSafe} {...p} />}
                  {form.foot === 'pile' && form.pileDia && form.pileLength && <>
                    <NumberField name="pilePull" label="Safe pull on one pile" unit="kN" optional hint="From the soil report" error={errors.pilePull} {...p} />
                    <NumberField name="pilePush" label="Safe sideways push" unit="kN" optional hint="From the soil report" error={errors.pilePush} {...p} />
                  </>}
                </>}
                <SelectField name="sbcSource" label="That figure is from" options={Object.keys(SOURCES)} render={(o) => SOURCES[o]} {...p} />
                {form.sbc && form.sbcSource !== 'layers' && <>
                  <SelectField name="sbcNet" label="Net or gross value" options={Object.keys(NETS)} render={(o) => NETS[o]} allowBlank="Not known (counted as gross)" {...p} />
                  <p className="wide row-note">{loads?.ground.typed && loads.ground.source === 'report' ? loads.ground.why : 'Soil reports often give a net value. It allows smaller footings, because the weight of the soil dug out is not counted against it. The report says which it is. If you do not know, leave this as it is: that is the careful way.'}</p>
                </>}
                {loads && loads.ground.source !== 'report' && (
                  <p className="wide assumed" role="status">
                    <strong>{loads.ground.source === 'assumed' ? `Assumed: ${fmt(loads.ground.sbc, 0)} kN/m². ` : loads.ground.source === 'layers' ? `Estimated: ${fmt(loads.ground.sbc, 0)} kN/m². ` : 'Not from a soil report. '}</strong>
                    {loads.ground.why} The footings are only a first estimate until a soil {loads.ground.source === 'layers' ? 'engineer confirms this value' : 'report gives the real value'}.
                  </p>
                )}
              </fieldset>
            </Fold>
            <Fold id="f-soil" title="Plot line, borehole and soil report">
              <details className="ground">
                <summary>Plot line or neighbour close by</summary>
                <fieldset>
                  {EDGES.map(([k, name]) => <NumberField key={k} name={k} label={name} unit="m" optional hint="Empty: plenty of room" {...p} />)}
                </fieldset>
                <p className="row-note">Free ground from the outside of the outer columns to the plot line, for the sides as you see them on the plan. Type 0 if the columns stand on the line. Footings then stay inside your plot. Where they cannot stand in the middle, a strap beam holds them.</p>
              </details>
              <Borehole form={form} loads={loads} set={(changes) => setForm((f) => ({ ...f, ...changes }))} />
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
            </Fold>
          </div>

          {tab === 'improve' && design && bad > 0 && <div id="improve"><Fixes key={key} bad={bad} find={findFor} onApply={(set, label) => { commit(label, fromEngine(set)); setPicked(null); toast('Applied. The whole building is being checked again.', { label: 'Undo', go: () => back.current() }) }}
            onPick={(kind, id) => show({ kind, id })} /></div>}
          <div hidden={tab !== 'improve'} className="ideas">
            {loads && <Cheaper key={`cheaper ${key}`} input={() => toInput(form)} amounts={design?.loads.quantities ?? null} cost={(q) => estimate(q, form, todayText())} bad={bad}
                onApply={(set, label) => { commit(label, fromEngine(set)); setPicked(null); toast('Applied. The whole building is being checked again.', { label: 'Undo', go: () => back.current() }) }} />}
            <div className="panel-buttons"><button type="button" className="secondary" onClick={compareLayouts}>Compare column layouts in 3D</button></div>
            <Fold id="f-foundations" title="Compare kinds of foundation">
              <div className="idea" id="foundations">
                <h3>Compare kinds of foundation</h3>
                <p>{loads?.raft === 'needed' ? 'Separate footings would touch or not pass here, so the app chose a raft. ' : loads?.piles ? 'Shallow footings may not suit this soil. ' : design?.parts.some((x) => x.kind === 'footing' && x.state !== 'ok') ? 'Some footings do not pass, so another kind may help. ' : ''}Separate, shared, raft and pile foundations side by side, each designed with the whole building. Kinds that make no sense here are left out, with the reason.</p>
                <Foundations key={key} now={design} chosen={form.foot} settlement={form.settlement} cost={priced} design={(foot, live) => designBuilding(toInput({ ...form, foot }), live, 'ahead')}
                  onChoose={(foot) => { commit(`Foundation: ${FEET[foot]}`, { foot }); toast('Foundation changed. The whole building is being checked again.', { label: 'Undo', go: () => back.current() }) }} />
              </div>
            </Fold>
            <Fold id="f-range" title="Choose how many columns">
              <div className="idea" id="range">
                <h3>Choose how many columns</h3>
                <p>Type the numbers you can accept. The app designs the whole building for each one that suits your rooms, and shows what it takes to stay safe.</p>
                <ColumnRange key={key} cost={priced} input={() => toInput(form)} now={design} design={designSpaced} onChoose={takeSpaced} />
              </div>
            </Fold>
            {ideas.length > 0 && (
              <Fold id="f-ideas" title="More ideas for this building">
                {ideas.map((idea) => (
                <div key={idea.title} className="idea">
                  <h3>{idea.title}</h3>
                  <p>{idea.why}</p>
                  <button type="button" className="secondary" onClick={() => { commit(idea.title, fromEngine(idea.set)); setIdeas([]) }}>Apply</button>
                </div>
              ))}
              </Fold>
            )}
            <Fold id="f-versions" title="Keep versions and compare them">
              <Versions form={form} text={meta.versions} onText={(versions) => setMeta((m) => ({ ...m, versions }))} stepsSince={stepsSince} says={says} cost={priced}
            design={(f, live) => designBuilding(toInput({ ...DEFAULTS, ...f }), live, 'ahead')}
            onKept={(name) => commit(`Kept as ${name}`, {}, undefined, true)}
            onOpen={(v) => {
              // Boxes that the version does not have go back to empty; the prices stay as they are now.
              commit(`Opened ${v.name}`, { ...designOnly(DEFAULTS), ...v.form }, undefined, true)
              setPicked(null)
              toast(`${v.name} is open again.`, { label: 'Undo', go: () => back.current() })
            }} />
            </Fold>
          </div>

          <div hidden={tab !== 'review'}>
            <Fold id="f-cost" title="Construction cost, prices and quantities">
              {design && <ConstructionCost design={design} form={form} set={set} meta={meta} onCompare={compareLayouts} onRange={() => goTo('improve', 'f-range')} />}
            </Fold>
            <Fold id="f-bars" title="Bar cutting list">
              {design && <BarList design={design} meta={meta} />}
            </Fold>
            <Fold id="f-checks" title="Every check of the building">
              {loads && <Checks design={design} pro={pro} onPick={show} onSize={(id, size) => { onSize(id, size); toast('Applied. The whole building is being checked again.', { label: 'Undo', go: () => back.current() }) }} onAuto={(list) => {
            const ids = new Set(list.map((p) => (p.kind === 'slab' ? 'slab' : p.id)))
            setGrid({ ...grid, sizes: Object.fromEntries(Object.entries(grid.sizes).filter(([id]) => !ids.has(id))) }, `Automatic size for ${[...ids].join(', ')}`)
          }} />}
            </Fold>
            {loads && t && eq && (
              <Fold id="f-basis" title="What this is based on">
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
              </Fold>
            )}
          </div>
          <p className="row-note">A structural engineer and a soil test are needed before building, whichever view is chosen.</p>
        </section>
      </main>
    </>
  )
}
