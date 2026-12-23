// One PDF for the whole building: plans, loads, the frame analysis, and the
// size, bars and result of every part. Made in the page from the design that
// is on the screen. It never calls the building as a whole safe.

import type { BuildingBeam, BuildingDesign, BuildingInput, Part, ReportMeta } from './api'
import { LIBS, footer, g, lastY, loadScript, memberName, num, pdfText, today } from './browserExports'
import type { AnyLib } from './browserExports'
import { floorName } from './grid'
import { SOIL_KINDS, USES, WALLS } from './names'

type Rgb = [number, number, number]
const NAVY: Rgb = [30, 58, 95]
const LINE: Rgb = [191, 199, 209]
const STATE: Record<Part['state'], [string, Rgb]> = { ok: ['Passes', [22, 115, 58]], check: ['Look closer', [150, 95, 0]], fail: ['Fails', [180, 35, 24]] }
const M = 15

const long = (b: BuildingBeam): b is Extract<BuildingBeam, { from: unknown }> => 'from' in b
const n = (p: Part, k: string) => Number(p.send[k]) || 0
const barsOf = (p: Part, ...labels: string[]) => p.bars.filter((b) => !labels.length || labels.includes(b.label)).map((b) => pdfText(b.text)).join(', ') || '-'

/** Storeys whose slab has the same beams and columns under it share one drawing. */
function layouts(design: BuildingDesign) {
  const { beams, columns, tall } = design.loads
  const seen = new Map<string, number[]>()
  for (let k = 1; k <= tall.length; k++) {
    const key = JSON.stringify([beams.filter((b) => b.levels.some((l) => l.level === k)).map((b) => b.id), columns.filter((c) => c.storeys.length >= k).map((c) => c.id)])
    seen.set(key, [...(seen.get(key) ?? []), k])
  }
  return [...seen.values()]
}

function names(storeys: number[]): string {
  const list = storeys.map((k) => floorName(k).toLowerCase())
  return `${list.length > 1 ? `${list.slice(0, -1).join(', ')} and ${list.at(-1)}` : list[0]} floor${list.length > 1 ? 's' : ''}`
}

/** Beams, columns and gaps of one storey, drawn into a box. */
function drawPlan(doc: AnyLib, design: BuildingDesign, input: BuildingInput, storey: number, left: number, top: number, w: number, h: number) {
  const { beams, columns } = design.loads
  const at = (gaps: number[], k: number) => gaps.slice(0, k).reduce((a, b) => a + b, 0)
  const wide = at(input.xs, input.xs.length)
  const deep = at(input.ys, input.ys.length)
  const scale = Math.min((w - 14) / wide, (h - 14) / deep)
  const X = (m: number) => left + 10 + m * scale
  const Y = (m: number) => top + 10 + m * scale
  const states = new Map(design.parts.map((p) => [`${p.kind} ${p.id}`, p.state]))
  const colour = (key: string): Rgb => (states.get(key) === 'ok' ? [60, 72, 88] : STATE[states.get(key) ?? 'check'][1])
  const label = (text: string, x: number, y: number, more = {}) => doc.text(text, x, y, { align: 'center', baseline: 'middle', ...more })
  doc.setFont('helvetica', 'normal')
  if (storey === 1) {
    doc.setLineWidth(0.2).setLineDashPattern([1, 1], 0)
    for (const p of design.parts) {
      if (!p.rect) continue
      doc.setDrawColor(...(p.state === 'ok' ? [150, 160, 172] as Rgb : STATE[p.state][1])).rect(X(p.rect[0]), Y(p.rect[1]), (p.rect[2] - p.rect[0]) * scale, (p.rect[3] - p.rect[1]) * scale)
    }
    doc.setLineDashPattern([], 0)
  }
  for (const b of beams.filter((b) => b.levels.some((l) => l.level === storey))) {
    doc.setDrawColor(...colour(`beam ${b.id}`)).setLineWidth(long(b) ? 0.7 : 0.4)
    let ends: [number, number, number, number]
    if (long(b)) ends = [at(input.xs, b.from[0]), at(input.ys, b.from[1]), at(input.xs, b.to[0]), at(input.ys, b.to[1])]
    else {
      const cut = b.cuts.find((c) => c.level === storey)
      if (!cut) continue
      const [x, y] = [at(input.xs, b.bay[0]), at(input.ys, b.bay[1])]
      const [dx, dy] = [at(input.xs, cut.room[1][0] + 1) - x, at(input.ys, cut.room[1][1] + 1) - y]
      ends = cut.dir === 'x' ? [x, y + cut.share * dy, x + dx, y + cut.share * dy] : [x + cut.share * dx, y, x + cut.share * dx, y + dy]
    }
    doc.line(X(ends[0]), Y(ends[1]), X(ends[2]), Y(ends[3]))
    const flat = ends[1] === ends[3]
    const size = `${b.b}x${b.D}`
    doc.setFontSize(Math.min(6, Math.max(4, scale * 0.6))).setTextColor(90)
    if (flat) label(size, X((ends[0] + ends[2]) / 2), Y(ends[1]) - 1.6)
    else doc.text(size, X(ends[0]) - 0.8, Y((ends[1] + ends[3]) / 2) + 3.5, { angle: 90 })
  }
  for (const c of columns.filter((c) => c.storeys.length >= storey)) {
    const s = Math.max((c.size / 1000) * scale, 1.6)
    const [x, y] = [X(at(input.xs, c.at[0])), Y(at(input.ys, c.at[1]))]
    doc.setFillColor(...colour(`column ${c.id}`)).rect(x - s / 2, y - s / 2, s, s, 'F')
    doc.setFontSize(6.5).setTextColor(...NAVY)
    doc.text(c.id, x + s / 2 + 0.6, y + s / 2 + 2.2)
  }
  doc.setFontSize(6.5).setTextColor(90)
  // Sizes between the lines that carry columns; the narrowest are left out, as their numbers would overlap.
  for (const axis of [0, 1] as const) {
    const gaps = axis ? input.ys : input.xs
    const on = [...new Set([0, gaps.length, ...columns.map((c) => c.at[axis])])].sort((a, b) => a - b)
    on.slice(1).forEach((to, n) => {
      const [a, z] = [at(gaps, on[n]), at(gaps, to)]
      if ((z - a) * scale < 7) return
      if (axis) doc.text(`${num(z - a)} m`, left + 4, Y((a + z) / 2) + 3, { angle: 90 })
      else label(`${num(z - a)} m`, X((a + z) / 2), top + 4)
    })
  }
  return 14 + deep * scale
}

export async function buildBuildingPdf(design: BuildingDesign, input: BuildingInput, meta: ReportMeta, soil: { soilRef?: string; soilNotes?: string }) {
  await loadScript(LIBS.jspdf)
  await loadScript(LIBS.autotable)
  const { jsPDF } = g.jspdf
  const autoTable = g.autoTable as (doc: AnyLib, opts: AnyLib) => void
  const doc = new jsPDF({ unit: 'mm', format: 'a4' })
  const W = doc.internal.pageSize.getWidth()
  const H = doc.internal.pageSize.getHeight()
  const { loads, parts } = design
  const { total: t, ground } = loads
  const sway = loads.frame!.sway
  let y = M

  const space = (need: number) => { if (y + need > H - 16) { doc.addPage(); y = M } }
  const heading = (text: string, note?: string) => {
    space(30)
    doc.setFont('helvetica', 'bold').setFontSize(12).setTextColor(...NAVY).text(text, M, y + 4)
    y += 7
    if (note) {
      doc.setFont('helvetica', 'normal').setFontSize(8.5).setTextColor(90)
      const lines = doc.splitTextToSize(pdfText(note), W - 2 * M)
      doc.text(lines, M, y + 2)
      y += 3.8 * lines.length + 1
    }
  }
  /** parts: one for each row, to colour the last column. */
  const table = (head: string[], body: string[][], right: number[] = [], of?: Part[]) => {
    autoTable(doc, {
      startY: y, head: [head.map(pdfText)], body: body.map((r) => r.map(pdfText)), theme: 'grid',
      styles: { fontSize: 7.5, cellPadding: 1.2, lineColor: LINE, valign: 'top' }, headStyles: { fillColor: NAVY, textColor: 255 },
      columnStyles: Object.fromEntries(right.map((k) => [k, { halign: 'right' }])),
      didParseCell: (c: AnyLib) => {
        if (of && c.section === 'body' && c.column.index === head.length - 1) Object.assign(c.cell.styles, { textColor: STATE[of[c.row.index].state][1], fontStyle: 'bold' })
      },
      margin: { left: M, right: M, bottom: 16 },
    })
    y = lastY(doc) + 6
  }
  const pairs = (body: [string, string][]) => {
    autoTable(doc, {
      startY: y, body: body.map((r) => r.map(pdfText)), theme: 'grid', styles: { fontSize: 8.5, cellPadding: 1.3, lineColor: LINE },
      columnStyles: { 0: { fontStyle: 'bold', cellWidth: 52 } }, margin: { left: M, right: M, bottom: 16 },
    })
    y = lastY(doc) + 6
  }
  const list = (items: string[]) => {
    autoTable(doc, { startY: y, body: items.map((x) => [`-  ${pdfText(x)}`]), theme: 'plain', styles: { fontSize: 8.5, cellPadding: 0.8 }, margin: { left: M, right: M, bottom: 16 } })
    y = lastY(doc) + 5
  }

  doc.setFont('helvetica', 'bold').setFontSize(17).setTextColor(...NAVY).text('Building design report', M, y + 5)
  doc.setFont('helvetica', 'normal').setFontSize(9).setTextColor(90)
  doc.text('IS 456:2000, IS 1893 (Part 1):2016, IS 13920:2016, IS 875. Made with RC Design Suite.', M, y + 11)
  y += 15
  autoTable(doc, {
    startY: y, theme: 'plain', styles: { fontSize: 9, cellPadding: 1 }, columnStyles: { 0: { fontStyle: 'bold', cellWidth: 28 }, 2: { fontStyle: 'bold', cellWidth: 28 } },
    body: [['Project', pdfText(meta.project) || '-', 'Building', pdfText(meta.member) || '-'], ['Prepared by', pdfText(meta.preparedBy) || '-', 'Date', today()]],
    margin: { left: M, right: M },
  })
  y = lastY(doc) + 4

  const bad = parts.filter((p) => p.state !== 'ok')
  const open = design.todo.filter((x) => !x.done)
  doc.setFillColor(...(bad.length ? STATE.fail[1] : NAVY)).rect(M, y, W - 2 * M, 13, 'F')
  doc.setTextColor(255).setFont('helvetica', 'bold').setFontSize(11.5)
  doc.text(bad.length ? `${bad.length} of ${parts.length} parts need attention` : `All ${parts.length} parts pass their own checks`, M + 3, y + 5.5)
  doc.setFont('helvetica', 'normal').setFontSize(8.5).text('This is a first design. It is not a statement that the building is safe to build.', M + 3, y + 10)
  y += 18

  heading('1. Still to do before building')
  list(open.map((x) => `${x.name}: ${x.text}`))

  heading('2. The building')
  const same = new Set(loads.tall).size === 1
  pairs([
    ['Floors', `${loads.tall.length}, ${same ? `each ${num(loads.tall[0])} m high` : loads.tall.map((h, k) => `${floorName(k + 1).toLowerCase()} ${num(h)} m`).join(', ')}`],
    ['Used as', USES[input.use] ?? input.use],
    ['Built-up area', `${num(t.area, 0)} m2`],
    ['Materials', `Concrete M${input.fck ?? 25}, steel Fe${input.fy ?? 500}`],
    ['Slab', `${loads.slab} mm`],
    ['Walls', WALLS[input.walls] ?? input.walls],
    ['Weight on the ground', `dead ${num(t.dead, 0)} kN, live ${num(t.live, 0)} kN`],
    ['Concrete above the footings', `${num(t.concrete, 1)} m3`],
    ['Soil', `${ground.kind ? SOIL_KINDS[ground.kind] ?? ground.name : 'Kind not given'}. Safe pressure ${num(ground.sbc, 0)} kN/m2, ${{ report: 'from a soil report', own: 'entered without a report', assumed: 'ASSUMED, no value was given' }[ground.source]}`],
    ['Footing depth', `${num(loads.footDepth)} m`],
    ...(soil.soilRef ? [['Soil report', soil.soilRef] as [string, string]] : []),
    ...(soil.soilNotes ? [['Soil notes', soil.soilNotes] as [string, string]] : []),
  ])

  space(150) // keeps the heading on the page of its first plan
  heading('3. Plans', 'Beam sizes in mm, width x depth. Parts that need attention are red or amber.')
  for (const storeys of layouts(design)) {
    const deep = input.ys.reduce((a, b) => a + b, 0)
    const wide = input.xs.reduce((a, b) => a + b, 0)
    const h = Math.min(105, 14 + ((W - 2 * M - 14) / wide) * deep)
    space(h + 8)
    doc.setFont('helvetica', 'bold').setFontSize(9).setTextColor(60).text(`Beams over the ${names(storeys)}`, M, y + 3)
    y += 5 + drawPlan(doc, design, input, storeys[0], M, y + 5, W - 2 * M, h) + 5
  }

  heading('4. Frame analysis', `Vertical load floor by floor (IS 456 Cl. 22.4). Earthquake zone ${input.zone} by the static method (IS 1893 Cl. 7.6), with stiff floors, twisting and cracked sections.`)
  const { x: a, y: b } = sway.directions
  table(['', 'Across the plan', 'Down the plan'], [
    ['Weight that moves (kN)', num(a.weight, 0), num(b.weight, 0)], ['Time of one sway (s)', num(a.period, 2), num(b.period, 2)],
    ['Share of the weight that pushes', `${num(100 * a.share, 1)}%`, `${num(100 * b.share, 1)}%`], ['Push at the base (kN)', num(a.base, 0), num(b.base, 0)],
    ['Weight off the centre of stiffness (m)', num(a.offCentre, 2), num(b.offCentre, 2)], ['Most over least movement of a floor (limit 1.5)', num(a.twist, 2), num(b.twist, 2)],
    ['Largest movement of a storey / its height (limit 0.004)', num(a.drift, 4), num(b.drift, 4)], ['Stability index (over 0.04: columns designed as swaying)', num(a.stability, 3), num(b.stability, 3)],
  ], [1, 2])
  table(['Floor', 'Push across (kN)', 'Shear (kN)', 'Movement (mm)', 'Push down the plan (kN)', 'Shear (kN)', 'Movement (mm)'],
    a.storeys.map((s, k) => [floorName(s.level), num(a.push[k], 0), num(s.shear, 0), num(s.move, 1), num(b.push[k], 0), num(b.storeys[k].shear, 0), num(b.storeys[k].move, 1)]).reverse(), [1, 2, 3, 4, 5, 6])

  const kind = (...k: Part['kind'][]) => parts.filter((p) => k.includes(p.kind))
  const used = (p: Part) => (p.use === null ? '-' : `${num(100 * p.use, 0)}%`)
  const slabs = kind('slab', 'balcony')
  heading('5. Slabs and balconies')
  table(['Slab', 'Spans (m)', 'Thick', 'Bars', 'Used', 'Result'], slabs.map((p) => [p.kind === 'balcony' ? `Balcony ${p.id.split('/')[0]}, ${floorName(p.storey ?? 1).toLowerCase()} floor` : p.id,
    p.kind === 'balcony' ? `out ${num(n(p, 'lx'))}` : `${num(n(p, 'lx'))} x ${num(n(p, 'ly'))}`, `${num(n(p, 'D'), 0)} mm`, p.bars.map((x) => `${x.label}: ${x.text}`).join('\n'), used(p), STATE[p.state][0]]), [4], slabs)

  const beams = kind('beam')
  heading('6. Beams', 'Largest moments and shear with load factors. Each beam has one size and one set of bars on every floor. Names ending in "extra" rest on other beams and are simple spans.')
  table(['Beam', 'Size', 'Span (m)', 'Mu span / column (kN.m)', 'Vu (kN)', 'Bottom bars', 'Top bars at columns', 'Stirrups', 'Used', 'Result'], beams.map((p) => {
    const framed = p.send.moments === 'frame'
    return [p.id.replace('/s', ' extra'), p.size.replace(' mm', ''), num(n(p, 'span')), framed ? `${num(n(p, 'frSag'), 0)} / ${num(n(p, 'frHog'), 0)}` : '-', framed ? num(n(p, 'frV'), 0) : '-',
      barsOf(p, 'Bottom bars'), barsOf(p, 'Top bars at the columns'), barsOf(p, 'Stirrups'), used(p), STATE[p.state][0]]
  }), [2, 3, 4, 8], beams)

  const columns = kind('column')
  heading('7. Columns', 'Loads before load factors, at the storey that decides the bars. EQ: earthquake moment at an end, across and down the plan.')
  table(['Column', 'Size (mm)', 'Storey', 'Dead / live (kN)', 'EQ (kN.m)', 'Bars', 'Ties', 'Used', 'Result'], columns.map((p) => [p.id, p.size.replace(' mm', ''), floorName(n(p, 'storey')),
    `${num(n(p, 'pDead'), 0)} / ${num(n(p, 'pLive'), 0)}`, `${num(n(p, 'eqMx'), 0)}, ${num(n(p, 'eqMy'), 0)}`, barsOf(p, 'Bars'), barsOf(p, 'Ties'), used(p), STATE[p.state][0]]), [3, 7], columns)

  const footings = kind('footing')
  heading('8. Footings', `Bottom ${num(loads.footDepth)} m below the ground. A footing under two names, such as A1-C1, is shared by all columns between them on that line.`)
  table(['Under', 'Size', 'Dead / live (kN)', 'Bars', 'Soil used', 'Result'], footings.map((p) => [p.id.split('/')[0], barsOf(p, 'Size'), `${num(n(p, 'pDead'), 0)} / ${num(n(p, 'pLive'), 0)}`,
    p.bars.filter((x) => x.label !== 'Size').map((x) => `${x.label}: ${x.text}`).join('\n'), used(p), STATE[p.state][0]]), [2, 4], footings)

  if (bad.length) {
    heading('9. What needs attention')
    table(['Part', 'Why'], bad.map((p) => [`${p.kind} ${p.id.split('/')[0]}`, p.fails.length ? p.fails.map((f) => `${f.name}: needs ${num(f.required)}, has ${num(f.provided)} ${f.unit}`).join('\n') : p.reason]))
  }
  heading(`${bad.length ? 10 : 9}. What this is based on`)
  list(loads.assumptions)
  if (loads.warnings.length) { heading('Look out for'); list(loads.warnings) }
  footer(doc)
  return { filename: `${memberName(meta)}-building-report.pdf`, bytes: new Uint8Array(doc.output('arraybuffer')) as Uint8Array<ArrayBuffer> }
}
