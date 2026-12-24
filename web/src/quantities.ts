// Totals of the concrete, steel and shuttering that quantities.py measured,
// and the cost (cost.ts) as an Excel file with live formulas.

import type { Quantities, ReportMeta } from './api'
import { LIBS, g, loadScript, memberName, today } from './browserExports'
import type { AnyLib } from './browserExports'
import { STATUS, nameOf, unitOf } from './cost'
import type { Estimate } from './cost'

export const KIND_NAMES: Record<Quantities['kinds'][number]['kind'], string> = { slab: 'Slabs', beam: 'Beams', column: 'Columns', footing: 'Footings', pile: 'Piles', bed: 'Levelling concrete', tie: 'Beams in the ground', stair: 'Stairs', lift: 'Lift pit and top slab', core: 'Concrete lift walls', tank: 'Water tanks on the roof' }

const sum = (list: number[]) => list.reduce((a, b) => a + b, 0)

/** Totals, as measured: without the extra for waste and laps. */
export function amounts(q: Quantities) {
  const kinds = q.kinds.map((k) => ({ ...k, steel: sum(k.steel.map((s) => s.kg)) }))
  const dias = [...new Set(q.kinds.flatMap((k) => k.steel.map((s) => s.dia)))].sort((a, b) => a - b)
  const byDia = dias.map((dia) => ({ dia, kg: sum(q.kinds.flatMap((k) => k.steel.filter((s) => s.dia === dia).map((s) => s.kg))) }))
  return { kinds, byDia, concrete: sum(kinds.map((k) => k.concrete)), form: sum(kinds.map((k) => k.form)), steel: sum(kinds.map((k) => k.steel)) }
}

/** Three sheets: the bill of quantities with its cost, the prices with their sources, and the amounts by part. */
export async function buildCostXlsx(q: Quantities, e: Estimate, area: number, meta: ReportMeta, date: string) {
  await loadScript(LIBS.xlsx)
  const XLSX = g.XLSX
  const t = amounts(q)
  const f = (formula: string, v: number, z = '#,##0') => ({ t: 'n', f: formula, v, z })
  const n = (v: number, z = '#,##0.0') => ({ t: 'n', v, z })
  const wb = XLSX.utils.book_new()
  const sheet = (name: string, rows: AnyLib[][], widths: number[]) => {
    const ws = XLSX.utils.aoa_to_sheet(rows)
    ws['!cols'] = widths.map((wch) => ({ wch }))
    XLSX.utils.book_append_sheet(wb, ws, name)
  }

  const bill: AnyLib[][] = [['Construction cost of the concrete frame'], ['Project', meta.project || '-'], ['Building', meta.member || '-'], ['Prepared by', meta.preparedBy || '-'], ['Date', today()], ['Place', e.place], [],
    ['Work', 'Unit', 'Measured', 'Extra bought (%)', 'Material (₹ each)', 'Labour (₹ each)', 'Machines (₹ each)', 'Builder’s own rate (₹)', 'Cost (₹)', 'Work for one unit from']]
  const first = bill.length + 1
  e.items.forEach((i, k) => {
    const at = first + k
    bill.push([i.name, i.unit, n(i.amount), n(i.extra), n(i.material), n(i.labour), n(i.equipment), n(i.allIn ? i.cost / i.buy : 0),
      f(`C${at}*(1+D${at}/100)*(E${at}+H${at})+C${at}*(F${at}+G${at})`, i.cost), i.from])
  })
  const last = bill.length
  bill.push([])
  const at = (k: number) => last + 2 + k
  const line = (name: string, percent: number | null, formula: string, v: number) => bill.push([name, null, null, percent === null ? null : n(percent), null, null, null, null, f(formula, v)])
  line('Material, labour and machines', null, `SUM(I${first}:I${last})`, e.material + e.labour + e.equipment + e.allIn)
  bill.push([e.delivery === null ? 'Delivery (not known, so not counted)' : 'Delivery', null, null, null, null, null, null, null, n(e.delivery ?? 0, '#,##0')])
  line('Contractor’s overheads and profit (%), not on a builder’s own rate', e.percent.overhead, `(I${at(0)}+I${at(1)}-SUMPRODUCT((H${first}:H${last}>0)*I${first}:I${last}))*D${at(2)}/100`, e.overhead)
  line('GST on the contractor’s bill (%)', e.percent.tax, `(I${at(0)}+I${at(1)}+I${at(2)})*D${at(3)}/100`, e.tax)
  line('Kept aside for surprises (%)', e.percent.contingency, `SUM(I${at(0)}:I${at(3)})*D${at(4)}/100`, e.contingency)
  line('Total', null, `SUM(I${at(0)}:I${at(4)})`, e.total)
  line('For each m² of floor', null, `I${at(5)}/${area.toFixed(2)}`, e.total / area)
  bill.push([], ['Likely from (₹)', null, null, null, null, null, null, null, n(e.low, '#,##0')], ['Likely up to (₹)', null, null, null, null, null, null, null, n(e.high, '#,##0')], [], ...[...e.guesses, ...e.notes].map((x) => [x]))
  sheet('Bill of quantities', bill, [44, 8, 12, 12, 14, 14, 14, 14, 14, 24])

  sheet('Prices', [['Prices used, not live. Read on', date], [], ['What', 'For each', 'Price (₹)', 'Lowest', 'Highest', 'Kind', 'Source', 'Date of the price', 'Amount', 'Cost (₹)', 'Link'],
    ...e.shopping.map((s, k) => [nameOf(s.key), unitOf(s.key), n(s.price.range[0]), n(s.price.range[1]), n(s.price.range[2]), STATUS[s.price.status], s.price.source, s.price.date, n(s.amount), f(`C${4 + k}*I${4 + k}`, s.cost), s.price.url ?? '']),
    [], ['The material and labour rates in the bill are worked out from these. Change a price on the page, or a rate in the bill.']], [26, 11, 10, 10, 10, 20, 40, 14, 12, 13, 44])

  const dias = t.byDia.map((d) => d.dia)
  const col = (k: number) => XLSX.utils.encode_col(k) as string
  const steelCol = 3 + dias.length // after part, concrete, shuttering and one column for each bar size
  const parts: AnyLib[][] = [['Part', 'Concrete (m³)', 'Shuttering (m²)', ...dias.map((d) => `${d} mm steel (kg)`), 'Steel (kg)']]
  q.kinds.forEach((k, i) => parts.push([KIND_NAMES[k.kind], n(k.concrete), n(k.form), ...dias.map((d) => n(k.steel.find((s) => s.dia === d)?.kg ?? 0)), f(`SUM(D${2 + i}:${col(steelCol - 1)}${2 + i})`, t.kinds[i].steel)]))
  const end = parts.length
  const down = (k: number, v: number) => f(`SUM(${col(k)}2:${col(k)}${end})`, v, '#,##0.0')
  parts.push(['Total', down(1, t.concrete), down(2, t.form), ...t.byDia.map((d, k) => down(3 + k, d.kg)), down(steelCol, t.steel)], [], ['Digging (m³)', n(q.earth.dug)], ['Filled back (m³)', n(q.earth.back)], ['Soil left over (m³)', n(q.earth.left)])
  sheet('By part', parts, [22, 14, 15, ...dias.map(() => 16), 14])
  return { filename: `${memberName(meta)}-cost.xlsx`, bytes: new Uint8Array(XLSX.write(wb, { type: 'array', bookType: 'xlsx' })) as Uint8Array<ArrayBuffer> }
}
