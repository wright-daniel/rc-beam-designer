import type { BoreInput, LayerInput } from './layers'
import type { Lane } from './engine'

export type Status = 'SAFE' | 'UNSAFE' | 'DETAILING REQUIRED' | 'NOT EVALUATED'

export interface BeamInput {
  b: number
  D: number
  cover: number
  mainBarDia: number
  fck: number
  fy: number
  mu?: number
  vu?: number
  tu?: number
  stirrupDia?: number
  stirrupLegs?: number
  /** Largest main bar to choose, mm. */
  maxBarDia?: number
  stirrupFy?: number
  dPrime?: number
  span?: number
  supportType?: 'simply_supported' | 'continuous' | 'cantilever'
  supportWidth?: number
  ductile?: boolean
  exposure?: 'mild' | 'moderate' | 'severe' | 'very_severe' | 'extreme'
  loads?: { dead: number; live: number; selfWeight: boolean; torsion?: number; points?: { dead: number; live: number; at: number }[]; spanPosition?: 'end' | 'interior'; earthquake?: EarthquakeInput; analysis?: Record<string, number> }
  sectionType?: 'rectangular' | 'T' | 'L'
  Df?: number
  bf?: number
}

export interface EarthquakeInput {
  mode: 'given' | 'estimate'
  moment?: number
  zone?: string
  soil?: string
  importance?: number
  storeys?: number
  storeyHeight?: number
  bays?: number
  frameSpacing?: number
  floorWeight?: number
}

interface Numbers { required: number | null; provided: number | null; unit?: string }

/** Why a search ended without an answer. search: stopped early. limit: nothing within the sizes allowed.
 *  missing: something is not known yet. judgement: an engineer must decide. unsupported: the app cannot design it. */
export interface Outcome { kind: 'search' | 'limit' | 'missing' | 'judgement' | 'unsupported'; text: string; governing?: string[]; needs?: string[] }

/** Form fields to change, by name. */
export type Changes = Record<string, number | string>

export interface Suggestions {
  problems: ({ text: string; name: string } & Numbers)[]
  options: {
    title: string; changes: Changes; cost: number | null; caution: string | null
    why: { topic: string; name: string; text: string | null; before: Numbers; after: Numbers | null }[]
    /** Cost against the design as it is now, in rupees. */
    more: number | null
    /** [what, now, then] for each size that changes. */
    rows: [string, string, string][]
    /** What still has to be settled by someone else. */
    open: string[]
    /** How many checks it passes; null if something is left to settle on site. */
    checks: number | null
  }[]
  costNote: string
  none: string | null
  outcome: Outcome | null
}

export interface Check {
  name: string
  shortName?: string
  required: number | null
  provided: number | null
  status: Status
  unit?: string
  comparator?: string
  note?: string
  message?: string
  recommendation?: string
}

export interface BarSelection {
  fits: boolean
  notation: string | null
  totalArea: number
  layerCount: number | null
  selectionNote?: string
}

export interface BeamResult {
  verdict: Status
  verdictReason: string
  isDoubly: boolean
  d: number
  muLim: number
  astTotal: number
  asc: number
  xu: number
  xuMax: number
  checks: Record<string, Check>
  verdictBreakdown: { label: string; status: Status }[]
  tensionBars?: BarSelection
  compressionBars?: BarSelection
  topBars?: BarSelection
  flange?: { type: 'T' | 'L'; bw: number; bf: number; Df: number; bfCode: number | null; governs: string }
  flangeNote?: string
  torsion?: { tu: number; mt: number; me1: number; me2: number; ve: number }
  crack?: { width: number; limit: number; advised: number }
  sideFaceBars?: { notation: string; required: number; area: number }
  designSection?: string
  loads?: {
    deadLoad: number; liveLoad: number; selfWeight: number; gk: number; qk: number; wu: number
    muSagging: number; muHogging: number; vu: number; designShear: number
    points?: { dead: number; live: number; at: number; pu: number }[]
    earthquake?: {
      source: 'given' | 'estimate' | 'frame'; me: number; vb?: number; zone?: string
      gravity: { muSagging: number; muHogging: number; vu: number }
      combinations: { name: string; sagging: number; hogging: number; shear: number }[]
    }
    capacityShear?: { vu: number; gravityShear: number; swayShear: number }
  }
  supportSection?: {
    mu: number; torsion?: { me1: number } | null; label: string; verdict: Status; verdictReason?: string; astTotal: number
    topBars?: BarSelection; bottomBars?: BarSelection
    providedSection?: { muR: number; xu: number; xuMax: number; dProvided: number }
  }
  ductile?: { code: string; notation: string; endSpacing: number; midSpacing: number; endZoneLength: number; advisories: string[] }
  shear?: { notation: string; tauV: number; tauC: number; tauCMax: number; fyv: number } | null
  providedSection?: { dProvided: number; astProvided: number; ascProvided: number; xu: number; xuMax: number; muR: number }
}

export interface Recommendation {
  title: string
  status: Status
  detail?: string
  actions?: [string, string][]
}

export interface CalcStep {
  key: string | null
  label: string
  formula: string | null
  substitution: string | null
  value: number | null
  unit: string
  clause: string | null
  note: string | null
  /** Plain-language reason for the step (Learn mode). */
  why: string | null
}

export interface CalcSection {
  title: string
  intro: string | null
  steps: CalcStep[]
}

export interface BbsRow {
  mark: string
  description: string
  shapeDims: string
  dia: number
  count: number
  cuttingLength: number
  totalLength: number
  weight: number
  note: string
}

export interface Bbs {
  rows: BbsRow[]
  totalWeight: number
  weightByDia: { dia: number; weight: number }[]
  assumptions: string[]
}

export interface ReportMeta {
  project?: string
  member?: string
  preparedBy?: string
  /** Buildings: the versions kept so far (versions.ts). */
  versions?: string
}

export type Member = 'beam' | 'slab' | 'column' | 'footing' | 'wall'

interface AxialLoads { pDead: number; pLive: number; mxDead?: number; mxLive?: number; myDead?: number; myLive?: number }

export interface ColumnInput extends AxialLoads {
  shape: 'rect' | 'circ'
  b?: number
  D: number
  height: number
  ends: string
  cover: number
  fck: number
  fy: number
  exposure?: BeamInput['exposure']
  ductile?: boolean
  earthquake?: EarthquakeInput & { axial?: number; mx?: number; my?: number; mxWith?: number; myWith?: number; both?: boolean; beamSpan?: number; position?: string; ordinary?: boolean }
  beamStrength?: number
  beamStrengthX?: number
  beamStrengthY?: number
  beamBarDia?: number
}

export interface ColumnResult {
  verdict: Status
  verdictReason: string
  verdictBreakdown: { label: string; status: Status }[]
  use?: number
  slenderness: { slender: boolean; le: number }
  governing?: { name: string; pu: number; mux: number; muy: number }
  bars?: { notation: string; pt: number; area: number; nx?: number; ny?: number }
  ties?: { notation: string; legsX?: number; legsY?: number; confining?: { notation: string; length: number } }
  earthquake: { source: string; zone?: string; axial: number; mx: number; my: number } | null
  checks: Record<string, Check>
}

export interface FootingInput extends AxialLoads {
  colShape: 'rect' | 'circ'
  colB?: number
  colD: number
  colFck: number
  colBarDia: number
  colBars: number
  sbc: number
  depth: number
  fck: number
  fy: number
  cover: number
  exposure?: BeamInput['exposure']
  earthquake?: { axial: number; mx: number; my: number; mxWith?: number; myWith?: number; both?: boolean }
  L?: number
  offL?: number
  offB?: number
  B?: number
  D?: number
}

export interface FootingResult {
  verdict: Status
  verdictReason: string
  verdictBreakdown: { label: string; status: Status }[]
  L: number
  B: number
  D: number
  alongL: { notation: string; mu: number }
  alongB: { notation: string; mu: number }
  soil: { high: number; low: number }
  transfer: { extra: number }
  checks: Record<string, Check>
}

export interface WallInput {
  height: number
  depth: number
  gamma: number
  phi: number
  mu: number
  sbc: number
  surcharge?: number
  water?: number
  drain?: 'yes'
  /** Left out: a cantilever wall. */
  kind?: 'gravity' | 'counterfort'
  slope?: number
  strip?: number
  stripFrom?: number
  stripWidth?: number
  earth?: string
  zone?: string
  length?: number
  fck: number
  fy: number
  cover: number
  exposure?: BeamInput['exposure']
  stem?: number
  base?: number
  B?: number
  toe?: number
  key?: number
}

interface WallBars { notation: string; mu: number; stop?: number | null }

/** One metre of retaining wall; sizes in mm. A gravity wall has only top, B, front and back. */
export interface WallResult {
  kind?: 'gravity' | 'counterfort'
  span?: number
  rib?: number
  back?: number
  upright?: WallBars
  ribBars?: { notation?: string }
  levelTies?: { notation: string }
  uprightTies?: { notation: string }
  verdict: Status
  verdictReason: string
  verdictBreakdown: { label: string; status: Status }[]
  stem: number
  top: number
  base: number
  B: number
  toe: number
  heel: number
  key: number
  stemBars: WallBars
  toeBars: WallBars
  heelBars: WallBars
  front: WallBars
  along: WallBars
  baseAlong: WallBars
  pressure: { high: number; low: number }
  /** Water it is designed for, m above the underside. */
  water: number
  concrete: number
  steel: number
  cost: number
  checks: Record<string, Check>
}

export interface SlabInput {
  lx: number
  ly?: number
  D: number
  cover: number
  barDia: number
  distBarDia: number
  fck: number
  fy: number
  floorFinish: number
  liveLoad: number
  cantilever?: boolean
  /** Wall or railing along the free edge of a cantilever, kN/m. */
  edgeLoad?: number
  /** Share of its weight by which an earthquake shakes a cantilever up and down. */
  shake?: number
  longEdges?: number
  shortEdges?: number
  cornersFree?: boolean
  supportWidth?: number
  exposure?: BeamInput['exposure']
}

export interface SlabStrip {
  key: string
  label: string
  role: 'main' | 'distribution' | 'edge'
  mu: number
  muR: number
  astRequired: number
  astProvided: number
  notation: string
  note?: string
}

interface CornerMesh { corners: number; notation: string }

export interface SlabResult {
  kind: 'one-way' | 'two-way' | 'cantilever'
  verdict: Status
  verdictReason: string
  verdictBreakdown: { label: string; status: Status }[]
  loads: { selfWeight: number; dead: number; live: number; wu: number }
  coefficients: { table: string; name?: string; span?: string } | null
  d: number
  vu: number
  strips: SlabStrip[]
  cornerSteel?: { size: number; both: CornerMesh | null; one: CornerMesh | null }
  crack?: { width: number }
  checks: Record<string, Check>
}

type AnyInput = BeamInput | SlabInput | ColumnInput | FootingInput | WallInput

/** What every design returns, whatever the member. */
/** What this member hands on to the member that carries it (load_path.py). */
export interface PassOn {
  to: Member
  ways: {
    label: string; why: string
    add: Record<string, number>; joint: Record<string, number>; set: Changes
    count: { label: string; max: number; value: number } | null
  }[]
  notes: string[]
}

export interface DesignResponse {
  meta: { engine: string; code: string }
  input: AnyInput
  result: { verdict: Status; verdictReason: string; checks: Record<string, Check> }
  notes: { category: string; text: string }[]
  steps: CalcSection[]
  bbs: Bbs | null
  suggestions?: Suggestions | null
  economy?: EconomyData | null
  passOn?: PassOn | null
  svg: string | null
  detail?: Detail | null
}

export interface SlabResponse extends DesignResponse {
  input: SlabInput
  result: SlabResult
}

export interface ColumnResponse extends DesignResponse {
  input: ColumnInput
  result: ColumnResult
}

export interface FootingResponse extends DesignResponse {
  input: FootingInput
  result: FootingResult
}

export interface WallResponse extends DesignResponse {
  input: WallInput
  /** What a wall needs checked, and whether it was done. */
  ground: { name: string; state: 'ok' | 'fails' | 'assumed' | 'open'; text: string }[]
  result: WallResult
}

export interface BeamResponse extends DesignResponse {
  input: BeamInput
  result: BeamResult
  recommendations: Recommendation[]
}

/** A regular building on a column grid (building.py). Gaps in m; `off` lists rooms with fewer storeys ([i, j, storeys]), `sizes` the members sized by hand (mm). */
export interface BuildingInput {
  xs: number[]; ys: number[]; off: number[][]; footDepth: number; pileDia: number | null; pileLength: number | null; pileSafe: number | null; pilePull: number | null; pilePush: number | null; layers: LayerInput[]; boreName: string | null; borePlace: string | null; bores: BoreInput[]
  open: number[][]; splits: (number | string)[][]; partitions: number[][]; balconies: (number | string)[][]; bumps: (number | string)[][]; slants: (number | string)[][]
  sizes: Record<string, number[]>; floors: number; storeyHeight: number; use: string; walls: string; zone: string; soil: string; sbc: number | null
  sbcSource: string | null; sbcNet: string | null; soilKind: string | null; water: number | null; settlement: number | null; salts: string | null; slope: string | null
  heights: number[][]; goneColumns: number[][]; goneBeams: (number | string)[][]
  stairs: (number | string)[][]; lifts: (number | string)[][]; tanks: (number | string)[][]; ties: string; feet?: 'soil' | null; footSizes?: 'few' | null; tieSet: (number | string)[][]
  wallOut: number | null; wallIn: number | null; inner: string; fck: number; fy: number; foot: string
  /** Wind (wind.py): basic speed in m/s or null, what stands around, and "yes" near a cyclone coast. */
  wind: number | null; site: string | null; cyclone: string | null
  /** Free ground outside the faces of the outermost columns, up to the plot line, in m: left, top, right, bottom. null: plenty. */
  edges: (number | null)[]
}

interface Load { dead: number; live: number }
export type Spot = [number, number]

interface BeamFacts {
  id: string; span: number; b: number; D: number; auto: [number, number]; mine: boolean; small: boolean
  levels: (Load & { level: number; wall: number; roof: boolean; points: (Load & { at: number })[]; src?: Source[] })[]; send: Changes
}
/** Between two columns, or inside a room and held by other beams. */
export type FrameBeam = BeamFacts & { from: Spot; to: Spot; long: boolean; slant?: { x: number; y: number }; walls?: number[] }
export type RoomBeam = BeamFacts & { bay: Spot; cuts: { level: number; dir: 'x' | 'y'; share: number; room: [Spot, Spot] }[] }
export type BuildingBeam = FrameBeam | RoomBeam

/** A change worth making, with the engine's own fields to set. */
export interface Idea { title: string; why: string; set: Partial<BuildingInput> }

/** Grid lines in m on the paper. tall: [i, j, storeys] for each bay with a frame. beams: pieces between grid lines, columns: [x, y] in m. */
export interface Frame { xs: number[]; ys: number[]; tall: [number, number, number][]; open: [number, number, number][]; columns: Spot[]; beams: ['x' | 'y', number, number][]; bumps: ['x' | 'y', number, number, number, number][]; slants: [string, number, number, number, number, number][] }
export interface Sketched { changes: Partial<BuildingInput>; origin: [number, number]; why: string[]; marks: { storey: number; at: number[] }[]; frame: Frame }
export interface ColumnChoice { columns: number; spacing: number[] }
export type Spacing = 'usual' | 'fewer' | 'closer'

/** Bars of a beam or a column for the drawings (bar_detail.py), in mm. over: how far the extra top bars run past a column's face. ld: length in which a bar grips.
    usual and close: spacing of the stirrups or ties, and [length, spacing] of the close ones at both ends. */
export type Detail = { over?: number | null; ld?: number; legs?: number; link: number; usual: number | null; close: [number, number] | null; leg?: number; lap?: number | null }

/** Where a load comes from: what kind of part, its name, and its dead and live load in kN. */
export type Source = [what: string, name: string, dead: number, live: number]

/** One part of the building after its full design. A footing has the id of its column and "/f". */
export interface Part {
  id: string; kind: 'slab' | 'balcony' | 'beam' | 'column' | 'footing' | 'tie' | 'stair' | 'lift' | 'core' | 'tank'; storey?: number
  /** Concrete lift walls: thickness, and the bars as [size, spacing], [number, size] at each end and corner, and over how many mm from it. */
  wallThick?: number; upright?: [number, number]; ends?: [number, number]; level?: [number, number]; zone?: number; ties?: number
  /** Sized by the user. */
  mine: boolean
  /** Worked out on something a test still has to prove, so it never counts as passing. */
  estimate?: boolean
  state: 'ok' | 'check' | 'fail'; big: boolean; verdict: Status; reason: string; size: string; use: number | null
  bars: { label: string; text: string }[]
  /** Columns: bars along the width and the depth, then the tie legs that hold each of them. */
  grid?: [number, number, number, number]
  /** Beams and columns, for the bar drawings. */
  detail?: Detail
  fails: { name: string; status: Status; required: number | null; provided: number | null; unit: string }[]
  send: Changes
  /** Footings: the columns on it, and its edges on the plan in m (left, top, right, bottom). */
  columns?: string[]; rect?: [number, number, number, number]
  /** Footings: designed thickness in mm, and heights in m from the ground, which is 0. bed: underside of the levelling concrete. */
  /** Footings of one column: middle of the footing from the column in mm (x, y), how far the steady load leans in mm, and what the shape is for. */
  off?: [number, number]; lean?: [number, number]; line?: 'lean' | 'narrow' | 'strap' | 'stuck' | 'raft' | 'pile'
  /** On piles: middle of each on the plan in m, and what they have in common: mm, m, and kN on the one that carries most. */
  piles?: [number, number][]; pile?: { dia: number; length: number; most: number }
  /** A raft: its rectangles on the plan in m, side by side, and their area in m². */
  shape?: [number, number, number, number][]; area?: number
  thick?: number; levels?: { top: number; bottom: number; bed: number }
  /** Beams in the ground and stairs: what they are, and why a beam is there. */
  title?: string; why?: string
  /** Lifts: thickness of the pit floor in mm, and how deep the footings must go to pass under the pit, in m. */
  floor?: number; needs?: number
  /** Beams in the ground, with load factors: kN·m and kN. */
  forces?: { sag: number; hog: number; shear: number; axial: number }
}

/** Sizes of a stair on one storey, in m (stairs.py). going: length of each flight on the plan. top: flat piece at the head of a straight stair. */
export interface StairShape {
  kind: 'dog' | 'straight'; height: number; risers: number; flights: number[]; rise: number; tread: number; going: number[]
  landing: number; width: number; well: number; zone: number; run: number; whole: boolean; top: number
}
export type Wall = 'top' | 'bottom' | 'left' | 'right'
/** A stair in a room. end: the wall with the half-way landing, or at the foot of a straight stair. start and zone: where it lies across the room. */
export interface Stair {
  id: string; bay: Spot; room: [Spot, Spot]; kind: 'dog' | 'straight'; end: Wall; side: 0 | 1; waist: number; beam: [number, number]; start: number; zone: number; run: number; whole: boolean
  levels: { level: number; geometry: StairShape }[]
}
/** A lift (lift.py). end: the wall behind it, opposite the door. car and well: across x front to back, clear, in m. over: from the top floor to the slab over the well. up: how far the well sticks out of the roof. */
export interface Lift {
  id: string; bay: Spot; room: [Spot, Spot]; end: Wall; side: 0 | 1; start: number; zone: number; run: number; whole: boolean
  /** Lifts side by side in the one well, and the least opening for them: across, and front to back. people, kg and car are of each. */
  count: number; need: [number, number]
  people: number; kg: number; car: [number, number]; well: [number, number]; pit: number; over: number; up: number; levels: { level: number }[]
  /** Concrete walls (core_wall.py), or null for brick. thick: mm. */
  core?: { thick: number } | null
}
/** A water tank on the roof (tank.py). level: the storey under it. rect: left, top, right, bottom on the plan in m. size: across and high of a bought tank, or length, width and water depth inside a concrete one. thick, wall: mm; tall: m above the roof. */
export interface Tank {
  id: string; bay: Spot; room: [Spot, Spot]; level: number; rect: [number, number, number, number]; litres: number; kind: 'plastic' | 'concrete'
  size: number[]; thick: number; wall?: number; wide: number; tall: number; span: number; dead: number; water: number; flat: boolean
}
/** A beam between columns in the ground. at: direction and first grid point. */
export interface GroundBeam {
  id: string; kind: 'plinth' | 'tie' | 'strap'; name: string; why: string; at?: ['x' | 'y', number, number]; from: Spot; to: Spot; span: number; b: number; D: number; auto: [number, number]; mine: boolean
  wall: number; dead: number
}

/** A change that was tried on the whole building. left: parts that would still need attention.
 *  more: cost against now, in rupees. rows: [what, now, then]. open: what the change does not settle. */
interface Tried { set: Partial<BuildingInput>; left: number; change: string; cost: number; more: number; rows: [string, string, string][]; open: string[]
  /** What has to be proven before it holds, where that is so. */
  estimate: string | null }
export interface FixOption extends Tried { title: string; why: string }
/** Changes that together leave the fewest problems. */
export interface FixPlan extends Tried { steps: string[]; whys: string[]; still: string[] }
export interface Fixes {
  before: number
  issues: { title: string; why: string; part: { kind: Part['kind']; id: string }; options: FixOption[]; outcome?: Outcome }[]
  /** The best plan, and all the plans to choose from, best first. */
  plan: FixPlan | null
  plans: FixPlan[]
}

/** Versions of a building that cost less, take less material or are easier to build, and pass every check (thrift.py), best first. passes: false if the building needs fixing first. */
export interface Cheaper { tried: number; passes: boolean; plans: (FixPlan & { saved: number; quantities: Quantities; ease: Ease })[]; /** Of the building as it is. */ ease: Ease | null }
/** How many different sizes there are of each kind of part, thicknesses of bars, and columns with crowded bars. */
export interface Ease { column: number; beam: number; tie: number; footing: number; bar: number; crowded: number }

export interface BuildingDesign { loads: BuildingLoads; parts: Part[]; todo: { name: string; done: boolean; text: string }[] }

/** Cheaper sections that pass every check (suggestions.py). */
export interface EconomyData {
  level: 'good' | 'some' | 'much'; saving: number; cost: number; use: number | null; costNote: string
  options: { title: string; changes: Changes; cost: number; saving: number; use: number | null; why: string; caution: string | null }[]
}

export interface Ground { kind: string | null; name: string; sbc: number; source: 'report' | 'own' | 'assumed' | 'layers'; soil: string; why: string; /** What was typed, if that is net */ typed?: number }

export interface BuildingLoads {
  slab: number; slabAuto: number; slabMine: boolean
  ground: Ground
  /** Parts that were taken out but have to stay, with the reason. */
  back: string[]
  slabs: { id: string; bay: Spot; areas: { level: number; room: [Spot, Spot] }[]; cut: boolean; lx: number; ly: number; floor: Load | null; roof: Load; send: Changes; strip?: [number, number]; triangle?: [Spot, Spot, Spot]; levels?: number[] }[]
  beams: BuildingBeam[]
  balconies: (Load & { id: string; from: Spot; to: Spot; storey: number; out: number; length: number; D: number; limit: number; bump: 'wall' | 'roof' | null; send: Changes })[]
  /** b: mm across the plan, D: mm down it, size: the larger of the two. */
  columns: { id: string; at: Spot; size: number; b: number; D: number; auto: number; mine: boolean; small: boolean; storeys: (Load & { level: number; src?: Source[] })[]; footing: Load & { side: number; send: Changes }; send: Changes }[]
  earthquake: { weight: number; zone: string; x: { force: number; share: number }; y: { force: number; share: number } }
  total: Load & { area: number; perArea: number; concrete: number }
  stairs: Stair[]
  lifts: Lift[]
  tanks: Tank[]
  ties: GroundBeam[]
  /** Columns side by side with no beam between them in the ground. possible: one can be placed. */
  untied: { from: Spot; to: Spot; at: ['x' | 'y', number, number]; want: string | null; why: string; possible: boolean }[]
  warnings: string[]
  assumptions: string[]
  /** Where footings have to stop: left, top, right, bottom of the plan in m. */
  plot?: (number | null)[]
  tall: number[]; footDepth: number
  /** Only with the full design. */
  frame?: FrameAnalysis
  cost?: number; footConcrete?: number; quantities?: Quantities; barList?: BarGroup[]
  /** Footings that touch: gap in mm, negative for an overlap. */
  clashes?: { a: string; b: string; gap: number }[]
  /** One slab under everything: chosen by the user, or because other footings would not do. */
  raft?: 'asked' | 'needed' | 'walls' | 'piles' | 'impossible' | null
  /** The piles under the building: mm, m, safe load of one in kN, and if that comes from a soil report. slab: they stand under one slab. aim: kN that a test must prove, where known is what the soil gives now. */
  piles?: { dia: number; length: number; safe: number; count: number; given: boolean; bad: number; slab?: boolean; aim?: number; known?: number
    /** From the layers of a borehole (borehole.py): kN at failure on the side in each and under the end, why it cannot count on it, and what the report leaves out. */
    bored?: { name: string; of: number; layers: { kind: string; top: number; bottom: number; by: 'cu' | 'phi' | 'n' | null; skin: number }[]; end: number; stop: 'rock' | 'depth' | null; missing: string[] } } | null
  settle?: Settle
  groundView?: GroundView
  bearing?: Bearing
  advice?: Advice
  whole?: WholeCheck[]
  stand?: Standing
  joints?: Joint[]
  basis?: Basis
}

/** How much every footing sinks, estimated from the layers (settle.py), in mm. */
export interface Settle {
  state: 'none' | 'over' | 'open' | 'ok'; text: string; given: number | null; missing: string[]; /** Part of the ground is not counted. */ short: boolean
  low?: number; high?: number; limit?: number; bore?: string; worst?: string
  /** What clay without a test for it could come to, mm, where that is more than allowed. */
  doubt?: { mm: number; limit: number; bore: string } | null
  /** later: the part of high that comes in the years after, in clay. */
  feet: { id: string; low: number; high: number; limit: number; bore: string; later: number }[]
  /** Columns beside each other, the most uneven first. gap: m; mm: how much more one sinks; part: one in so many of the gap. */
  pairs: { a: string; b: string; gap: number; mm: number; limit: number; part: number | null; state: 'ok' | 'open' | 'over' }[]
  apart: { a: string; b: string; mm: number; limit: number; ok: boolean; sure: boolean } | null
}

/** Where the beams meet one column (joints.py). use: push through the joint over its strength, at its worst floor; 0 where no check is needed. crowded: which bars have no room.
 *  roomy: the least size, across and down the plan, that gives room. open: the column itself does not pass yet. */
export interface Joint { id: string; level: number | null; way: 'x' | 'y' | null; faces: number; need: number; can: number; use: number; crowded: string[]; roomy?: [number, number]; open: boolean }
/** What the design rests on (basis.py). ask: who must confirm it. */
export interface Basis {
  rows: { group: string; what: string; value: string; from: 'report' | 'input' | 'worked' | 'code' | 'assumed'; note: string; ask: string | null }[]
  codes: { what: string; code: string; edition: string; status: 'checked' | 'partly' | 'confirm'; note: string; left: string }[]
}

/** Whether a foundation slides, tips or lifts (stand.py). safe: times safe against sliding; with: how many others hold it through beams in the ground. */
export interface Standing {
  friction: number; water: boolean; by: 'piles' | 'raft' | null
  rows: { id: string; columns: string[]; push: number; holds: number; safe: number; need: number; case: 'steady' | 'push'; way: 'x' | 'y'; with: number; together?: number; tip: number | null; tipNeed?: number; lifted: boolean; state: 'ok' | 'bad' }[]
}

/** One check of the building as a whole (whole.py). look: met by one edition of the code, not by the other, or open. do: what helps. */
export interface WholeCheck { name: string; state: 'ok' | 'look' | 'bad'; text: string; clause: string; do: string }

/** The safe pressure that the layers allow under every footing (bearing.py), in kN/m². value: one figure to design all of them with. */
export interface Bearing {
  state: 'none' | 'ok' | 'open' | 'low'; used: number; value: number | null; by?: 'strength' | 'sinking'; text: string; over: string[]; notes: string[]
  /** size in m. atFailure, strength and sinking are net: over the weight of the earth dug out. safe and press are whole. */
  rows: { id: string; size: [number, number]; atFailure: number; strength: number; sinking: number | null; safe: number; /** Weight of the earth dug out. */ earth: number; press: number; by: 'strength' | 'sinking'; layer: number; bore: string; over: boolean; open: boolean }[]
}

/** What decides the foundation, how to dig for it, and where every soil value came from (ground_advice.py). open: not known. */
export interface AdviceRow { what: string; state: 'ok' | 'look' | 'bad' | 'open'; text: string; clause: string }
export interface Traced { bore: string; layer: number; top: number; bottom: number; kind: string; what: string; value: string; how: 'report' | 'worked' | 'assumed' | 'missing'; note: string; use: string }
export interface Advice { factors: AdviceRow[]; digging: AdviceRow[]; trace: Traced[] }

/** What the boreholes say (ground_view.py). n: corrected N. */
export interface GroundView {
  lines: string[]; differ: string[]; site: { soil: string | null; n: number | null; why: string }
  options: { kind: 'single' | 'shared' | 'raft' | 'pile'; look: boolean; why: string }[]
  derived: { name: string; layers: { n: number | null; nq: number | null; ny: number | null }[] }[]
}

/** Parts with the same bars (bar_list.py). at: the parts on each floor, 0 in the ground. each: bars in one part, not rounded;
 *  length: mm, null where bars run through with laps; metres: in one part. */
export interface BarGroup {
  mark: string; kind: Exclude<Quantities['kinds'][number]['kind'], 'bed'> | 'balcony'; at: [number, string[]][]
  rows: { what: string; shape: string; dims: string; dia: number; each: number; length: number | null; metres: number }[]
}

/** From quantities.py: m3 of concrete, m2 of shuttering, and kg of steel by diameter. */
export interface Quantities {
  kinds: { kind: 'slab' | 'beam' | 'column' | 'footing' | 'pile' | 'bed' | 'tie' | 'stair' | 'lift' | 'core' | 'tank'; concrete: number; form: number; steel: { dia: number; kg: number }[] }[]
  /** Metres of bored pile of one diameter. */
  bored?: { dia: number; length: number } | null
  /** Parts whose design gave no bars to count. */
  missing: number
  /** Usual rates in rupees, and what is added for waste (spill) and for laps and waste of steel, in %. */
  rates: { concrete: number; steel: number; form: number; spill: number; laps: number }
  fck: number; fy: number
  /** m3 of soil as it lies in the ground: dug out, put back and left over. */
  earth: { dug: number; back: number; left: number }
}

/** One way the ground can shake (frame.py). */
export interface Sway {
  base: number; share: number; period: number; weight: number; offCentre: number; push: number[]; drift: number; stability: number; twist: number
  /** Share that concrete lift walls take. */
  walls?: number
  /** The building's own ways of shaking: time of one sway, share of the weight that moves this way, and how much of it is twisting. */
  modes?: { period: number; share: number; turns: number }[]
  /** How much the push was raised to reach the one of the static method. */
  raised?: number
  /** move: mm further than its foot; far: mm from where the floor stood. */
  storeys: { level: number; shear: number; move: number; ratio: number; stability: number; far: number }[]
  /** The bent shape under the calculated push (frame.py). floors: moves along x and y of the corner of the plan, m, and the turn. joints: [level, move, turn] of each column. at: where each push acts. feet: how far each footing moves up and turns, on soil that gives way. */
  picture?: { floors: [number, number, number][]; joints: Record<string, { x?: [number, number, number][]; y?: [number, number, number][] }>; at: [number, number][]; scale: number; feet?: Record<string, { x?: [number, number]; y?: [number, number] }> }
}
/** The wind one way (wind.py). total, push: kN; sway: movement of the top over the height; worse: it pushes harder than the earthquake. */
export interface WindWay { push: number[]; total: number; cf: number; ka: number; kd: number; sway: number; worse: boolean; storeys: { level: number; k2: number; speed: number; pressure: number }[] }
export interface Wind { basic: number; assumed: boolean; site: string; coast: boolean; k1: number; k4: number; height: number; sway: number; directions: { x: WindWay; y: WindWay } }
export interface FrameAnalysis { sway: { wind: Wind; directions: { x: Sway; y: Sway }; limit: number; drift: number; stability: number; twist: number; moves: boolean; exact: boolean } }

/** One thing a part must resist, at its worst. need, can: in the unit of the action. pu, mx, my: load and bending together, kN and kN·m. from: the earthquake's own part of need. */
export interface Demand { use: number; storey: number; case: string; need?: number; can?: number; from?: number | null; pu?: number; mx?: number; my?: number; canX?: number; canY?: number; way?: 'x' | 'y' }
/** What an earthquake asks of one part, next to the building's own loads. All uses are demand over strength; 1 is the limit. */
export interface Impact {
  id: string; kind: 'beam' | 'column' | 'core' | 'footing'; state: Part['state']
  actions: { name: string; unit: string; steady: Demand; quake: Demand & { way: 'x' | 'y' }; ways: { x: number; y: number } }[]
  governs: string; way: 'x' | 'y'; storey: number; case: string
  /** Foundations only: what it is, and the columns that stand on it. */
  form?: 'pad' | 'shared' | 'strap' | 'raft' | 'piles' | 'pileRaft'; columns?: string[]
  steady: number; quake: number; overall: number; adds: number; why: string
  /** Use on each storey, and for a column the push that goes down through it, kN. */
  levels?: Record<string, number>; carries?: { x: number[]; y: number[] }
}
export interface Impacts { parts: Impact[]; left: { id: string; kind: Part['kind']; why: string }[]; zone: string }

/** One look at the building: with the feet held firmly (times is null), or on soil this many times as stiff as is likely. roof: mm; period: s. */
export interface FootCase { times: number | null; drift: number; stability: number; roof: number; period?: { x: number; y: number } }
export interface FootPart { id: string; kind: 'beam' | 'column' | 'footing'; state: Part['state']; storey: number; governs: string; held: number; soft: number; over: boolean }
/** soft_soil.py. why: the reason if it is not worked out. left: what was not checked again. */
export interface SoftSoil { why: string | null; designed?: boolean; limit?: number; stiff?: number; cases?: FootCase[]; over?: FootPart[]; most?: FootPart[]; count?: number; left?: string[]
  /** The bent shape with feet held firmly and on the softer soil. */
  picture?: Record<'held' | 'soft', Record<'x' | 'y', NonNullable<Sway['picture']>>>
  /** By "kind id": the use on soil that gives way, and on each storey. */
  uses?: Record<string, { use: number; over: boolean; state: Part['state']; levels: Record<string, number> | null }> }

export interface Described { changes: Partial<BuildingInput>; understood: string[] }

/** marks and storey: where in a drawing the problem is. */
export interface FieldError { field: string | null; message: string; marks?: number[][]; storey?: number | null }

export class ApiError extends Error {
  fields: FieldError[]
  constructor(fields: FieldError[]) {
    super(fields.map((f) => f.message).join('; '))
    this.fields = fields
  }
}

/** True when the page runs the engine itself (the in-browser build) instead of calling the API. */
export const IN_BROWSER = import.meta.env.VITE_ENGINE === 'browser'

export type EngineCall = 'rc_design' | 'rc_design_slab' | 'rc_design_column' | 'rc_design_footing' | 'rc_design_wall' | 'rc_compare_walls' | 'rc_building' | 'rc_ideas' | 'rc_fixes' | 'rc_cheaper' | 'rc_impact' | 'rc_soft_soil' | 'rc_rearrange' | 'rc_rehouse' | 'rc_columns' | 'rc_design_building' | 'rc_part_advice' | 'rc_sketch' | 'rc_describe'

async function inBrowser<T>(lane: Lane, fn: EngineCall, ...args: string[]): Promise<T> {
  const { callEngine } = await import('./engine')
  const reply = await callEngine<T>(lane, fn, ...args)
  if (!reply.ok) throw new ApiError(reply.errors)
  return reply.data
}

const design = <T,>(member: Member, fn: EngineCall, input: AnyInput) => ask<T>(`${member}/design`, fn, input)

async function ask<T>(path: string, fn: EngineCall, input: object, lane: Lane = 'now'): Promise<T> {
  if (IN_BROWSER) return inBrowser<T>(lane, fn, JSON.stringify(input))
  const res = await fetch(`/api/${path}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(input),
  })
  if (res.ok) return res.json()
  throw await errorFrom(res)
}

export const designBeam = (input: BeamInput) => design<BeamResponse>('beam', 'rc_design', input)
export const designSlab = (input: SlabInput) => design<SlabResponse>('slab', 'rc_design_slab', input)
export const designColumn = (input: ColumnInput) => design<ColumnResponse>('column', 'rc_design_column', input)
export const designFooting = (input: FootingInput) => design<FootingResponse>('footing', 'rc_design_footing', input)
export interface WallComparison {
  rows: { kind: string; name: string; size: string; concrete: number; steel: number; dig: number; cost: number; passes: boolean; fails: string[]; limit: string }[]
  best: string | null
}
export const compareWalls = (input: WallInput) => ask<WallComparison>('wall/compare', 'rc_compare_walls', input)
export const designWall = (input: WallInput) => design<WallResponse>('wall', 'rc_design_wall', input)

export const buildingLoads = (input: BuildingInput) => ask<BuildingLoads>('building/loads', 'rc_building', input)
export const partAdvice = (kind: Part['kind'], form: Changes) => ask<{ suggestions: Suggestions | null; economy: EconomyData | null }>('building/advice', 'rc_part_advice', { kind, form })

/** Designs worked out so far, so that a fix that was tried, or a step that is undone, shows at once. */
const designs = new Map<string, BuildingDesign>()
const KEPT = 24

/** Design every part, in short turns so that a newer change is not kept waiting. Null once `live` says the answer is no longer wanted. */
export async function designBuilding(input: BuildingInput, live: () => boolean, lane: Lane = 'now'): Promise<BuildingDesign | null> {
  const key = JSON.stringify(input)
  const found = designs.get(key) ?? await inSlices<BuildingDesign>('building/design', 'rc_design_building', input, live, lane)
  if (!found) return null
  designs.delete(key)
  designs.set(key, found)
  if (designs.size > KEPT) designs.delete(designs.keys().next().value!)
  return found
}
/** What an earthquake asks of each part. The design it starts from is still in the engine's memory. */
export const earthquakeImpact = (input: BuildingInput, live: () => boolean) => inSlices<Impacts>('building/impact', 'rc_impact', input, live, 'now')
/** The earthquake with footings that turn and sink a little. */
export const softSoil = (input: BuildingInput, live: () => boolean) => inSlices<SoftSoil>('building/soft-soil', 'rc_soft_soil', input, live, 'now')
/** Whether this building has been designed already. */
export const isDesigned = (input: BuildingInput) => designs.has(JSON.stringify(input))
/** How far a search for fixes has got: changes tried, and the best of them, which can be applied as it is. */
export interface FixProgress { tried: number; plan: Fixes['plan'] }
export const findFixes = (input: BuildingInput, live: () => boolean, onTurn?: (p: FixProgress) => void) =>
  inSlices<Fixes, FixProgress>('building/fixes', 'rc_fixes', input, live, 'ahead', onTurn)
export const findCheaper = (input: BuildingInput, aim: 'cost' | 'material' | 'build', live: () => boolean, onTurn?: (p: Cheaper) => void) =>
  inSlices<Cheaper, Cheaper>('building/cheaper', 'rc_cheaper', { ...input, aim }, live, 'ahead', onTurn)
/** The stairs and lifts of one plan, in the nearest rooms of another that they fit; lost counts those that fit nowhere. */
export const rehouse = (from: BuildingInput, to: Partial<BuildingInput>, shift: [number, number]) => ask<{ set: Partial<BuildingInput>; lost: number }>('building/rehouse', 'rc_rehouse', { from, to, shift })
/** The same rooms with their columns set out again; null where that cannot be done. */
export const rearrangeBuilding = async (input: BuildingInput, spacing: Spacing | number[]) => (await ask<{ set: Partial<BuildingInput> | null }>('building/rearrange', 'rc_rearrange', { ...input, spacing })).set
/** The numbers of columns the same rooms can stand on, fewest first, each with a spacing for rearrangeBuilding. */
export const columnChoices = (input: BuildingInput) => ask<ColumnChoice[]>('building/columns', 'rc_columns', input, 'ahead')

/** Work that is done a little at a time, so that the page stays alive. Null once it is no longer wanted. */
async function inSlices<T, P = object>(path: string, fn: EngineCall, input: BuildingInput & { aim?: string }, live: () => boolean, lane: Lane, onTurn?: (p: P) => void): Promise<T | null> {
  while (live()) {
    const r = await ask<({ done: true } & T) | ({ done: false } & P)>(path, fn, { ...input, seconds: lane === 'ahead' ? 0.5 : 0.2 }, lane)
    if (r.done) return live() ? r : null
    if (live()) onTurn?.(r)
    await new Promise((go) => setTimeout(go, 0))
  }
  return null
}
export const buildingIdeas = (input: BuildingInput) => ask<Idea[]>('building/ideas', 'rc_ideas', input, 'ahead')
/** plans: the walls of each storey, from the ground up. */
export const sketchBuilding = (plans: number[][][], spacing: Spacing) => ask<Sketched>('building/sketch', 'rc_sketch', { plans, spacing })
export const describeBuilding = (text: string) => ask<Described>('building/describe', 'rc_describe', { text })

async function errorFrom(res: Response): Promise<ApiError> {
  const body = await res.json().catch(() => null)
  const detail = body?.detail
  if (Array.isArray(detail)) {
    return new ApiError(
      detail.map((d: Partial<FieldError> & { loc?: string[]; msg?: string }) => ({
        marks: d.marks, storey: d.storey,
        field: d.field ?? (d.loc ? String(d.loc[d.loc.length - 1]) : null),
        message: d.message ?? d.msg ?? 'Invalid value',
      })),
    )
  }
  return new ApiError([{ field: null, message: `Server error (${res.status}). Is the API running?` }])
}

/** Save the PDF report or Excel schedule for the design on screen. */
export async function downloadExport(member: Member, kind: 'report.pdf' | 'bbs.xlsx', meta: ReportMeta, data: DesignResponse) {
  if (IN_BROWSER || member !== 'beam') {
    // Made in the page: always in the in-browser build, and for all but beams, which alone have a server report.
    const [{ buildReportPdf, buildBbsXlsx }, { saveFile }] = await Promise.all([import('./browserExports'), import('./engine')])
    const file = kind === 'report.pdf' ? await buildReportPdf(member, data, meta) : await buildBbsXlsx(data, meta)
    return saveFile(file.filename, file.bytes)
  }
  const res = await fetch(`/api/beam/${kind}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ beam: data.input, meta }),
  })
  if (!res.ok) throw await errorFrom(res)
  const blob = await res.blob()
  const match = /filename="([^"]+)"/.exec(res.headers.get('Content-Disposition') ?? '')
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = match?.[1] ?? kind
  document.body.appendChild(a)
  a.click()
  a.remove()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}
