import type { BuildingDesign, BuildingLoads, Part } from './api'
import type { Estimate } from './cost'
import { failing, standsOn, whyFails } from './fresh'
import { gridOf } from './grid'
import { USES } from './names'
import { fmt } from './shared'
import type { Form } from './shared'

/** Who the Building page speaks to. The calculations are the same; only what is shown first differs. */
export type Level = 'home' | 'student' | 'engineer'
export const LEVELS: Record<Level, string> = { home: 'Home', student: 'Student', engineer: 'Engineer' }
export type Tab = 'design' | 'explore' | 'improve' | 'review'

/** Buildings saved before had Guided and Professional. */
export const levelOf = (mode: string | undefined): Level => (mode === 'pro' || mode === 'engineer' ? 'engineer' : mode === 'student' ? 'student' : 'home')

export type Tone = 'ok' | 'look' | 'bad'
export interface Row { name: string; value: string; note?: string; tone?: Tone }
export interface Panel { title: string; lead: string; rows: Row[] }
/** What the page knows. design and cost are null while the building is being checked. */
export interface Known { form: Form; loads: BuildingLoads | null; design: BuildingDesign | null; cost: Estimate | null }

export const near = (v: number) => (v >= 1e7 ? `₹${fmt(v / 1e7, 2)} crore` : v >= 1e5 ? `₹${fmt(v / 1e5, 1)} lakh` : `₹${Math.round(v).toLocaleString('en-IN')}`)
const whole = (v: number) => Math.round(v).toLocaleString('en-IN')
const row = (name: string, value: string, note?: string, tone?: Tone): Row => ({ name, value, note, tone })
const WAIT = 'Checking…'
const sum = (list: number[]) => list.reduce((a, b) => a + b, 0)

const carried = (c: BuildingLoads['columns'][number]) => c.footing.dead + c.footing.live
/** The column that brings most load to the ground. */
export const heaviest = (loads: BuildingLoads) => loads.columns.reduce((a, b) => (carried(a) >= carried(b) ? a : b))

/** What the figure for the soil rests on. Only a soil report settles it. */
function soilRow(loads: BuildingLoads, name: string): Row {
  const { source, sbc } = loads.ground
  const from = { report: 'From a soil report', own: 'Typed without a soil report', layers: 'Worked out from the soil layers', assumed: 'Assumed, not tested' }[source]
  return row(name, `${fmt(sbc, 0)} kN/m²`, from, source === 'report' ? undefined : 'look')
}

/** How many parts pass. A part whose design still has to be proved by a test does not count as passing. */
function strength(design: BuildingDesign) {
  const bad = failing(design).length, open = design.parts.filter((p) => p.estimate).length
  return { bad, open, all: design.parts.length, tone: (bad ? 'bad' : open ? 'look' : 'ok') as Tone }
}
const push = (design: BuildingDesign) => {
  const { x, y } = design.loads.frame!.sway.directions
  return x.base >= y.base ? x : y
}
const costRow = (name: string, cost: Estimate | null, note: (c: Estimate) => string): Row =>
  cost ? row(name, near(cost.total), cost.missing.length ? 'Too low: some prices are missing' : note(cost), cost.missing.length ? 'look' : undefined) : row(name, WAIT)
const rangeOf = (c: Estimate) => `${near(c.low)} to ${near(c.high)}`

/** The few figures at the top of the page. */
export function facts(level: Level, { loads, design, cost }: Known): Row[] {
  if (!loads) return []
  const s = design && strength(design)
  if (level === 'home') {
    const { source } = loads.ground
    return [
      costRow('Likely cost', cost, (c) => `${rangeOf(c)}, frame only`),
      !s ? row('Strong enough?', WAIT) : s.bad ? row('Strong enough?', `${s.bad} thing${s.bad > 1 ? 's' : ''} to fix`, 'Improve looks for a fix', 'bad')
        : s.open ? row('Strong enough?', 'Not proved yet', 'The foundation needs a test', 'look') : row('Strong enough?', 'Yes, so far', 'All parts pass their own checks', 'ok'),
      row('The ground', source === 'report' ? 'Tested' : 'Not tested yet', source === 'report' ? 'From your soil report' : 'Ask for a soil test', source === 'report' ? 'ok' : 'look'),
    ]
  }
  const passing = s ? row(level === 'student' ? 'Parts that pass' : 'Parts passing', `${s.all - s.bad - s.open} of ${s.all}`, s.bad ? whyShort(design!) : s.open ? 'The foundation is an estimate' : undefined, s.tone) : row('Parts that pass', WAIT)
  const base = design?.loads.frame ? push(design) : null
  if (level === 'student') {
    const c = heaviest(loads)
    return [
      passing,
      row('Heaviest column', `${whole(carried(c))} kN`, `Column ${c.id}, about ${whole(carried(c) / 9.81)} tonnes`),
      base ? row('Earthquake push', `${whole(base.base)} kN`, `${fmt(100 * base.share, 1)}% of the weight`) : row('Earthquake push', WAIT),
      costRow('Cost of the frame', cost, (c) => `About ₹${whole(c.total / loads.total.area)} per m²`),
    ]
  }
  const sway = design?.loads.frame?.sway
  return [
    passing,
    base ? row('Base shear', `${whole(base.base)} kN`, `${fmt(100 * base.share, 1)}% of W, zone ${loads.earthquake.zone}`) : row('Base shear', WAIT),
    sway ? row('Largest drift', `1/${whole(1 / Math.max(sway.drift, 1e-6))}`, `Limit 1/${whole(1 / sway.limit)}`, sway.drift > sway.limit ? 'bad' : 'ok') : row('Largest drift', WAIT),
    soilRow(loads, 'Soil pressure'),
    costRow('Cost', cost, rangeOf),
  ]
}

const KIND: [string, Part['kind'][]][] = [['Slabs', ['slab', 'balcony']], ['Beams', ['beam']], ['Columns', ['column']], ['Footings', ['footing']], ['Beams in the ground', ['tie']], ['Stairs', ['stair']], ['Lifts and lift walls', ['lift', 'core']], ['Water tanks', ['tank']]]
/** Kinds of part that fail, without the reason. */
const whyShort = (d: BuildingDesign) => whyFails(d).split('. ')[0]

function kinds(design: BuildingDesign): Row[] {
  return KIND.flatMap(([name, of]) => {
    const all = design.parts.filter((p) => of.includes(p.kind))
    if (!all.length) return []
    const good = all.filter((p) => p.state === 'ok').length, most = Math.max(...all.map((p) => p.use ?? 0))
    return [row(name, `${good} of ${all.length}`, most ? `Most used: ${fmt(100 * most, 0)}%` : undefined, good === all.length ? 'ok' : all.some((p) => p.state === 'fail') ? 'bad' : 'look')]
  })
}

/** The way of the load from the floor to the soil, at the heaviest column. */
function path(loads: BuildingLoads, design: BuildingDesign | null): Row[] {
  const c = heaviest(loads)
  const beams = loads.beams.filter((b) => 'from' in b && [b.from, b.to].some(([i, j]) => i === c.at[0] && j === c.at[1])).length
  const base = design?.parts.find((p) => p.kind === 'footing' && p.columns?.includes(c.id))
  const [w, h] = base?.rect ? [base.rect[2] - base.rect[0], base.rect[3] - base.rect[1]] : [0, 0]
  const single = base?.rect && !base.shape && !base.piles && base.columns?.length === 1
  return [
    row('1. Slab', `${loads.slab} mm`, 'Carries people and its own weight to the beams'),
    row('2. Beams', `${beams} meet here`, 'Bend under the slab and press on the column'),
    row(`3. Column ${c.id}`, `${whole(carried(c))} kN`, c.storeys.length > 1 ? `The load of ${c.storeys.length} floors adds up` : 'The load of its floor'),
    !design ? row('4. Foundation', WAIT) : single ? row('4. Footing', `${fmt(w, 2)} × ${fmt(h, 2)} m`, `Spreads the load over ${fmt(w * h, 1)} m² of ground`)
      : row('4. Foundation', base?.piles ? 'Piles' : base?.shape ? 'Raft' : 'Shared footing', base?.piles ? 'Take the load down to deeper soil' : 'Spreads the load of several columns over the ground'),
    { ...soilRow(loads, '5. Soil'), note: 'Must not be pressed harder than this' },
  ]
}

const TONE: Record<string, Tone> = { ok: 'ok', look: 'look', bad: 'bad' }
const RANK: Record<string, number> = { bad: 0, look: 1, ok: 2 }

/** What the panel beside the picture says, for each kind of user and step. */
export function panel(level: Level, tab: Tab, known: Known): Panel {
  const { form, loads, design, cost } = known
  const s = design && strength(design)
  if (!loads) return { title: 'Getting ready', lead: 'The building is being worked out.', rows: [] }
  const t = loads.total
  if (tab === 'design') {
    if (level === 'home') return { title: 'What are you building?', lead: 'Change anything here or on the plan. The app works out the rest.', rows: [] }
    const live = loads.slabs.find((x) => x.floor)?.floor?.live, roof = loads.slabs[0]?.roof.live
    const wind = design?.loads.frame?.sway.wind.basic
    if (level === 'student') return {
      title: 'What goes into the design', lead: 'Each value comes from somewhere. Change one and see what follows.',
      rows: [
        ...(live ? [row('Live load', `${fmt(live)} kN/m²`, `People and furniture, ${USES[form.use]?.toLowerCase() ?? 'as chosen'}, IS 875 Part 2`)] : []),
        row('Concrete and steel', `M${form.fck}, Fe ${form.fy}`, `Strengths of ${form.fck} and ${form.fy} N/mm²`),
        row('Slab', `${loads.slab} mm`, loads.slabMine ? 'The thickness you chose' : 'Set mostly by the longest span, so that it does not sag'),
        row('Earthquake zone', form.zone, 'A higher zone means a larger sideways push'),
        { ...soilRow(loads, 'Safe soil pressure'), note: 'Half of it needs about twice the footing area' },
      ],
    }
    return {
      title: 'Inputs', lead: 'IS 456, IS 875, IS 1893, IS 13920.',
      rows: [
        row('Live, floor and roof', `${live ? `${fmt(live)} and ` : 'roof only, '}${fmt(roof ?? 0)} kN/m²`),
        row('Materials', `M${form.fck}, Fe ${form.fy}`),
        row('Zone and wind', `${form.zone}, ${wind ? `${fmt(wind, 0)} m/s` : 'wind being worked out'}`, form.wind ? undefined : 'Wind speed assumed', form.wind ? undefined : 'look'),
        soilRow(loads, 'Soil pressure'),
        row('Footing depth', `${form.footDepth} m`),
        row('Slab', `${loads.slab} mm`, loads.slabMine ? 'Set by you' : undefined),
      ],
    }
  }
  if (tab === 'explore') {
    if (level === 'home') return {
      title: 'Your building', lead: 'Turn it, or tap any part to see what it does.',
      rows: [
        row('Floor area', `${whole(t.area)} m²`, `${whole(t.area * 10.764)} square feet`),
        row('Columns', String(loads.columns.length), 'The posts that hold everything up'),
        row('Weight', `${whole((t.dead + t.live) / 9.81)} tonnes`, 'With people and furniture'),
        design ? row('It stands on', standsOn(design), loads.piles || loads.raft === 'piles' ? 'Take the weight down to deeper soil' : 'Spread the weight on the ground') : row('It stands on', WAIT),
      ],
    }
    if (level === 'student') return { title: 'How the load reaches the ground', lead: `Slab, beam, column, footing, soil. Here for column ${heaviest(loads).id}, the heaviest.`, rows: path(loads, design) }
    return { title: 'Members', lead: 'How many of each kind pass. Tap a part in the picture for its forces and bars.', rows: design ? kinds(design) : [] }
  }
  if (tab === 'improve') {
    if (!s) return { title: 'Improve', lead: 'Checking every part…', rows: [] }
    const c = heaviest(loads), q = design!.loads.quantities
    const now = q && cost ? [row('Now', near(cost.total), `${loads.columns.length} columns, ${whole(sum(q.kinds.map((k) => k.concrete)))} m³ of concrete, ${fmt(sum(q.kinds.flatMap((k) => k.steel.map((x) => x.kg))) / 1000, 1)} t of steel`)] : []
    if (s.bad) return {
      title: `${s.bad} part${s.bad > 1 ? 's need' : ' needs'} a change`, lead: `${level === 'home' ? '' : `${whyShort(design!)}. The first, ${failing(design!)[0].id.split('/')[0]}: ${failing(design!)[0].reason} `}The app can look for changes, test each one on the whole building and show what it costs.`,
      rows: level === 'engineer' ? now : [],
    }
    return {
      title: 'Everything passes. Make it cheaper?', lead: s.open ? 'One thing is still open: the foundation is an estimate until a test proves it.' : 'The app looks for a version that costs less and is still safe.',
      rows: level === 'home' ? [] : [...now, ...(level === 'student' ? [row('Heaviest column', `${whole(carried(c))} kN`, 'Fewer columns make each one, its beams and its footing bigger')] : [])],
    }
  }
  const soil = soilRow(loads, 'Soil test')
  if (level === 'home') return {
    title: 'Is it ready to build?', lead: 'Not yet. This is what is left.',
    rows: [
      s ? row('Every part strong enough', s.bad ? `${s.bad} to fix` : s.open ? 'Not proved yet' : 'Yes', undefined, s.tone) : row('Every part strong enough', WAIT),
      row('Soil test', soil.tone ? 'Needed' : 'Done', soil.tone ? 'It can change the size of the footings' : 'An engineer should compare it with this design', soil.tone ?? 'ok'),
      row('Engineer’s signature', 'Needed', 'Take the full report with you', 'look'),
      ...(loads.warnings.length ? [row('Things to look out for', String(loads.warnings.length), 'Read them under “What this is based on”', 'look')] : []),
      row('Not in the cost', 'Finishing', 'Walls, plaster, doors, wiring and plumbing'),
    ],
  }
  const checks = [...(design?.loads.whole ?? [])].sort((a, b) => RANK[a.state] - RANK[b.state])
  const open = checks.filter((x) => x.state !== 'ok').length
  const first = checks.slice(0, Math.max(open, 3)).map((x) => row(x.name, { ok: 'Met', look: 'Look at it', bad: 'Not met' }[x.state], level === 'student' ? x.text : x.clause, TONE[x.state]))
  const asks = design?.loads.basis?.rows.filter((r) => r.ask).length ?? 0
  const joints = design?.loads.joints ?? [], weak = joints.filter((j) => j.use > 1).length
  return {
    title: level === 'student' ? 'Checks on the whole building' : 'Before you sign',
    lead: !design ? 'Checking the whole building…' : `${open ? `${open} of ${checks.length} whole-building checks need a look` : `All ${checks.length} whole-building checks are met`}.${open ? ' Parts can all pass while the shape is still weak.' : ''}`,
    rows: [
      ...first,
      ...(level === 'engineer' && joints.length ? [row('Beam and column joints', weak ? `${weak} too weak` : `${joints.length} checked`, undefined, weak ? 'bad' : 'ok')] : []),
      ...(level === 'engineer' && asks ? [row('Assumptions', `${asks} to confirm`, 'Each with its source and who confirms it', 'look')] : []),
      ...(loads.warnings.length ? [row('Things to look out for', String(loads.warnings.length), 'Listed under “What this is based on”', 'look')] : []),
    ],
  }
}

/** Name, size and place in one line. */
export function about({ form, loads }: Known, place: string): string {
  const g = gridOf(form)
  return [`${g.floors} floor${g.floors > 1 ? 's' : ''}`, `${fmt(sum(g.xs), 1)} × ${fmt(sum(g.ys), 1)} m`, loads && `${whole(loads.total.area)} m²`, place].filter(Boolean).join(', ')
}
