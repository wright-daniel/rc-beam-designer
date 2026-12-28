// The bar cutting list of the whole building (bar_list.py), counted floor by floor,
// how to cut the bars from 12 m lengths, and both as an Excel file.

import type { BarGroup, ReportMeta } from './api'
import { LIBS, g, loadScript, memberName, today } from './browserExports'
import type { AnyLib } from './browserExports'
import { floorName } from './grid'
import { KIND_NAMES } from './quantities'

/** m: how long bars come, and the lap that joins two of them, in bar sizes. */
export const STOCK = 12
const LAP = 50
/** mm: thinner bars come in coils, so nothing is left over from a length. */
const COIL = 8

export interface BarRow { what: string; shape: string; dims: string; dia: number; count: number | null; length: number | null; metres: number; kg: number }
export interface BarLine { mark: string; kind: BarGroup['kind']; level: number; members: string[]; rows: BarRow[] }

export const kindName = (kind: BarGroup['kind']) => (kind === 'balcony' ? 'Balconies' : KIND_NAMES[kind])
export const placeName = (level: number) => (level ? `${floorName(level)} floor` : 'In the ground')
const weight = (metres: number, dia: number) => (metres * dia * dia) / 162.2

/** Everything on one floor, in whole bars. */
export function onFloor(list: BarGroup[], level: number): BarLine[] {
  return list.flatMap(({ mark, kind, at, rows }) => {
    const members = at.find(([k]) => k === level)?.[1]
    if (!members) return []
    return [{ mark, kind, level, members, rows: rows.map(({ what, shape, dims, dia, each, length, metres }) => {
      const count = length === null ? null : Math.ceil(members.length * each - 0.02)
      const long = length === null ? members.length * metres : (count! * length) / 1000
      return { what, shape, dims, dia, count, length, metres: long, kg: weight(long, dia) }
    }) }]
  })
}

export const levels = (list: BarGroup[]) => [...new Set(list.flatMap((x) => x.at.map(([k]) => k)))].sort((a, b) => a - b)
export const everything = (list: BarGroup[]) => levels(list).flatMap((k) => onFloor(list, k))

/** Bars that are cut the same way: pieces in mm, the longest first, and what is left of the 12 m. */
export interface Pattern { level: number; dia: number; times: number; pieces: { length: number; count: number }[]; left: number }

/** Cuts for one bar size on one floor: the longest piece that still fits, again and again.
 *  Pieces over 12 m are made of whole bars with laps and one shorter piece. */
export function cutting(lines: BarLine[], level: number, dia: number): Pattern[] {
  const full = STOCK * 1000, lap = LAP * dia
  const need = new Map<number, number>()
  const add = (length: number, count: number) => { if (count > 0) need.set(length, (need.get(length) ?? 0) + count) }
  for (const x of lines) for (const r of x.rows) {
    if (x.level !== level || r.dia !== dia) continue
    if (r.length === null) { add(full, Math.ceil((r.metres * 1000) / (full - lap))); continue }
    const joins = r.length > full ? Math.ceil((r.length - full) / (full - lap)) : 0
    add(full, joins * r.count!)
    add(r.length - joins * (full - lap), r.count!)
  }
  const sizes = [...need.keys()].sort((a, b) => b - a)
  const out: Pattern[] = []
  for (;;) {
    let left = full
    const pieces: Pattern['pieces'] = []
    for (const s of sizes) {
      const count = Math.min(need.get(s)!, Math.floor(left / s))
      if (count > 0) { pieces.push({ length: s, count }); left -= count * s }
    }
    if (!pieces.length) return out
    // The same cut is made for as long as every piece in it is still needed.
    const times = Math.min(...pieces.map((p) => Math.floor(need.get(p.length)! / p.count)))
    for (const p of pieces) need.set(p.length, need.get(p.length)! - times * p.count)
    out.push({ level, dia, times, pieces, left })
  }
}

export interface Buy { dia: number; metres: number; kg: number; /** Number of 12 m bars, null for coils. */ bars: number | null; /** kg to buy, with laps of long bars and what is left over. */ buy: number }

/** What to buy, bar size by bar size, and how to cut it floor by floor. */
export function toBuy(list: BarGroup[]): { sizes: Buy[]; patterns: Pattern[] } {
  const lines = everything(list)
  const dias = [...new Set(list.flatMap((x) => x.rows.map((r) => r.dia)))].sort((a, b) => a - b)
  const patterns: Pattern[] = []
  const sizes = dias.map((dia) => {
    const metres = lines.reduce((t, x) => t + x.rows.reduce((s, r) => s + (r.dia === dia ? r.metres : 0), 0), 0)
    const kg = weight(metres, dia)
    if (dia <= COIL) return { dia, metres, kg, bars: null, buy: kg }
    const mine = levels(list).flatMap((k) => cutting(lines, k, dia))
    patterns.push(...mine)
    const bars = mine.reduce((t, p) => t + p.times, 0)
    return { dia, metres, kg, bars, buy: weight(bars * STOCK, dia) }
  })
  return { sizes, patterns }
}

export const NOTES = [
  'Lengths are along the middle of the bar, with hooks and bends, rounded up to a whole cm.',
  'Parts with the same bars share a mark. Numbers are for all parts named in the row, on that floor.',
  'Bars over a column or a slab edge that serve two parts are shared half and half between them.',
  `Column bars are one storey long with their lap. Other bars over ${STOCK} m are joined with laps of ${LAP} times the bar size. Laps of shorter bars, where you choose to join them, are not counted.`,
  'Slabs with a stair or a lift lose bars by the size of the opening. Cut the real ones on site, and add the bars around the opening.',
  'Bars of a raft run through and are lapped, so only their total length is given.',
  'Chairs, spacers and starter bars for walls are not in the list. Retaining walls have their own page and list.',
  'An engineer must approve the design, and the lengths must be checked on site, before any bar is cut.',
]

/** Four sheets: the list with live formulas, what to buy, how to cut, and notes. */
export async function buildBarListXlsx(list: BarGroup[], meta: ReportMeta) {
  await loadScript(LIBS.xlsx)
  const XLSX = g.XLSX
  const n = (v: number | null, z = '#,##0') => (v === null ? null : { t: 'n', v, z })
  const f = (formula: string, v: number, z = '#,##0.0') => ({ t: 'n', f: formula, v, z })
  const wb = XLSX.utils.book_new()
  const sheet = (name: string, rows: AnyLib[][], widths: number[], filter?: string) => {
    const ws = XLSX.utils.aoa_to_sheet(rows)
    ws['!cols'] = widths.map((wch) => ({ wch }))
    if (filter) ws['!autofilter'] = { ref: filter }
    XLSX.utils.book_append_sheet(wb, ws, name)
  }
  const rows: AnyLib[][] = [['Bar cutting list of the whole building'], ['Project', meta.project || '-'], ['Building', meta.member || '-'], ['Prepared by', meta.preparedBy || '-'], ['Date', today()], [],
    ['Floor', 'Part', 'Mark', 'For', 'Parts', 'Bars', 'Shape', 'Shape sizes (mm)', 'Bar (mm)', 'Number', 'Cutting length (mm)', 'Total length (m)', 'Weight (kg)']]
  const head = rows.length
  const lines = everything(list)
  for (const x of lines) x.rows.forEach((r, k) => {
    const at = rows.length + 1
    rows.push([placeName(x.level), kindName(x.kind), `${x.mark}-${k + 1}`, x.members.join(', '), n(x.members.length), r.what, r.shape, r.dims, n(r.dia), n(r.count), n(r.length),
      r.count === null ? n(r.metres, '#,##0.0') : f(`J${at}*K${at}/1000`, r.metres), f(`L${at}*I${at}^2/162.2`, r.kg)])
  })
  const last = rows.length
  sheet('Bar list', rows, [16, 20, 9, 34, 7, 34, 26, 30, 9, 9, 13, 12, 12], `A${head}:M${last}`)

  const { sizes, patterns } = toBuy(list)
  const where = (c: string) => `'Bar list'!${c}${head + 1}:${c}${last}`
  const buy: AnyLib[][] = [['Bar (mm)', 'Total length (m)', 'Weight (kg)', `Bars of ${STOCK} m to buy`, 'Weight to buy (kg)', 'Left over and laps (%)']]
  sizes.forEach((s, k) => {
    const at = k + 2
    buy.push([n(s.dia), f(`SUMIF(${where('I')},A${at},${where('L')})`, s.metres), f(`SUMIF(${where('I')},A${at},${where('M')})`, s.kg), s.bars === null ? 'Coil' : n(s.bars),
      s.bars === null ? f(`C${at}`, s.buy) : f(`D${at}*${STOCK}*A${at}^2/162.2`, s.buy), f(`(E${at}/C${at}-1)*100`, (s.buy / s.kg - 1) * 100)])
  })
  const end = buy.length
  const kg = sizes.reduce((t, s) => t + s.kg, 0), all = sizes.reduce((t, s) => t + s.buy, 0)
  buy.push(['Total', null, f(`SUM(C2:C${end})`, kg), null, f(`SUM(E2:E${end})`, all), f(`(E${end + 1}/C${end + 1}-1)*100`, (all / kg - 1) * 100)])
  sheet('To buy', buy, [10, 16, 14, 20, 18, 22])

  sheet('How to cut', [['Floor', 'Bar (mm)', `Bars of ${STOCK} m`, 'Cut each into (mm)', 'Left over (mm)'],
    ...patterns.map((p) => [placeName(p.level), n(p.dia), n(p.times), p.pieces.map((x) => `${x.count} x ${x.length}`).join(' + '), n(p.left)])], [16, 10, 14, 60, 14])
  sheet('Notes', NOTES.map((x) => [x]), [120])
  return { filename: `${memberName(meta)}-bar-list.xlsx`, bytes: new Uint8Array(XLSX.write(wb, { type: 'array', bookType: 'xlsx' })) as Uint8Array<ArrayBuffer> }
}
