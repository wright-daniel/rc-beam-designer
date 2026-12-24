// A cut through a footing, with its heights from the ground. The same lines are
// used on the page and in the PDF. Sizes in mm in, points of a 360 wide picture out.

import type { BuildingLoads, Part } from './api'
import { gridAt } from './planLines'

export interface FootingCut {
  /** Length of the cut and thickness of the footing. */
  wide: number; thick: number
  /** Below the ground, all negative: top and underside of the footing, underside of the levelling concrete. */
  top: number; bottom: number; bed: number
  /** Middle of each column from the left end of the cut, and its size. */
  columns: { id: string; at: number; size: number }[]
  raft?: boolean
  /** The rows of piles seen in the cut, from its left end, their width in mm and their length in m. */
  piles?: { at: number[]; dia: number; length: number }
}

/** The cut along the longer way a shared footing runs, or across the plan for one column. */
export function cutOf(part: Part, loads: BuildingLoads, xs: number[], ys: number[]): FootingCut | null {
  if (!part.rect || !part.levels || !part.thick) return null
  const on = loads.columns.filter((c) => part.columns?.includes(c.id))
  if (part.shape) return acrossRaft(part, on, xs, ys)
  const [across, down] = part.off ?? [0, 0]
  const axis = new Set(on.map((c) => c.at[1])).size > new Set(on.map((c) => c.at[0])).size || Math.abs(down) > Math.abs(across) ? 1 : 0
  const from = part.rect[axis]
  const { top, bottom, bed } = part.levels
  const rows = [...new Set((part.piles ?? []).map((p) => Math.round((p[axis] - from) * 1000)))].sort((a, b) => a - b)
  return {
    wide: Math.round((part.rect[axis + 2] - from) * 1000), thick: part.thick, top: top * 1000, bottom: bottom * 1000, bed: bed * 1000,
    columns: on.map((c) => ({ id: c.id, at: (gridAt(axis ? ys : xs, c.at[axis]) - from) * 1000, size: axis ? c.D : c.b })),
    ...(part.pile ? { piles: { at: rows, dia: part.pile.dia, length: part.pile.length } } : {}),
  }
}

/** A raft is cut along the column line with the most columns, up to where the slab ends. */
function acrossRaft(part: Part, on: BuildingLoads['columns'], xs: number[], ys: number[]): FootingCut {
  const lines = [0, 1].flatMap((axis) => [...new Set(on.map((c) => c.at[1 - axis]))].map((line) => ({ axis, line, cols: on.filter((c) => c.at[1 - axis] === line).sort((a, b) => a.at[axis] - b.at[axis]) })))
  const { axis, line, cols } = lines.reduce((a, b) => (b.cols.length > a.cols.length ? b : a))
  const gaps = axis ? ys : xs, place = gridAt(axis ? xs : ys, line)
  const met = part.shape!.filter((r) => r[1 - axis] <= place && r[3 - axis] >= place).sort((a, b) => a[axis] - b[axis])
  const from = met[0][axis]
  let to = met[0][axis + 2]
  for (const r of met) if (r[axis] <= to + 1e-6) to = Math.max(to, r[axis + 2])
  const { top, bottom, bed } = part.levels!
  // The piles in the row nearest to the cut.
  const inside = (part.piles ?? []).filter((p) => p[axis] > from && p[axis] < to)
  const near = Math.min(...inside.map((p) => Math.abs(p[1 - axis] - place)))
  const rows = [...new Set(inside.filter((p) => Math.abs(p[1 - axis] - place) < near + 0.3).map((p) => Math.round((p[axis] - from) * 1000)))].sort((a, b) => a - b)
  return {
    ...(part.pile ? { piles: { at: rows.filter((v, k) => !k || v - rows[k - 1] >= 2 * part.pile!.dia), dia: part.pile.dia, length: part.pile.length } } : {}),
    wide: Math.round((to - from) * 1000), thick: part.thick!, top: top * 1000, bottom: bottom * 1000, bed: bed * 1000, raft: true,
    columns: cols.map((c) => ({ id: c.id, at: (gridAt(gaps, c.at[axis]) - from) * 1000, size: axis ? c.D : c.b })).filter((c) => c.at <= (to - from) * 1000),
  }
}

export type Ink = 'earth' | 'concrete' | 'bed' | 'bar' | 'extra' | 'link' | 'size'
export interface Picture {
  w: number; h: number
  boxes: { ink: Ink; x: number; y: number; w: number; h: number }[]
  lines: { ink: Ink; at: [number, number, number, number] }[]
  /** Bars seen end on. */
  dots?: { ink: Ink; x: number; y: number; r: number }[]
  /** Numbered marks that the list under the drawing explains. */
  marks?: { x: number; y: number; n: number }[]
  texts: { x: number; y: number; text: string; align: 'left' | 'center' | 'right' }[]
  /** Heights and widths have their own scale when a long footing would be too flat to read. */
  stretched: boolean
}

export const level = (mm: number) => `${mm < 0 ? '-' : ''}${(Math.abs(mm) / 1000).toFixed(2)} m`
const LIP = 100 // mm, how far the levelling concrete reaches past the footing

export function draw(cut: FootingCut, bars: { top: boolean }): Picture {
  const [left, right, ground] = [118, 292, 42]
  const across = Math.min((right - left) / (cut.wide + 2 * LIP), 0.11)
  const down = Math.min(Math.max(across, 130 / -cut.bed), 190 / -cut.bed)
  const mid = (left + right) / 2
  const X = (mm: number) => mid + (mm - cut.wide / 2) * across
  const Y = (mm: number) => ground - mm * down
  const STUB = cut.piles ? 46 : 0 // the piles go on far below the picture
  const p: Picture = { w: 360, h: Y(cut.bed) + 44 + STUB, boxes: [], lines: [], texts: [], stretched: Math.abs(down / across - 1) > 0.05 }
  const box = (ink: Ink, x1: number, y1: number, x2: number, y2: number) => p.boxes.push({ ink, x: x1, y: y1, w: x2 - x1, h: y2 - y1 })
  const line = (ink: Ink, ...at: [number, number, number, number]) => p.lines.push({ ink, at })
  const text = (x: number, y: number, t: string, align: 'left' | 'center' | 'right' = 'left') => p.texts.push({ x, y, text: t, align })

  box('earth', left - 6, ground, right + 6, Y(cut.bed) + STUB)
  box('bed', X(-LIP), Y(cut.bottom), X(cut.wide + LIP), Y(cut.bed))
  for (const at of cut.piles?.at ?? []) {
    const [a, b, end] = [X(at - cut.piles!.dia / 2), X(at + cut.piles!.dia / 2), Y(cut.bed) + STUB]
    box('concrete', a, Y(cut.bottom), b, end)
    for (const x of [a + 3, b - 3]) line('bar', x, Y(cut.top) + 6, x, end)
  }
  box('concrete', X(0), Y(cut.top), X(cut.wide), Y(cut.bottom))
  const cover = Math.min(50 * down, (Y(cut.bottom) - Y(cut.top)) / 3)
  for (const c of cut.columns) {
    const [a, b] = [X(c.at - c.size / 2), X(c.at + c.size / 2)]
    box('concrete', a, ground - 22, b, Y(cut.top))
    const inset = Math.min(3, (b - a) / 4)
    for (const x of [a + inset, b - inset]) line('bar', x, ground - 22, x, Y(cut.bottom) - cover)
    text((a + b) / 2, ground - 27, c.id, 'center')
  }
  line('bar', X(0) + 3, Y(cut.bottom) - cover, X(cut.wide) - 3, Y(cut.bottom) - cover)
  if (bars.top) line('bar', X(0) + 3, Y(cut.top) + cover, X(cut.wide) - 3, Y(cut.top) + cover)
  line('size', left - 12, ground, right + 12, ground)

  // Heights on the left, moved apart where they would overlap.
  let last = -Infinity
  for (const [name, mm] of [['Ground', 0], [cut.raft ? (cut.piles ? 'Top of slab' : 'Top of raft') : cut.piles ? 'Top of cap' : 'Top of footing', cut.top], ['Underside', cut.bottom], ['Levelling layer', cut.bed]] as const) {
    const at = Y(mm), y = Math.max(at, last + 12)
    last = y
    text(2, y + 3.5, `${name} ${level(mm)}`)
    line('size', 104, y, left - 8, at)
  }
  // Sizes on the right and below.
  const size = (x: number, y1: number, y2: number, t: string[], at = (y1 + y2) / 2) => {
    line('size', x, y1, x, y2)
    for (const y of [y1, y2]) line('size', x - 3, y, x + 3, y)
    t.forEach((s, k) => text(x + 5, at + 3.5 + 11 * (k - (t.length - 1) / 2), s))
  }
  size(right + 12, ground, Y(cut.bottom), ['Depth', `${num(-cut.bottom)} mm`], (ground + Y(cut.top)) / 2)
  if (cut.piles) ['Piles', `${num(cut.piles.dia)} wide`, `${cut.piles.length} m long`].forEach((t, k) => text(right + 12, Y(cut.bed) + 14 + 11 * k, t))
  size(right + 6, Y(cut.top), Y(cut.bottom), [])
  text(right + 17, (Y(cut.top) + Y(cut.bottom)) / 2 + 8, `${num(cut.thick)} thick`)
  const under = Y(cut.bed) + 14 + STUB
  line('size', X(0), under, X(cut.wide), under)
  for (const x of [X(0), X(cut.wide)]) line('size', x, under - 3, x, under + 3)
  text(mid, under + 13, `${num(cut.wide)} mm`, 'center')
  const [only] = cut.columns
  if (cut.columns.length === 1 && Math.abs(only.at - cut.wide / 2) > 5) { // the two sides of a column off the middle
    p.h += 14
    line('size', X(only.at), under - 3, X(only.at), under + 17)
    text((X(0) + X(only.at)) / 2, under + 25, num(only.at), 'center')
    text((X(only.at) + X(cut.wide)) / 2, under + 25, num(cut.wide - only.at), 'center')
  }
  return p
}

const num = (v: number) => String(Math.round(v))
