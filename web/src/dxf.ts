// The building as a drawing that AutoCAD and other CAD programs open: a DXF
// file in the plain R12 format, everything in millimetres. It holds a footing
// plan, a beam plan for each different floor, sections, and schedules of every
// size and its bars. Made from the design that is on the screen.

import type { BuildingDesign, BuildingInput, Lift, Part, ReportMeta, Stair } from './api'
import { barText, beamCross, beamSide, columnCross, columnSide, placeOf } from './barDrawing'
import type { Cross, Side, Tall } from './barDrawing'
import { memberName, num, pdfText, today } from './browserExports'
import { cutOf, level } from './footingSection'
import { edgeOf } from './status'
import type { FootingCut } from './footingSection'
import { floorName } from './grid'
import { wallCut, wellLines } from './liftDrawing'
import { floorLeft, pieces, planLines } from './stairShape'
import { beamEnds, columnLines, gridAt, gridLines, layouts, onColumns, storeyNames } from './planLines'

/** Name and AutoCAD colour number of each layer. */
const LAYERS = { GRID: 8, COLUMNS: 1, BEAMS: 5, SLABS: 9, FOOTINGS: 3, GROUND_BEAMS: 4, STAIRS: 6, BARS: 1, STIRRUPS: 3, SECTIONS: 7, DIMENSIONS: 2, TEXT: 7, TABLES: 8, ATTENTION: 1 } as const
type Layer = keyof typeof LAYERS
type Spot = [number, number]

/** Text heights in mm: 2.5 mm and 5 mm on paper at 1:100. */
const SMALL = 180
const TEXT = 250
const TITLE = 500
/** Sections are drawn this many times full size, to be readable beside the plans. */
const ENLARGE = 4

/** Collects shapes and writes them as DXF. Up is +y, as in CAD. */
class Drawing {
  private out: string[] = []
  private box = [Infinity, Infinity, -Infinity, -Infinity]

  private put(...pairs: [number, string | number][]) {
    for (const [code, v] of pairs) this.out.push(String(code), typeof v === 'number' && code >= 10 && code < 60 ? String(Math.round(v * 1000) / 1000) : String(v))
  }
  private seen(...spots: Spot[]) {
    for (const [x, y] of spots) this.box = [Math.min(this.box[0], x), Math.min(this.box[1], y), Math.max(this.box[2], x), Math.max(this.box[3], y)]
  }
  line(layer: Layer, a: Spot, b: Spot, style?: 'DASHED' | 'CENTER') {
    this.seen(a, b)
    this.put([0, 'LINE'], [8, layer], ...(style ? [[6, style] as [number, string]] : []), [10, a[0]], [20, a[1]], [30, 0], [11, b[0]], [21, b[1]], [31, 0])
  }
  shape(layer: Layer, spots: Spot[], style?: 'DASHED' | 'CENTER') {
    this.seen(...spots)
    this.put([0, 'POLYLINE'], [8, layer], ...(style ? [[6, style] as [number, string]] : []), [66, 1], [10, 0], [20, 0], [30, 0], [70, 1])
    for (const [x, y] of spots) this.put([0, 'VERTEX'], [8, layer], [10, x], [20, y], [30, 0])
    this.put([0, 'SEQEND'], [8, layer])
  }
  rect(layer: Layer, x: number, y: number, x2: number, y2: number, style?: 'DASHED' | 'CENTER') {
    this.shape(layer, [[x, y], [x2, y], [x2, y2], [x, y2]], style)
  }
  solid(layer: Layer, x: number, y: number, x2: number, y2: number) {
    this.seen([x, y], [x2, y2])
    this.put([0, 'SOLID'], [8, layer], [10, x], [20, y], [30, 0], [11, x2], [21, y], [31, 0], [12, x], [22, y2], [32, 0], [13, x2], [23, y2], [33, 0])
  }
  circle(layer: Layer, [x, y]: Spot, r: number) {
    this.seen([x - r, y - r], [x + r, y + r])
    this.put([0, 'CIRCLE'], [8, layer], [10, x], [20, y], [30, 0], [40, r])
  }
  /** align: which point of the text stands at the spot. */
  text(layer: Layer, [x, y]: Spot, height: number, text: string, align: 'left' | 'middle' = 'left', turn = 0) {
    this.seen([x, y])
    // The oldest format has no accents or symbols.
    const plain = pdfText(text).replace(/₹/g, 'Rs ').replace(/[^\x20-\x7e]/g, '')
    this.put([0, 'TEXT'], [8, layer], [10, x], [20, y], [30, 0], [40, height], [1, plain], ...(turn ? [[50, turn] as [number, number]] : []),
      ...(align === 'middle' ? [[72, 1], [11, x], [21, y], [31, 0], [73, 2]] as [number, number][] : []))
  }
  /** A size between two points, with short slanting ticks. off: how far the line stands from them. */
  size(a: Spot, b: Spot, off: number, height = SMALL, label?: string) {
    const flat = a[1] === b[1]
    const move = ([x, y]: Spot): Spot => (flat ? [x, y + off] : [x + off, y])
    const [p, q] = [move(a), move(b)]
    const t = height / 3
    this.line('DIMENSIONS', p, q)
    for (const [from, to] of [[a, p], [b, q]]) {
      this.line('DIMENSIONS', from, to)
      this.line('DIMENSIONS', [to[0] - t, to[1] - t], [to[0] + t, to[1] + t])
    }
    const middle: Spot = [(p[0] + q[0]) / 2, (p[1] + q[1]) / 2]
    const text = label ?? String(Math.round(Math.abs(flat ? b[0] - a[0] : b[1] - a[1])))
    this.text('DIMENSIONS', flat ? [middle[0], middle[1] + height * 0.8] : [middle[0] - height * 0.8, middle[1]], height, text, 'middle', flat ? 0 : 90)
  }
  file(): string {
    const [x, y, x2, y2] = this.box
    const body = this.out.splice(0)
    this.put([0, 'SECTION'], [2, 'HEADER'], [9, '$ACADVER'], [1, 'AC1009'], [9, '$EXTMIN'], [10, x], [20, y], [30, 0], [9, '$EXTMAX'], [10, x2], [20, y2], [30, 0],
      [9, '$LTSCALE'], [40, 1], [0, 'ENDSEC'], [0, 'SECTION'], [2, 'TABLES'])
    this.put([0, 'TABLE'], [2, 'LTYPE'], [70, 3], [0, 'LTYPE'], [2, 'CONTINUOUS'], [70, 0], [3, 'Solid line'], [72, 65], [73, 0], [40, 0],
      [0, 'LTYPE'], [2, 'DASHED'], [70, 0], [3, 'Dashed'], [72, 65], [73, 2], [40, 300], [49, 200], [49, -100],
      [0, 'LTYPE'], [2, 'CENTER'], [70, 0], [3, 'Centre line'], [72, 65], [73, 4], [40, 1000], [49, 700], [49, -100], [49, 100], [49, -100], [0, 'ENDTAB'])
    const layers = Object.entries(LAYERS)
    this.put([0, 'TABLE'], [2, 'LAYER'], [70, layers.length + 1], [0, 'LAYER'], [2, '0'], [70, 0], [62, 7], [6, 'CONTINUOUS'])
    for (const [name, colour] of layers) this.put([0, 'LAYER'], [2, name], [70, 0], [62, colour], [6, 'CONTINUOUS'])
    this.put([0, 'ENDTAB'], [0, 'TABLE'], [2, 'STYLE'], [70, 1], [0, 'STYLE'], [2, 'STANDARD'], [70, 0], [40, 0], [41, 1], [50, 0], [71, 0], [42, 200], [3, 'txt'], [4, ''], [0, 'ENDTAB'],
      [0, 'ENDSEC'], [0, 'SECTION'], [2, 'ENTITIES'])
    return [...this.out, ...body, '0', 'ENDSEC', '0', 'EOF', ''].join('\r\n')
  }
}

/** Parts that are built alike: same size, same bars. */
interface Type { mark: string; parts: Part[] }
const MARKS: [Type['mark'], Part['kind'][]][] = [['SL', ['slab', 'balcony']], ['BM', ['beam']], ['CL', ['column']], ['FT', ['footing']], ['GB', ['tie']], ['ST', ['stair']], ['LF', ['lift']], ['LW', ['core']], ['WT', ['tank']]]

export function typesOf(parts: Part[]): Type[] {
  return MARKS.flatMap(([mark, kinds]) => {
    const seen = new Map<string, Part[]>()
    for (const p of parts.filter((p) => kinds.includes(p.kind))) {
      const key = JSON.stringify([p.kind, p.title, p.size, p.bars.map((b) => [b.label, b.text]), p.grid, p.state === 'ok'])
      seen.set(key, [...(seen.get(key) ?? []), p])
    }
    return [...seen.values()].map((of, k) => ({ mark: `${mark}${k + 1}`, parts: of }))
  })
}

/** A beam or column cut through, with its bars. Top left corner at (x, y). */
function crossSection(d: Drawing, c: Cross, x: number, y: number) {
  const at = (u: number, v: number): Spot => [x + u * ENLARGE, y - v * ENLARGE]
  const box = (layer: Layer, a: number) => { const [p, q] = [at(a, a), at(c.b - a, c.D - a)]; d.rect(layer, p[0], q[1], q[0], p[1]) }
  box('SECTIONS', 0)
  box('STIRRUPS', c.cover)
  box('STIRRUPS', c.cover + c.link)
  for (const [u, v, u2, v2] of c.links) d.line('STIRRUPS', at(u, v), at(u2, v2))
  for (const o of c.dots) d.circle('BARS', at(o.x, o.y), (o.dia / 2) * ENLARGE)
  d.size(at(0, c.D), at(c.b, c.D), -300, SMALL * 0.7, String(c.b))
  d.size(at(0, c.D), at(0, 0), -300, SMALL * 0.7, String(c.D))
}

/** A beam from the side at full size. The middle of its left support is at x, its top at y. */
function beamElevation(d: Drawing, s: Side, x: number, y: number) {
  const [left, right] = [s.ends[0].width / 2, s.span - s.ends[1].width / 2]
  s.ends.forEach((e, k) => {
    const c = x + (k ? s.span : 0)
    d.rect('SECTIONS', c - e.width / 2, y - s.D - (s.onBeam ? 60 : 400), c + e.width / 2, y + (s.onBeam ? 0 : 400))
    if (e.name) d.text('TEXT', [c, y + 550], SMALL, e.name, 'middle')
  })
  d.rect('SECTIONS', x + left, y - s.D, x + right, y)
  for (const u of s.links) d.line('STIRRUPS', [x + u, y - 30], [x + u, y - s.D + 30])
  for (const b of s.bars) d.line('BARS', [x + b.at[0], y - b.at[1]], [x + b.at[2], y - b.at[3]])
  if (s.over) for (const [a, b] of [[left, left + s.over], [right - s.over, right]]) d.size([x + a, y], [x + b, y], 200, SMALL * 0.7, num(s.over, 0))
  for (const z of s.zones) d.size([x + z.from, y - s.D], [x + z.to, y - s.D], -500, SMALL * 0.7, `${num(z.to - z.from, 0)}, every ${num(z.every, 0)}`)
}

/** One storey of a column at full size. Its left side is at x, the floor at y. */
function columnElevation(d: Drawing, s: Tall, bars: number[], x: number, y: number) {
  d.line('SECTIONS', [x, y - 300], [x, y + s.clear + 300]); d.line('SECTIONS', [x + s.side, y - 300], [x + s.side, y + s.clear + 300])
  for (const h of [0, s.clear]) d.line('SECTIONS', [x - 400, y + h], [x + s.side + 400, y + h], 'CENTER')
  for (const u of bars) d.line('BARS', [x + u, y - 300], [x + u, y + s.clear + 300])
  for (const h of s.links) d.line('STIRRUPS', [x + 40, y + h], [x + s.side - 40, y + h])
  for (const z of s.zones) {
    d.size([x + s.side, y + z.from], [x + s.side, y + z.to], 600, SMALL * 0.7)
    d.text('TEXT', [x + s.side + 800, y + (z.from + z.to) / 2], SMALL * 0.7, `every ${num(z.every, 0)}`)
  }
}

/** A cut through a footing at full size. The ground is at (x, y), x at the left end of the footing. */
function footingSection(d: Drawing, cut: FootingCut, x: number, y: number) {
  const [w, end] = [cut.wide, x + cut.wide]
  d.rect('SECTIONS', x, y + cut.bottom, end, y + cut.top)
  d.rect('SECTIONS', x - 100, y + cut.bed, end + 100, y + cut.bottom, 'DASHED')
  d.line('SECTIONS', [x - 500, y], [end + 500, y], 'CENTER')
  for (const c of cut.columns) {
    const [a, b] = [x + c.at - c.size / 2, x + c.at + c.size / 2]
    for (const [side, inward] of [[a, 1], [b, -1]]) {
      d.line('SECTIONS', [side, y + 300], [side, y + cut.top])
      d.line('BARS', [side + 60 * inward, y + 300], [side + 60 * inward, y + cut.bottom + 60])
    }
    d.text('TEXT', [(a + b) / 2, y + 450], SMALL, c.id, 'middle')
  }
  for (const at of cut.piles?.at ?? []) {
    const [a, b, low] = [x + at - cut.piles!.dia / 2, x + at + cut.piles!.dia / 2, y + cut.bottom - 1000 * cut.piles!.length]
    d.rect('SECTIONS', a, low, b, y + cut.bottom)
    for (const u of [a + 60, b - 60]) d.line('BARS', [u, low + 60], [u, y + cut.top - 100])
  }
  if (cut.piles) d.text('TEXT', [end + 300, y + cut.bed - 600], SMALL, `Piles ${cut.piles.dia} wide, ${cut.piles.length} m long`)
  d.line('BARS', [x + 50, y + cut.bottom + 60], [end - 50, y + cut.bottom + 60])
  if (cut.columns.length > 1) d.line('BARS', [x + 50, y + cut.top - 60], [end - 50, y + cut.top - 60])
  d.size([x, y + cut.bed], [end, y + cut.bed], -350, SMALL, String(w))
  d.size([end, y + cut.bottom], [end, y + cut.top], 350)
  d.size([end, y + cut.bottom], [end, y], 900)
  const last = { y: Infinity }
  for (const [name, mm] of [['Ground', 0], ['Top', cut.top], ['Underside', cut.bottom], ['Levelling concrete', cut.bed]] as const) {
    const at = Math.min(y + mm, last.y - SMALL * 1.4)
    last.y = at
    d.text('DIMENSIONS', [x - 3300, at - SMALL / 2], SMALL, `${name} ${level(mm)}`)
  }
}

/** A stair seen from the side at full size, with its lower floor at y and the wall at its end at x. */
function stairSection(d: Drawing, st: Stair, x: number, y: number) {
  const g = st.levels[0].geometry
  const mm = ([u, z]: [number, number]): Spot => [x + u * 1000, y + z * 1000]
  for (const p of pieces(g, st.waist, st.side)) {
    d.shape('STAIRS', p.outline.map(mm))
    const [a, b] = p.outline.slice(-2)
    // Main bars, 25 mm above the underside.
    d.line('BARS', mm([a[0], a[1] + 0.03]), mm([b[0], b[1] + 0.03]))
  }
  const [run, high] = [g.run * 1000, g.height * 1000]
  d.line('SECTIONS', [x - 400, y], [x + run + 400, y], 'CENTER')
  d.line('SECTIONS', [x - 400, y + high], [x + run + 400, y + high], 'CENTER')
  if (g.kind === 'dog') {
    const under = y + g.flights[0] * g.rise * 1000
    d.rect('STAIRS', x - st.beam[0] / 2, under - st.beam[1], x + st.beam[0] / 2, under)
  }
  const [a, b] = pieces(g, st.waist, st.side)[0].at
  d.size([x + a * 1000, y], [x + b * 1000, y], -700, SMALL, `${g.flights[0]} steps, ${Math.round((b - a) * 1000)}`)
  if (g.landing) d.size([x + (g.kind === 'dog' ? a * 1000 - g.landing * 1000 : b * 1000), y], [x + (g.kind === 'dog' ? a * 1000 : (b + g.landing) * 1000), y], -700, SMALL)
  d.size([x + run, y], [x + run, y + high], 900)
}

/** A lift well cut from back to front at full size, with the ground at y and the clear inside from x. */
function liftSection(d: Drawing, l: Lift, p: Part, tall: number[], x: number, y: number) {
  const deep = l.well[1] * 1000, floor = p.floor ?? 200, pit = -l.pit * 1000
  const box = (layer: Layer, u1: number, v1: number, u2: number, v2: number) => d.rect(layer, x + u1, y + v1, x + u2, y + v2)
  box('GROUND_BEAMS', -200, pit - floor, deep + 200, pit)
  for (const u of l.core ? [deep] : [-200, deep]) box('GROUND_BEAMS', u, pit, u + 200, 0)
  let at = 0
  for (const h of tall.slice(0, l.levels.length)) {
    d.line('SECTIONS', [x - 600, y + at], [x + deep + 900, y + at], 'CENTER')
    const next = at + h * 1000
    if (!l.core) box('STAIRS', -230, at, 0, next)
    box('STAIRS', deep, at + 2100, deep + 230, next)
    d.size([x + deep, y + at], [x + deep, y + next], 1100)
    at = next
  }
  d.line('SECTIONS', [x - 600, y + at], [x + deep + 900, y + at], 'CENTER')
  const top = at + l.up * 1000
  if (l.up > 0.01) for (const u of l.core ? [deep] : [-230, deep]) box('STAIRS', u, at, u + 230, top)
  if (l.core) box('COLUMNS', -l.core.thick, pit - floor, 0, top)
  box('SLABS', -230, top, deep + 230, top + 150)
  d.size([x, y + pit], [x, y], -900)
  d.size([x, y + pit - floor], [x + deep, y + pit - floor], -500, SMALL)
  if (l.up > 0.01) d.size([x + deep, y + at], [x + deep, y + top], 1100)
}

/** A ruled table with its top left corner at (x, y). Returns its width and height. */
function table(d: Drawing, x: number, y: number, title: string, head: string[], body: string[][], red: (row: number) => boolean = () => false): Spot {
  const widths = head.map((h, k) => (Math.max(h.length, ...body.map((r) => r[k].length)) + 2) * SMALL * 0.95)
  const wide = widths.reduce((a, b) => a + b, 0)
  const high = SMALL * 2.2
  d.text('TEXT', [x, y], TEXT * 1.2, title)
  let top = y - TEXT
  const start = top
  for (const [n, row] of [head, ...body].entries()) {
    d.line('TABLES', [x, top], [x + wide, top])
    let left = x
    row.forEach((cell, k) => { d.text(n && red(n - 1) ? 'ATTENTION' : 'TEXT', [left + SMALL, top - high * 0.68], SMALL, cell); left += widths[k] })
    top -= high
  }
  d.line('TABLES', [x, top], [x + wide, top])
  let left = x
  for (const w of [0, ...widths]) { left += w; d.line('TABLES', [left, start], [left, top]) }
  return [wide, y - top]
}

export function buildingDxf(design: BuildingDesign, input: BuildingInput, meta: ReportMeta): string {
  const d = new Drawing()
  const { loads, parts } = design
  const types = typesOf(parts)
  const markOf = new Map(types.flatMap((t) => t.parts.map((p) => [p, t.mark] as const)))
  const part = (kind: Part['kind'], id: string) => parts.find((p) => p.kind === kind && p.id === id)
  const mm = (gaps: number[], k: number) => gridAt(gaps, k) * 1000
  const wide = mm(input.xs, input.xs.length)
  const deep = mm(input.ys, input.ys.length)
  const half = new Map(loads.columns.map((c) => [String(c.at), c.size / 2]))
  const [across, down] = [columnLines(design, input, 0), columnLines(design, input, 1)]
  const layerOf = (p: Part | undefined, usual: Layer): Layer => (p && p.state !== 'ok' ? 'ATTENTION' : usual)

  // Sizes and titles stand clear of the footings and balconies that reach outside the grid.
  const rects = parts.flatMap((p) => (p.rect ? [p.rect.map((v) => v * 1000)] : []))
  const past = Math.max(0, ...rects.flatMap(([a, b, a2, b2]) => [-a, -b, a2 - wide, b2 - deep]), ...loads.balconies.map((b) => b.out * 1000))
  const step = wide + 2 * past + 6500
  const near = past + 500

  /** Grid lines, their names and the sizes between them. (x, 0) is the top left corner of the building. */
  const grid = (x: number, title: string, note: string) => {
    const out = near + 1100
    const r = 350
    // Where two lines are close, the second name stands further out.
    const steps = (gaps: number[], lines: number[]) => {
      let last = -Infinity, far = 0
      return lines.map((k) => { const at = mm(gaps, k); far = at - last < 2.2 * r && !far ? 2.2 * r : 0; last = at; return far })
    }
    const [high, left] = [steps(input.xs, across), steps(input.ys, down)]
    across.forEach((k, n) => {
      const [at, top] = [x + mm(input.xs, k), out + high[n]]
      d.line('GRID', [at, top], [at, -deep - past - 300], 'CENTER')
      d.circle('GRID', [at, top + r], r)
      d.text('GRID', [at, top + r], TEXT, String.fromCharCode(65 + k), 'middle')
    })
    down.forEach((k, n) => {
      const [at, side] = [-mm(input.ys, k), x - out - left[n]]
      d.line('GRID', [side, at], [x + wide + past + 300, at], 'CENTER')
      d.circle('GRID', [side - r, at], r)
      d.text('GRID', [side - r, at], TEXT, String(k + 1), 'middle')
    })
    across.slice(1).forEach((k, n) => d.size([x + mm(input.xs, across[n]), near], [x + mm(input.xs, k), near], 0))
    down.slice(1).forEach((k, n) => d.size([x - near, -mm(input.ys, k)], [x - near, -mm(input.ys, down[n])], 0))
    d.size([x, near], [x + wide, near], 500)
    d.size([x - near, -deep], [x - near, 0], -500)
    d.text('TEXT', [x, -deep - past - 1300], TITLE, title)
    d.text('TEXT', [x, -deep - past - 1900], TEXT, note)
  }
  const columnsOn = (x: number, storey: number, names: boolean) => {
    for (const c of loads.columns.filter((c) => c.storeys.length >= storey)) {
      const [u, v] = [x + mm(input.xs, c.at[0]), -mm(input.ys, c.at[1])]
      const [w, h] = [c.b / 2, c.D / 2]
      const p = part('column', c.id)
      const layer = layerOf(p, 'COLUMNS')
      d.solid(layer, u - w, v - h, u + w, v + h)
      d.rect(layer, u - w, v - h, u + w, v + h)
      if (names) d.text(layer, [u + w + 60, v - h - 60 - SMALL], SMALL, `${c.id} (${p ? markOf.get(p) : ''})`)
    }
  }

  let x = 0
  grid(x, 'FOOTING, GROUND BEAM AND COLUMN PLAN', `Underside of footings ${num(loads.footDepth * 1000, 0)} below ground. FT: footing, GB: ground beam, CL: column.`)
  for (const p of parts) {
    if (!p.rect) continue
    const [a, b, a2, b2] = p.rect.map((v) => v * 1000)
    const layer = layerOf(p, 'FOOTINGS')
    if (p.shape) for (const [u, v, u2, v2] of edgeOf(p.shape)) d.line(layer, [x + u * 1000, -v * 1000], [x + u2 * 1000, -v2 * 1000])
    else d.rect(layer, x + a, -b2, x + a2, -b)
    for (const [u, v] of p.piles ?? []) d.circle(layer, [x + u * 1000, -v * 1000], p.pile!.dia / 2)
    d.text(layer, [x + a + 80, -b2 + 80], SMALL, markOf.get(p) ?? '')
  }
  /** Both faces of a slanted beam, clear of its columns, and its name along it. */
  const slanted = (layer: Layer, [u, v, u2, v2]: number[], ends: Spot[], w: number, text: string) => {
    const long = Math.hypot(u2 - u, v2 - v), [a, b] = [(u2 - u) / long, (v2 - v) / long]
    const [cut, cut2] = ends.map((e) => (half.get(String(e)) ?? 0) / Math.max(Math.abs(a), Math.abs(b)))
    for (const s of [-w, w]) d.line(layer, [u + a * cut - b * s, v + b * cut + a * s], [u2 - a * cut2 - b * s, v2 - b * cut2 + a * s])
    const off = w + SMALL * 0.8
    d.text(layer, [(u + u2) / 2 - b * off, (v + v2) / 2 + a * off], SMALL, text, 'middle', (Math.atan2(b, a) * 180) / Math.PI)
  }
  for (const t of loads.ties) {
    const p = part('tie', t.id)
    const layer = layerOf(p, 'GROUND_BEAMS')
    const [u, v, u2, v2] = [x + mm(input.xs, t.from[0]), -mm(input.ys, t.from[1]), x + mm(input.xs, t.to[0]), -mm(input.ys, t.to[1])]
    const [cut, cut2, w] = [half.get(String(t.from)) ?? 0, half.get(String(t.to)) ?? 0, t.b / 2]
    const text = `${p ? markOf.get(p) : ''} ${t.b}x${t.D}`
    const style = t.kind !== 'plinth' ? 'DASHED' : undefined
    if (v !== v2 && u !== u2) slanted(layer, [u, v, u2, v2], [t.from, t.to], w, text)
    else if (v === v2) {
      for (const s of [-w, w]) d.line(layer, [u + cut, v + s], [u2 - cut2, v + s], style)
      d.text(layer, [(u + u2) / 2, v + w + SMALL * 0.8], SMALL, text, 'middle')
    } else {
      for (const s of [-w, w]) d.line(layer, [u + s, v - cut], [u + s, v2 + cut2], style)
      d.text(layer, [u - w - SMALL * 0.8, (v + v2) / 2], SMALL, text, 'middle', 90)
    }
  }
  columnsOn(x, 1, true)

  for (const storeys of layouts(design)) {
    x += step
    const level = storeys[0]
    grid(x, `BEAMS AND SLAB OVER THE ${storeyNames(storeys).toUpperCase()}`, `BM: beam, width x depth. SL: slab.${loads.stairs.some((s) => s.levels.some((l) => l.level === level)) ? ' ST: stair, with its opening.' : ''}${loads.lifts.length ? ' LF: lift, with its opening.' : ''}${loads.tanks.some((t) => t.level === level) ? ' WT: water tank.' : ''}`)
    for (const b of loads.beams.filter((b) => b.levels.some((l) => l.level === level))) {
      const ends = beamEnds(b, input, level)
      if (!ends) continue
      const p = part('beam', b.id)
      const layer = layerOf(p, 'BEAMS')
      const [u, v, u2, v2] = [x + ends[0] * 1000, -ends[1] * 1000, x + ends[2] * 1000, -ends[3] * 1000]
      const flat = v === v2
      const [cut, cut2] = onColumns(b) ? [half.get(String(b.from)) ?? 0, half.get(String(b.to)) ?? 0] : [115, 115]
      const w = b.b / 2
      const text = `${p ? markOf.get(p) : ''} ${b.b}x${b.D}`
      if (!flat && u !== u2 && onColumns(b)) slanted(layer, [u, v, u2, v2], [b.from, b.to], w, text)
      else if (flat) {
        for (const s of [-w, w]) d.line(layer, [u + cut, v + s], [u2 - cut2, v + s])
        d.text(layer, [(u + u2) / 2, v + w + SMALL * 0.8], SMALL, text, 'middle')
      } else {
        for (const s of [-w, w]) d.line(layer, [u + s, v - cut], [u + s, v2 + cut2])
        d.text(layer, [u - w - SMALL * 0.8, (v + v2) / 2], SMALL, text, 'middle', 90)
      }
    }
    const cells = new Set<string>()
    for (const s of loads.slabs) {
      if (s.triangle && s.levels!.includes(level)) {
        const slab = part('slab', s.id)
        const middle = (axis: 0 | 1) => s.triangle!.reduce((t, n) => t + mm(axis ? input.ys : input.xs, n[axis]), 0) / 3
        d.text(layerOf(slab, 'SLABS'), [x + middle(0), -middle(1)], SMALL, `${slab ? markOf.get(slab) : ''}, ${loads.slab} mm`, 'middle')
      }
      for (const a of s.areas.filter((a) => a.level === level)) {
        const [[i, j], [p, q]] = a.room
        for (let m = i; m <= p; m++) for (let n = j; n <= q; n++) cells.add(`${m},${n}`)
        const slab = part('slab', s.id)
        const st = [...loads.stairs, ...loads.lifts].find((st) => String(st.room) === String(a.room) && st.levels.some((l) => l.level === level))
        if (st) { // the largest piece of floor beside the opening
          const [left] = floorLeft(st, gridLines(input.xs), gridLines(input.ys)).sort((a, b) => (b[2] - b[0]) * (b[3] - b[1]) - (a[2] - a[0]) * (a[3] - a[1]))
          if (left) d.text(layerOf(slab, 'SLABS'), [x + 500 * (left[0] + left[2]), -500 * (left[1] + left[3])], TEXT, `${slab ? markOf.get(slab) : ''}, ${loads.slab} mm`, 'middle', left[2] - left[0] < 2 ? 90 : 0)
          continue
        }
        // Off the middle where an extra beam runs through the room.
        const cut = loads.beams.some((b) => !onColumns(b) && b.cuts.some((c) => c.level === level && String(c.room) === String(a.room)))
        const inside = (gaps: number[], from: number, to: number) => mm(gaps, from) + (mm(gaps, to) - mm(gaps, from)) * (cut ? 0.3 : 0.5)
        d.text(layerOf(slab, 'SLABS'), [x + inside(input.xs, i, p + 1), -inside(input.ys, j, q + 1)], TEXT, `${slab ? markOf.get(slab) : ''}, ${loads.slab} mm`, 'middle')
      }
    }
    for (const b of loads.balconies.filter((b) => b.storey === level)) {
      const p = parts.find((p) => p.kind === 'balcony' && p.id === b.id && p.storey === b.storey)
      const [u, v, u2, v2] = [x + mm(input.xs, b.from[0]), -mm(input.ys, b.from[1]), x + mm(input.xs, b.to[0]), -mm(input.ys, b.to[1])]
      const out = b.out * 1000
      const layer = layerOf(p, 'SLABS')
      const flat = v === v2
      const before = cells.has(flat ? `${b.from[0]},${b.from[1] - 1}` : `${b.from[0] - 1},${b.from[1]}`)
      const box = flat ? [u, before ? v - out : v, u2, before ? v : v + out] : [before ? u : u - out, v2, before ? u + out : u, v]
      d.rect(layer, box[0], box[1], box[2], box[3])
      d.text(layer, [(box[0] + box[2]) / 2, (box[1] + box[3]) / 2], SMALL, `${p ? markOf.get(p) : ''}, ${b.D} mm`, 'middle', flat ? 0 : 90)
    }
    for (const l of loads.lifts.filter((l) => l.levels.some((v) => v.level === level))) {
      const p = part('lift', l.id)
      const layer = layerOf(p, 'STAIRS')
      const { opening, inside, cars, between, walls } = wellLines(l, gridLines(input.xs), gridLines(input.ys))
      const box = ([a, b, c, e]: number[]) => d.rect(layer, x + a * 1000, -e * 1000, x + c * 1000, -b * 1000)
      for (const b of [opening, inside, ...cars, ...between, ...walls]) box(b)
      for (const car of cars) {
        d.line(layer, [x + car[0] * 1000, -car[1] * 1000], [x + car[2] * 1000, -car[3] * 1000])
        d.line(layer, [x + car[2] * 1000, -car[1] * 1000], [x + car[0] * 1000, -car[3] * 1000])
      }
      d.text(layer, [x + 500 * (inside[0] + inside[2]), -1000 * inside[1] - SMALL * 1.4], SMALL, p ? markOf.get(p) ?? '' : '', 'middle')
    }
    for (const t of loads.tanks.filter((t) => t.level === level)) {
      const p = part('tank', t.id)
      const layer = layerOf(p, 'STAIRS')
      const [a, b, c, e] = t.rect.map((v) => v * 1000)
      d.rect(layer, x + a, -e, x + c, -b)
      if (t.kind === 'plastic') d.circle(layer, [x + (a + c) / 2, -(b + e) / 2], t.size[0] * 500)
      else d.rect(layer, x + a + t.wall!, -e + t.wall!, x + c - t.wall!, -b - t.wall!)
      d.text(layer, [x + (a + c) / 2, -(b + e) / 2], SMALL, `${p ? markOf.get(p) : ''}, ${t.litres} L ABOVE ROOF`, 'middle')
    }
    for (const st of loads.stairs) {
      const on = st.levels.find((l) => l.level === level)
      if (!on) continue
      const p = part('stair', st.id)
      const layer = layerOf(p, 'STAIRS')
      const lines = planLines(st, on.geometry, gridLines(input.xs), gridLines(input.ys))
      const spot = ([u, v]: number[]): Spot => [x + u * 1000, -v * 1000]
      for (const b of [lines.opening, ...lines.boxes]) { const [[u, v], [u2, v2]] = [spot(b), spot(b.slice(2))]; d.rect(layer, u, v2, u2, v) }
      for (const l of lines.steps) d.line(layer, spot(l), spot(l.slice(2)))
      const [from, to] = lines.up.map(spot)
      const turn = Math.atan2(to[1] - from[1], to[0] - from[0])
      d.line('TEXT', from, to)
      for (const off of [0.4, -0.4]) d.line('TEXT', to, [to[0] - 250 * Math.cos(turn + off), to[1] - 250 * Math.sin(turn + off)])
      // On the half-way landing, or on the first flight if there is none.
      const [u, v, u2, v2] = (lines.boxes[1] ?? lines.boxes[0]).map((n) => n * 1000)
      d.text('TEXT', [x + (u + u2) / 2, -(v + v2) / 2], SMALL, `${p ? markOf.get(p) : ''} UP`, 'middle')
    }
    columnsOn(x, level, false)
  }

  // ---- Below the plans: notes, sections, schedules ----
  let y = -deep - past - 4500
  const bad = parts.filter((p) => p.state !== 'ok').length
  const line = (text: string, layer: Layer = 'TEXT', height = TEXT) => { d.text(layer, [0, y], height, text); y -= height * 1.8 }
  line(`${meta.project ? `${meta.project}: ` : ''}${meta.member || 'BUILDING'}`.toUpperCase(), 'TEXT', TITLE)
  line(`Made with RC Design Suite on ${today()}${meta.preparedBy ? `, prepared by ${meta.preparedBy}` : ''}. All sizes in mm.`)
  line('FIRST DESIGN, NOT FOR CONSTRUCTION until a structural engineer has checked it.', 'ATTENTION')
  if (bad) line(`${bad} of ${parts.length} parts need attention. They are red here, and must be put right first.`, 'ATTENTION')
  line(`Concrete M${input.fck ?? 25}, steel Fe${input.fy ?? 500}. Clear cover: slabs 20, beams 30, columns 40, footings 50${loads.piles ? ', pile caps 60, piles 50' : ''}. Safe soil pressure ${num(loads.ground.sbc, 0)} kN/m2${loads.ground.source === 'report' ? '' : ', NOT from a soil report'}.`)
  line(`Floor heights: ${loads.tall.map((h, k) => `${floorName(k + 1).toLowerCase()} ${num(h * 1000, 0)}`).join(', ')}.`)
  y -= 1500

  const of = (mark: string) => types.filter((t) => t.mark.startsWith(mark))
  const sections = (title: string, list: Type[], width: number, high: number, draw: (t: Type, x: number, y: number) => void) => {
    if (!list.length) return
    d.text('TEXT', [0, y], TITLE, title)
    y -= 900
    const each = Math.max(1, Math.floor(Math.max(step * (layouts(design).length + 1), 40000) / width))
    list.forEach((t, k) => {
      if (k && k % each === 0) y -= high
      draw(t, (k % each) * width + 900, y)
    })
    y -= high + 800
  }
  const depth = (t: Type) => parseFloat(t.parts[0].size.split('×')[1])
  const breadth = (t: Type) => parseFloat(t.parts[0].size)
  const beams = of('BM')
  if (beams.length) {
    const gap = Math.max(...beams.map(breadth)) * ENLARGE + 1500
    sections(`BEAM SECTIONS, DRAWN ${ENLARGE} TIMES FULL SIZE`, beams, 2 * gap + 1500, Math.max(...beams.map(depth)) * ENLARGE + 2600, (t, sx, sy) => {
      const p = t.parts[0]
      const framed = barText(p, 'Top bars at the columns')
      d.text('TEXT', [sx, sy], TEXT, `${t.mark}: ${p.size.replace(' mm', '')}`)
      d.text('TEXT', [sx, sy - 500], SMALL, 'Middle of the span')
      crossSection(d, beamCross(p, false), sx, sy - 700)
      if (framed) {
        d.text('TEXT', [sx + gap, sy - 500], SMALL, 'At a column')
        crossSection(d, beamCross(p, true), sx + gap, sy - 700)
      }
    })
  }
  const long = [...beams, ...of('GB')].flatMap((t) => { const at = placeOf(t.parts[0], loads), s = at && beamSide(t.parts[0], at); return s ? [{ ...t, s }] : [] })
  if (long.length) sections('BEAMS FROM THE SIDE, FULL SIZE. THE FIRST OF EACH KIND', long, Math.max(...long.map((t) => t.s.span)) + 1800, Math.max(...long.map((t) => t.s.D)) + 3400, (t, sx, sy) => {
    const { s } = long.find((o) => o.mark === t.mark)!
    d.text('TEXT', [sx, sy], TEXT, `${t.mark}: ${t.parts[0].id.replace(/\/.*/, '')}`)
    beamElevation(d, s, sx + 400, sy - 1400)
  })
  const columns = of('CL')
  if (columns.length) {
    const most = Math.max(...columns.map(breadth)) * ENLARGE
    sections(`COLUMN SECTIONS, DRAWN ${ENLARGE} TIMES FULL SIZE`, columns, most + 3000, most + 2200, (t, sx, sy) => {
      d.text('TEXT', [sx, sy], TEXT, `${t.mark}: ${t.parts[0].size.replace(' mm', '')}`)
      crossSection(d, columnCross(t.parts[0]), sx, sy - 350)
    })
    const tall = columns.flatMap((t) => { const s = columnSide(t.parts[0]); return s ? [{ ...t, s }] : [] })
    if (tall.length) sections('COLUMNS FROM THE SIDE, ONE STOREY, FULL SIZE', tall, Math.max(...tall.map((t) => t.s.side)) + 3400, Math.max(...tall.map((t) => t.s.clear)) + 2200, (t, sx, sy) => {
      const one = tall.find((o) => o.mark === t.mark)!
      d.text('TEXT', [sx, sy], TEXT, t.mark)
      columnElevation(d, one.s, [...new Set(columnCross(t.parts[0]).dots.map((o) => Math.round(o.x)))], sx + 400, sy - 800 - one.s.clear)
      if (one.s.lap) d.text('TEXT', [sx, sy - 1600 - one.s.clear], SMALL * 0.7, `Lap ${num(one.s.lap, 0)}, near mid-height`)
    })
  }

  const buried = of('GB')
  if (buried.length) {
    sections(`BEAMS IN THE GROUND, DRAWN ${ENLARGE} TIMES FULL SIZE`, buried, Math.max(...buried.map(breadth)) * ENLARGE + 3500, Math.max(...buried.map(depth)) * ENLARGE + 2600, (t, sx, sy) => {
      const p = t.parts[0]
      d.text('TEXT', [sx, sy], TEXT, `${t.mark}: ${p.size.replace(' mm', '')}`)
      d.text('TEXT', [sx, sy - 500], SMALL, p.title ?? '')
      crossSection(d, beamCross(p, false), sx, sy - 700)
    })
  }

  const feet = of('FT').flatMap((t) => { const cut = cutOf(t.parts[0], loads, input.xs, input.ys); return cut ? [{ ...t, cut }] : [] })
  if (feet.length) {
    d.text('TEXT', [0, y], TITLE, 'FOOTING SECTIONS, FULL SIZE. HEIGHTS FROM THE GROUND, WHICH IS 0')
    y -= 900
    const room = Math.max(step * (layouts(design).length + 1), 40000)
    const high = Math.max(...feet.map((t) => -t.cut.bed + 1000 * (t.cut.piles?.length ?? 0))) + 2600
    let at = 0
    for (const t of feet) {
      const need = t.cut.wide + 5800
      if (at && at + need > room) { at = 0; y -= high }
      d.text('TEXT', [at, y], TEXT, `${t.mark}: ${t.cut.raft ? 'raft under the whole building, cut along the line of ' + t.cut.columns.map((c) => c.id).join(', ') : `under ${t.parts.map((p) => p.id.split('/')[0]).join(', ')}`}`)
      footingSection(d, t.cut, at + 3600, y - 1100)
      at += need
    }
    y -= high + 800
  }

  const steps = of('ST').flatMap((t) => { const st = loads.stairs.find((s) => s.id === t.parts[0].id); return st ? [{ ...t, st }] : [] })
  if (steps.length) {
    d.text('TEXT', [0, y], TITLE, 'STAIR SECTIONS, FULL SIZE')
    y -= 900
    for (const t of steps) {
      const g = t.st.levels[0].geometry
      d.text('TEXT', [0, y], TEXT, `${t.mark}: ${t.parts[0].title}, rooms ${t.parts.map((p) => p.id.split('/')[0]).join(', ')}`)
      const base = y - 900 - g.height * 1000
      stairSection(d, t.st, 900, base)
      t.parts[0].bars.forEach((b, k) => d.text('TEXT', [g.run * 1000 + 3500, y - 900 - k * SMALL * 2], SMALL, `${b.label}: ${b.text}`))
      y = Math.min(base - 1700, y - 900 - t.parts[0].bars.length * SMALL * 2 - 800)
    }
    y -= 800
  }

  const wells = of('LF').flatMap((t) => { const l = loads.lifts.find((l) => l.id === t.parts[0].id); return l ? [{ ...t, l }] : [] })
  if (wells.length) {
    d.text('TEXT', [0, y], TITLE, 'LIFT SECTIONS, FULL SIZE')
    y -= 900
    for (const t of wells) {
      d.text('TEXT', [0, y], TEXT, `${t.mark}: ${t.l.count > 1 ? `${t.l.count} lifts side by side, each` : 'lift'} for ${t.l.people}, rooms ${t.parts.map((p) => p.id.split('/')[0]).join(', ')}`)
      const high = loads.tall.slice(0, t.l.levels.length).reduce((a, b) => a + b, 0) + t.l.up
      const base = y - 1100 - high * 1000
      liftSection(d, t.l, t.parts[0], loads.tall, 1800, base)
      t.parts[0].bars.forEach((b, k) => d.text('TEXT', [t.l.well[1] * 1000 + 4600, y - 900 - k * SMALL * 2], SMALL, `${b.label}: ${b.text}`))
      y = base - t.l.pit * 1000 - 2200
    }
    y -= 800
  }

  const cores = of('LW').flatMap((t) => { const l = loads.lifts.find((l) => l.id.replace(/e$/, 'w') === t.parts[0].id); return l ? [{ ...t, l }] : [] })
  if (cores.length) {
    d.text('TEXT', [0, y], TITLE, 'CONCRETE LIFT WALLS, CUT LEVEL, FULL SIZE')
    y -= 900
    for (const t of cores) {
      const cut = wallCut(t.l, t.parts[0])
      d.text('TEXT', [0, y], TEXT, `${t.mark}: lift in rooms ${t.parts.map((p) => p.id.split('/')[0]).join(', ')}, back wall at the top, door at the bottom`)
      const top = y - 1100
      for (const [a, b, c, e] of cut.walls) d.rect('COLUMNS', 900 + a, top - e, 900 + c, top - b)
      for (const [a, b, c, e] of [...cut.links, ...cut.rings]) d.rect('BARS', 900 + a, top - e, 900 + c, top - b)
      for (const o of cut.dots) d.circle('BARS', [900 + o.x, top - o.y], o.dia / 2)
      d.size([900, top], [900 + cut.B, top], 400)
      d.size([900, top - cut.H], [900, top], -500)
      t.parts[0].bars.forEach((b, k) => d.text('TEXT', [cut.B + 1800, top - k * SMALL * 2], SMALL, pdfText(`${b.label}: ${b.text}`)))
      y = Math.min(top - cut.H, top - t.parts[0].bars.length * SMALL * 2) - 1500
    }
  }

  for (const t of of('WT')) {
    d.text('TEXT', [0, y], TITLE, `WATER TANK ${t.mark}, ON ROOMS ${t.parts.map((p) => p.id.split('/')[0]).join(', ')}`)
    t.parts[0].bars.forEach((b, k) => d.text('TEXT', [0, y - 500 - k * SMALL * 2], SMALL, pdfText(`${b.label}: ${b.text}`)))
    y -= 1300 + t.parts[0].bars.length * SMALL * 2
  }

  for (const [mark, title] of [['BM', 'BEAM SCHEDULE'], ['CL', 'COLUMN SCHEDULE'], ['FT', 'FOOTING SCHEDULE'], ['GB', 'GROUND BEAM SCHEDULE'], ['SL', 'SLAB SCHEDULE']]) {
    const list = of(mark)
    if (!list.length) continue
    const labels = [...new Set(list.flatMap((t) => t.parts[0].bars.map((b) => b.label)))].filter((l) => l !== 'Size')
    const plain = (s: string) => pdfText(s)
    const [, high] = table(d, 0, y, title, ['Type', 'Size (mm)', 'Number', ...labels, 'Checks'], list.map((t) => [t.mark, plain(barText(t.parts[0], 'Size') || t.parts[0].size), String(t.parts.length),
      ...labels.map((l) => plain(barText(t.parts[0], l)) || '-'), t.parts[0].state === 'ok' ? 'Pass' : 'NEEDS ATTENTION']), (k) => list[k].parts[0].state !== 'ok')
    y -= high + 1500
  }
  line('Beams: the top bars at the columns are extra, beside the ones that run through. They reach at least 0.3 of the clear span past the column.')
  return d.file()
}

export function buildingDrawing(design: BuildingDesign, input: BuildingInput, meta: ReportMeta) {
  return { filename: `${memberName(meta)}-drawings.dxf`, bytes: new TextEncoder().encode(buildingDxf(design, input, meta)) as Uint8Array<ArrayBuffer> }
}
