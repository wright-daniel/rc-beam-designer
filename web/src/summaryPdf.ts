// Two pages in plain words for the owner of the building: what it is, what it
// may cost, and what is left before it can be built. The full report has the rest.

import type { BuildingDesign, BuildingInput, ReportMeta } from './api'
import { LIBS, footer, g, lastY, loadScript, memberName, pdfText, today } from './browserExports'
import type { AnyLib } from './browserExports'
import { drawPlan } from './buildingReport'
import type { Estimate } from './cost'
import { about, facts, panel } from './dashboard'
import type { Known, Row, Tone } from './dashboard'
import { statusOf } from './stage'

type Rgb = [number, number, number]
const NAVY: Rgb = [30, 58, 95]
const INK: Record<Tone, Rgb> = { ok: [22, 115, 58], look: [150, 95, 0], bad: [180, 35, 24] }
const M = 15
/** The fonts of the file have no rupee sign. */
const plain = (s: string) => pdfText(s.replace(/₹/g, 'Rs '))

export async function buildSummaryPdf(design: BuildingDesign, input: BuildingInput, meta: ReportMeta, known: Known, cost: Estimate) {
  await loadScript(LIBS.jspdf)
  await loadScript(LIBS.autotable)
  const { jsPDF } = g.jspdf
  const autoTable = g.autoTable as (doc: AnyLib, opts: AnyLib) => void
  const doc = new jsPDF({ unit: 'mm', format: 'a4' })
  const W = doc.internal.pageSize.getWidth()
  let y = M
  const heading = (text: string) => {
    doc.setFont('helvetica', 'bold').setFontSize(13).setTextColor(...NAVY).text(text, M, y + 4)
    y += 8
  }
  const rows = (list: Row[]) => {
    autoTable(doc, {
      startY: y, theme: 'grid', styles: { fontSize: 10, cellPadding: 2, lineColor: [191, 199, 209], textColor: 40 }, margin: { left: M, right: M, bottom: 16 },
      columnStyles: { 0: { cellWidth: 48, fontStyle: 'bold' }, 1: { cellWidth: 50, fontStyle: 'bold' } },
      body: list.map((r) => [r.name, r.value, r.note ?? ''].map(plain)),
      didParseCell: (c: AnyLib) => { const tone = list[c.row.index]?.tone; if (tone && c.column.index === 1) c.cell.styles.textColor = INK[tone] },
    })
    y = lastY(doc) + 8
  }
  const list = (items: string[]) => {
    autoTable(doc, { startY: y, body: items.map((x) => [`-  ${plain(x)}`]), theme: 'plain', styles: { fontSize: 9.5, cellPadding: 0.9, textColor: 40 }, margin: { left: M, right: M, bottom: 16 } })
    y = lastY(doc) + 6
  }

  doc.setFont('helvetica', 'bold').setFontSize(18).setTextColor(...NAVY).text(pdfText(meta.member?.trim() || 'Building'), M, y + 5)
  doc.setFont('helvetica', 'normal').setFontSize(10).setTextColor(90).text(pdfText(`${about(known, cost.place)}. Summary of ${today()}`), M, y + 11)
  y += 18
  // The page points at its own steps; on paper those words mean nothing.
  const status = statusOf(design, { missing: false, wind: !!known.form.wind })
  rows([{ name: 'Status', value: status.name, note: status.says, tone: status.tone }, ...facts('home', known).map((r) => (r.name === 'Strong enough?' && r.tone === 'bad' ? { ...r, note: 'See the next page' } : r)), ...panel('home', 'explore', known).rows])
  heading('Ground floor plan')
  y += Math.min(drawPlan(doc, design, input, 1, M, y, W - 2 * M, 120), 135)

  doc.addPage()
  y = M
  heading('What is left before building')
  rows(panel('home', 'review', known).rows.map((r) => (r.name === 'Things to look out for' ? { ...r, note: 'Listed below' } : r)))
  heading('The cost of the structure')
  rows([
    { name: 'Material', value: `₹${Math.round(cost.material).toLocaleString('en-IN')}` },
    { name: 'Labour and machines', value: `₹${Math.round(cost.labour + cost.equipment + cost.allIn).toLocaleString('en-IN')}` },
    { name: 'Everything else', value: `₹${Math.round(cost.total - cost.material - cost.labour - cost.equipment - cost.allIn).toLocaleString('en-IN')}`, note: 'Delivery if given, contractor, tax and money kept aside' },
    { name: 'Total', value: `₹${Math.round(cost.total).toLocaleString('en-IN')}`, note: 'The structure only. The prices are dated, not live.' },
  ])
  const seen = design.loads.warnings
  if (seen.length) {
    heading('Look out for')
    list(seen.slice(0, 6))
    if (seen.length > 6) list([`${seen.length - 6} more are in the full report.`])
  }
  doc.setFont('helvetica', 'bold').setFontSize(9.5).setTextColor(...NAVY)
  doc.text(doc.splitTextToSize('This is a first design by software. A soil test and the signature of a structural engineer are needed before building.', W - 2 * M), M, y + 2)
  footer(doc)
  return { filename: `${memberName(meta).replace(/[^\w-]+/g, '-')}-summary.pdf`, bytes: new Uint8Array(doc.output('arraybuffer')) }
}
