// The soil and foundation report: what was found in the ground, how strong it is,
// which foundations were compared and why one comes first, how to dig, and what a
// soil engineer still has to confirm. Every value says where it came from.

import type { AdviceRow, BuildingDesign, BuildingInput, ReportMeta } from './api'
import { LIBS, footer, g, lastY, loadScript, memberName, num, pdfText, today } from './browserExports'
import type { AnyLib } from './browserExports'
import { drawPlan } from './buildingReport'
import { NAMES, bestOf, verdict } from './foundationRow'
import type { Compared } from './foundationRow'
import { LAYER_KINDS, PLACES, boreName, boresOf, layersOf, sourceOf } from './layers'
import { USES } from './names'
import { pressures } from './pressures'
import type { Form } from './shared'

type Rgb = [number, number, number]
const NAVY: Rgb = [30, 58, 95], LINE: Rgb = [191, 199, 209], M = 15
const INK: Record<AdviceRow['state'], Rgb> = { ok: [22, 115, 58], look: [150, 95, 0], open: [150, 95, 0], bad: [180, 35, 24] }
const FOUND = { ok: 'Fine', look: 'Look at it', bad: 'A problem', open: 'Not sure yet' }
const HOW = { report: 'Measured', worked: 'Worked out', assumed: 'Assumed', missing: 'Not given' }
const WHOSE = { report: 'from the soil report', own: 'typed by the user, not from a soil report', assumed: 'assumed by the app', layers: 'worked out from the layers' }
const SOIL: Record<string, Rgb> = {
  fill: [168, 162, 158], softClay: [196, 164, 132], clay: [176, 137, 104], stiffClay: [141, 103, 72], blackCotton: [87, 83, 78], silt: [214, 199, 161], looseSand: [236, 217, 160], sand: [224, 191, 107], gravel: [201, 162, 39], rock: [120, 130, 143],
}
export const SECTIONS = ['Project and building', 'Structure and floors', 'What is known about the ground', 'Boreholes', 'Soil layers', 'Ground water', 'Tests in the field and the laboratory', 'Soil values used', 'Safe pressure of the soil', 'Sinking', 'Foundations compared', 'Foundation to go on with', 'Depth and pressure to design with', 'Digging and building', 'Limits, and what is still to be found out']

export async function buildGroundPdf(design: BuildingDesign, input: BuildingInput, form: Form, meta: ReportMeta, compared: Compared) {
  await loadScript(LIBS.jspdf)
  await loadScript(LIBS.autotable)
  const { jsPDF } = g.jspdf
  const autoTable = g.autoTable as (doc: AnyLib, opts: AnyLib) => void
  const doc = new jsPDF({ unit: 'mm', format: 'a4' })
  const W = doc.internal.pageSize.getWidth(), H = doc.internal.pageSize.getHeight()
  const { loads } = design, { ground, settle, bearing, groundView: view, advice, piles, total } = loads
  const used = form.layersOk === 'yes', bores = used ? boresOf(form).filter((o) => o.layers) : []
  const text = (s: string) => pdfText(s.replace(/₹/g, 'Rs ').replace(/°/g, ' deg'))
  let y = M, n = 0

  const space = (need: number) => { if (y + need > H - 16) { doc.addPage(); y = M } }
  const heading = () => {
    space(28)
    doc.setFont('helvetica', 'bold').setFontSize(12).setTextColor(...NAVY).text(`${n + 1}. ${SECTIONS[n]}`, M, y + 4)
    n += 1
    y += 8
  }
  const say = (s: string) => {
    if (!s) return
    doc.setFont('helvetica', 'normal').setFontSize(9)
    const lines = doc.splitTextToSize(text(s), W - 2 * M)
    space(4 * lines.length + 2)
    doc.setTextColor(50).text(lines, M, y + 2)
    y += 4 * lines.length + 2
  }
  const table = (head: string[], body: string[][], right: number[] = [], tone?: (AdviceRow['state'] | undefined)[], toned = 1) => {
    if (!body.length) return
    const plain = head.every((h) => !h)
    autoTable(doc, {
      startY: y, ...(plain ? {} : { head: [head.map(text)] }), body: body.map((r) => r.map(text)), theme: 'grid', rowPageBreak: 'avoid',
      styles: { fontSize: 8, cellPadding: 1.3, lineColor: LINE, valign: 'top', textColor: 40 }, headStyles: { fillColor: NAVY, textColor: 255 },
      columnStyles: plain ? { 0: { fontStyle: 'bold', cellWidth: 52 } } : Object.fromEntries(right.map((k) => [k, { halign: 'right' }])),
      didParseCell: (c: AnyLib) => { const t = tone?.[c.row.index]; if (t && c.section === 'body' && c.column.index === toned) Object.assign(c.cell.styles, { textColor: INK[t], fontStyle: 'bold' }) },
      margin: { left: M, right: M, bottom: 16 },
    })
    y = lastY(doc) + 5
  }
  const list = (items: string[]) => {
    if (!items.length) return
    autoTable(doc, { startY: y, body: items.map((x) => [`-  ${text(x)}`]), theme: 'plain', styles: { fontSize: 9, cellPadding: 0.8, textColor: 50 }, margin: { left: M, right: M, bottom: 16 } })
    y = lastY(doc) + 4
  }
  const found = (rows: AdviceRow[]) => table(['Looked at', 'Result', 'What was found', 'Rule'], rows.map((x) => [x.what, FOUND[x.state], x.text, x.clause]), [], rows.map((x) => x.state))

  doc.setFont('helvetica', 'bold').setFontSize(17).setTextColor(...NAVY).text('Soil and foundation report', M, y + 5)
  doc.setFont('helvetica', 'normal').setFontSize(9).setTextColor(90).text('Geotechnical assessment and foundation recommendation. Made with RC Design Suite.', M, y + 11)
  y += 16
  const warn = doc.setFont('helvetica', 'normal').setFontSize(9).splitTextToSize(text(`A preliminary estimate by software. It does not replace a soil investigation or the report of a geotechnical engineer. ${bores.length ? 'The soil values were typed or copied from a soil report and checked by the user, not by the app.' : 'No soil layers were given, so much of it rests on assumptions.'}`), W - 2 * M - 6)
  doc.setFillColor(253, 244, 227).setDrawColor(...INK.look).rect(M, y, W - 2 * M, 4 * warn.length + 4, 'FD')
  doc.setTextColor(90, 60, 0).text(warn, M + 3, y + 5)
  y += 4 * warn.length + 10

  heading()
  table(['', ''], [
    ['Project', meta.project || '-'], ['Building', meta.member || '-'], ['Prepared by', meta.preparedBy || '-'], ['Date', today()],
    ['Used as', USES[input.use] ?? input.use], ['Built-up area', `${num(total.area, 0)} m²`],
  ])

  heading()
  table(['', ''], [
    ['Structure', `Reinforced concrete frame${loads.lifts.some((l) => l.core) ? ' with concrete lift walls' : ''}`],
    ['Floors', `${loads.tall.length}, together ${num(loads.tall.reduce((a, b) => a + b, 0), 1)} m high`],
    ['Columns', `${loads.columns.length}`],
    ['Weight on the ground', `${num(total.dead, 0)} kN always there, ${num(total.live, 0)} kN from use, without safety factors`],
    ['Earthquake zone', `${input.zone}, soil type ${ground.soil}`],
  ])
  space(110)
  y += Math.min(drawPlan(doc, design, input, 1, M, y, W - 2 * M, 95), 108) + 5

  heading()
  say(`${bores.length ? `${bores.length} borehole${bores.length > 1 ? 's' : ''}, given by the user.` : 'No boreholes were given.'} ${form.soilRef ? `Soil report: ${form.soilRef}.` : 'No reference of a soil report was given.'} ${form.soilNotes || ''}`)
  if (form.layers && !used) say('Soil layers were typed but not confirmed by the user, so they are not used here.')
  list(view?.lines ?? [])

  heading()
  if (bores.length) table(['Borehole', 'Where on the plan', 'Date', 'Depth', 'Read from'], bores.map((o, k) => [boreName(o, k), PLACES[o.place] ?? 'Not given', o.date || 'Not given', `${layersOf(o.layers).at(-1)!.bottom} m`, o.file || 'Typed by the user']), [3])
  else say('None.')

  heading()
  if (!bores.length) say(`Not known. The soil at the surface was given as: ${ground.name}.`)
  else {
    // The boreholes side by side, up to four on a line, all to one scale.
    const deep = Math.max(...bores.map((o) => Number(layersOf(o.layers).at(-1)!.bottom))), tall = 62, wide = (W - 2 * M) / 4
    const foot = loads.footDepth
    for (let from = 0; from < bores.length; from += 4) {
      space(tall + 14)
      bores.slice(from, from + 4).forEach((o, i) => {
        const x = M + i * wide + 9, at = (m: number) => y + 6 + (m / deep) * tall
        doc.setFont('helvetica', 'bold').setFontSize(8).setTextColor(...NAVY).text(text(boreName(o, from + i)).slice(0, 24), x, y + 3)
        let top = 0, last = -9
        doc.setFont('helvetica', 'normal').setFontSize(6.5)
        for (const l of layersOf(o.layers)) {
          const end = Number(l.bottom)
          doc.setLineWidth(0.15).setDrawColor(...NAVY).setFillColor(...(SOIL[l.kind] ?? LINE)).rect(x, at(top), 9, at(end) - at(top), 'FD')
          doc.setTextColor(40).text(`${num(end, 1)}`, x - 1, at(end) + 1, { align: 'right' })
          last = Math.max((at(top) + at(end)) / 2 + 1, last + 2.8)
          doc.text(text(`${LAYER_KINDS[l.kind]}${l.n ? `, N ${l.n}` : ''}`), x + 10.5, last)
          top = end
        }
        doc.setDrawColor(...INK.bad).setLineWidth(0.4).line(x - 1.5, at(foot), x + 10, at(foot))
        if (o.water && Number(o.water) < deep) doc.setDrawColor(31, 111, 208).line(x - 1.5, at(Number(o.water)), x + 10, at(Number(o.water)))
      })
      y += tall + 11
    }
    say(`Depths in m. Red line: underside of the ${piles ? 'pile caps' : 'foundation'}, ${num(foot)} m down. Blue line: ground water.`)
    list(view?.differ ?? [])
  }

  heading()
  const wet = bores.filter((o) => o.water), level = wet.length ? Math.min(...wet.map((o) => Number(o.water))) : form.water ? Number(form.water) : null
  say(level === null ? 'The depth of the ground water was not given.' : `${wet.length > 1 ? `Found in ${wet.length} boreholes, the highest` : 'Found'} at ${num(level)} m below the ground. The highest level is used everywhere.`)
  say('Water can stand higher in the rains than on the day of the boring.')

  heading()
  const trace = advice?.trace ?? []
  const spots = (rows: typeof trace, from: boolean) => rows.map((x) => {
    const k = bores.findIndex((o, i) => boreName(o, i) === x.bore)
    return [x.bore, `${x.layer}. ${LAYER_KINDS[x.kind]}, ${num(x.top, 1)} to ${num(x.bottom, 1)} m`, x.what, x.value || HOW[x.how], from ? x.note : `${HOW[x.how]}${x.note ? `. ${x.note}` : ''}`, from ? (k < 0 ? '' : sourceOf(bores[k], x.layer, x.what).replace('by you', 'by the user')) : x.use]
  })
  const tested = trace.filter((x) => x.how === 'report')
  if (tested.length) table(['Borehole', 'Layer', 'Test value', 'Result', 'Test', 'Where it was read'], spots(tested, true))
  else say('No test results were given.')

  heading()
  if (trace.length) {
    say('Measured values come from the soil report. Everything else was worked out or assumed by the app, or is missing.')
    table(['Borehole', 'Layer', 'Value', '', 'Where from', 'Used for'], spots(trace, false), [], trace.map((x) => (x.how === 'missing' || x.how === 'assumed' ? 'look' : undefined)), 4)
  } else say(`Only the safe pressure of the soil, ${num(ground.sbc, 0)} kN/m², ${WHOSE[ground.source]}. ${ground.why}`)

  heading()
  const four = pressures(loads)
  if (four) {
    say(`${four.footing ? `For footing ${four.footing}, the one that uses most of what the soil allows. ` : ''}Net is over the weight of the earth dug out; whole adds that earth. In kN/m².`)
    table(['Pressure', 'Net', 'Whole', 'Where from'], four.rows.map((x) => [`${x.name}${x.used ? ' (in use)' : ''}`, x.net === null ? '-' : num(x.net, 0), x.whole === null ? '-' : num(x.whole, 0), `${x.from}${x.note ? `. ${x.note}` : ''}`]), [1, 2])
    say(four.note)
  } else say(`${num(ground.sbc, 0)} kN/m², ${WHOSE[ground.source]}. ${ground.why}`)
  if (bearing?.rows.length) {
    table(['Footing', 'Size (m)', 'Gives way at, net', 'Strength, net', 'Sinking, net', 'Allowed, whole', 'Presses', 'Decided by'], bearing.rows.slice(0, 30).map((x) => [x.id.split('/')[0], `${num(x.size[0])} x ${num(x.size[1])}`, `${x.atFailure}`, `${x.strength}`, `${x.sinking ?? 'not known'}`, `${x.safe}`, `${x.press}${x.over ? ' (too much)' : ''}`, `${x.by === 'strength' ? 'Strength' : 'Sinking'}, ${x.bore}, layer ${x.layer}`]), [2, 3, 4, 5, 6])
    if (bearing.rows.length > 30) say(`${bearing.rows.length - 30} more footings are not listed.`)
    list(bearing.notes)
  }

  heading()
  if (settle) {
    say(`${settle.text} ${settle.missing.join(' ')}`)
    if (settle.pairs.length) table(['Columns', 'Apart', 'Difference', 'Allowed', 'Slope', 'Result'], settle.pairs.slice(0, 15).map((x) => [`${x.a} - ${x.b}`, `${num(x.gap)} m`, `${x.mm} mm`, `${num(x.limit, 1)} mm`, x.part ? `1 in ${x.part}` : 'level', { ok: 'Fine', open: 'Not sure', over: 'Too uneven' }[x.state]]), [1, 2, 3, 4], settle.pairs.slice(0, 15).map((x) => (x.state === 'over' ? 'bad' : x.state)), 5)
    const later = Math.max(0, ...settle.feet.map((f) => f.later))
    if (later > 0) say(`Up to ${num(later, 0)} mm of it comes slowly, in the years after building.`)
  } else say('Not worked out.')

  heading()
  const best = bestOf(compared.rows)
  table(['Kind', 'How many', 'Size', 'Concrete, steel', 'Sinks', 'Building costs', 'Verdict'], compared.rows.map((r) => [NAMES[r.kind], r.units, r.size, `${num(r.concrete, 0)} m³, ${num(r.steel, 0)} kg`, r.sinks, `₹${Math.round(r.cost).toLocaleString('en-IN')}`, verdict(r, best)]))
  list(compared.left)
  say('Each kind was designed with the whole building. The costs are for the whole structure at the prices in the app.')
  if (advice) { say('What decides it here:'); found(advice.factors) }

  heading()
  const feet = design.parts.filter((p) => p.kind === 'footing'), failing = feet.filter((p) => p.state !== 'ok').length
  const inUse = piles ? 'Piles' : feet.some((p) => p.shape) ? 'A raft, one slab under everything' : feet.some((p) => (p.columns?.length ?? 0) > 1) ? 'Footings, some of them shared' : 'One footing under each column'
  say(best ? `To look at first: ${NAMES[best.kind]}. ${verdict(best, best)}` : 'None of the kinds that were compared passes. The building, the soil values or the ground itself must change before a foundation can be recommended.')
  const kindNow = piles ? 'pile' : feet.some((p) => p.shape) ? 'raft' : feet.some((p) => (p.columns?.length ?? 0) > 1) ? 'shared' : 'single'
  const kindBest = best && (['single', 'raft', 'pile'].includes(best.kind) ? best.kind : 'shared')
  say(`The design in this file now has: ${inUse}. ${failing ? `${failing} of its ${feet.length} parts do not pass yet.` : settle?.state === 'over' ? 'It is strong enough, but it sinks too much or too unevenly.' : 'It passes its own checks.'}${kindBest && kindBest !== kindNow ? ' It is not the one to look at first: change the foundation in the app and make this report again.' : ''}`)
  if (best && best.settle !== 'ok') say('This stays open until the sinking is worked out from full soil layers.')

  heading()
  table(['', ''], [
    [piles ? 'Underside of the pile caps' : 'Underside of the foundation', `${num(loads.footDepth)} m below the ground`],
    ...(piles ? [['Piles', `${piles.count}, ${piles.dia} mm wide, ${num(piles.length, 1)} m long, toe at ${num(loads.footDepth + piles.length, 1)} m`], ['Safe load of one pile', `${num(piles.safe, 0)} kN, ${piles.given ? 'from the soil report' : piles.bored ? 'worked out from the layers' : 'only estimated'}. Test-load one first.`]] : []),
    ['Pressure to design with', `${num(ground.sbc, 0)} kN/m² whole, ${WHOSE[ground.source]}${ground.typed ? ` (${num(ground.typed, 0)} net)` : ''}`],
  ])

  heading()
  if (advice) found(advice.digging)
  list(['The one in charge on site looks at the sides of the pit every day, and after rain.', 'When the pit is dug, compare the soil at its bottom with this report before any concrete is poured. If it is softer or wetter, stop and ask the soil engineer.', 'Pour the thin bed of concrete the same day, so that rain and feet do not soften the soil.'])

  heading()
  const asks = (loads.basis?.rows ?? [])
    .filter((x) => !(bores.length && x.what === 'Kind of soil') && x.ask && /soil|ground|geotech/i.test(`${x.group} ${x.what} ${x.ask}`))
  table(['Assumption', 'Value', 'Who must confirm it'], asks.map((x) => [x.what, `${x.value}${x.note ? `. ${x.note}` : ''}`, x.ask!]))
  const missing = trace.filter((x) => x.how === 'missing' && x.use !== 'nothing here')
  list([
    ...missing.map((x) => `${x.bore}, layer ${x.layer}: ${x.what.toLowerCase()} is missing, so ${x.use}.`).slice(0, 12),
    ...(advice?.factors ?? []).filter((x) => x.state === 'open').map((x) => `${x.what}: ${x.text}`),
    'Between the boreholes the soil can be different. The app does not guess it.',
    'Buildings next door and their footings are not looked at.',
    'Aggressive soil or water that attacks concrete, and swelling soil, need laboratory tests that are not part of this report.',
  ])
  space(12)
  doc.setFont('helvetica', 'normal').setFontSize(9).setTextColor(40).text('Checked by a geotechnical engineer (name, signature, date): ______________________________', M, y + 8)
  footer(doc, 'Preliminary estimate by software. It must be checked and signed by a qualified geotechnical engineer.')
  return { filename: `${memberName(meta).replace(/[^\w-]+/g, '-')}-soil-report.pdf`, bytes: new Uint8Array(doc.output('arraybuffer')) }
}
