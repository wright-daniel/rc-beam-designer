// The cost of the concrete, steel and shuttering that quantities.py measured,
// with the user's own rates, and the same as an Excel file with live formulas.

import type { Quantities, ReportMeta } from './api'
import { LIBS, g, loadScript, memberName, today } from './browserExports'
import type { AnyLib } from './browserExports'
import type { Form } from './shared'

export const KIND_NAMES: Record<Quantities['kinds'][number]['kind'], string> = { slab: 'Slabs', beam: 'Beams', column: 'Columns', footing: 'Footings', bed: 'Levelling concrete', tie: 'Beams in the ground', stair: 'Stairs' }

export type Rate = keyof Quantities['rates']
export type Rates = Quantities['rates'] & { own: boolean }
/** Where the user's own rate is kept in the form, and what it can be. */
export const RATE_FIELDS: Record<Rate, { field: string; label: string; unit: string; low: number; high: number }> = {
  concrete: { field: 'rateConcrete', label: 'Concrete, in place', unit: '₹/m³', low: 1000, high: 50000 },
  steel: { field: 'rateSteel', label: 'Steel, cut and fixed', unit: '₹/kg', low: 20, high: 500 },
  form: { field: 'rateForm', label: 'Shuttering', unit: '₹/m²', low: 50, high: 5000 },
  spill: { field: 'rateSpill', label: 'Extra concrete for waste', unit: '%', low: 0, high: 20 },
  laps: { field: 'rateLaps', label: 'Extra steel for laps and waste', unit: '%', low: 0, high: 30 },
}
export const RATES = Object.keys(RATE_FIELDS) as Rate[]

export function ratesOf(form: Form, usual: Quantities['rates']): Rates {
  const mine = Object.fromEntries(RATES.filter((r) => form[RATE_FIELDS[r].field]).map((r) => [r, Number(form[RATE_FIELDS[r].field])]))
  return { ...usual, ...mine, own: Object.keys(mine).length > 0 }
}

const sum = (list: number[]) => list.reduce((a, b) => a + b, 0)

/** Totals. Measured amounts are without the extra for waste and laps; the cost is with it. */
export function amounts(q: Quantities, r: Rates) {
  const kinds = q.kinds.map((k) => ({ ...k, steel: sum(k.steel.map((s) => s.kg)) }))
  const dias = [...new Set(q.kinds.flatMap((k) => k.steel.map((s) => s.dia)))].sort((a, b) => a - b)
  const byDia = dias.map((dia) => ({ dia, kg: sum(q.kinds.flatMap((k) => k.steel.filter((s) => s.dia === dia).map((s) => s.kg))) }))
  const [concrete, form, steel] = [sum(kinds.map((k) => k.concrete)), sum(kinds.map((k) => k.form)), sum(kinds.map((k) => k.steel))]
  const total = { kinds, byDia, concrete, form, steel }
  return { ...total, cost: sum(costRows(total, r).map((c) => c.cost)) }
}

export function costRows(q: { concrete: number; form: number; steel: number }, r: Rates) {
  const [concrete, steel] = [q.concrete * (1 + r.spill / 100), q.steel * (1 + r.laps / 100)]
  return [
    { name: `Concrete, with ${r.spill}% extra`, amount: concrete, digits: 1, unit: 'm³', rate: r.concrete, cost: concrete * r.concrete },
    { name: `Steel, with ${r.laps}% extra`, amount: steel, digits: 0, unit: 'kg', rate: r.steel, cost: steel * r.steel },
    { name: 'Shuttering', amount: q.form, digits: 0, unit: 'm²', rate: r.form, cost: q.form * r.form },
  ]
}

export async function buildQuantitiesXlsx(q: Quantities, r: Rates, area: number, notes: string[], meta: ReportMeta) {
  await loadScript(LIBS.xlsx)
  const XLSX = g.XLSX
  const t = amounts(q, r)
  const f = (formula: string, v: number) => ({ t: 'n', f: formula, v, z: '#,##0.0' })
  const n = (v: number) => ({ t: 'n', v, z: '#,##0.0' })
  const dias = t.byDia.map((d) => d.dia)
  const col = (k: number) => XLSX.utils.encode_col(k) as string
  const steelCol = 3 + dias.length // after part, concrete, shuttering and one column for each bar size
  const rows: AnyLib[][] = [
    ['Quantities and cost'], ['Project', meta.project || '-'], ['Building', meta.member || '-'], ['Prepared by', meta.preparedBy || '-'], ['Date', today()], [],
    ['Part', 'Concrete (m³)', 'Shuttering (m²)', ...dias.map((d) => `${d} mm steel (kg)`), 'Steel (kg)'],
  ]
  const first = rows.length + 1
  q.kinds.forEach((k, i) => rows.push([KIND_NAMES[k.kind], n(k.concrete), n(k.form), ...dias.map((d) => n(k.steel.find((s) => s.dia === d)?.kg ?? 0)),
    f(`SUM(D${first + i}:${col(steelCol - 1)}${first + i})`, t.kinds[i].steel)]))
  const last = rows.length
  const total = last + 1
  const down = (k: number, v: number) => f(`SUM(${col(k)}${first}:${col(k)}${last})`, v)
  rows.push(['Total', down(1, t.concrete), down(2, t.form), ...t.byDia.map((d, k) => down(3 + k, d.kg)), down(steelCol, t.steel)], [])
  rows.push(['Cost', 'Measured', 'Extra (%)', 'To buy', 'Unit', 'Rate (₹)', 'Cost (₹)'])
  const start = rows.length + 1
  const line = (k: number, name: string, from: string, v: number, extra: number, unit: string, rate: number) => {
    const at = start + k
    rows.push([name, f(`${from}${total}`, v), n(extra), f(`B${at}*(1+C${at}/100)`, v * (1 + extra / 100)), unit, n(rate), f(`D${at}*F${at}`, v * (1 + extra / 100) * rate)])
  }
  line(0, 'Concrete', 'B', t.concrete, r.spill, 'm³', r.concrete)
  line(1, 'Steel', col(steelCol), t.steel, r.laps, 'kg', r.steel)
  line(2, 'Shuttering', 'C', t.form, 0, 'm²', r.form)
  rows.push(['Total', null, null, null, null, null, f(`SUM(G${start}:G${start + 2})`, t.cost)])
  rows.push(['For each m² of floor', null, null, n(area), 'm²', null, f(`G${start + 3}/D${start + 4}`, t.cost / area)], [])
  rows.push(['Change a rate or an extra and the cost follows.'], ...notes.map((x) => [x]))
  const ws = XLSX.utils.aoa_to_sheet(rows)
  ws['!cols'] = [22, 14, 15, ...dias.map(() => 16), 14].map((wch) => ({ wch }))
  const wb = XLSX.utils.book_new()
  XLSX.utils.book_append_sheet(wb, ws, 'Quantities')
  return { filename: `${memberName(meta)}-quantities.xlsx`, bytes: new Uint8Array(XLSX.write(wb, { type: 'array', bookType: 'xlsx' })) as Uint8Array<ArrayBuffer> }
}
