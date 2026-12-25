// The bars of a beam or a column, seen from the side and cut through. Everything
// is worked out once in mm; the page and the PDF draw it on a 360 wide picture
// and the CAD file at full size.

import type { BeamResponse, BuildingLoads, ColumnResponse, Part, Spot } from './api'
import type { Ink, Picture } from './footingSection'

export const COVER = { beam: 30, column: 40, buried: 40 }
const GAP = 25 // mm between layers of bars, or the bar size if larger

/** What a drawing needs of a part. */
type Barred = Pick<Part, 'id' | 'kind' | 'size' | 'bars' | 'grid' | 'detail' | 'send'> & { cover?: number }

export const barText = (p: Barred, label: string) => p.bars.find((b) => b.label === label)?.text ?? ''
/** "2-16 mm + 2-12 mm" as one [count, diameter] for each layer. */
export const layersOf = (text: string) => [...text.matchAll(/(\d+)-(\d+)/g)].map((m) => [Number(m[1]), Number(m[2])] as const)

/** The name of the bars along the two sides of a deep or twisted beam. */
export const SIDE = 'Side bars, on each side'

/** Which bars a dot or a line stands for. */
export type Role = 'bottom' | 'top' | 'extra' | 'side'
export interface Cross { b: number; D: number; cover: number; link: number; dots: { x: number; y: number; dia: number; role: Role }[]; links: [number, number, number, number][] }

/** A beam cut through, from its top left corner, y downwards. */
export function beamCross(p: Barred, atColumn: boolean): Cross {
  const [b, D] = p.size.split('×').map((v) => parseFloat(v))
  const cover = p.cover ?? (p.kind === 'tie' ? COVER.buried : COVER.beam)
  const legs = p.detail?.legs ?? Number(/(\d+)-legged/.exec(barText(p, 'Stirrups'))?.[1] ?? 2)
  const link = p.detail?.link ?? Number(/legged (\d+)/.exec(barText(p, 'Stirrups'))?.[1] ?? 8)
  const inner = cover + link
  const clear = b - 2 * inner
  const out: Cross = { b, D, cover, link, dots: [], links: [] }
  for (let k = 1; k < legs - 1; k++) { const x = inner + (clear * k) / (legs - 1); out.links.push([x, inner, x, D - inner]) }
  type Bar = { dia: number; role: Role }
  const many = (text: string, role: Role): Bar[][] => layersOf(text).map(([n, dia]) => Array<Bar>(n).fill({ dia, role }))
  const stack = (rows: Bar[][], top: boolean) => {
    let depth = inner
    for (const row of rows) {
      row.forEach(({ dia, role }, k) => {
        const x = row.length === 1 ? b / 2 : inner + row[0].dia / 2 + ((clear - row[0].dia / 2 - row.at(-1)!.dia / 2) * k) / (row.length - 1)
        out.dots.push({ x, y: top ? depth + dia / 2 : D - depth - dia / 2, dia, role })
      })
      const most = Math.max(...row.map((r) => r.dia))
      depth += most + Math.max(GAP, most)
    }
  }
  const through = many(barText(p, 'Top bars in the middle'), 'top')
  const extra = atColumn ? many(barText(p, 'Top bars at the columns'), 'extra') : []
  // The extra bars stand between the ones that run through if there is room, or else under them.
  const [one, two] = [through[0], extra[0]]
  if (one && two && one.length >= 2) {
    const all = [one[0], ...one.slice(2), ...two, one[1]]
    if ((clear - all.reduce((a, v) => a + v.dia, 0)) / (all.length - 1) >= Math.max(GAP, ...all.map((v) => v.dia))) { through[0] = all; extra.shift() }
  }
  stack([...through, ...extra], true)
  stack(many(barText(p, 'Bottom bars'), 'bottom'), false)
  for (const [n, dia] of layersOf(barText(p, SIDE))) for (let k = 1; k <= n; k++) for (const x of [inner + dia / 2, b - inner - dia / 2]) out.dots.push({ x, y: inner + ((D - 2 * inner) * k) / (n + 1), dia, role: 'side' })
  return out
}

/** A rectangular column cut through, seen as on the plan, from its top left corner. */
export function columnCross(p: Barred): Cross {
  const [b, D] = p.size.split('×').map((v) => parseFloat(v))
  const [count, dia] = layersOf(barText(p, 'Bars'))[0] ?? [4, 16]
  const link = p.detail?.link ?? Number(/(\d+) mm every/.exec(barText(p, 'Ties'))?.[1] ?? 8)
  const [nx, ny, legsAcross, legsDown] = p.grid ?? [count / 4 + 1, count / 4 + 1, 2, 2]
  const cover = p.cover ?? COVER.column
  const out: Cross = { b, D, cover, link, dots: [], links: [] }
  const edge = cover + link + dia / 2
  const place = (k: number, n: number, side: number) => edge + ((side - 2 * edge) * k) / (n - 1)
  for (let i = 0; i < nx; i++) for (let j = 0; j < ny; j++) if (i === 0 || j === 0 || i === nx - 1 || j === ny - 1) out.dots.push({ x: place(i, nx, b), y: place(j, ny, D), dia, role: 'bottom' })
  // Cross ties hold the inner bars, spread as evenly as the bars allow.
  const held = (legs: number, n: number) => [...new Set(Array.from({ length: Math.max(legs - 2, 0) }, (_, k) => Math.round(((k + 1) * (n - 1)) / (legs - 1))))]
  const from = cover + link
  for (const k of held(legsAcross, nx)) { const x = place(k, nx, b) + dia / 2; out.links.push([x, from, x, D - from]) }
  for (const k of held(legsDown, ny)) { const y = place(k, ny, D) + dia / 2; out.links.push([from, y, b - from, y]) }
  return out
}

type Line = [number, number, number, number]
/** Support at one end of a beam. free: nothing holds it there (a cantilever). */
interface End { name: string; width: number; on: boolean; free?: boolean }
/** Where a beam stands. onBeam: its supports are beams. */
export interface Place { span: number; ends: End[]; onBeam: boolean }
export interface Side {
  D: number; span: number
  /** on: a beam goes on behind the support. */
  ends: End[]
  onBeam: boolean
  /** From the middle of the left support, y downwards from the top of the beam. */
  bars: { role: Role; at: Line }[]
  links: number[]
  zones: { from: number; to: number; every: number }[]
  /** How far the extra top bars run past the face; null if there are none or they run right through. */
  over: number | null
}

const name = ([i, j]: Spot) => `${String.fromCharCode(65 + i)}${j + 1}`

/** Where stirrups stand between two points, close ones at both ends. */
function spread(from: number, to: number, usual: number, close: [number, number] | null): { zones: Side['zones']; links: number[] } {
  const zones = close && close[0] * 2 < to - from
    ? [{ from, to: from + close[0], every: close[1] }, { from: from + close[0], to: to - close[0], every: usual }, { from: to - close[0], to, every: close[1] }]
    : [{ from, to, every: close ? close[1] : usual }]
  const links: number[] = []
  const middle = (from + to) / 2
  // From both ends towards the middle, the first 50 mm from the face.
  for (let x = from + 50; x < middle; x += zones[0].to > x || zones.length === 1 ? zones[0].every : usual) links.push(x, from + to - x)
  links.sort((a, b) => a - b)
  const half = links.length / 2
  if (links[half] - links[half - 1] > (zones.length === 1 ? zones[0].every : usual)) links.push(middle)
  return { zones, links: links.sort((a, b) => a - b) }
}

/** The supports of a beam of the building. */
export function placeOf(p: Part, loads: BuildingLoads): Place | null {
  const beam = loads.beams.find((b) => b.id === p.id && p.kind === 'beam')
  const tie = loads.ties.find((t) => t.id === p.id && p.kind === 'tie')
  const m = tie ?? beam
  if (!m) return null
  const framed = 'from' in m ? m : undefined
  const slanted = (o: { from: Spot; to: Spot }) => o.from[0] !== o.to[0] && o.from[1] !== o.to[1]
  const across = framed && framed.from[1] === framed.to[1]
  const list: { from: Spot; to: Spot }[] = tie ? loads.ties : loads.beams.flatMap((b) => ('from' in b ? [b] : []))
  const ends = (framed ? [framed.from, framed.to] : [null, null]).map((at, k) => {
    if (!at) return { name: '', width: 230, on: false }
    const other = !slanted(framed!) && list.some((o) => o !== m && !slanted(o) && (o.from[1] === o.to[1]) === across && String(k ? o.from : o.to) === String(at))
    const c = loads.columns.find((o) => String(o.at) === String(at))
    return { name: name(at), width: !c ? 230 : slanted(framed!) ? Math.min(c.b, c.D) : across ? c.b : c.D, on: other }
  })
  return { span: m.span * 1000, ends, onBeam: !framed }
}

/** A beam seen from the side, on its own supports. */
export function beamSide(p: Barred, { span, ends, onBeam }: Place): Side | null {
  if (!p.detail?.usual) return null
  const D = Number(p.size.split('×')[1].replace(/[^\d.]/g, ''))
  const [left, right] = [ends[0].width / 2, span - ends[1].width / 2]
  const cover = p.cover ?? (p.kind === 'tie' ? COVER.buried : COVER.beam)
  const [top, low] = [cover + p.detail.link + 8, D - cover - p.detail.link - 8]
  const bars: Side['bars'] = []
  const start = ends[0].on ? -left : -left + 50, stop = ends[1].free ? span - 50 : ends[1].on ? span + ends[1].width / 2 : span + ends[1].width / 2 - 50
  const ld = p.detail.ld ?? 500
  // Where no beam goes on, a bar bends into the support until it grips.
  const leg = (end: 0 | 1) => ends[end].free ? D * 0.4 : Math.max(p.detail!.leg ?? 0, ld - (ends[end].width - 50) - 100, 150)
  for (const [role, y, way] of [['top', top, 1], ['bottom', low, -1]] as const) {
    bars.push({ role, at: [start, y, stop, y] })
    if (!ends[0].on) bars.push({ role, at: [start, y, start, y + way * leg(0)] })
    if (!ends[1].on) bars.push({ role, at: [stop, y, stop, y + way * leg(1)] })
  }
  let over: number | null = null
  if (barText(p, 'Top bars at the columns') && p.detail.over) {
    const y = top + Math.max(0.07 * D, 30)
    if (p.detail.over >= right - left - 1) bars.push({ role: 'extra', at: [start, y, stop, y] })
    else {
      over = p.detail.over
      bars.push({ role: 'extra', at: [start, y, left + over, y] }, { role: 'extra', at: [right - over, y, stop, y] })
    }
    if (!ends[0].on) bars.push({ role: 'extra', at: [start + 25, y, start + 25, y + leg(0)] })
    if (!ends[1].on) bars.push({ role: 'extra', at: [stop - 25, y, stop - 25, y + leg(1)] })
  }
  return { D, span, ends, onBeam, bars, ...spread(left, right, p.detail.usual, p.detail.close), over }
}

export interface Tall { clear: number; side: number; zones: Side['zones']; links: number[]; lap: number | null }
/** One storey of a column between the floor and the beams, from the floor up. */
export function columnSide(p: Barred): Tall | null {
  const clear = Number(p.send.height) * 1000
  if (!p.detail?.usual || !clear) return null
  return { clear, side: parseFloat(p.size), ...spread(0, clear, p.detail.usual, p.detail.close), lap: p.detail.lap ?? null }
}

const INK: Record<Role, Ink> = { bottom: 'bar', top: 'bar', extra: 'extra', side: 'bar' }
const num = (v: number) => String(Math.round(v))

/** A picture and the list that explains its numbers. */
export interface Drawing { picture: Picture; list: string[]; note: string; name: string }

function sheet() {
  const p: Picture & { dots: NonNullable<Picture['dots']>; marks: NonNullable<Picture['marks']> } = { w: 360, h: 0, boxes: [], lines: [], texts: [], dots: [], marks: [], stretched: false }
  const line = (ink: Ink, ...at: Line) => p.lines.push({ ink, at })
  const text = (x: number, y: number, t: string, align: 'left' | 'center' | 'right' = 'center') => p.texts.push({ x, y, text: t, align })
  const mark = (n: number, x: number, y: number) => p.marks.push({ n, x, y })
  const box = (ink: Ink, x: number, y: number, x2: number, y2: number) => p.boxes.push({ ink, x, y, w: x2 - x, h: y2 - y })
  const across = (x: number, x2: number, y: number, t: string, below = true) => {
    line('size', x, y, x2, y)
    for (const v of [x, x2]) line('size', v, y - 3, v, y + 3)
    text((x + x2) / 2, below ? y + 10.5 : y - 4, t)
  }
  const down = (x: number, y: number, y2: number, t: string[], right = true) => {
    line('size', x, y, x, y2)
    for (const v of [y, y2]) line('size', x - 3, v, x + 3, v)
    t.forEach((s, k) => text(x + (right ? 6 : -6), (y + y2) / 2 + 3.5 + 11 * (k - (t.length - 1) / 2), s, right ? 'left' : 'right'))
  }
  /** A cut through with its bars, (x, y) at its top left. */
  const cross = (c: Cross, x: number, y: number, k: number) => {
    box('concrete', x, y, x + c.b * k, y + c.D * k)
    const [a, u, v] = [c.cover * k, c.b * k, c.D * k]
    for (const at of [[a, a, u - a, a], [u - a, a, u - a, v - a], [u - a, v - a, a, v - a], [a, v - a, a, a]] as Line[]) line('link', x + at[0], y + at[1], x + at[2], y + at[3])
    for (const l of c.links) line('link', x + l[0] * k, y + l[1] * k, x + l[2] * k, y + l[3] * k)
    for (const d of c.dots) p.dots.push({ ink: INK[d.role], x: x + d.x * k, y: y + d.y * k, r: Math.max((d.dia / 2) * k, 1.8) })
  }
  return { p, line, text, mark, box, across, down, cross }
}

/** The whole drawing of a beam: from the side, cut at a column and cut in the middle. */
export function beamDrawing(part: Barred, place: Place): Drawing | null {
  const s = beamSide(part, place)
  if (!s) return null
  const { p, line, text, mark, box, across, down, cross } = sheet()
  const [w1, w2] = [s.ends[0].width / 2, s.ends[1].width / 2]
  const k = 336 / (s.span + w1 + w2)
  const tall = Math.min(Math.max(s.D * k, 74), 100)
  const v = tall / s.D
  p.stretched = v / k > 1.05
  const X = (mm: number) => 12 + (mm + w1) * k
  const top = 58
  const Y = (mm: number) => top + mm * v
  const [left, right] = [w1, s.span - w2]
  const stub = 20
  const extra = barText(part, 'Top bars at the columns')
  s.ends.forEach((e, n) => {
    if (e.free) return
    const c = n ? s.span : 0
    const [a, b] = [X(c - e.width / 2), X(c + e.width / 2)]
    if (s.onBeam) box('concrete', a, top, b, Y(s.D) + 10)
    else box('concrete', a, top - stub, b, Y(s.D) + stub)
    if (e.name) text((a + b) / 2, top - stub - 5, e.name)
  })
  box('concrete', X(left), top, X(right), Y(s.D))
  // Lines closer than 2 points would run into one another.
  let last = -9
  for (const x of s.links) { const at = X(x); if (at - last >= 2 || x === s.links.at(-1)) { line('link', at, Y(COVER.beam), at, Y(s.D - COVER.beam)); last = at } }
  for (const b of s.bars) line(INK[b.role], X(b.at[0]), Y(b.at[1]), X(b.at[2]), Y(b.at[3]))
  const middle = (left + right) / 2
  if (s.over) {
    across(X(left), X(left + s.over), top - 9, num(s.over), false)
    across(X(right - s.over), X(right), top - 9, num(s.over), false)
  }
  const under = Y(s.D) + 11
  for (const z of s.zones) across(X(z.from), X(z.to), under, z.to - z.from < 500 ? num(z.every) : `every ${num(z.every)}`)
  across(X(left), X(right), under + (s.onBeam ? 22 : 24), s.ends[1].free ? `${num(right - left)} out from the ${s.onBeam ? 'beam' : 'column'}` : `${num(right - left)} between the ${s.onBeam ? 'beams' : 'columns'}`)
  // The numbers, on their bars.
  const list: string[] = []
  const add = (t: string) => list.push(t)
  const barsAt = (role: Role) => s.bars.find((b) => b.role === role)!.at[1]
  add(`${barText(part, 'Top bars in the middle') || '2-12 mm'} along the whole top`)
  mark(1, X(middle), Y(barsAt('top')))
  if (extra && s.bars.some((b) => b.role === 'extra')) {
    add(s.over ? `${extra} more at the top over each column, to ${num(s.over)} mm past its face` : `${extra} more at the top, right through`)
    mark(2, X(left + (s.over ? s.over * 0.72 : (right - left) * 0.2)), Y(barsAt('extra')) + 3)
  }
  add(`${barText(part, 'Bottom bars')} along the whole bottom`)
  mark(list.length, X(left + (right - left) * 0.62), Y(barsAt('bottom')))
  const sides = layersOf(barText(part, SIDE))[0]
  if (sides) {
    add(`${sides[0]}-${sides[1]} mm along each side, between the top and the bottom bars`)
    for (let k = 1; k <= sides[0]; k++) line('bar', X(left), Y((s.D * k) / (sides[0] + 1)), X(right), Y((s.D * k) / (sides[0] + 1)))
  }
  const d = part.detail!
  add(`Stirrups, ${d.link} mm${d.legs && d.legs > 2 ? ` with ${d.legs} legs` : ''}: ${d.close ? `every ${num(d.close[1])} mm for ${num(d.close[0])} mm from each face, every ${num(d.usual!)} mm between` : `every ${num(d.usual!)} mm`}`)
  mark(list.length, X(left + (right - left) * 0.36), Y(s.D * 0.55))
  // Cuts
  const [end, mid] = [beamCross(part, true), beamCross(part, false)]
  const same = !extra
  const sc = Math.min(112 / end.D, 104 / end.b)
  const y0 = under + 64
  const letters: [string, Cross, number, string][] = same ? [['A', mid, 180, 'Cut anywhere']] : [['A', end, 104, 'Cut A, at a column'], ['B', mid, 262, 'Cut B, in the middle']]
  for (const [letter, c, at, title] of letters) {
    const x = at - (c.b * sc) / 2
    text(at, y0 - 8, title)
    cross(c, x, y0, sc)
    down(x - 9, y0, y0 + c.D * sc, [num(c.D)], false)
    across(x, x + c.b * sc, y0 + c.D * sc + 9, num(c.b))
    if (!same) {
      const cut = letter === 'A' ? left + (right - left) * 0.05 : middle + (right - left) * 0.05
      for (const y of [top - 3, Y(s.D) + 3]) line('size', X(cut), y - 5, X(cut), y + 5)
      text(X(cut) + 5, top - 3, letter, 'left')
    }
    const first = (role: Role) => c.dots.filter((o) => o.role === role).at(role === 'side' ? 1 : -1)
    const rows: [Role, number][] = [['top', 1], ['extra', 2], ['bottom', extra ? 3 : 2], ['side', extra ? 4 : 3]]
    for (const [role, n] of rows) { const o = first(role); if (o && !(role === 'extra' && !extra)) { const [ox, oy] = [x + o.x * sc, y0 + o.y * sc]; const tx = x + c.b * sc + 14, ty = role === 'extra' ? Math.max(oy, y0 + 20) + 4 : oy; line('size', ox, oy, tx - 6, ty); mark(n, tx, ty) } }
    const low = y0 + c.D * sc * (sides ? 0.72 : 0.55)
    mark(list.length, x + c.b * sc + 14, low); line('size', x + (c.b - c.cover) * sc, low, x + c.b * sc + 8, low)
  }
  p.h = y0 + end.D * sc + 26
  const bends = s.ends.some((e) => !e.on)
  const cover = end.cover
  return { picture: p, list, name: `Beam ${part.id.replace(/\/.*/, '')}`, note: `Sizes in mm. ${cover} mm of concrete covers the stirrups.${bends ? ` Where no beam goes on, the bars bend into the ${s.onBeam ? 'beam' : 'column'} until they have gripped over ${num(d.ld ?? 0)} mm.` : ''}${s.onBeam ? '' : ' Do not join bars at a column, or close to it.'}${p.stretched ? ' The side view is drawn taller than it is.' : ''}` }
}

/** The whole drawing of a column: one storey from the side, and cut through. */
export function columnDrawing(part: Barred): Drawing | null {
  const s = columnSide(part)
  if (!s) return null
  const { p, line, text, mark, box, across, down, cross } = sheet()
  const c = columnCross(part)
  const [wide, tall, x, beam] = [56, 230, 74, 26]
  const [top, k] = [30 + beam, tall / s.clear]
  const Y = (mm: number) => top + tall - mm * k
  const S = (mm: number) => x + (mm / s.side) * wide
  p.stretched = wide / s.side / k > 1.05
  box('concrete', x - 30, top - beam, x + wide + 30, top)
  box('concrete', x - 30, top + tall, x + wide + 30, top + tall + 14)
  box('concrete', x, top - beam - 12, x + wide, top + tall + 26)
  let last = Infinity
  for (const at of s.links) { const y = Y(at); if (last - y >= 2 || at === s.links.at(-1)) { line('link', S(c.cover), y, S(s.side - c.cover), y); last = y } }
  const across_ = [...new Set(c.dots.map((o) => Math.round(o.x)))].sort((a, b) => a - b)
  for (const o of across_) line('bar', S(o), top - beam - 12, S(o), top + tall + 26)
  const lap = s.lap && s.lap < s.clear * 0.8 ? s.lap : null
  if (lap) {
    for (const o of [across_[0], across_.at(-1)!]) line('extra', S(o) + (o === across_[0] ? 3 : -3), Y(s.clear / 2 + lap / 2), S(o) + (o === across_[0] ? 3 : -3), Y(s.clear / 2 - lap / 2))
    down(x - 12, Y(s.clear / 2 + lap / 2), Y(s.clear / 2 - lap / 2), ['lap', num(lap)], false)
  }
  for (const z of s.zones) down(x + wide + 12, Y(z.to), Y(z.from), s.zones.length > 1 ? [num(z.to - z.from), `every ${num(z.every)}`] : [`every ${num(z.every)}`])
  text(x + wide / 2, 12, 'Beams above')
  text(x + wide / 2, top + tall + 38, `${num(s.clear)} from floor to beam`)
  const kx = 112 / Math.max(c.b, c.D), [cw, cd] = [c.b * kx, c.D * kx], x0 = 284 - cw / 2, y0 = top + 34
  text(x0 + cw / 2, y0 - 10, 'Cut through')
  cross(c, x0, y0, kx)
  across(x0, x0 + cw, y0 + cd + 10, num(c.b))
  down(x0 - 9, y0, y0 + cd, [num(c.D)], false)
  const dot = c.dots.at(-1)!
  line('size', x0 + dot.x * kx, y0 + dot.y * kx, x0 + cw + 8, y0 + cd - 4)
  mark(1, x0 + cw + 13, y0 + cd - 4)
  line('size', x0 + cw - c.cover * kx, y0 + cd * 0.4, x0 + cw + 8, y0 + cd * 0.4)
  mark(2, x0 + cw + 13, y0 + cd * 0.4)
  mark(1, S(across_.at(-1)!), Y(s.clear * 0.33)); mark(2, x + wide / 2, Y(s.clear * 0.72))
  p.h = top + tall + 46
  const d = part.detail!
  const list = [`${barText(part, 'Bars')} standing from the footing to the roof`, `Ties, ${d.link} mm: ${d.close ? `every ${num(d.close[1])} mm for ${num(d.close[0])} mm at the top and bottom of each storey, every ${num(d.usual!)} mm between` : `every ${num(d.usual!)} mm over the whole height`}`]
  return {
    picture: p, list, name: `Column ${part.id}`,
    note: `Sizes in mm. ${c.cover} mm of concrete covers the ties. ${d.close ? 'The close ties' : 'Ties'} also go on through the depth of the beams.${s.lap ? ` New bars overlap the ones below by ${num(s.lap)} mm near the middle of a storey, not more than half of them at one level.` : ''}${p.stretched ? ' The side view is drawn wider than it is.' : ''}`,
  }
}

export const drawingOf = (part: Part, loads: BuildingLoads) => (part.kind === 'column' ? columnDrawing(part) : part.kind === 'beam' || part.kind === 'tie' ? inPlace(part, loads) : null)
const inPlace = (part: Part, loads: BuildingLoads) => { const at = placeOf(part, loads); return at && beamDrawing(part, at) }

const row = (label: string, text?: string | null) => (text ? [{ label, text }] : [])

/** The drawing on the Beam page. Without a span only the cut is known, and the page shows that already. */
export function beamPageDrawing({ input: i, result: r, detail }: BeamResponse): Drawing | null {
  if (!detail || !i.span) return null
  const free = i.supportType === 'cantilever', width = i.supportWidth ?? 230
  const [pull, other] = [r.tensionBars?.notation, r.compressionBars?.notation ?? r.topBars?.notation ?? '2-10Ø']
  const [, second] = i.supportType === 'continuous' ? [false, true] : [false, false]
  const part: Barred = {
    id: '', kind: 'beam', size: `${i.b} × ${i.D} mm`, send: {}, detail, cover: i.cover,
    bars: [...row('Bottom bars', free ? other : pull), ...row('Top bars in the middle', free ? pull : other), ...(free ? [] : row('Top bars at the columns', r.supportSection?.topBars?.notation)), ...row(SIDE, r.sideFaceBars?.notation)]
      .map((b) => ({ ...b, text: b.text.replaceAll('Ø', ' mm').replaceAll('×', '') })),
  }
  const span = i.span * 1000
  return beamDrawing(part, {
    // A cantilever is measured from the face of its support.
    span: free ? span + width / 2 : span, onBeam: false,
    ends: [{ name: '', width, on: i.supportType === 'continuous' && i.loads?.spanPosition === 'interior' }, free ? { name: '', width: 0, on: false, free } : { name: '', width, on: second }],
  })
}

/** The drawing on the Column page. A round column has only its cut. */
export function columnPageDrawing({ input: i, result: r, detail }: ColumnResponse): Drawing | null {
  if (!detail || i.shape === 'circ' || !r.bars) return null
  return columnDrawing({
    id: '', kind: 'column', size: `${i.b} × ${i.D} mm`, send: { height: i.height }, detail, cover: i.cover, bars: row('Bars', r.bars.notation.replaceAll('Ø', ' mm').replaceAll('×', '')),
    grid: r.bars.nx && r.bars.ny ? [r.bars.nx, r.bars.ny, r.ties?.legsY ?? 2, r.ties?.legsX ?? 2] : undefined,
  })
}
