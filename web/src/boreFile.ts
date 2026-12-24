/**
 * Soil layers out of a file: the table of a borehole in Excel, CSV or a PDF with real text.
 * It only copies what the table says. What it cannot read stays empty and is named, and nothing
 * is used until the user has compared it with the report (Borehole.tsx). Fits any table with a
 * header row; the rules for the numbers themselves are in borehole.py.
 */
import { isClay, isSand, layersText } from './layers'
import type { Bore, Layer } from './layers'

/** A piece of text in a row. x0 and x1: where it stands, in columns of a sheet or points of a page. y and h: the height it stands at on a page, upwards, and its own height. */
export interface Cell { text: string; x0: number; x1: number; y?: number; h?: number }
export interface Page { name: string; rows: Cell[][] }
/** A borehole as read. said: the words of the report for each layer. */
export interface Read { bore: Bore; said: string[]; notes: string[] }

type Field = 'bore' | 'from' | 'to' | 'depth' | 'thick' | 'soil' | 'symbol' | 'n' | 'cu' | 'phi' | 'unit' | 'mv'
const MOST_LAYERS = 20, MOST_BORES = 10, HEADER_ROWS = 6

/** What a column holds, by its title. The first that fits counts. */
const TITLES: [Field, RegExp][] = [
  ['bore', /^(bore ?hole|bore|bh)( ?(no|number|id|name)\.?)?$/],
  ['mv', /\bmv\b|compressib/],
  ['thick', /thick/],
  ['phi', /φ|ϕ|\bphi\b|friction|shearing resistance/],
  ['cu', /\bcu\b|\bsu\b|^c\b|cohesion|undrained|shear strength/],
  ['unit', /γ|gamma|unit w(eigh)?t|bulk (density|unit)|\bdensity/],
  ['n', /\bspt\b|\bn\b ?-? ?val|^n\b|n-value|standard penetration/],
  ['symbol', /symbol|group|classification|\bis class/],
  ['soil', /soil|descri|strat|material|litholog|layer type/],
  ['from', /\bfrom\b|\btop\b/],
  ['to', /\bto\b|bottom|\bbase\b|down to/],
  ['depth', /depth|\brl\b.*below/],
]
const plain = (s: string) => s.toLowerCase().replace(/[\s_]+/g, ' ').trim()
/** Water content, corrected N, dry density and the like must not pass for the column that was asked for. */
const OTHER = /water|moisture|content|dry|submerged|saturat|limit|index|gravity|void|recovery|rqd|corrected|sample|grain|pressure|capacity|reduced level/
const titleOf = (text: string): Field | null => {
  const t = plain(text)
  if (!t || t.length > 60 || OTHER.test(t)) return null
  return TITLES.find(([, r]) => r.test(t))?.[0] ?? null
}

const NUMBER = /-?\d+(?:\.\d+)?/
const EMPTY = /^(-+|–|—|nil|na|n\/a|np|\*)?$/i
const only = (s: string) => (/^[<>≥≤~+]?\s*-?\d+(\.\d+)?\s*(°|m|kn\/m[²³23]|kpa|deg\.?)?$/i.test(s.trim()) ? Number(NUMBER.exec(s)![0]) : null)
/** "0-7", "0.0 to 3.5 m" */
const RANGE = /^(\d+(?:\.\d+)?)\s*m?\s*(?:-|–|—|to)\s*(\d+(?:\.\d+)?)\s*m?$/i
const text = (v: number, digits = 2) => String(Number(v.toFixed(digits)))

const SYMBOLS: [RegExp, string][] = [[/^c[lih](-?m[lih])?$/, 'clay'], [/^m[lih]$/, 'silt'], [/^s[wpmc](-?s[wpmc])?$/, 'sand'], [/^g[wpmc](-?g[wpmc])?$/, 'gravel']]

/** The kind of soil in the app's list for the words of a report, or '' where they leave it open. */
export function kindOf(said: string): string {
  const t = plain(said)
  if (/black cotton|expansive/.test(t)) return 'blackCotton'
  if (/\bfill(ed)?\b|made ground|made-up|debris|rubbish/.test(t)) return 'fill'
  // What comes after "with" is only mixed in.
  const main = t.split(/\b(?:with|having|containing|mixed|trace|traces|some|underlain|followed)\b/)[0]
  if (/rock|granite|basalt|sandstone|limestone|shale|gneiss|laterite/.test(main)) return /weather|disintegrat|fractur|soft|laterite|fragment/.test(t) ? '' : 'rock'
  const nouns = main.match(/\b(clay|silt|sand|gravel)s?\b/g)?.map((s) => s.replace(/s$/, '')) ?? []
  if (new Set(nouns).size > 1) return '' // "sand and clay": the report must say which one counts
  const noun = nouns[0] ?? SYMBOLS.find(([r]) => main.split(/[\s(),/]+/).some((w) => r.test(w)))?.[1]
  if (noun === 'clay') return /\b(very )?soft\b/.test(main) && !/stiff|firm/.test(main) ? 'softClay' : /stiff|hard/.test(main) && !/medium|firm/.test(main) ? 'stiffClay' : 'clay'
  if (noun === 'sand') return /loose/.test(main) ? 'looseSand' : 'sand'
  return noun ?? ''
}

interface Column { field: Field | null; title: string; x0: number; x1: number }

/** The titles, over as many rows as they take, or null if no table starts here. */
function header(rows: Cell[][], at: number): { columns: Column[]; next: number } | null {
  if (!rows[at].some((c) => titleOf(c.text))) return null
  let best: { columns: Column[]; next: number } | null = null
  const columns: Column[] = []
  for (let n = at; n < Math.min(at + HEADER_ROWS, rows.length); n++) {
    // A row that starts with a depth is data already.
    if (n > at && rows[n].some((c) => only(c.text) !== null || RANGE.test(c.text.trim()))) break
    const [last, here] = [rows[n - 1]?.[0], rows[n][0]]
    if (best && here?.y !== undefined && last.y! - here.y > 1.7 * here.h!) break // a wider gap ends the titles of a page
    for (const c of rows[n]) {
      const over = columns.find((k) => k.x0 < c.x1 && c.x0 < k.x1)
      if (over && c.x1 - c.x0 <= 1.6 * (over.x1 - over.x0) && over.x1 - over.x0 <= 1.6 * (c.x1 - c.x0)) Object.assign(over, { title: `${over.title} ${c.text}`, x0: Math.min(over.x0, c.x0), x1: Math.max(over.x1, c.x1) })
      else if (over && n > at) { if (over.x1 - over.x0 > c.x1 - c.x0) { if (titleOf(over.title) === 'depth') over.title = ''; columns.push({ field: null, title: c.text, x0: c.x0, x1: c.x1 }) } else over.title += ` ${c.text}` }
      else columns.push({ field: null, title: c.text, x0: c.x0, x1: c.x1 })
    }
    const named = columns.map((c) => ({ ...c, field: titleOf(c.title) }))
    const has = (f: Field) => named.some((c) => c.field === f)
    if ((has('soil') || has('symbol')) && (has('to') || has('depth') || has('thick'))) best = { columns: named, next: n + 1 }
  }
  return best
}

/** The column a cell stands under. */
function under(columns: Column[], c: Cell): Column | null {
  const away = (k: Column) => Math.max(k.x0 - c.x1, c.x0 - k.x1, 0) + Math.abs(k.x0 + k.x1 - c.x0 - c.x1) / 1000
  const near = columns.reduce((a, b) => (away(b) < away(a) ? b : a))
  return away(near) < 60 && !(Number.isInteger(c.x0) && c.x1 === c.x0 + 0.9 && away(near) > 0.5) ? near : null
}

interface Row { bore: string; from: number | null; to: number | null; depth: number | null; thick: number | null; said: string; symbol: string; cells: Partial<Record<Field, string>> }

function rowOf(columns: Column[], cells: Cell[]): Row {
  const got: Partial<Record<Field, string>> = {}
  for (const c of cells) {
    const f = under(columns, c)?.field
    if (f && !EMPTY.test(c.text.trim())) got[f] = got[f] ? `${got[f]} ${c.text.trim()}` : c.text.trim()
  }
  const number = (f: Field) => (got[f] === undefined ? null : only(got[f]!))
  const range = RANGE.exec(got.depth ?? '')
  return {
    bore: got.bore ?? '', from: range ? Number(range[1]) : number('from'), to: range ? Number(range[2]) : number('to'), depth: range ? null : number('depth'), thick: number('thick'),
    said: got.soil ?? '', symbol: got.symbol ?? '', cells: got,
  }
}

const FOOTER = /^(note|remark|end of|termination|terminated|checked|prepared)/i
/** On a page the words for one layer can take several lines, above and below its numbers. Lines that stand close together are one text. */
function joinWords(columns: Column[], rows: Cell[][]): Cell[][] {
  const words = (c: Cell) => under(columns, c)?.field === 'soil'
  const lines = rows.flatMap((r, k) => r.filter(words).map((c) => ({ c, k }))).filter(({ c }) => c.y !== undefined && !FOOTER.test(c.text)).sort((a, b) => b.c.y! - a.c.y!)
  if (!lines.length) return rows
  const numbers = rows.map((r) => r.filter((c) => !words(c))), data = rows.flatMap((_, k) => (numbers[k].length ? [k] : []))
  if (!data.length) return rows
  const tall = Math.max(...lines.map(({ c }) => c.h!))
  const gaps = lines.slice(1).map(({ c }, k) => lines[k].c.y! - c.y!)
  const lead = Math.min(...gaps.filter((g) => g > 1))
  const blocks: (typeof lines)[] = [[lines[0]]]
  gaps.forEach((g, k) => { if (lead <= 1.7 * tall && g <= 1.25 * lead) blocks.at(-1)!.push(lines[k + 1]); else blocks.push([lines[k + 1]]) })
  const texts = blocks.flatMap((b) => (b.length > 1 && b.every(({ k }) => numbers[k].length) ? b.map((one) => [one]) : [b]))
  const out = numbers.map((r) => [...r])
  for (const b of texts) {
    const top = b[0].c.y!, low = b.at(-1)!.c.y!
    const away = (k: number) => { const y = numbers[k][0].y!; return Math.max(y - top, low - y, 0) }
    const near = data.reduce((a, k) => (away(k) < away(a) - 1e-6 ? k : a))
    if (away(near) <= 8 * tall) out[near].push({ ...b[0].c, text: b.map(({ c }) => c.text).join(' ') })
  }
  return out.filter((r) => r.length)
}

/** Turns the units of the report into the app's. `by` null: a unit that it does not know. */
function unitsOf(columns: Column[], f: 'cu' | 'unit' | 'mv'): { by: number | null; note: string } {
  const t = plain(columns.find((c) => c.field === f)?.title ?? '').replace(/\s*\^\s*/g, '')
  if (f === 'cu') return /kg ?\/ ?(sq\.? ?cm|cm)/.test(t) ? { by: 98.07, note: 'The shear strength was in kg/cm² and is now in kN/m².' } : /t ?\/ ?(sq\.? ?m|m)/.test(t) ? { by: 9.81, note: 'The shear strength was in t/m² and is now in kN/m².' } : { by: 1, note: '' }
  if (f === 'unit') return /g(m|ms)? ?\/ ?c|gm\/cc|t ?\/ ?(cu\.? ?m|m)/.test(t) ? { by: 9.81, note: 'The unit weight was in g/cc or t/m³ and is now in kN/m³.' } : /kg ?\/ ?(cu\.? ?m|m)/.test(t) ? { by: 0.00981, note: 'The unit weight was in kg/m³ and is now in kN/m³.' } : { by: 1, note: '' }
  return /cm|kg/.test(t) ? { by: null, note: 'The squeeze values are not in m²/MN, so they were left out.' } : /kn/.test(t) ? { by: 1000, note: 'The squeeze was in m²/kN and is now in m²/MN.' } : { by: 1, note: '' }
}

interface Draft { layer: Layer; said: string; ns: number[]; refused: boolean; lines: number; depths: number[] }

function boreOf(name: string, water: string, columns: Column[], rows: Row[]): Read | null {
  const notes: string[] = [], drafts: Draft[] = []
  const units = { cu: unitsOf(columns, 'cu'), unit: unitsOf(columns, 'unit'), mv: unitsOf(columns, 'mv') }
  const feet = /\b(ft|feet|foot)\b/.test(columns.filter((c) => ['from', 'to', 'depth', 'thick'].includes(c.field ?? '')).map((c) => plain(c.title)).join(' '))
  const long = feet ? 0.3048 : 1
  const placed = rows.filter((r) => r.to !== null || r.thick !== null)
  const samples = !placed.length && rows.some((r) => r.depth !== null && !r.said && !r.symbol)
  let deep = 0
  for (const r of rows) {
    const said = [r.said, r.symbol && !r.said ? r.symbol : ''].filter(Boolean).join(' ')
    const depth = r.to ?? (r.thick !== null ? deep / long + r.thick : samples ? null : r.depth)
    const now = drafts.at(-1)
    const alone = depth === null && r.depth === null && r.from === null
    if (alone && now && r.said && !Object.keys(r.cells).some((k) => !['soil', 'symbol'].includes(k))) { // the words go on in the next line
      if (now.lines < 4 && !FOOTER.test(r.said)) { now.said += ` ${r.said}`; now.lines++ }
      continue
    }
    if (alone && !said && !r.cells.n) continue
    let d = now
    if (!d || said) {
      d = { layer: { bottom: '', kind: '', n: '', cu: '', phi: '', unit: '', mv: '' }, said, ns: [], refused: false, lines: 1, depths: [] }
      drafts.push(d)
      if (r.from !== null && Math.abs(r.from * long - deep) > 0.011) notes.push(`Layer ${drafts.length} starts at ${text(r.from * long)} m in the file, but the one above it ends at ${text(deep)} m. The app takes it from ${text(deep)} m, so check that nothing is missing.`)
    }
    if (depth !== null) { deep = depth * long; d.layer.bottom = text(deep) }
    if (r.depth !== null) d.depths.push(r.depth * long)
    const n = r.cells.n
    if (n !== undefined) {
      const v = only(n)
      if (v !== null && v >= 0) { d.ns.push(v); if (/[>≥+]/.test(n)) notes.push(`Layer ${drafts.length}: N is "${n}" in the file. The app uses ${v}.`) }
      else if (/^r$|refus/i.test(n)) d.refused = true
      else notes.push(`Layer ${drafts.length}: the N-value "${n}" is not one number, so it was left out.`)
    }
    for (const f of ['cu', 'phi', 'unit', 'mv'] as const) {
      const cell = r.cells[f]
      if (cell === undefined) continue
      const v = only(cell), by = f === 'phi' ? 1 : units[f].by
      if (v === null || by === null) { if (v === null) notes.push(`Layer ${drafts.length}: "${cell}" is not one number, so it was left out.`); continue }
      const next = v * by
      // Of several tests in one layer the weakest counts, and for the squeeze the largest.
      if (d.layer[f] !== '' && Number(d.layer[f]) !== Number(text(next, 3))) notes.push(`Layer ${drafts.length} has more than one ${{ cu: 'shear strength', phi: 'friction angle', unit: 'unit weight', mv: 'squeeze value' }[f]}. The ${f === 'mv' ? 'largest' : 'smallest'} is used.`)
      d.layer[f] = text(d.layer[f] === '' ? next : (f === 'mv' ? Math.max : Math.min)(Number(d.layer[f]), next), 3)
    }
  }
  if (!drafts.length) return null
  drafts.forEach((d, k) => {
    const l = d.layer, id = `Layer ${k + 1}`
    l.kind = kindOf(d.said)
    if (l.kind === 'rock') l.n = l.cu = l.phi = l.unit = l.mv = ''
    else if (d.ns.length) {
      l.n = String(Math.min(...d.ns))
      if (new Set(d.ns).size > 1) notes.push(`${id} has the N-values ${d.ns.join(', ')}. The smallest is used.`)
    }
    if (d.refused) notes.push(`${id} says that the test was refused. That is not a number, so it was left out.`)
    if (l.kind && !isClay(l.kind)) l.cu = l.mv = ''
    if (l.kind && !isSand(l.kind)) l.phi = ''
    if (!l.bottom && d.depths.length) notes.push(`${id} was sampled at ${d.depths.map((v) => text(v)).join(', ')} m, but the file does not say where it ends. Type that from the report.`)
  })
  if (!placed.length && !samples && rows.some((r) => r.depth !== null)) notes.push('The file gives one depth for each layer. The app takes it as the bottom of the layer. If it is the depth of a sample, correct it.')
  if (feet) notes.push('The depths were in feet and are now in metres.')
  for (const f of ['cu', 'unit', 'mv'] as const) if (units[f].note && rows.some((r) => r.cells[f] !== undefined)) notes.push(units[f].note)
  if (drafts.some((d) => d.layer.cu)) notes.push('Shear strength must be the undrained one, cu. Check that the report means that by its cohesion.')
  if (drafts.length > MOST_LAYERS) notes.push(`The file has ${drafts.length} layers. The app takes the first ${MOST_LAYERS}.`)
  const kept = drafts.slice(0, MOST_LAYERS)
  return { bore: { name, place: '', date: '', water, layers: layersText(kept.map((d) => d.layer)) }, said: kept.map((d) => d.said), notes: [...new Set(notes)] }
}

const NAME = /\b(?:bh|bore ?hole)\s*(?:no\.?|number|id)?\s*[-:. ]*\s*([a-z]?-?\d+[a-z]?)\b/i
const nameIn = (rows: Cell[][]) => { for (const row of [...rows].reverse()) { const m = NAME.exec(row.map((c) => c.text).join(' ')); if (m) return `BH-${m[1].replace(/^-/, '').toUpperCase()}` } return '' }
/** The depth of the water in m, or ''. Only where the words and the number stand together. */
function waterIn(rows: Cell[][]): string {
  for (const row of rows) {
    const line = row.map((c) => c.text).join(' ')
    const at = /(ground ?water|water table|water level|\bgwt\b|\bgwl\b)/i.exec(line)
    if (!at) continue
    const rest = line.slice(at.index + at[0].length)
    if (/^[^\d]*(not (met|encounter|found|observ)|nil)/i.test(rest)) continue
    const m = /^[^\d]{0,40}(\d+(?:\.\d+)?)\s*(m\b|metre|meter|$)/i.exec(rest)
    if (m && Number(m[1]) <= 50) return text(Number(m[1]))
  }
  return ''
}

/** Every borehole that the pages of a file show. */
export function readBores(pages: Page[]): Read[] {
  const out: Read[] = []
  for (const { name: sheet, rows } of pages) {
    const tables: { at: number; next: number; columns: Column[] }[] = []
    for (let k = 0; k < rows.length; k++) {
      // A heading above the table can look like a title, so the start with the most columns counts.
      const count = (h: ReturnType<typeof header>) => new Set(h?.columns.map((c) => c.field).filter(Boolean)).size
      const starts = Array.from({ length: Math.min(HEADER_ROWS, rows.length - k) }, (_, n) => ({ at: k + n, h: header(rows, k + n) }))
      const { at, h } = starts.reduce((a, b) => (count(b.h) > count(a.h) ? b : a))
      if (h && starts[0].h) { tables.push({ at, ...h }); k = h.next - 1 }
    }
    tables.forEach((t, n) => {
      const before = rows.slice(n ? tables[n - 1].next : 0, t.at), after = rows.slice(t.next, tables[n + 1]?.at)
      const data = joinWords(t.columns, after).map((cells) => rowOf(t.columns, cells))
      const groups = new Map<string, Row[]>()
      let id = ''
      for (const r of data) { id = r.bore || id; groups.set(id, [...(groups.get(id) ?? []), r]) }
      for (const [key, mine] of groups) {
        const title = key ? (/^\d+$/.test(key) ? `BH-${key}` : key) : nameIn(before) || nameIn([[{ text: sheet, x0: 0, x1: 1 }]])
        const got = boreOf(title.slice(0, 40), groups.size > 1 ? '' : waterIn(before) || waterIn(after), t.columns, mine)
        if (got) out.push(got)
      }
    })
  }
  return out.slice(0, MOST_BORES)
}

/** A CSV as rows, with commas, semicolons or tabs between the cells. */
export function csvRows(all: string): Cell[][] {
  const first = all.split(/\r?\n/).slice(0, 5).join('\n')
  const count = (c: string) => first.split(c).length
  const by = [',', ';', '\t'].reduce((a, b) => (count(b) > count(a) ? b : a))
  const rows: string[][] = [['']]
  let quoted = false
  for (let k = 0; k < all.length; k++) {
    const c = all[k], row = rows.at(-1)!
    if (quoted) { if (c !== '"') row[row.length - 1] += c; else if (all[k + 1] === '"') { row[row.length - 1] += '"'; k++ } else quoted = false }
    else if (c === '"') quoted = true
    else if (c === by) row.push('')
    else if (c === '\n') rows.push([''])
    else if (c !== '\r') row[row.length - 1] += c
  }
  return rows.map(cellsOf)
}
/** Cells of a sheet stand 1 apart and are 0.9 wide, so that neighbours never touch. */
const cellsOf = (row: (string | undefined)[]): Cell[] => row.flatMap((t, k) => (t?.trim() ? [{ text: t.replace(/\s+/g, ' ').trim(), x0: k, x1: k + 0.9 }] : []))

export class Unreadable extends Error {}

/** The files inside a zip, which is what an .xlsx file is. */
async function unzip(bytes: Uint8Array<ArrayBuffer>, wanted: (name: string) => boolean): Promise<Map<string, string>> {
  const v = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength), out = new Map<string, string>()
  let end = bytes.length - 22
  while (end >= 0 && v.getUint32(end, true) !== 0x06054b50) end--
  if (end < 0) throw new Unreadable('This is not an Excel file that the app can open. Save it as .xlsx or .csv and try again.')
  let at = v.getUint32(end + 16, true)
  for (let n = v.getUint16(end + 10, true); n > 0 && v.getUint32(at, true) === 0x02014b50; n--) {
    const [how, size, full] = [v.getUint16(at + 10, true), v.getUint32(at + 20, true), v.getUint32(at + 24, true)]
    const [a, b, c] = [28, 30, 32].map((k) => v.getUint16(at + k, true)), local = v.getUint32(at + 42, true)
    const name = new TextDecoder().decode(bytes.subarray(at + 46, at + 46 + a))
    if (wanted(name)) {
      if (full > 3e7) throw new Unreadable('This file is too large. Keep only the borehole table in it.')
      const from = local + 30 + v.getUint16(local + 26, true) + v.getUint16(local + 28, true), packed = bytes.slice(from, from + size)
      const stream = how === 8 ? new Blob([packed]).stream().pipeThrough(new DecompressionStream('deflate-raw')) : new Blob([packed]).stream()
      out.set(name, await new Response(stream).text())
    }
    at += 46 + a + b + c
  }
  return out
}

const ENTITY: Record<string, string> = { amp: '&', lt: '<', gt: '>', quot: '"', apos: "'" }
const decode = (s: string) => s.replace(/&(#x[\da-f]+|#\d+|\w+);/gi, (all, e: string) => (e[0] === '#' ? String.fromCodePoint(Number(e[1].toLowerCase() === 'x' ? `0${e.slice(1)}` : e.slice(1))) : ENTITY[e] ?? all))
const inside = (xml: string) => decode([...xml.replace(/<rPh[\s\S]*?<\/rPh>/g, '').matchAll(/<t(?:\s[^>]*)?>([\s\S]*?)<\/t>/g)].map((m) => m[1]).join(''))
const attr = (tag: string, name: string) => new RegExp(`\\s${name}="([^"]*)"`).exec(tag)?.[1] ?? ''

export async function xlsxPages(bytes: Uint8Array<ArrayBuffer>): Promise<Page[]> {
  const files = await unzip(bytes, (n) => /^xl\/(workbook\.xml|sharedStrings\.xml|_rels\/workbook\.xml\.rels|worksheets\/[^/]+\.xml)$/.test(n))
  const shared = [...(files.get('xl/sharedStrings.xml') ?? '').matchAll(/<si>([\s\S]*?)<\/si>/g)].map((m) => inside(m[1]))
  const links = new Map([...(files.get('xl/_rels/workbook.xml.rels') ?? '').matchAll(/<Relationship\s[^>]*>/g)].map(([t]) => [attr(t, 'Id'), attr(t, 'Target').replace(/^\/?xl\//, '')]))
  const sheets = [...(files.get('xl/workbook.xml') ?? '').matchAll(/<sheet\s[^>]*>/g)].map(([t]) => ({ name: decode(attr(t, 'name')), xml: files.get(`xl/${links.get(attr(t, 'r:id'))}`) ?? '' }))
  if (!sheets.length) throw new Unreadable('This Excel file has no sheets that the app can open. Save it as .csv and try again.')
  return sheets.map(({ name, xml }) => ({
    name, rows: [...xml.matchAll(/<row[\s>][\s\S]*?<\/row>/g)].map(([row]) => {
      const cells: (string | undefined)[] = []
      for (const [, open, body = ''] of row.matchAll(/<c(\s[^>]*?)(?:\/>|>([\s\S]*?)<\/c>)/g)) {
        const col = [...(/^[A-Z]+/.exec(attr(open, 'r'))?.[0] ?? '')].reduce((a, ch) => 26 * a + ch.charCodeAt(0) - 64, 0) - 1
        if (col < 0 || col > 200) continue
        const kind = attr(open, 't'), v = /<v>([\s\S]*?)<\/v>/.exec(body)?.[1]
        // Excel keeps 0.3 as 0.30000000000000004.
        cells[col] = kind === 's' ? shared[Number(v)] : kind === 'inlineStr' ? inside(body) : kind === 'e' || v === undefined ? undefined : kind === 'str' ? decode(v) : String(Number(Number(v).toPrecision(12)))
      }
      return cellsOf(Array.from(cells))
    }),
  }))
}

/** Pieces of text on a page of a PDF, put together to lines and cells. y grows upwards. */
export function pageRows(items: { str: string; x: number; y: number; width: number; height: number }[]): Cell[][] {
  const lines: { y: number; items: typeof items }[] = []
  for (const it of items.filter((i) => i.str.trim()).sort((a, b) => b.y - a.y)) {
    const line = lines.at(-1)
    if (line && Math.abs(line.y - it.y) <= Math.max(2, 0.4 * it.height)) line.items.push(it)
    else lines.push({ y: it.y, items: [it] })
  }
  return lines.map(({ items: line }) => {
    const cells: Cell[] = []
    for (const it of line.sort((a, b) => a.x - b.x)) {
      const last = cells.at(-1), gap = last ? it.x - last.x1 : Infinity
      if (last && gap < 0.45 * it.height) { last.text += (gap > 0.12 * it.height ? ' ' : '') + it.str; last.x1 = it.x + it.width }
      else cells.push({ text: it.str, x0: it.x, x1: it.x + it.width, y: it.y, h: it.height })
    }
    return cells.map((c) => ({ ...c, text: c.text.replace(/\s+/g, ' ').trim() }))
  })
}

async function pdfPages(bytes: Uint8Array<ArrayBuffer>): Promise<Page[]> {
  const pdf = await import('pdfjs-dist/legacy/build/pdf.mjs')
  pdf.GlobalWorkerOptions.workerSrc = new URL('pdfjs-dist/legacy/build/pdf.worker.min.mjs', import.meta.url).href
  const task = pdf.getDocument({ data: bytes })
  try {
    const doc = await task.promise, pages: Page[] = []
    for (let n = 1; n <= Math.min(doc.numPages, 200); n++) {
      const { items } = await (await doc.getPage(n)).getTextContent()
      pages.push({ name: '', rows: pageRows(items.flatMap((i) => ('str' in i ? [{ str: i.str, x: i.transform[4], y: i.transform[5], width: i.width, height: i.height || 8 }] : []))) })
    }
    if (!pages.some((p) => p.rows.length)) throw new Unreadable('This PDF is a scan: a picture of the page without any text in it. Type the layers by hand, or ask for the report as Excel.')
    return pages
  } finally { void task.destroy() }
}

export async function readFile(file: File): Promise<Read[]> {
  if (file.size > 3e7) throw new Unreadable('This file is larger than 30 MB. Keep only the pages with the borehole tables.')
  const bytes = new Uint8Array(await file.arrayBuffer()), kind = /\.(\w+)$/.exec(file.name)?.[1].toLowerCase() ?? ''
  if (kind === 'xls') throw new Unreadable('This is the old Excel format. Open it in Excel, save it as .xlsx or .csv, and try again.')
  let pages: Page[]
  try {
    pages = kind === 'pdf' ? await pdfPages(bytes) : kind === 'xlsx' || kind === 'xlsm' ? await xlsxPages(bytes) : [{ name: '', rows: csvRows(new TextDecoder().decode(bytes).replace(/^\uFEFF/, '')) }]
  } catch (e) {
    throw e instanceof Unreadable ? e : new Unreadable('The app could not open this file. It may be damaged or locked with a password.')
  }
  const got = readBores(pages)
  if (!got.length) throw new Unreadable('No table of layers was found. It needs a row of titles with a depth and a soil description, and the layers below it.')
  return got
}

export const TEMPLATE = `${['Borehole', 'From (m)', 'To (m)', 'Soil description', 'SPT N', 'cu (kN/m2)', 'Friction angle (deg)', 'Unit weight (kN/m3)', 'mv (m2/MN)'].join(',')}\r\n`
