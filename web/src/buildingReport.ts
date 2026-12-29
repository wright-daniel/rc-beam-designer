import { LAYER_KINDS } from './layers'
import { SOURCES, STATUS as CODE_STATUS, timesSafe } from './basis'
// One PDF for the whole building: plans, loads, the frame analysis, and the
// size, bars and result of every part. Made in the page from the design that
// is on the screen. It never calls the building as a whole safe.

import { shakes } from './shakes'
import type { BuildingDesign, BuildingInput, Part, ReportMeta } from './api'
import { LIBS, footer, g, lastY, loadScript, memberName, num, pdfText, today } from './browserExports'
import type { AnyLib } from './browserExports'
import { drawingOf, SIDE } from './barDrawing'
import { typesOf } from './dxf'
import { cutOf, draw, level } from './footingSection'
import type { Ink, Picture } from './footingSection'
import { edgeOf } from './status'
import { statusOf } from './stage'
import { floorName } from './grid'
import { SITES, SOIL_KINDS, USES, WALLS } from './names'
import { liftPicture, wallPicture, wellLines } from './liftDrawing'
import { pieces, planLines } from './stairShape'
import { beamEnds, columnLines, gridAt, gridLines, layouts, onColumns, storeyNames } from './planLines'
import { STATUS, nameOf, unitOf } from './cost'
import type { Estimate } from './cost'
import { KIND_NAMES, amounts } from './quantities'

type Rgb = [number, number, number]
const NAVY: Rgb = [30, 58, 95]
const LINE: Rgb = [191, 199, 209]
const STATE: Record<Part['state'], [string, Rgb]> = { ok: ['Passes', [22, 115, 58]], check: ['Look closer', [150, 95, 0]], fail: ['Fails', [180, 35, 24]] }
const M = 15

const n = (p: Part, k: string) => Number(p.send[k]) || 0
const barsOf = (p: Part, ...labels: string[]) => p.bars.filter((b) => !labels.length || labels.includes(b.label)).map((b) => pdfText(b.text)).join(', ') || '-'

/** Beams, columns, stairs and gaps of one storey, drawn into a box. Storey 0 is what lies in the ground. */
export function drawPlan(doc: AnyLib, design: BuildingDesign, input: BuildingInput, storey: number, left: number, top: number, w: number, h: number) {
  const { beams, columns } = design.loads
  const at = gridAt
  const wide = at(input.xs, input.xs.length)
  const deep = at(input.ys, input.ys.length)
  const scale = Math.min((w - 14) / wide, (h - 14) / deep)
  const X = (m: number) => left + 10 + m * scale
  const Y = (m: number) => top + 10 + m * scale
  const states = new Map(design.parts.map((p) => [`${p.kind} ${p.id}`, p.state]))
  const colour = (key: string): Rgb => (states.get(key) === 'ok' ? [60, 72, 88] : STATE[states.get(key) ?? 'check'][1])
  const label = (text: string, x: number, y: number, more = {}) => doc.text(text, x, y, { align: 'center', baseline: 'middle', ...more })
  /** Above the middle of a slanted beam, clear of its line. */
  const beside = (text: string, x1: number, y1: number, x2: number, y2: number) => {
    const long = Math.hypot(x2 - x1, y2 - y1), off = x2 > x1 ? 4.5 : -4.5
    label(text, (x1 + x2) / 2 + (off * (y2 - y1)) / long, (y1 + y2) / 2 - (off * (x2 - x1)) / long)
  }
  doc.setFont('helvetica', 'normal')
  if (storey === 0) {
    doc.setLineWidth(0.2).setLineDashPattern([1, 1], 0)
    for (const p of design.parts) {
      if (!p.rect) continue
      doc.setDrawColor(...(p.state === 'ok' ? [150, 160, 172] as Rgb : STATE[p.state][1]))
      if (p.shape) for (const e of edgeOf(p.shape)) doc.line(X(e[0]), Y(e[1]), X(e[2]), Y(e[3]))
      else doc.rect(X(p.rect[0]), Y(p.rect[1]), (p.rect[2] - p.rect[0]) * scale, (p.rect[3] - p.rect[1]) * scale)
      for (const [u, v] of p.piles ?? []) doc.circle(X(u), Y(v), (p.pile!.dia / 2000) * scale)
    }
    doc.setLineDashPattern([], 0)
  }
  for (const b of beams.filter((b) => b.levels.some((l) => l.level === storey))) {
    doc.setDrawColor(...colour(`beam ${b.id}`)).setLineWidth(onColumns(b) ? 0.7 : 0.4)
    const ends = beamEnds(b, input, storey)
    if (!ends) continue
    doc.line(X(ends[0]), Y(ends[1]), X(ends[2]), Y(ends[3]))
    const flat = ends[1] === ends[3]
    const size = `${b.b}x${b.D}`
    doc.setFontSize(Math.min(6, Math.max(4, scale * 0.6))).setTextColor(90)
    if (!flat && ends[0] !== ends[2]) beside(size, X(ends[0]), Y(ends[1]), X(ends[2]), Y(ends[3]))
    else if (flat) label(size, X((ends[0] + ends[2]) / 2), Y(ends[1]) - 1.6)
    else doc.text(size, X(ends[0]) - 0.8, Y((ends[1] + ends[3]) / 2) + 3.5, { angle: 90 })
  }
  if (storey === 0) {
    for (const t of design.loads.ties) {
      doc.setDrawColor(...colour(`tie ${t.id}`)).setLineWidth(0.6).setLineDashPattern(t.kind !== 'plinth' ? [1.5, 1] : [], 0)
      const [x1, y1, x2, y2] = [X(at(input.xs, t.from[0])), Y(at(input.ys, t.from[1])), X(at(input.xs, t.to[0])), Y(at(input.ys, t.to[1]))]
      doc.line(x1, y1, x2, y2)
      doc.setFontSize(Math.min(6, Math.max(4, scale * 0.6))).setTextColor(90)
      if (y1 !== y2 && x1 !== x2) beside(`${t.b}x${t.D}`, x1, y1, x2, y2)
      else if (y1 === y2) label(`${t.b}x${t.D}`, (x1 + x2) / 2, y1 - 1.6)
      else doc.text(`${t.b}x${t.D}`, x1 - 0.8, (y1 + y2) / 2 + 3.5, { angle: 90 })
    }
    doc.setLineDashPattern([], 0)
  }
  for (const st of design.loads.stairs) {
    const on = st.levels.find((l) => l.level === storey)
    if (!on) continue
    const lines = planLines(st, on.geometry, gridLines(input.xs), gridLines(input.ys))
    doc.setDrawColor(...colour(`stair ${st.id}`)).setLineWidth(0.15)
    for (const [a, b, c, d] of [lines.opening, ...lines.boxes]) doc.rect(X(a), Y(b), (c - a) * scale, (d - b) * scale)
    for (const [a, b, c, d] of lines.steps) doc.line(X(a), Y(b), X(c), Y(d))
    doc.setFontSize(5.5).setTextColor(60)
    label('UP', X((lines.opening[0] + lines.opening[2]) / 2), Y((lines.opening[1] + lines.opening[3]) / 2))
  }
  for (const l of design.loads.lifts.filter((l) => l.levels.some((v) => v.level === storey))) {
    const { opening, inside, cars, between, walls } = wellLines(l, gridLines(input.xs), gridLines(input.ys))
    doc.setDrawColor(...colour(`lift ${l.id}`)).setLineWidth(0.15)
    for (const [a, b, c, d] of [opening, inside, ...cars, ...between, ...walls]) doc.rect(X(a), Y(b), (c - a) * scale, (d - b) * scale)
    doc.setFontSize(5.5).setTextColor(60)
    for (const car of cars) label('LIFT', X((car[0] + car[2]) / 2), Y((car[1] + car[3]) / 2))
  }
  for (const t of design.loads.tanks.filter((t) => t.level === storey)) {
    const [a, b, c, d] = t.rect
    doc.setDrawColor(...colour(`tank ${t.id}`)).setLineWidth(0.15).rect(X(a), Y(b), (c - a) * scale, (d - b) * scale)
    if (t.kind === 'plastic') doc.circle(X((a + c) / 2), Y((b + d) / 2), (t.size[0] / 2) * scale)
    doc.setFontSize(5.5).setTextColor(60)
    label(`TANK ${t.litres} L`, X((a + c) / 2), Y((b + d) / 2))
  }
  for (const c of columns.filter((c) => c.storeys.length >= storey)) {
    const [w, h] = [c.b, c.D].map((v) => Math.max((v / 1000) * scale, 1.6))
    const [x, y] = [X(at(input.xs, c.at[0])), Y(at(input.ys, c.at[1]))]
    doc.setFillColor(...colour(`column ${c.id}`)).rect(x - w / 2, y - h / 2, w, h, 'F')
    doc.setFontSize(6.5).setTextColor(...NAVY)
    doc.text(c.id, x + w / 2 + 0.6, y + h / 2 + 2.2)
  }
  doc.setFontSize(6.5).setTextColor(90)
  // Sizes between the lines that carry columns; the narrowest are left out, as their numbers would overlap.
  for (const axis of [0, 1] as const) {
    const gaps = axis ? input.ys : input.xs
    const on = columnLines(design, input, axis)
    on.slice(1).forEach((to, n) => {
      const [a, z] = [at(gaps, on[n]), at(gaps, to)]
      if ((z - a) * scale < 7) return
      if (axis) doc.text(`${num(z - a)} m`, left + 4, Y((a + z) / 2) + 3, { angle: 90 })
      else label(`${num(z - a)} m`, X((a + z) / 2), top + 4)
    })
  }
  // Footings reach past the last grid line.
  const past = storey ? 0 : Math.max(0, ...design.parts.map((p) => (p.rect ? p.rect[3] - deep : 0)))
  return 14 + (deep + past) * scale
}

export async function buildBuildingPdf(design: BuildingDesign, input: BuildingInput, meta: ReportMeta, soil: { soilRef?: string; soilNotes?: string }, cost: Estimate) {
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

  /** A drawing with its top left at (ox, oy), s mm for each of its points. */
  const picture = (p: Picture, ox: number, oy: number, s: number) => {
    const fill: Partial<Record<Ink, Rgb>> = { earth: [240, 233, 222], bed: [226, 224, 218], concrete: [226, 229, 233] }
    const ink: Partial<Record<Ink, Rgb>> = { bar: STATE.fail[1], extra: [31, 111, 208], link: [43, 138, 90] }
    doc.setLineWidth(0.2)
    for (const b of p.boxes) doc.setFillColor(...fill[b.ink]!).setDrawColor(...(b.ink === 'earth' ? fill.earth! : NAVY)).rect(ox + b.x * s, oy + b.y * s, b.w * s, b.h * s, 'FD')
    for (const l of p.lines) {
      doc.setLineWidth(l.ink === 'bar' || l.ink === 'extra' ? 0.4 : 0.15).setDrawColor(...(ink[l.ink] ?? [120, 120, 120] as Rgb))
      doc.line(ox + l.at[0] * s, oy + l.at[1] * s, ox + l.at[2] * s, oy + l.at[3] * s)
    }
    for (const d of p.dots ?? []) doc.setFillColor(...(ink[d.ink] ?? NAVY)).circle(ox + d.x * s, oy + d.y * s, d.r * s, 'F')
    // Text of 9.5 points of the picture, in points of paper.
    const size = Math.min(7, 9.5 * s * 2.83)
    doc.setFont('helvetica', 'normal').setFontSize(size).setTextColor(40)
    for (const t of p.texts) doc.text(pdfText(t.text), ox + t.x * s, oy + t.y * s, { align: t.align })
    for (const m of p.marks ?? []) {
      doc.setLineWidth(0.15).setDrawColor(40).setFillColor(255, 255, 255).circle(ox + m.x * s, oy + m.y * s, 6.5 * s, 'FD')
      doc.setFont('helvetica', 'bold').text(String(m.n), ox + m.x * s, oy + (m.y + 3.2) * s, { align: 'center' })
    }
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

  const status = statusOf(design, { missing: false, wind: !!input.wind })
  heading('1. Still to do before building')
  list([`Status: ${status.name}. ${status.says}`, ...status.reasons.filter((x) => x.to?.[1] !== 'improve').map((x) => x.text)])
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
    ['Soil', `${ground.kind ? SOIL_KINDS[ground.kind] ?? ground.name : 'Kind not given'}. Safe pressure ${num(ground.sbc, 0)} kN/m2, ${{ report: 'from a soil report', own: 'entered without a report', assumed: 'ASSUMED, no value was given', layers: 'ESTIMATED from the soil layers (IS 6403), for a soil engineer to confirm' }[ground.source]}`],
    ['Footing depth', `${num(loads.footDepth)} m, from the ground to the underside of the footings`],
    ...(soil.soilRef ? [['Soil report', soil.soilRef] as [string, string]] : []),
    ...[{ name: input.boreName || 'Borehole 1', layers: input.layers }, ...input.bores].filter((o) => o.layers.length).map((o): [string, string] => [o.name!, o.layers.map(([bottom, kind, n, cu, phi, unit, mv]) => `${LAYER_KINDS[kind]} to ${bottom} m${n !== null ? `, N ${n}` : ''}${cu !== null ? `, cu ${cu} kN/m2` : ''}${phi !== null ? `, friction angle ${phi} degrees` : ''}${unit !== null ? `, ${unit} kN/m3` : ''}${mv ? `, mv ${mv} m2/MN` : ''}`).join('; ')]),
    ...(loads.groundView ? [['The ground', [...loads.groundView.lines, ...loads.groundView.differ, loads.groundView.site.why].filter(Boolean).join(' ')] as [string, string]] : []),
    ...(loads.bearing?.text ? [['Soil strength by the layers', [loads.bearing.text, ...loads.bearing.notes].join(' ').replaceAll('kN/m²', 'kN/m2')] as [string, string]] : []),
    ...(loads.settle ? [['Sinking', [loads.settle.text, ...loads.settle.missing].join(' ')] as [string, string]] : []),
    ...(soil.soilNotes ? [['Soil notes', soil.soilNotes] as [string, string]] : []),
  ])

  space(150) // keeps the heading on the page of its first plan
  heading('3. Plans', 'Beam sizes in mm, width x depth. Parts that need attention are red or amber.')
  for (const storeys of [[0], ...layouts(design)]) {
    const deep = input.ys.reduce((a, b) => a + b, 0)
    const wide = input.xs.reduce((a, b) => a + b, 0)
    const h = Math.min(105, 14 + ((W - 2 * M - 14) / wide) * deep)
    space(h + 8)
    doc.setFont('helvetica', 'bold').setFontSize(9).setTextColor(60).text(storeys[0] ? `Beams over the ${storeyNames(storeys)}${loads.stairs.some((s) => s.levels.some((l) => l.level === storeys[0])) ? ', and the stairs up from it' : ''}` : 'In the ground: footings and the beams between the columns', M, y + 3)
    y += 5 + drawPlan(doc, design, input, storeys[0], M, y + 5, W - 2 * M, h) + 5
  }

  heading('4. Frame analysis', `Vertical load floor by floor (IS 456 Cl. 22.4). Earthquake zone ${input.zone} by the ${sway.exact ? 'response spectrum method (IS 1893 Cl. 7.7), from the ways the building sways and twists by itself' : 'static method (IS 1893 Cl. 7.6)'}, with stiff floors, twisting and cracked sections.`)
  const { x: a, y: b } = sway.directions
  table(['', 'Across the plan', 'Down the plan'], [
    ['Weight that moves (kN)', num(a.weight, 0), num(b.weight, 0)], ['Time of one sway (s)', num(a.period, 2), num(b.period, 2)],
    ['Share of the weight that pushes', `${num(100 * a.share, 1)}%`, `${num(100 * b.share, 1)}%`], ['Push at the base (kN)', num(a.base, 0), num(b.base, 0)],
    ['Weight off the centre of stiffness (m)', num(a.offCentre, 2), num(b.offCentre, 2)], ['Most over least movement of a floor (limit 1.5)', num(a.twist, 2), num(b.twist, 2)],
    ['Largest movement of a storey / its height (limit 0.004)', num(a.drift, 4), num(b.drift, 4)], ['Stability index (over 0.04: columns designed as swaying)', num(a.stability, 3), num(b.stability, 3)],
  ], [1, 2])
  table(['Floor', 'Push across (kN)', 'Shear (kN)', 'Movement (mm)', 'Push down the plan (kN)', 'Shear (kN)', 'Movement (mm)'],
    a.storeys.map((s, k) => [floorName(s.level), num(a.push[k], 0), num(s.shear, 0), num(s.move, 1), num(b.push[k], 0), num(b.storeys[k].shear, 0), num(b.storeys[k].move, 1)]).reverse(), [1, 2, 3, 4, 5, 6])

  if (a.modes && b.modes) {
    const ways = a.modes.map((m, k) => ({ ...m, down: b.modes![k].share })).slice(0, 10)
    table(['Way of shaking', 'What it does', 'Time (s)', 'Weight moving across', 'Weight moving down the plan'],
      ways.map((m, k) => [String(k + 1), shakes(m.share, m.down, m.turns), num(m.period, 2), `${num(100 * m.share, 1)}%`, `${num(100 * m.down, 1)}%`]), [2, 3, 4])
    const how = doc.setFont('helvetica', 'normal').setFontSize(8).setTextColor(90).splitTextToSize(`Put together by the CQC rule with 5% damping (Cl. 7.7.5.3). Multiplied by ${num(a.raised ?? 1, 2)} across and ${num(b.raised ?? 1, 2)} down the plan, so that the push is no less than the static method gives (Cl. 7.7.3). The push also acts 5% of the width off centre.`, W - 2 * M)
    space(4 * how.length + 4)
    doc.text(how, M, y + 1)
    y += 4 * how.length + 3
  }

  if (loads.whole) {
    const LOOK = { ok: 'Met', look: 'LOOK AT IT', bad: 'NOT MET' }
    table(['The building as a whole', 'Result', 'What was found', 'From'], loads.whole.map((x) => [x.name, LOOK[x.state], `${x.text} ${x.do}`.trim(), x.clause]))
  }
  if (loads.settle?.pairs.length)
    table(['Columns beside each other', 'Apart (m)', 'Sink differently by (mm)', 'Allowed (mm)', 'Result'],
      loads.settle.pairs.slice(0, 12).map((x) => [`${x.a} - ${x.b}`, num(x.gap), num(x.mm, 0), num(x.limit, 1), { ok: 'Fine', open: 'Not sure', over: 'TOO UNEVEN' }[x.state]]), [1, 2, 3])

  const { wind } = sway
  const [wx, wy] = [wind.directions.x, wind.directions.y]
  space(30)
  doc.setFont('helvetica', 'bold').setFontSize(9).setTextColor(60).text(`Wind, IS 875 (Part 3): ${wind.basic} m/s${wind.assumed ? ' (assumed)' : ''}, ${SITES[wind.site].toLowerCase()}${wind.coast ? ', near a cyclone coast' : ''}`, M, y + 3)
  y += 6
  table(['', 'Across the plan', 'Down the plan'], [
    ['Design wind speed at the top, k1 k2 k4 (m/s)', num(wx.storeys.at(-1)!.speed, 1), num(wy.storeys.at(-1)!.speed, 1)], ['Design pressure at the top (kN/m2)', num(wx.storeys.at(-1)!.pressure, 2), num(wy.storeys.at(-1)!.pressure, 2)],
    ['Force coefficient Cf', num(wx.cf, 2), num(wy.cf, 2)], ['Push of the wind (kN)', num(wx.total, 0), num(wy.total, 0)], ['It is worse than the earthquake', wx.worse ? 'yes' : 'no', wy.worse ? 'yes' : 'no'],
    ['Movement of the top / height (limit 0.002)', num(wx.sway, 5), num(wy.sway, 5)],
  ], [1, 2])

  const kind = (...k: Part['kind'][]) => parts.filter((p) => k.includes(p.kind))
  const used = (p: Part) => (p.use === null ? '-' : `${num(100 * p.use, 0)}%`)
  const slabs = kind('slab', 'balcony')
  const triangle = (id: string) => { const s = loads.slabs.find((s) => s.id === id); return s ? `sides ${num(s.lx)} and ${num(s.ly)}` : '-' }
  heading('5. Slabs and balconies')
  table(['Slab', 'Spans (m)', 'Thick', 'Bars', 'Used', 'Result'], slabs.map((p) => [p.kind === 'balcony' ? `${loads.balconies.some((x) => x.id === p.id && x.bump) ? 'Floor past' : 'Balcony'} ${p.id.split('/')[0]}, ${floorName(p.storey ?? 1).toLowerCase()} floor` : p.id.replace('/v', ', triangle'),
    p.kind === 'balcony' ? `out ${num(n(p, 'lx'))}` : p.id.endsWith('/v') ? triangle(p.id) : `${num(n(p, 'lx'))} x ${num(n(p, 'ly'))}`, `${num(n(p, 'D'), 0)} mm`, p.bars.map((x) => `${x.label}: ${x.text}`).join('\n'), used(p), STATE[p.state][0]]), [4], slabs)

  const beams = kind('beam')
  heading('6. Beams', 'Largest moments and shear with load factors. Each beam has one size and one set of bars on every floor. Names ending in "extra" rest on other beams and are simple spans.')
  table(['Beam', 'Size', 'Span (m)', 'Mu span / column (kN.m)', 'Vu (kN)', 'Bottom bars', 'Top bars at columns', 'Stirrups', 'Used', 'Result'], beams.map((p) => {
    const framed = p.send.moments === 'frame'
    return [p.id.replace('/s', ' extra').replace('/d', ' slanted'), p.size.replace(' mm', ''), num(n(p, 'span')), framed ? `${num(n(p, 'frSag'), 0)} / ${num(n(p, 'frHog'), 0)}` : '-', framed ? num(n(p, 'frV'), 0) : '-',
      barsOf(p, 'Bottom bars'), barsOf(p, 'Top bars at the columns'), [barsOf(p, 'Stirrups'), barsOf(p, SIDE).replace(/^(\d.*)$/, '$1 on each side')].filter((x) => /\d/.test(x)).join('\n'), used(p), STATE[p.state][0]]
  }), [2, 3, 4, 8], beams)

  const columns = kind('column')
  heading('7. Columns', 'Loads before load factors, at the storey that decides the bars. EQ: earthquake moment at an end, across and down the plan.')
  table(['Column', 'Size (mm)', 'Storey', 'Dead / live (kN)', 'EQ (kN.m)', 'Bars', 'Ties', 'Used', 'Result'], columns.map((p) => [p.id, p.size.replace(' mm', ''), floorName(n(p, 'storey')),
    `${num(n(p, 'pDead'), 0)} / ${num(n(p, 'pLive'), 0)}`, `${num(n(p, 'eqMx'), 0)}, ${num(n(p, 'eqMy'), 0)}`, barsOf(p, 'Bars'), barsOf(p, 'Ties'), used(p), STATE[p.state][0]]), [3, 7], columns)

  if (loads.joints?.length) {
    const counted = loads.joints.filter((x) => x.level !== null), full = loads.joints.filter((x) => x.crowded.length)
    if (counted.length) table(['Joint at column', 'Worst at', 'Push in an earthquake (kN)', 'Holds (kN)', 'Used'], counted.map((x) => [x.id, x.level ? `top of ${floorName(x.level).toLowerCase()} floor` : 'ground level', num(x.need, 0), num(x.can, 0), `${num(100 * x.use, 0)}%${x.use > 1.0005 ? ' TOO WEAK' : ''}`]), [2, 3, 4])
    if (full.length) table(['Crowded bars at column', 'What has no room', 'What helps'], full.map((x) => [x.id, x.crowded.join(' '), x.roomy ? `${x.roomy.join(' x ')} mm` : 'A wider column or a deeper beam']))
  }

  const footings = kind('footing')
  heading('8. Footings', `Heights are from the ground, which is 0. The underside is at ${level(-1000 * loads.footDepth)}, on 100 mm of plain levelling concrete. A footing under two names, such as A1-C1, is shared by all columns between them on that line.${footings.some((p) => p.shape) ? ' Here one slab, a raft, lies under the whole building. It is worked out as a stiff slab, strip by strip (IS 2950), and an engineer should confirm it with a plate analysis.' : ''}${loads.piles ? ` Every column stands on bored piles, ${loads.piles.dia} mm wide and ${loads.piles.length} m long below their cap, ${loads.piles.count} in all. One may carry ${loads.piles.safe} kN, ${loads.piles.given ? 'from the soil report' : 'worked out from the soil near the surface (IS 2911-1-2 Annex B, divided by 2.5)'}. Bore the soil to well below the piles and test-load one before building. Settlement is not worked out.` : ''}${footings.some((p) => p.line === 'strap') ? ' Footings at the plot line are held level by a strap beam, listed with the beams in the ground.' : ''}`)
  table(['Under', 'Size', 'Top at', 'Dead / live (kN)', 'Bars', loads.piles ? 'Pile load used' : 'Soil used', 'Result'], footings.map((p) => [p.shape ? 'All columns' : p.id.split('/')[0], barsOf(p, 'Size'), p.levels ? level(1000 * p.levels.top) : '-', `${num(n(p, 'pDead'), 0)} / ${num(n(p, 'pLive'), 0)}`,
    p.bars.filter((x) => x.label !== 'Size').map((x) => `${x.label}: ${x.text}`).join('\n'), used(p), STATE[p.state][0]]), [3, 5], footings)
  if (loads.stand?.rows.length)
    table(['Footing', 'Sideways push (kN)', 'Soil holds (kN)', 'Safe against sliding', 'Safe against tipping', 'Result'], loads.stand.rows.map((x) => [x.id.split('/')[0], num(x.push, 0), num(x.holds, 0), `${timesSafe(x.safe)}, asked ${x.need}${x.with ? `; ${timesSafe(x.together!)} with neighbours` : ''}`, x.tip === null ? 'over 3' : `${timesSafe(x.tip)}, asked ${x.tipNeed}`, x.state === 'ok' ? 'Stays' : 'CAN MOVE']), [1, 2])
  if (loads.stand?.rows.length) table(['Sliding and tipping'], [[`IS 1904 Cl. 17: at least 1.5 times safe with an earthquake or wind, 1.75 (sliding) and 2 (tipping) without. Friction on the soil ${loads.stand.friction}, assumed: a soil engineer must confirm it. The earth beside the footings is not counted.`]])
  const typical = footings.filter((p) => p.thick).sort((p, q) => q.thick! - p.thick!)[0]
  const cut = typical && cutOf(typical, loads, input.xs, input.ys)
  if (cut) {
    const p = draw(cut, { top: cut.columns.length > 1 })
    const s = 0.36 // mm for each point of the picture
    space(p.h * s + 12)
    doc.setFont('helvetica', 'bold').setFontSize(9).setTextColor(60).text(pdfText(`${typical.shape ? 'Cut through the raft' : `Cut through the thickest footing, under ${typical.id.split('/')[0]}`}${typical.piles ? ', with its piles' : ''}${p.stretched ? '. Heights are drawn larger than widths' : ''}`), M, y + 3)
    picture(p, M, y + 5, s)
    y += p.h * s + 9
  }

  let next = 9
  // Beams and columns that are built alike share one drawing. Two side by side.
  const drawn = typesOf(design.parts).filter((t) => /^(BM|CL|GB)/.test(t.mark)).flatMap((t) => { const d = drawingOf(t.parts[0], loads); return d ? [{ d, of: t.parts.map((p) => p.id.replace(/\/.*/, '')) }] : [] })
  if (drawn.length) {
    heading(`${next++}. Drawings of the bars`, 'Beams and columns with the same size and bars share a drawing, made for the first one named. The spans of the others can differ. Red: main bars. Blue: extra top bars at the columns, and laps. Green: stirrups and ties.')
    const wide = (W - 2 * M - 8) / 2, s = wide / 360
    for (let k = 0; k < drawn.length; k += 2) {
      const pair = drawn.slice(k, k + 2).map((x) => {
        doc.setFont('helvetica', 'normal').setFontSize(7)
        const names = doc.splitTextToSize(pdfText(`${x.d.name.split(' ')[0]} ${x.of.join(', ')}`), wide) as string[]
        const list = x.d.list.flatMap((t, n) => doc.splitTextToSize(pdfText(`${n + 1}  ${t}`), wide) as string[])
        return { ...x, names, list, high: names.length * 3.2 + x.d.picture.h * s + list.length * 3.2 + 8 }
      })
      space(Math.max(...pair.map((x) => x.high)))
      pair.forEach((x, n) => {
        const ox = M + n * (wide + 8)
        doc.setFont('helvetica', 'bold').setFontSize(7).setTextColor(40).text(x.names, ox, y + 3)
        picture(x.d.picture, ox, y + 3 + x.names.length * 3.2, s)
        doc.setFont('helvetica', 'normal').setFontSize(7).setTextColor(40).text(x.list, ox, y + 6 + x.names.length * 3.2 + x.d.picture.h * s)
      })
      y += Math.max(...pair.map((x) => x.high))
    }
    y += 4
  }

  const buried = kind('tie')
  if (buried.length) {
    heading(`${next++}. Beams in the ground`, 'Plinth beams have their top at ground level and carry the ground floor walls. Foundation tie beams lie just above the footings and hold them together in an earthquake. A strap beam holds a footing level at the plot line and must not rest on the ground. Forces are with load factors.')
    table(['Beam', 'Kind', 'Size', 'Mu span / column (kN.m)', 'Vu (kN)', 'Pull or push (kN)', 'Bars, top and bottom', 'Stirrups', 'Used', 'Result'], buried.map((p) => [p.id.replace(/\/[te]$/, ''), p.title ?? '', p.size.replace(' mm', ''),
      `${num(p.forces?.sag ?? 0, 0)} / ${num(p.forces?.hog ?? 0, 0)}`, num(p.forces?.shear ?? 0, 0), num(p.forces?.axial ?? 0, 0), barsOf(p, 'Bottom bars'), barsOf(p, 'Stirrups'), used(p), STATE[p.state][0]]), [3, 4, 5, 8], buried)
  }
  const stairs = kind('stair')
  if (stairs.length) {
    heading(`${next++}. Stairs`, 'Each flight spans with its landing from the beam at the floor to the beam under the half-way landing. The loads on those beams and columns are included in their design. How a stair braces the frame in an earthquake is not worked out.')
    table(['Stair', 'Design', 'Used', 'Result'], stairs.map((p) => [`${p.title}\n${p.id.replace('/u', '')}`, p.bars.map((x) => `${x.label}: ${x.text}`).join('\n'), used(p), STATE[p.state][0]]), [2], stairs)
    const st = loads.stairs[0], g = st.levels[0].geometry
    const s = Math.min(80 / g.run, 55 / g.height)
    space(g.height * s + 22)
    doc.setFont('helvetica', 'bold').setFontSize(9).setTextColor(60).text(`Stair ${st.id.replace('/u', '')} from the side, ${num(g.height)} m high`, M, y + 3)
    const [ox, oy] = [M + 10, y + 8 + g.height * s]
    doc.setLineWidth(0.15).setDrawColor(120).line(ox - 5, oy, ox + g.run * s + 5, oy).line(ox - 5, oy - g.height * s, ox + g.run * s + 5, oy - g.height * s)
    for (const p of pieces(g, st.waist, st.side)) {
      const [first, ...rest] = p.outline.map(([u, z]) => [ox + u * s, oy - z * s])
      doc.setFillColor(203, 208, 215).setDrawColor(...NAVY).lines(rest.map(([a, b], k) => [a - (k ? rest[k - 1] : first)[0], b - (k ? rest[k - 1] : first)[1]]), first[0], first[1], [1, 1], 'FD', true)
    }
    y = oy + 12
  }

  const lifts = kind('lift')
  if (lifts.length) {
    heading(`${next++}. Lifts`, 'Brick walls of the well stand on the beams of each floor, and the lift hangs from the top. Sizes are the outline dimensions of IS 14665 and weights are usual ones: check them against the lift maker\'s drawing before building.')
    table(['Lift', 'Design', 'Used', 'Result'], lifts.map((p) => [p.id.replace('/e', ''), [...p.bars.map((x) => `${x.label}: ${x.text}`), ...(p.state === 'ok' ? [] : [p.reason])].join('\n'), used(p), STATE[p.state][0]]), [2], lifts)
    const p = liftPicture(loads.lifts[0], lifts[0], loads.tall)
    const s = Math.min(0.3, 110 / p.h)
    space(p.h * s + 14)
    doc.setFont('helvetica', 'bold').setFontSize(9).setTextColor(60).text(`Lift ${lifts[0].id.replace('/e', '')} from the side`, M, y + 3)
    picture(p, M, y + 5, s)
    y += p.h * s + 12
  }

  const cores = kind('core')
  if (cores.length) {
    heading(`${next++}. Concrete lift walls`, 'Three walls round the lift, on the raft, that share the earthquake and the wind with the frames (IS 13920 Cl. 10). They are designed once held firmly at the foot and once rocking on the soil. An engineer must check the beams that meet them, and confirm the clauses against the printed code.')
    table(['Lift', 'Design', 'Used', 'Result'], cores.map((p) => [p.id.replace('/w', ''), [...p.bars.map((x) => `${x.label}: ${x.text}`), ...(p.state === 'ok' ? [] : [p.reason])].join('\n'), used(p), STATE[p.state][0]]), [2], cores)
    const p = wallPicture(loads.lifts.find((l) => l.id.replace(/e$/, 'w') === cores[0].id)!, cores[0])
    space(p.h * 0.3 + 14)
    doc.setFont('helvetica', 'bold').setFontSize(9).setTextColor(60).text(`Lift walls ${cores[0].id.replace('/w', '')}, cut level`, M, y + 3)
    picture(p, M, y + 5, 0.3)
    y += p.h * 0.3 + 12
  }

  const tanks = kind('tank')
  if (tanks.length) {
    heading(`${next++}. Water tanks on the roof`, 'Each stands on two beams of the room, not on the roof slab. Its water counts as live load, and all of it moves with the building in an earthquake. Concrete tanks to IS 3370 (Part 2):2009.')
    table(['Tank', 'Design', 'Used', 'Result'], tanks.map((p) => [p.id.replace('/w', ''), [...p.bars.map((x) => `${x.label}: ${x.text}`), ...(p.state === 'ok' ? [] : [p.reason])].join('\n'), used(p), STATE[p.state][0]]), [2], tanks)
  }

  const rupees = (v: number) => Math.round(v).toLocaleString('en-IN')
  heading(`${next++}. Quantities`)
  const q = amounts(loads.quantities!)
  table(['Part', 'Concrete (m3)', 'Shuttering (m2)', 'Steel (kg)'], [...q.kinds.filter((k) => k.concrete > 0).map((k) => [KIND_NAMES[k.kind], num(k.concrete, 1), num(k.form, 0), num(k.steel, 0)]), ['Total', num(q.concrete, 1), num(q.form, 0), num(q.steel, 0)]], [1, 2, 3])
  table(['Steel by bar size', ...q.byDia.map((d) => `${d.dia} mm`)], [['kg', ...q.byDia.map((d) => num(d.kg, 0))]], q.byDia.map((_, k) => k + 1))
  heading(`${next++}. Construction cost, ${cost.place}`, `Likely between Rs ${rupees(cost.low)} and Rs ${rupees(cost.high)}. Prices are not live: each has its date below.`)
  table(['Work', 'Measured', 'Rate (Rs)', 'Cost (Rs)'], [...cost.items.map((i) => [i.name, `${num(i.amount, i.digits)} ${i.unit}`, num(i.rate, i.rate < 100 ? 1 : 0), rupees(i.cost)]),
    ['Delivery', '', '', cost.delivery === null ? 'not known' : rupees(cost.delivery)], [`Contractor's overheads and profit, ${cost.percent.overhead}%`, '', '', rupees(cost.overhead)],
    [`GST on the contractor's bill, ${cost.percent.tax}%`, '', '', rupees(cost.tax)], [`Kept aside for surprises, ${cost.percent.contingency}%`, '', '', rupees(cost.contingency)], ['Total', '', '', rupees(cost.total)]], [1, 2, 3])
  table(['Price of', 'For each', 'Rs', 'Range (Rs)', 'Kind', 'Source and date'], cost.shopping.map(({ key, price: p }) => [nameOf(key), unitOf(key), num(p.range[0], 0), p.ranged ? `${num(p.range[1], 0)} to ${num(p.range[2], 0)}` : '-', STATUS[p.status], `${p.source}, ${p.date}`]), [2])
  table(['What this cost rests on'], [...cost.guesses, ...cost.notes].map((x) => [x]))

  if (bad.length) {
    heading(`${next++}. What needs attention`)
    table(['Part', 'Why'], bad.map((p) => [`${p.kind} ${p.id.split('/')[0]}`, p.fails.length ? p.fails.map((f) => `${f.name}: needs ${num(f.required)}, has ${num(f.provided)} ${f.unit}`).join('\n') : p.reason]))
  }
  heading(`${next}. What this is based on`)
  list(loads.assumptions)
  if (loads.basis) {
    doc.addPage()
    y = M
    const { rows, codes } = loads.basis, clean = (t: string) => t.replaceAll('m²', 'm2').replaceAll('m³', 'm3')
    heading(`${next + 1}. Every value and where it came from`, `${rows.filter((x) => x.ask).length} of these ${rows.length} values must be confirmed before building. "Your input" includes choices left as the app offered them.`)
    for (const group of new Set(rows.map((x) => x.group)))
      table([group, 'Value', 'From', 'Note', 'To confirm by'], rows.filter((x) => x.group === group).map((x) => [x.what, clean(x.value), SOURCES[x.from], clean(x.note), x.ask ?? '-']))
    heading(`${next + 2}. Standards used`, 'Selected rules of these standards are used, not all of them.')
    table(['For', 'Standard', 'Edition', 'Status', 'Used here', 'Not covered'], codes.map((x) => [x.what, x.code, x.edition, CODE_STATUS[x.status], x.note, x.left]))
  }
  if (loads.warnings.length) { heading('Look out for'); list(loads.warnings) }
  footer(doc)
  return { filename: `${memberName(meta)}-building-report.pdf`, bytes: new Uint8Array(doc.output('arraybuffer')) as Uint8Array<ArrayBuffer> }
}
