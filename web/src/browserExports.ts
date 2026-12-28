// PDF report and Excel bar bending schedule, built in the page for the
// in-browser build (where the server's reportlab and openpyxl are not
// available). They are made from the same design response the page shows:
// the engine's checks, calculation steps, drawing and BBS.
//
// The libraries load on first use from jsDelivr, pinned to exact versions.

import type { BeamResponse, ColumnResponse, DesignResponse, FootingResponse, Member, ReportMeta, SlabResponse, Status, WallResponse } from './api'
import { title } from './saved'

export const LIBS = {
  jspdf: 'https://cdn.jsdelivr.net/npm/jspdf@3.0.4/dist/jspdf.umd.min.js',
  autotable: 'https://cdn.jsdelivr.net/npm/jspdf-autotable@5.0.9/dist/jspdf.plugin.autotable.min.js',
  xlsx: 'https://cdn.jsdelivr.net/npm/xlsx@0.18.5/dist/xlsx.full.min.js',
}

/* eslint-disable @typescript-eslint/no-explicit-any -- the UMD libraries ship no types here */
export type AnyLib = any

const loaded = new Map<string, Promise<void>>()

export function loadScript(src: string): Promise<void> {
  let p = loaded.get(src)
  if (!p) {
    p = new Promise<void>((resolve, reject) => {
      const s = document.createElement('script')
      s.src = src
      s.async = true
      s.onload = () => resolve()
      s.onerror = () => {
        loaded.delete(src)
        reject(new Error('Could not load the file library. Check your connection and try again.'))
      }
      document.head.appendChild(s)
    })
    loaded.set(src, p)
  }
  return p
}

export const g = globalThis as AnyLib

export const lastY = (doc: AnyLib): number => doc.lastAutoTable.finalY

export function today(): string {
  return new Date().toLocaleDateString('en-GB', { day: '2-digit', month: 'short', year: 'numeric' })
}

export function memberName(meta: ReportMeta): string {
  return (meta.member || 'design').replace(/[^A-Za-z0-9_-]/g, '-').slice(0, 40) || 'design'
}

const STATUS_TEXT: Record<Status, string> = {
  SAFE: 'Safe',
  UNSAFE: 'Unsafe',
  'DETAILING REQUIRED': 'Detailing required',
  'NOT EVALUATED': 'Not evaluated',
}

const STATUS_RGB: Record<Status, [number, number, number]> = {
  SAFE: [22, 115, 58],
  UNSAFE: [180, 35, 24],
  'DETAILING REQUIRED': [150, 95, 0],
  'NOT EVALUATED': [100, 110, 120],
}

export function num(v: number | null | undefined, digits = 2): string {
  if (v === null || v === undefined || !Number.isFinite(v)) return '-'
  return Number(v.toFixed(digits)).toString()
}

/** Draw the cross-section SVG onto a canvas and return it as a PNG data URL. */
async function svgToPng(svg: string, scale = 2): Promise<{ url: string; w: number; h: number } | null> {
  const blobUrl = URL.createObjectURL(new Blob([svg], { type: 'image/svg+xml' }))
  try {
    const img = new Image()
    await new Promise<void>((resolve, reject) => {
      img.onload = () => resolve()
      img.onerror = () => reject(new Error('drawing'))
      img.src = blobUrl
    })
    const w = img.naturalWidth || 400
    const h = img.naturalHeight || 400
    const canvas = document.createElement('canvas')
    canvas.width = w * scale
    canvas.height = h * scale
    const ctx = canvas.getContext('2d')
    if (!ctx) return null
    ctx.fillStyle = '#fff'
    ctx.fillRect(0, 0, canvas.width, canvas.height)
    ctx.drawImage(img, 0, 0, canvas.width, canvas.height)
    return { url: canvas.toDataURL('image/png'), w, h }
  } catch {
    return null
  } finally {
    URL.revokeObjectURL(blobUrl)
  }
}

/** jsPDF's built-in fonts cover Latin-1 only: spell out the few symbols the engine uses. */
export function pdfText(s: string | null | undefined): string {
  if (!s) return ''
  return s
    .replace(/≤/g, '<=').replace(/≥/g, '>=').replace(/×/g, 'x').replace(/·/g, '.')
    .replace(/√/g, 'sqrt').replace(/τ/g, 'tau').replace(/φ|ϕ/g, 'phi').replace(/σ/g, 'sigma')
    .replace(/α/g, 'alpha').replace(/β/g, 'beta').replace(/γ/g, 'gamma').replace(/δ/g, 'delta')
    .replace(/ε/g, 'eps').replace(/μ/g, 'u').replace(/Σ/g, 'Sum ').replace(/π/g, 'pi')
    .replace(/[–—]/g, '-').replace(/[‘’]/g, "'").replace(/[“”]/g, '"').replace(/…/g, '...')
    .replace(/²/g, '2').replace(/³/g, '3').replace(/′/g, "'").replace(/→/g, '->')
    .replace(/₀/g, '0').replace(/₁/g, '1').replace(/₂/g, '2').replace(/ₓ/g, 'x')
    .replace(/[^\x20-\xff\n]/g, '')
}

/** The warning and page number at the foot of every page. */
export function footer(doc: AnyLib, text = 'Preliminary design aid. Results must be checked and signed by a qualified structural engineer.') {
  const pages = doc.getNumberOfPages()
  const W = doc.internal.pageSize.getWidth()
  const H = doc.internal.pageSize.getHeight()
  for (let i = 1; i <= pages; i++) {
    doc.setPage(i)
    doc.setFont('helvetica', 'normal').setFontSize(7.5).setTextColor(120)
    doc.text(text, 15, H - 8)
    doc.text(`Page ${i} of ${pages}`, W - 15, H - 8, { align: 'right' })
  }
}

type Row = [string, string]

const bars = (sel?: { notation: string | null }) => pdfText(sel?.notation) || '-'

function beamSummary(data: BeamResponse): Row[] {
  const r = data.result
  const inp = data.input
  const summary: Row[] = [
    ['Section', `${pdfText(r.flange ? `${r.flange.type}-beam, bw ${num(r.flange.bw, 0)}, bf ${num(r.flange.bf, 0)}, Df ${num(r.flange.Df, 0)}` : `${num(inp.b, 0)} x ${num(inp.D, 0)}`)} mm`],
    ['Materials', `M${inp.fck}, Fe${inp.fy}`],
    ['Design moment Mu', `${num(inp.mu, 1)} kN.m`],
    ['Design shear Vu', `${num(inp.vu, 1)} kN`],
    ...(r.torsion ? [['Twisting moment Tu', `${num(r.torsion.tu, 1)} kN.m`] as Row] : []),
    ['Effective depth d', `${num(r.d, 0)} mm`],
    ['Mu,lim', `${num(r.muLim, 1)} kN.m`],
    ['Tension steel', `${bars(r.tensionBars)} (${num(r.tensionBars?.totalArea, 0)} mm2)`],
  ]
  if (r.isDoubly) summary.push(['Compression steel', `${bars(r.compressionBars)} (${num(r.compressionBars?.totalArea, 0)} mm2)`])
  if (r.shear?.notation) summary.push(['Stirrups', pdfText(r.shear.notation)])
  if (r.ductile) summary.push(['Ductile stirrups', pdfText(r.ductile.notation)])
  if (r.supportSection) summary.push(['Top steel at support', `${bars(r.supportSection.topBars)} for ${num(r.supportSection.mu, 1)} kN.m`])
  const eq = r.loads?.earthquake
  if (eq) summary.push(['Earthquake moment', `${num(eq.me, 1)} kN.m at each end, ${eq.source === 'estimate' ? `estimated, zone ${eq.zone}` : 'from frame analysis'}`])
  return summary
}

function slabSummary(data: SlabResponse): Row[] {
  const { input: i, result: r } = data
  return [
    ['Slab', `${num(i.D, 0)} mm thick, ${r.kind}`],
    ['Spans', r.kind === 'cantilever' ? `projects ${num(i.lx)} m` : `${num(i.lx)} x ${num(i.ly)} m`],
    ['Materials', `M${i.fck}, Fe${i.fy}, cover ${num(i.cover, 0)} mm`],
    ['Loads', `dead ${num(r.loads.dead)} (with self-weight), live ${num(r.loads.live)} kN/m2`],
    ['Factored load', `${num(r.loads.wu)} kN/m2`],
    ...r.strips.map((s): Row => [pdfText(s.label), pdfText(s.notation)]),
    ...(r.cornerSteel?.both ? [['Corner mesh, both edges end', pdfText(r.cornerSteel.both.notation)] as Row] : []),
    ...(r.cornerSteel?.one ? [['Corner mesh, one edge ends', pdfText(r.cornerSteel.one.notation)] as Row] : []),
  ]
}

function columnSummary(data: ColumnResponse): Row[] {
  const { input: i, result: r } = data
  const eq = r.earthquake
  return [
    ['Column', `${i.shape === 'circ' ? `${num(i.D, 0)} mm round` : `${num(i.b, 0)} x ${num(i.D, 0)} mm`}, ${num(i.height)} m high`],
    ['Materials', `M${i.fck}, Fe${i.fy}, cover ${num(i.cover, 0)} mm`],
    ['Loads (unfactored)', `dead ${num(i.pDead)}, live ${num(i.pLive)} kN`],
    ...(r.governing ? [['Worst case', pdfText(r.governing.name)], ['Design load', `${num(r.governing.pu, 0)} kN`],
      ['Design moments', `${num(r.governing.mux, 1)}${i.shape === 'circ' ? '' : ` and ${num(r.governing.muy, 1)}`} kN.m`]] as Row[] : []),
    ...(r.bars ? [['Main bars', pdfText(r.bars.notation)] as Row] : []),
    ...(r.ties ? [['Ties', pdfText(r.ties.notation)] as Row] : []),
    ...(r.ties?.confining ? [['Ties at the ends', `${pdfText(r.ties.confining.notation)} over ${num(r.ties.confining.length, 0)} mm`] as Row] : []),
    ...(eq ? [['Earthquake', `${num(eq.mx, 1)} kN.m at each end, ${eq.source === 'estimate' ? `estimated, zone ${eq.zone}` : 'from frame analysis'}`] as Row] : []),
  ]
}

function footingSummary(data: FootingResponse): Row[] {
  const { input: i, result: r } = data
  return [
    ['Footing', `${num(r.L, 0)} x ${num(r.B, 0)} x ${num(r.D, 0)} mm`],
    ['Column', i.colShape === 'circ' ? `${num(i.colD, 0)} mm round` : `${num(i.colB, 0)} x ${num(i.colD, 0)} mm`],
    ['Materials', `M${i.fck}, Fe${i.fy}, cover ${num(i.cover, 0)} mm`],
    ['Loads (unfactored)', `dead ${num(i.pDead)}, live ${num(i.pLive)} kN`],
    ['Soil', `safe ${num(i.sbc, 0)}, highest ${num(r.soil.high, 0)} kN/m2`],
    ['Bars along length', pdfText(r.alongL.notation)],
    ['Bars along width', pdfText(r.alongB.notation)],
    ['Extra dowels', r.transfer.extra ? `${r.transfer.extra} of ${i.colBarDia} mm` : 'none'],
  ]
}

function wallSummary(data: WallResponse): Row[] {
  const { input: i, result: r } = data
  const own: Row[] = r.kind === 'gravity' ? [
    ['Kind', 'gravity wall, plain concrete without bars'],
    ['Wall', `${num(r.top, 0)} mm at the top, ${num(r.B, 0)} mm at the bottom`],
  ] : r.kind === 'counterfort' ? [
    ['Kind', `counterfort wall, ribs ${num(r.rib ?? 0, 0)} mm every ${num((r.span ?? 0) / 1000)} m`],
    ['Wall', `${num(r.stem, 0)} mm thick`],
  ] : [['Wall', `${num(r.stem, 0)} mm at the foot, ${num(r.top, 0)} mm at the top`]]
  if (r.kind !== 'gravity') own.push(['Base', `${num(r.B, 0)} wide x ${num(r.base, 0)} mm thick, ${num(r.toe, 0)} mm in front`], ['Key', r.key ? `${num(r.key, 0)} mm deep, ${num(r.stem, 0)} mm wide` : 'none'])
  const bars: Row[] = r.kind === 'gravity' ? [] : r.kind === 'counterfort' ? [
    ['Rib bars and ties', pdfText(`${r.ribBars?.notation ?? 'do not fit'}; level ${r.levelTies?.notation}; upright ${r.uprightTies?.notation}`)],
    ['Bars along the wall', pdfText(`${r.stemBars.notation}, both faces`)],
    ['Toe and heel bars', pdfText(`${r.toeBars.notation}; ${r.heelBars.notation}`)],
  ] : [
    ['Main wall bars', pdfText(r.stemBars.notation + (r.stemBars.stop ? `, every second one stops at ${num(r.stemBars.stop, 0)} mm` : ''))],
    ['Toe and heel bars', pdfText(`${r.toeBars.notation}; ${r.heelBars.notation}`)],
  ]
  return [
    ['Heights', `${num(i.height)} m of earth held, base ${num(i.depth)} m deep`],
    ...own,
    ['Materials', r.kind === 'gravity' ? `M${i.fck}, no steel` : `M${i.fck}, Fe${i.fy}, cover ${num(i.cover, 0)} mm`],
    ['Earth', `${num(i.gamma)} kN/m3, ${num(i.phi, 0)} degrees, friction ${num(i.mu)}`],
    ['Load and water behind', `${num(i.surcharge ?? 0)} kN/m2, water ${num(i.water ?? 0)} m${i.slope ? `, ground sloping ${num(i.slope)} degrees` : ''}${i.strip ? `, strip of ${num(i.strip)} kN/m2, ${num(i.stripWidth ?? 0)} m wide, ${num(i.stripFrom ?? 0)} m behind` : ''}`],
    ['Earthquake', i.zone ? `zone ${i.zone}` : 'not included'],
    ['Soil', `safe ${num(i.sbc, 0)}, highest ${num(r.pressure.high, 0)} kN/m2`],
    ...bars,
    ...data.ground.filter((g) => g.state === 'open').map((g): Row => [`Not checked: ${g.name.toLowerCase()}`, pdfText(g.text)]),
  ]
}

export async function buildReportPdf(member: Member, data: DesignResponse, meta: ReportMeta): Promise<{ filename: string; bytes: Uint8Array<ArrayBuffer> }> {
  await loadScript(LIBS.jspdf)
  await loadScript(LIBS.autotable)
  const { jsPDF } = g.jspdf
  const autoTable = g.autoTable as (doc: AnyLib, opts: AnyLib) => void
  const doc = new jsPDF({ unit: 'mm', format: 'a4' })
  const W = doc.internal.pageSize.getWidth()
  const M = 15
  const navy: [number, number, number] = [30, 58, 95]
  const r = data.result
  let y = M

  doc.setFont('helvetica', 'bold').setFontSize(16).setTextColor(...navy)
  doc.text(`${title(member)} design calculation`, M, y + 4)
  doc.setFont('helvetica', 'normal').setFontSize(9).setTextColor(90)
  doc.text(pdfText(`${data.meta.code}${member === 'beam' || member === 'column' ? ' · IS 13920:2016 where ductile detailing applies' : ''} · RC Design Suite ${data.meta.engine}`), M, y + 10)
  y += 15

  autoTable(doc, {
    startY: y,
    theme: 'plain',
    styles: { fontSize: 9, cellPadding: 1 },
    columnStyles: { 0: { fontStyle: 'bold', cellWidth: 28 }, 2: { fontStyle: 'bold', cellWidth: 28 } },
    body: [
      ['Project', pdfText(meta.project) || '-', 'Member', pdfText(meta.member) || '-'],
      ['Prepared by', pdfText(meta.preparedBy) || '-', 'Date', today()],
    ],
    margin: { left: M, right: M },
  })
  y = lastY(doc) + 4

  // Verdict banner
  const rgb = STATUS_RGB[r.verdict] ?? STATUS_RGB['NOT EVALUATED']
  doc.setFillColor(...rgb).rect(M, y, W - 2 * M, 12, 'F')
  doc.setTextColor(255).setFont('helvetica', 'bold').setFontSize(12)
  doc.text(`Verdict: ${STATUS_TEXT[r.verdict] ?? r.verdict}`, M + 3, y + 5)
  doc.setFont('helvetica', 'normal').setFontSize(8.5)
  doc.text(doc.splitTextToSize(pdfText(r.verdictReason), W - 2 * M - 6)[0] ?? '', M + 3, y + 9.5)
  y += 16

  const summary = member === 'slab' ? slabSummary(data as SlabResponse)
    : member === 'column' ? columnSummary(data as ColumnResponse)
    : member === 'footing' ? footingSummary(data as FootingResponse)
    : member === 'wall' ? wallSummary(data as WallResponse)
    : beamSummary(data as BeamResponse)

  // Key results beside the section drawing
  const drawing = data.svg ? await svgToPng(data.svg) : null
  const imgW = member !== 'beam' && member !== 'slab' ? 82 : 62
  const imgH = drawing ? Math.min(85, (drawing.h / drawing.w) * imgW) : 0
  autoTable(doc, {
    startY: y,
    head: [['Key results', '']],
    body: summary,
    theme: 'grid',
    styles: { fontSize: 8.5, cellPadding: 1.4, lineColor: [191, 199, 209] },
    headStyles: { fillColor: navy, textColor: 255 },
    columnStyles: { 0: { fontStyle: 'bold', cellWidth: 38 } },
    margin: { left: M, right: drawing ? M + imgW + 5 : M },
  })
  const afterSummary = lastY(doc)
  if (drawing) doc.addImage(drawing.url, 'PNG', W - M - imgW, y, imgW, imgH, undefined, 'FAST')
  y = Math.max(afterSummary, y + imgH) + 5

  // Design checks
  const checks = Object.values(r.checks ?? {})
  autoTable(doc, {
    startY: y,
    head: [['Check', 'Required', 'Provided', 'Unit', 'Status']],
    body: checks.map((c) => [
      pdfText(c.name),
      num(c.required),
      num(c.provided),
      pdfText(c.unit),
      STATUS_TEXT[c.status] ?? c.status,
    ]),
    theme: 'grid',
    styles: { fontSize: 8.5, cellPadding: 1.4, lineColor: [191, 199, 209] },
    headStyles: { fillColor: navy, textColor: 255 },
    columnStyles: { 1: { halign: 'right' }, 2: { halign: 'right' }, 4: { fontStyle: 'bold' } },
    didParseCell: (h: AnyLib) => {
      if (h.section === 'body' && h.column.index === 4) {
        const c = checks[h.row.index]
        h.cell.styles.textColor = STATUS_RGB[c.status] ?? [0, 0, 0]
      }
    },
    margin: { left: M, right: M },
  })
  y = lastY(doc) + 6

  // Calculation steps
  for (const group of data.steps) {
    autoTable(doc, {
      startY: y,
      head: [[{ content: pdfText(group.title), colSpan: 4 }], ['Step', 'Formula and substitution', 'Value', 'Clause']],
      body: group.steps.map((s) => [
        pdfText(s.label),
        [s.formula, s.substitution, s.note].filter(Boolean).map(pdfText).join('\n'),
        s.value === null ? '' : `${num(s.value, 3)} ${pdfText(s.unit)}`.trim(),
        pdfText(s.clause),
      ]),
      theme: 'grid',
      styles: { fontSize: 8, cellPadding: 1.3, lineColor: [191, 199, 209], valign: 'top' },
      headStyles: { fillColor: [232, 238, 246], textColor: navy },
      columnStyles: { 0: { cellWidth: 42 }, 2: { cellWidth: 28, halign: 'right' }, 3: { cellWidth: 26 } },
      margin: { left: M, right: M },
    })
    y = lastY(doc) + 5
  }

  if (data.notes.length) {
    autoTable(doc, {
      startY: y,
      head: [['Notes']],
      body: data.notes.map((n) => [pdfText(n.text)]),
      theme: 'plain',
      styles: { fontSize: 8, cellPadding: 1 },
      headStyles: { textColor: navy },
      margin: { left: M, right: M },
    })
  }

  footer(doc)
  return { filename: `${memberName(meta)}-calculation.pdf`, bytes: new Uint8Array(doc.output('arraybuffer')) }
}

export async function buildBbsXlsx(data: DesignResponse, meta: ReportMeta): Promise<{ filename: string; bytes: Uint8Array<ArrayBuffer> }> {
  const bbs = data.bbs
  if (!bbs) throw new Error('Enter the span to generate a bar bending schedule.')
  await loadScript(LIBS.xlsx)
  const XLSX = g.XLSX
  const headers = ['Bar mark', 'Description', 'Shape', 'Shape dimensions (mm)', 'Dia (mm)', 'No. of bars',
    'Cutting length (mm)', 'Total length (m)', 'Unit wt (kg/m)', 'Weight (kg)', 'Remarks']
  const aoa: AnyLib[][] = [
    ['Bar Bending Schedule'],
    ['Project', meta.project || '-'],
    ['Member', meta.member || '-'],
    ['Prepared by', meta.preparedBy || '-'],
    ['Date', today()],
    ['Reference', 'IS 2502 / IS 456:2000'],
    [],
    headers,
  ]
  const hr = aoa.length // header row number (1-based)
  bbs.rows.forEach((row: AnyLib, i: number) => {
    const n = hr + i + 1
    aoa.push([
      row.mark, row.description, row.shape ?? '', row.shapeDims, row.dia, row.count,
      Math.round(row.cuttingLength),
      { t: 'n', f: `F${n}*G${n}/1000`, v: row.totalLength },
      row.unitWeight === undefined ? null : Number(Number(row.unitWeight).toFixed(3)),
      { t: 'n', f: `H${n}*I${n}`, v: row.weight },
      row.note,
    ])
  })
  const first = hr + 1
  const last = hr + bbs.rows.length
  aoa.push([])
  aoa.push(['Steel by diameter'])
  for (const item of bbs.weightByDia) {
    aoa.push([`${item.dia} mm`, null, null, null, null, null, null, null, null,
      { t: 'n', f: `SUMIF(E${first}:E${last},${item.dia},J${first}:J${last})`, v: item.weight }])
  }
  aoa.push(['Total steel (kg)', null, null, null, null, null, null, null, null,
    { t: 'n', f: `SUM(J${first}:J${last})`, v: bbs.totalWeight }])

  const ws = XLSX.utils.aoa_to_sheet(aoa)
  ws['!cols'] = [10, 24, 22, 30, 9, 11, 14, 13, 12, 12, 44].map((wch) => ({ wch }))
  for (let r = first; r <= last + bbs.weightByDia.length + 3; r++) {
    for (const col of ['H', 'J']) {
      const cell = ws[`${col}${r}`]
      if (cell && cell.t === 'n') cell.z = '0.00'
    }
  }
  const wa = XLSX.utils.aoa_to_sheet([
    ['Cutting-length assumptions'],
    [],
    ...bbs.assumptions.map((t: string) => [`- ${t}`]),
    [],
    ['Generated by RC Design Suite. Check against the approved drawings before cutting.'],
  ])
  wa['!cols'] = [{ wch: 110 }]
  const wb = XLSX.utils.book_new()
  XLSX.utils.book_append_sheet(wb, ws, 'BBS')
  XLSX.utils.book_append_sheet(wb, wa, 'Assumptions')
  const out = XLSX.write(wb, { bookType: 'xlsx', type: 'array' }) as ArrayBuffer
  return { filename: `${memberName(meta)}-BBS.xlsx`, bytes: new Uint8Array(out) }
}
