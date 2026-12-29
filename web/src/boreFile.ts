/**
 * Soil layers out of a file: the table of a borehole in Excel, CSV or a PDF with real text.
 * It only copies what the table says. What it cannot read stays empty and is named, and nothing
 * is used until the user has compared it with the report (Borehole.tsx). Fits any table with a
 * header row; the rules for the numbers themselves are in borehole.py.
 */
import { isClay, isSand, layersText, sticks } from './layers'
import type { Bore, Layer } from './layers'

/** A piece of text in a row. x0 and x1: where it stands, in columns of a sheet or points of a page. y and h: the height it stands at on a page, upwards, and its own height. up: a title written upwards. */
export interface Cell { text: string; x0: number; x1: number; y?: number; h?: number; up?: boolean }
export interface Page { name: string; rows: Cell[][] }
/** A borehole as read. said: the words of the report for each layer. */
export interface Read { bore: Bore; said: string[]; notes: string[]; /** Pages of the file with its table, from 1, or the name of the sheet. */ pages?: number[]; sheet?: string }

type Field = 'bore' | 'from' | 'to' | 'depth' | 'thick' | 'soil' | 'symbol' | 'n' | 'cu' | 'phi' | 'unit' | 'mv'
const MOST_LAYERS = 40, MOST_BORES = 20, HEADER_ROWS = 6

/** What a column holds, by its title. The first that fits counts. */
const TITLES: [Field, RegExp][] = [
  ['depth', /^depth of\b/],
  ['to', /\b(r\.? ?l\.?|level|bottom) of (the )?(layer|stratum)/],
  ['bore', /^(bore ?hole|bore|bh)( ?(no|number|id|name)\.?)?$/],
  ['mv', /\bmv\b|compressib/],
  ['thick', /thick/],
  ['phi', /^\W*deg(ree)?s?\W*$|φ|ϕ|\bphi\b|friction|shearing resistance/],
  ['cu', /\bcu\b|\bsu\b|^c\b|cohesion|undrained|shear strength/],
  ['unit', /γ|gamma|unit w(eigh)?t|bulk (density|unit)|\bdensity/],
  ['n', /\bspt\b|\bs\.p\.t\b|\bn\b['’”"]? ?-? ?val|^n\b|n-value|standard penetration/],
  ['symbol', /symbol|group|classification|\bis class/],
  ['soil', /soil|descri|strat|material|litholog|layer type/],
  ['from', /\bfrom\b|\btop\b/],
  ['to', /\bto\b|bottom|\bbase\b|down to/],
  ['depth', /depth|\brl\b.*below/],
]
const plain = (s: string) => s.toLowerCase().replace(/[\s_]+/g, ' ').trim()
/** Water content, corrected N, dry density and the like must not pass for the column that was asked for. */
const OTHER = /dcpt|cone|water|moisture|content|dry|submerged|saturat|limit|index|gravity|void|recovery|rqd|corrected|sample|grain|pressure|capacity|reduced level|relative|consistency/
const titleOf = (text: string): Field | null => {
  const t = plain(text).replace(/\b(from|below) (the )?(n\.? ?s\.? ?l\b\.?|e?\.?g\.? ?l\b\.?|natural ground|existing ground|ground|surface)/, 'below')
  if (!t || t.length > 60 || OTHER.test(t)) return null
  return TITLES.find(([, r]) => r.test(t))?.[0] ?? null
}

const NUMBER = /-?\d+(?:\.\d+)?/
const EMPTY = /^(-+|–|—|nil|na|n\/a|np|\*)?$/i
const only = (s: string) => (/^[<>≥≤~+]?\s*-?\d+(\.\d+)?\s*(°|m|kn\/m[²³23]|kpa|deg\.?)?$/i.test(s.trim()) ? Number(NUMBER.exec(s)![0]) : null)
/** "0-7", "0.0 to 3.5 m" */
const RANGE = /^(\d+(?:\.\d+)?)\s*m?\s*(?:-|–|—|to)\s*(\d+(?:\.\d+)?)\s*m?$/i
/** One title over two columns of depths. */
const PAIR = /^(\d+\.\d+)\s+(\d+\.\d+)$/
const text = (v: number, digits = 2) => String(Number(v.toFixed(digits)))

const SYMBOLS: [RegExp, string][] = [[/^c[lih](-?[cm][lih])?$/, 'clay'], [/^m[lih](-?[cm][lih])?$/, 'silt'], [/^s[wpmc](-?s[wpmc])?$/, 'sand'], [/^g[wpmc](-?g[wpmc])?$/, 'gravel']]

/** The kind of soil in the app's list for the words of a report, or '' where they leave it open. */
export function kindOf(said: string): string {
  const t = plain(said)
  if (/black cotton|expansive/.test(t)) return 'blackCotton'
  if (/\bfill(ed|ing)?\b|made ground|made-up|debris|rubbish/.test(t)) return 'fill'
  // What comes after "with" is only mixed in.
  const main = t.split(/\b(?:with|having|containing|mixed|trace|traces|some|underlain|followed)\b/)[0]
  if (/rock|granite|basalt|(sand|lime|clay|silt|mud) ?stone|shale|gneiss|laterite|quartzite|schist|dolomite/.test(main)) return /weather|disintegrat|fractur|soft|laterite|fragment/.test(t) ? '' : 'rock'
  const nouns = main.match(/\b(clay|silt|sand|gravel)s?\b/g)?.map((s) => s.replace(/s$/, '')) ?? []
  if (new Set(nouns).size > 1) return '' // "sand and clay": the report must say which one counts
  const noun = nouns[0] ?? SYMBOLS.find(([r]) => main.split(/[\s(),/]+/).some((w) => r.test(w)))?.[1]
  if (noun === 'clay') return /\b(very )?soft\b/.test(main) && !/stiff|firm/.test(main) ? 'softClay' : /stiff|hard/.test(main) && !/medium|firm/.test(main) ? 'stiffClay' : 'clay'
  if (noun === 'sand') return /loose/.test(main) ? 'looseSand' : 'sand'
  return noun ?? ''
}

const SPT = /\bs\.?p\.?t\b|standard penetration/i
/** over: the title stands over the titles of several columns, so it is not a column itself. */
interface Column { field: Field | null; title: string; x0: number; x1: number; over?: boolean; up?: boolean }

/** The titles, over as many rows as they take, or null if no table starts here. */
function header(rows: Cell[][], at: number): { columns: Column[]; next: number } | null {
  if (!rows[at].some((c) => titleOf(c.text))) return null
  let best: { columns: Column[]; next: number } | null = null
  const columns: Column[] = []
  for (let n = at; n < Math.min(at + HEADER_ROWS, rows.length); n++) {
    // A row that starts with a depth is data already.
    if (n > at && (rows[n - 1][0].up || rows[n].some((c) => !c.up && (only(c.text) !== null || RANGE.test(c.text.trim()))))) break
    const [last, here] = [rows[n - 1]?.[0], rows[n][0]]
    if (best && !here?.up && here?.y !== undefined && last.y! - here.y > 1.7 * here.h!) break // a wider gap ends the titles of a page
    for (const c of rows[n]) {
      if (c.up && /^(observed|field|corrected)\b/i.test(c.text) && columns.some((k) => SPT.test(k.title))) {
        columns.push({ field: null, title: `SPT ${c.text}`, x0: c.x0, x1: c.x1, up: true })
        continue
      }
      const over = columns.find((k) => k.x0 < c.x1 && c.x0 < k.x1)
      if (over && c.x1 - c.x0 <= 1.6 * (over.x1 - over.x0) && over.x1 - over.x0 <= 1.6 * (c.x1 - c.x0)) Object.assign(over, { title: `${over.title} ${c.text}`, x0: Math.min(over.x0, c.x0), x1: Math.max(over.x1, c.x1) })
      else if (over && n > at) { if (over.x1 - over.x0 > c.x1 - c.x0) {
        // One title over several: N observed and N corrected stand under SPT.
        const above = titleOf(over.title), spt = SPT.test(over.title) && /observ|field|corrected|\bn\b/i.test(c.text)
        columns.push({ field: null, title: spt ? `SPT ${c.text}` : c.text, x0: c.x0, x1: c.x1, up: c.up })
        if (above === 'depth') over.title = ''
        if (spt) over.title = 'SPT group index'
      } else over.title += ` ${c.text}` }
      else columns.push({ field: null, title: c.text, x0: c.x0, x1: c.x1, up: c.up })
    }
    const split = columns.some((c) => /^SPT ./.test(c.title) && titleOf(c.title) === 'n')
    const named = columns.map((c) => ({ ...c, field: split && /^spt$/i.test(c.title) ? null : titleOf(c.title) }))
    named.forEach((c, k) => { if (named.filter((m, j) => j > k && m.x0 < c.x1 && c.x0 < m.x1 && m.x1 - m.x0 < c.x1 - c.x0).reduce((a, m) => a + (m.up && !c.up ? 2 : 1), 0) > 1) Object.assign(c, { over: true, field: null }) })
    const has = (f: Field) => named.some((c) => c.field === f)
    if ((has('soil') || has('symbol')) && (has('to') || has('depth') || has('thick'))) best = { columns: named, next: n + 1 }
  }
  return best
}

const UNITS = /^(-|%|m|mm|cm|nos?\.?|deg(ree)?s?\.?|°|[a-z]{1,3} ?\/ ?(cc|sq\.? ?c?m|cu\.? ?c?m|c?m[²³23]?)|kpa)$/i
/** A row of units under the titles belongs to them. */
function unitRow(h: { columns: Column[]; next: number }, rows: Cell[][]) {
  const row = rows[h.next]
  if (!row || row.length < 3 || !row.every((c) => UNITS.test(c.text.trim())) || !row.some((c) => c.text.trim() !== '-')) return h
  const columns = h.columns.map((c) => ({ ...c }))
  for (const c of row) { const k = under(columns, c); if (k?.field) k.title += ` ${c.text}` }
  return { columns, next: h.next + 1 }
}

/** The column a cell stands under. */
function under(columns: Column[], c: Cell): Column | null {
  const away = (k: Column) => Math.max(k.x0 - c.x1, c.x0 - k.x1, 0) + Math.abs(k.x0 + k.x1 - c.x0 - c.x1) / 1000
  const near = columns.filter((k) => !k.over).reduce((a, b) => (away(b) < away(a) ? b : a))
  return away(near) < 60 && !(Number.isInteger(c.x0) && c.x1 === c.x0 + 0.9 && away(near) > 0.5) ? near : null
}

/** go: the first row of a table that goes on from the page before. */
interface Row { go?: boolean; bore: string; from: number | null; to: number | null; depth: number | null; thick: number | null; said: string; symbol: string; cells: Partial<Record<Field, string>> }

function rowOf(columns: Column[], cells: Cell[]): Row {
  const got: Partial<Record<Field, string>> = {}
  for (const c of cells) {
    const f = under(columns, c)?.field
    if (f && !EMPTY.test(c.text.trim())) got[f] = got[f] ? `${got[f]} ${c.text.trim()}` : c.text.trim()
  }
  const number = (f: Field) => (got[f] === undefined ? null : only(got[f]!))
  const two = PAIR.exec(got.depth ?? ''), range = RANGE.exec(got.depth ?? '') ?? (two && Number(two[2]) > Number(two[1]) ? two : null)
  return {
    bore: got.bore ?? '', from: range ? Number(range[1]) : number('from'), to: range ? Number(range[2]) : number('to'), depth: range ? null : number('depth'), thick: number('thick'),
    said: got.soil ?? '', symbol: got.symbol ?? '', cells: got,
  }
}

/** Where one cell with words stands beside several rows, its words stand in the middle of them. So the middles tell which row each cell starts at. Null if they do not fit. */
function middles(rows: number[], words: number[]): number[] | null {
  const starts: number[] = [], pitch = (rows[0] - rows.at(-1)!) / Math.max(rows.length - 1, 1)
  let at = 0
  for (const y of words) {
    if (at >= rows.length) return null
    const end = rows.reduce((a, r, k) => (k >= at && Math.abs((rows[at] + r) / 2 - y) < Math.abs((rows[at] + rows[a]) / 2 - y) ? k : a), at)
    if (Math.abs((rows[at] + rows[end]) / 2 - y) > (words.length === 1 ? 0.6 : 0.3) * pitch) return null
    starts.push(at)
    at = end + 1
  }
  return at === rows.length && words.length < rows.length ? starts : null
}

const DEEP: Field[] = ['from', 'to', 'depth', 'thick']
/** Words that only say how a soil looks or feels, without naming it. */
const HOW = /^(?:(?:light|dark|yellow|brown|red|grey|gray|black|white|pale|whit)(?:d?ish)?|hard|(?:very )?(?:stiff|dense|loose|soft)|medium|very|fine|coarse|to|and|[\s,/&-])+$/i
const END = /\b(bore ?hole|boring|bh)\b.{0,20}\bterminat(ed|ion)\b|\bend of (the )?(bore|log)/i
const FOOTER = /^(note|remark|end of|termination|terminated|checked|prepared)/i
/** On a page the words for one layer can take several lines, above and below its numbers. Lines that stand close together are one text. */
function joinWords(columns: Column[], given: Cell[][]): Cell[][] {
  // "MI-" above the numbers and "MH" below them are one symbol.
  const alone = (r: Cell[]) => r[0]?.y !== undefined && r.every((c) => ['symbol', 'soil'].includes(under(columns, c)?.field ?? '')), rows = given.map((r) => [...r])
  for (const r of rows.filter(alone)) {
    for (const c of r.filter((k) => under(columns, k)?.field === 'symbol')) {
      const near = rows.filter((k) => k.length && !alone(k)).reduce((a: Cell[] | null, k) => (!a || Math.abs(k[0].y! - c.y!) < Math.abs(a[0].y! - c.y!) ? k : a), null)
      if (!near || Math.abs(near[0].y! - c.y!) > 3 * c.h!) continue
      r.splice(r.indexOf(c), 1)
      const own = near.find((k) => under(columns, k)?.field === 'symbol')
      if (own) own.text = `${own.text}${c.text}`; else near.push(c)
    }
  }
  const words = (c: Cell) => under(columns, c)?.field === 'soil'
  const lines = rows.flatMap((r, k) => r.filter(words).map((c) => ({ c, k }))).filter(({ c }) => c.y !== undefined && !FOOTER.test(c.text)).sort((a, b) => b.c.y! - a.c.y!)
  if (!lines.length) return rows.filter((r) => r.length)
  const numbers = rows.map((r) => r.filter((c) => !words(c))), data = rows.flatMap((_, k) => (numbers[k].length ? [k] : []))
  if (!data.length) return rows
  const tall = Math.max(...lines.map(({ c }) => c.h!))
  const gaps = lines.slice(1).map(({ c }, k) => lines[k].c.y! - c.y!)
  const lead = Math.min(...gaps.filter((g) => g > 1))
  const blocks: (typeof lines)[] = [[lines[0]]]
  gaps.forEach((g, k) => { if (lead <= 1.7 * tall && g <= 1.25 * lead) blocks.at(-1)!.push(lines[k + 1]); else blocks.push([lines[k + 1]]) })
  const texts = blocks.flatMap((b) => (b.length > 1 && b.every(({ k }) => numbers[k].length) ? b.map((one) => [one]) : [b]))
  const out = numbers.map((r) => [...r])
  const deep = data.filter((k) => numbers[k].some((c) => DEEP.includes(under(columns, c)?.field as Field) && /\d/.test(c.text)))
  const firsts = deep.length ? middles(deep.map((k) => numbers[k][0].y!), blocks.map((b) => (b[0].c.y! + b.at(-1)!.c.y!) / 2)) : null
  if (firsts) {
    blocks.forEach((b, n) => out[deep[firsts[n]]].push({ ...b[0].c, text: b.map(({ c }) => c.text).join(' ') }))
    return out.filter((r) => r.length)
  }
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

interface Draft { layer: Layer; said: string; symbol: string; ns: number[]; refused: boolean; lines: number; depths: number[] }

function boreOf(name: string, water: string, columns: Column[], rows: Row[]): Read | null {
  const notes: string[] = [], drafts: Draft[] = []
  const units = { cu: unitsOf(columns, 'cu'), unit: unitsOf(columns, 'unit'), mv: unitsOf(columns, 'mv') }
  const feet = /\b(ft|feet|foot)\b/.test(columns.filter((c) => ['from', 'to', 'depth', 'thick'].includes(c.field ?? '')).map((c) => plain(c.title)).join(' '))
  const long = feet ? 0.3048 : 1
  const placed = rows.filter((r) => r.to !== null || r.thick !== null)
  const samples = !placed.length && rows.some((r) => r.depth !== null && !r.said && !r.symbol)
  // Where the blows of a test stand beside their sum, three samples or more, the sum is the N-value.
  const blows = rows.flatMap((r) => { const v = r.cells.n?.trim().split(/\s+/).map(Number); return v && v.length > 2 && v.every((x) => x >= 0) ? [v] : [] })
  const summed = blows.length > 2 && blows.every((v) => v.slice(0, -1).some((a, i) => v.slice(i + 1, -1).some((b) => a + b === v.at(-1))))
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
    const same = now && ((r.go && r.said === now.said) || (!r.said && r.symbol !== '' && (r.symbol === now.symbol || (samples && !now.symbol))))
    if (d && same) d.symbol ||= r.symbol
    // The words can stand in the middle of their layer, below its first test.
    if (d && said && !d.said && !d.symbol && drafts.length === 1) Object.assign(d, { said, symbol: r.symbol })
    // "Brownish hard" on one line and "silty clay" on the next are one soil.
    else if (d && said && !same && r.said && HOW.test(d.said)) d.said += ` ${r.said}`
    else if (!d || (said && !same)) {
      d = { layer: { bottom: '', kind: '', n: '', cu: '', phi: '', unit: '', mv: '' }, said, symbol: r.symbol, ns: [], refused: false, lines: 1, depths: [] }
      drafts.push(d)
      if (r.from !== null && Math.abs(r.from * long - deep) > 0.011) notes.push(`Layer ${drafts.length} starts at ${text(r.from * long)} m in the file, but the one above it ends at ${text(deep)} m. The app takes it from ${text(deep)} m, so check that nothing is missing.`)
    }
    if (depth !== null) { deep = depth * long; d.layer.bottom = text(deep) }
    if (r.depth !== null) d.depths.push(r.depth * long)
    const n = (summed && /^\d+(\s+\d+){2,}$/.test(r.cells.n?.trim() ?? '') ? r.cells.n!.trim().split(/\s+/).at(-1)! : r.cells.n)?.replace(/^n\s*(?=[=>≥])/i, '').replace(/\s+[ox*•●]$/i, '') // a mark of the graph beside it
    if (n !== undefined) {
      const v = only(n)
      if (v !== null && v >= 0) { d.ns.push(v); if (/[>≥+]/.test(n)) notes.push(`Layer ${drafts.length}: N is "${n}" in the file. The app uses ${v}.`) }
      else if (/^r$|refus|rebound/i.test(n)) d.refused = true
      else if (/\d/.test(n)) notes.push(`Layer ${drafts.length}: the N-value "${n}" is not one number, so it was left out.`)
    }
    for (const f of ['cu', 'phi', 'unit', 'mv'] as const) {
      const cell = r.cells[f]
      if (cell === undefined) continue
      const v = only(cell), by = f === 'phi' ? 1 : units[f].by
      if (v === null || by === null) { if (v === null && /\d/.test(cell)) notes.push(`Layer ${drafts.length}: "${cell}" is not one number, so it was left out.`); continue }
      // No soil or rock weighs under 5 kN/m³, so such a number is in g/cc.
      const light = f === 'unit' && by === 1 && v < 5
      if (light) notes.push('The unit weight was in g/cc and is now in kN/m³.')
      const next = v * (light ? 9.81 : by)
      // Of several tests in one layer the weakest counts, and for the squeeze the largest.
      if (d.layer[f] !== '' && Number(d.layer[f]) !== Number(text(next, 3))) notes.push(`Layer ${drafts.length} has more than one ${{ cu: 'shear strength', phi: 'friction angle', unit: 'unit weight', mv: 'squeeze value' }[f]}. The ${f === 'mv' ? 'largest' : 'smallest'} is used.`)
      d.layer[f] = text(d.layer[f] === '' ? next : (f === 'mv' ? Math.max : Math.min)(Number(d.layer[f]), next), 3)
    }
  }
  // Words of a legend or a footer have no depth and no value. They aren't layers.
  const real = drafts.filter((d) => d.layer.bottom || d.depths.length || d.ns.length || d.refused || d.layer.cu || d.layer.phi || d.layer.unit)
  if (real.length > 1 && real.length < drafts.length) {
    const kept = notes.splice(0).flatMap((t) => {
      const id = /^Layer (\d+)/.exec(t), k = id ? real.indexOf(drafts[Number(id[1]) - 1]) : -1
      return !id ? [t] : k < 0 ? [] : [t.replace(id[0], `Layer ${k + 1}`)]
    })
    notes.push(...kept, `Words without a depth were left out: ${drafts.filter((d) => !real.includes(d)).map((d) => `"${d.said.slice(0, 40)}"`).slice(0, 4).join(', ')}. Compare the layers with the file.`)
    drafts.splice(0, drafts.length, ...real)
  }
  if (!drafts.length) return null
  if (samples) drafts.forEach((d, k) => {
    // Samples only: the soil changed somewhere between two of them.
    const last = d.depths.at(-1), next = drafts[k + 1]?.depths[0]
    if (d.layer.bottom || last === undefined) return
    // One last sample, just under the soil above it: that soil then ends at its own last sample.
    const final = k === drafts.length - 2 && drafts[k + 1].depths.length === 1
    d.layer.bottom = text(final ? last : next ?? last)
  })
  if (samples) notes.push('The file gives depths of samples, not where one soil ends. The app ends each layer at the first sample of the next soil, and the last layer at the last sample. Correct this if the report says it better.')
  drafts.forEach((d, k) => {
    const l = d.layer, id = `Layer ${k + 1}`
    l.kind = kindOf(d.said) || (/rock|stone/i.test(d.said) ? '' : kindOf(d.symbol))
    if (l.kind === 'rock') l.n = l.cu = l.phi = l.unit = l.mv = ''
    else if (d.ns.length) {
      l.n = String(Math.min(...d.ns))
      if (new Set(d.ns).size > 1) notes.push(`${id} has the N-values ${d.ns.join(', ')}. The smallest is used.`)
    }
    if (d.refused) notes.push(`${id} says that the test was refused. That is not a number, so it was left out.`)
    if (l.kind && !isClay(l.kind)) l.mv = ''
    if ((l.kind && !sticks(l.kind)) || (l.kind === 'silt' && !Number(l.cu))) l.cu = ''
    if (l.kind && !isSand(l.kind)) l.phi = ''
  })
  if (!placed.length && !samples && rows.some((r) => r.depth !== null)) notes.push('The file gives one depth for each layer. The app takes it as the bottom of the layer. If it is the depth of a sample, correct it.')
  const cone = columns.find((c) => /dcpt|cone/i.test(c.title))
  if (cone) notes.push('The blow counts in this table come from a cone test (DCPT), not from the standard test (SPT). The two are not the same number, so they were left out. Ask who made the report for N-values, or for the safe pressure.')
  if (feet) notes.push('The depths were in feet and are now in metres.')
  for (const f of ['cu', 'unit', 'mv'] as const) if (units[f].note && rows.some((r) => r.cells[f] !== undefined)) notes.push(units[f].note)
  if (drafts.some((d) => d.layer.cu)) notes.push('Shear strength must be the undrained one, cu. Check that the report means that by its cohesion.')
  if (drafts.length > MOST_LAYERS) notes.push(`The file has ${drafts.length} layers. The app takes the first ${MOST_LAYERS}.`)
  const kept = drafts.slice(0, MOST_LAYERS)
  return { bore: { name, place: '', date: '', water, layers: layersText(kept.map((d) => d.layer)) }, said: kept.map((d) => d.said), notes: [...new Set(notes)] }
}

const NAME = /\b(?:bh|bore ?hole)\s*(?:no\.?|number|id)?\s*[-:. ]*\s*([a-z]?-?\d+[a-z]?)\b/i
const nameIn = (rows: Cell[][]) => {
  // "Bore Hole" in one box and its number in the box below.
  for (const [k, row] of rows.entries()) {
    const box = row.length > 1 && row.find((c) => c.y !== undefined && /^(bh|bore ?hole)( ?(no|number)\.?)?$/i.test(c.text))
    const id = box && rows.slice(k + 1, k + 4).flat().find((c) => c.x0 < box.x1 && box.x0 < c.x1 && /^[a-z]{0,2}-?\d+[a-z]?$/i.test(c.text))
    if (id) return `BH-${id.text.replace(/^bh-?/i, '').toUpperCase()}`
  }
  for (const row of [...rows].reverse()) { const m = NAME.exec(row.map((c) => c.text).join(' ')); if (m) return `BH-${m[1].replace(/^-/, '').toUpperCase()}` } return '' }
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

/** A list of boreholes with the depth of the water in each, which reports often print apart. */
function waterList(pages: Page[]): Map<string, string> {
  const out = new Map<string, string>()
  for (const { rows } of pages) {
    for (let k = 0; k < rows.length; k++) {
      if (!rows[k].some((c) => /depth.*water|water.*(depth|table|level)/i.test(c.text)) || rows[k].some((c) => c.text.length > 60)) continue
      for (const r of rows.slice(k + 1, k + 60)) {
        const id = r.length === 2 ? nameIn([[r[0]]]) : '', v = id ? only(r[1].text) : null
        if (v !== null && v <= 50) out.set(id, text(v))
        else if (out.size) break
      }
    }
  }
  return out
}

/** Prose and lists of numbers can look like a table. Depths go down the page and stand in most rows. */
function real(rows: Row[], page: boolean): boolean {
  if (!page) return true
  const deep = rows.flatMap((r) => { const v = r.to ?? r.depth ?? r.thick; return v === null ? [] : [v] })
  const thick = rows.some((r) => r.thick !== null)
  return deep.length >= Math.max(1, rows.length / 3) && deep.at(-1)! <= 200 && (thick || deep.every((v, k) => !k || v >= deep[k - 1]))
    && rows.some((r) => kindOf(r.said) || kindOf(r.symbol) || /rock|soil|strata|murr?um/i.test(r.said)) && rows.every((r) => r.said.length < 200)
}

/** The rest of a table on the next page, which often has no titles of its own. Null if the page shows something else. */
function goesOn(of: { columns: Column[]; rows: Row[] }, rows: Cell[][]): { rows: Row[]; ended: boolean } | null {
  const depth = (r: Row) => r.to ?? r.depth, last = of.rows.findLast((r) => depth(r) !== null)
  if (!last || rows.some((r) => r[0]?.y === undefined)) return null
  const stop = rows.findIndex((r) => END.test(r.map((c) => c.text).join(' '))), body = stop < 0 ? rows : rows.slice(0, stop)
  const whole = (cells: Cell[]) => { const r = rowOf(of.columns, cells), d = depth(r); return d !== null && d > (depth(last) ?? 0) && (r.said !== '' || r.symbol !== '') }
  const first = body.findIndex(whole)
  if (first < 0) return null
  const next = depth(rowOf(of.columns, body[first]))!
  const mine = joinWords(of.columns, body.slice(first)).map((cells) => rowOf(of.columns, cells))
  // The next layer follows on closely. A new list, say of tests, starts at the top again or jumps.
  return next - depth(last)! <= 6 && mine.filter((r) => depth(r) !== null).length > 1 && real(mine, true) ? { rows: mine, ended: stop >= 0 } : null
}

/** Every borehole that the pages of a file show. */
export function readBores(pages: Page[]): Read[] {
  const found: { name: string; water: string; columns: Column[]; rows: Row[]; pages: number[]; sheet: string }[] = []
  let open = null as { of: (typeof found)[number]; page: number } | null // the table that the last page ended with
  for (const [at0, { name: sheet, rows }] of pages.entries()) {
    const tables: { at: number; next: number; columns: Column[] }[] = []
    for (let k = 0; k < rows.length; k++) {
      // A heading above the table can look like a title, so the start with the most columns counts.
      const count = (h: ReturnType<typeof header>) => new Set(h?.columns.map((c) => c.field).filter(Boolean)).size
      const titled = (h: ReturnType<typeof header>) => (h?.columns.some((c) => c.up) ? h.columns.filter((c) => c.field).length : 0)
      const starts = Array.from({ length: Math.min(HEADER_ROWS, rows.length - k) }, (_, n) => ({ at: k + n, h: header(rows, k + n) }))
      const { at, h } = starts.reduce((a, b) => (count(b.h) > count(a.h) || (count(b.h) === count(a.h) && titled(b.h) > titled(a.h)) ? b : a))
      if (h && starts[0].h) { const whole = unitRow(h, rows); tables.push({ at, ...whole }); k = whole.next - 1 }
    }
    if (!tables.length && open?.page === at0 - 1) {
      const more = goesOn(open.of, rows)
      if (more) { open.of.rows.push({ ...more.rows[0], go: true }, ...more.rows.slice(1)); open.of.pages.push(at0 + 1); open = more.ended ? null : { ...open, page: at0 } }
    }
    tables.forEach((t, n) => {
      const before = rows.slice(n ? tables[n - 1].next : 0, t.at + 1), below = rows.slice(t.next, tables[n + 1]?.at)
      // What stands under "borehole terminated at" is a page number or a caption.
      const end = t.columns.some((c) => c.field === 'bore') ? -1 : below.findIndex((r) => END.test(r.map((c) => c.text).join(' ')))
      const after = end > 0 ? below.slice(0, end) : below
      const page = after.some((r) => r[0]?.y !== undefined)
      const data = joinWords(t.columns, after).map((cells) => rowOf(t.columns, cells))
      const groups = new Map<string, Row[]>()
      let id = ''
      for (const r of data) { id = r.bore || id; groups.set(id, [...(groups.get(id) ?? []), r]) }
      for (const [key, mine] of groups) {
        if (!real(mine, page)) continue
        const title = key ? (/^\d+$/.test(key) ? `BH-${key}` : key) : nameIn(before) || nameIn([[{ text: sheet, x0: 0, x1: 1 }]])
        const water = groups.size > 1 ? '' : waterIn(before) || waterIn(below)
        const last = found.find((f) => page && title && f.name === title), depth = (r: Row | undefined) => r?.to ?? r?.depth ?? null
        const [end, first] = [depth(last?.rows.findLast((r) => depth(r) !== null)), depth(mine.find((r) => depth(r) !== null))]
        const goes = last && end !== null && first !== null && first > end
        if (goes) { last.rows.push({ ...mine[0], go: true }, ...mine.slice(1)); last.water ||= water; last.pages.push(at0 + 1) }
        else found.push({ name: title, water, columns: t.columns, rows: mine, pages: [at0 + 1], sheet })
        open = page && groups.size === 1 && n === tables.length - 1 && after === below ? { of: goes ? last : found.at(-1)!, page: at0 } : null
      }
    })
  }
  const waters = waterList(pages)
  const read = found.flatMap((f) => { const r = boreOf(f.name.slice(0, 40), f.water || (waters.get(f.name) ?? ''), f.columns, f.rows); return r ? [{ ...r, pages: [...new Set(f.pages)], sheet: f.sheet }] : [] })
  // Reports print a borehole as a log and again in a summary. The one that says more counts.
  const says = (r: Read) => r.bore.layers.split(/[;,\n]/).filter((v) => v.trim()).length / Math.max(r.said.length, 1)
  const out = read.filter((r, k) => !r.bore.name || !read.some((o, j) => j !== k && o.bore.name === r.bore.name && (says(o) > says(r) || (says(o) === says(r) && j < k))))
  for (const r of out) {
    const twin = read.find((o) => o !== r && o.bore.name !== '' && o.bore.name === r.bore.name)
    if (twin) { r.bore.water ||= twin.bore.water; r.notes.push(`${r.bore.name} stands in the file more than once. The table that says the most is used.`) }
  }
  if (out.length > MOST_BORES) out[0].notes.unshift(`The file has ${out.length} boreholes. The app takes the first ${MOST_BORES}.`)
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
/** A PDF whose pages can be shown beside the boxes. scans: the pages that are pictures, without text. */
export interface Report { pages: number; scans: number[]; draw: (n: number, turn: number, on: HTMLCanvasElement) => Promise<void> }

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

export interface Piece { str: string; x: number; y: number; width: number; height: number; /** 1: written upwards, -1: downwards */ turn?: 1 | -1 }

/** A page whose words mostly run up or down was put in sideways. This turns it. */
function upright(items: Piece[]): Piece[] {
  const count = (t: Piece['turn']) => items.filter((i) => i.turn === t).reduce((a, i) => a + i.str.trim().length, 0)
  const flat = count(undefined), side = count(1) > count(-1) ? 1 : -1
  if (count(side) <= 1.5 * flat) return items
  // Text that runs upwards on the page runs to the right after a turn to the right.
  return items.map((i) => ({ ...i, x: side * i.y, y: -side * i.x, turn: i.turn === side ? undefined : i.turn ? undefined : side === 1 ? -1 : 1 }))
}

/** Titles written upwards, each as one cell at the foot of its band of titles. */
function sideTitles(items: Piece[]): { cell: Cell; top: number }[] {
  interface Line { text: string; x: number; lo: number; hi: number; h: number; turn: 1 | -1 }
  const lines: Line[] = []
  for (const i of [...items].sort((a, b) => a.turn! - b.turn! || a.turn! * (a.y - b.y))) {
    const lo = i.turn === 1 ? i.y : i.y - i.width, hi = lo + i.width
    const on = lines.find((l) => l.turn === i.turn && Math.abs(l.x - i.x) < 0.5 * l.h && (i.turn === 1 ? lo - l.hi : l.lo - hi) < 0.8 * l.h && (i.turn === 1 ? lo - l.hi : l.lo - hi) > -0.3 * l.h)
    if (on) { on.text += ((i.turn === 1 ? lo - on.hi : on.lo - hi) > 0.12 * on.h ? ' ' : '') + i.str; on.lo = Math.min(on.lo, lo); on.hi = Math.max(on.hi, hi) }
    else lines.push({ text: i.str, x: i.x, lo, hi, h: i.height, turn: i.turn! })
  }
  const titles: (Line & { last: number })[] = []
  for (const l of lines.sort((a, b) => a.turn * a.x - b.turn * b.x)) {
    // A unit in brackets ends a title.
    const t = titles.find((k) => !k.text.endsWith(')') && k.turn === l.turn && Math.abs(l.x - k.last) <= 1.3 * k.h && l.lo < k.hi && k.lo < l.hi)
    if (t) { t.text += ` ${l.text}`; t.lo = Math.min(t.lo, l.lo); t.hi = Math.max(t.hi, l.hi); t.last = l.x }
    else titles.push({ ...l, last: l.x })
  }
  return titles.map((t) => {
    const [a, b] = [Math.min(t.x, t.last), Math.max(t.x, t.last)]
    return { cell: { text: t.text.replace(/\s+/g, ' ').trim(), x0: t.turn === 1 ? a - t.h : a, x1: t.turn === 1 ? b : b + t.h, y: t.lo, h: t.h, up: true }, top: t.hi }
  })
}

/** Some programs write the numbers of several columns as one piece of text. */
function apartOf(i: Piece): Piece[] {
  const words = i.str.trim().split(/\s+/)
  if (words.length < 2 || !(words.every((w) => AMOUNT.test(w)) || words.every((w) => w === '-'))) return [i]
  let at = 0
  return words.map((str) => {
    const k = i.str.indexOf(str, at), wide = i.width / i.str.length
    at = k + str.length
    return { ...i, str, x: i.x + k * wide, width: str.length * wide }
  })
}

const AMOUNT = /^[<>≥]?-?\d+(\.\d+)?$/
/** Pieces of text on a page of a PDF, put together to lines and cells. y grows upwards. */
export function pageRows(given: Piece[]): Cell[][] {
  // Bold letters are often made by printing the same words twice.
  const all: Piece[] = []
  for (const i of upright(given.filter((p) => p.str.trim()))) if (!all.some((k) => k.str === i.str && Math.abs(k.x - i.x) < 1 && Math.abs(k.y - i.y) < 1)) all.push(i)
  const lines: { y: number; items: Piece[] }[] = []
  for (const it of all.filter((i) => !i.turn).flatMap(apartOf).sort((a, b) => b.y - a.y)) {
    const line = lines.at(-1)
    if (line && Math.abs(line.y - it.y) <= Math.max(2, 0.4 * it.height)) line.items.push(it)
    else lines.push({ y: it.y, items: [it] })
  }
  let rows = lines.map(({ items: line }) => {
    const cells: Cell[] = []
    let before = ''
    for (const it of line.sort((a, b) => a.x - b.x)) {
      const last = cells.at(-1), gap = last ? it.x - last.x1! : Infinity
      const apart = gap > 0.12 * it.height && AMOUNT.test(it.str.trim()) && AMOUNT.test(before) // two numbers side by side are two cells
      if (last && gap < 0.45 * it.height && !apart) { last.text += (gap > 0.12 * it.height ? ' ' : '') + it.str; last.x1 = it.x + it.width }
      else cells.push({ text: it.str, x0: it.x, x1: it.x + it.width, y: it.y, h: it.height })
      before = it.str.trim()
    }
    return cells.map((c) => ({ ...c, text: c.text.replace(/\s+/g, ' ').trim() }))
  })
  const bands: { lo: number; hi: number; cells: Cell[] }[] = []
  for (const { cell, top } of sideTitles(all.filter((i) => i.turn))) {
    const on = bands.find((b) => cell.y! < b.hi && b.lo < top)
    if (on) { on.cells.push(cell); on.lo = Math.min(on.lo, cell.y!); on.hi = Math.max(on.hi, top) } else bands.push({ lo: cell.y!, hi: top, cells: [cell] })
  }
  for (const b of bands.filter((k) => k.cells.length > 1)) {
    // Numbers among the titles belong to a graph.
    rows = rows.map((r) => (r[0].y! < b.hi && r[0].y! > b.lo - 0.8 * r[0].h! ? r.filter((c) => !AMOUNT.test(c.text)) : r)).filter((r) => r.length)
    const at = rows.findIndex((r) => r[0].y! < b.lo - 0.8 * r[0].h!)
    rows.splice(at < 0 ? rows.length : at, 0, b.cells.map((c) => ({ ...c, y: b.lo })))
  }
  return rows
}

/** The text of one page as it is seen, with the turn of the page taken into account. */
export function piecesOf(items: { str: string; transform: number[]; width: number; height: number }[], view: number[], high: number): Piece[] {
  return items.map((i) => {
    const [a, b, , , e, f] = i.transform, along = [view[0] * a + view[2] * b, view[1] * a + view[3] * b]
    const steep = Math.abs(along[1]) > 2 * Math.abs(along[0])
    return { str: i.str, x: view[0] * e + view[2] * f + view[4], y: high - (view[1] * e + view[3] * f + view[5]), width: i.width, height: i.height || 8, ...(steep ? { turn: along[1] < 0 ? 1 as const : -1 as const } : {}) }
  })
}

async function openPdf(bytes: Uint8Array<ArrayBuffer>) {
  const pdf = await import('pdfjs-dist/legacy/build/pdf.mjs')
  pdf.GlobalWorkerOptions.workerSrc = new URL('pdfjs-dist/legacy/build/pdf.worker.min.mjs', import.meta.url).href
  return await pdf.getDocument({ data: bytes }).promise
}

async function pdfPages(bytes: Uint8Array<ArrayBuffer>): Promise<{ pages: Page[]; report: Report }> {
  const doc = await openPdf(bytes), pages: Page[] = []
  for (let n = 1; n <= Math.min(doc.numPages, 200); n++) {
    const page = await doc.getPage(n), { items } = await page.getTextContent(), view = page.getViewport({ scale: 1 })
    pages.push({ name: '', rows: pageRows(piecesOf(items.flatMap((i) => ('str' in i ? [i] : [])), view.transform, view.height)) })
  }
  return {
    pages, report: {
      pages: doc.numPages, scans: pages.flatMap((p, k) => (p.rows.length ? [] : [k + 1])),
      async draw(n, turn, on) {
        const page = await doc.getPage(n), size = page.getViewport({ scale: 1, rotation: page.rotate + turn })
        const view = page.getViewport({ scale: Math.min(1600 / size.width, 3), rotation: page.rotate + turn })
        on.width = view.width; on.height = view.height
        await page.render({ canvas: on, viewport: view }).promise
      },
    },
  }
}

/** "13, 15 to 21" */
export const pageList = (list: number[]) => list.reduce((a: number[][], n) => { if (a.at(-1)?.at(-1) === n - 1) a.at(-1)!.push(n); else a.push([n]); return a }, []).map((r) => (r.length > 2 ? `${r[0]} to ${r.at(-1)}` : r.join(', '))).join(', ')

/** What a file says. With a PDF comes the report itself, to look at. */
export async function readFile(file: File): Promise<{ got: Read[]; report?: Report; error?: string }> {
  if (file.size > 6e7) throw new Unreadable('This file is larger than 60 MB. Keep only the pages with the borehole tables.')
  const bytes = new Uint8Array(await file.arrayBuffer()), kind = /\.(\w+)$/.exec(file.name)?.[1].toLowerCase() ?? ''
  if (kind === 'xls') throw new Unreadable('This is the old Excel format. Open it in Excel, save it as .xlsx or .csv, and try again.')
  let pages: Page[], report: Report | undefined
  try {
    if (kind === 'pdf') ({ pages, report } = await pdfPages(bytes))
    else pages = kind === 'xlsx' || kind === 'xlsm' ? await xlsxPages(bytes) : [{ name: '', rows: csvRows(new TextDecoder().decode(bytes).replace(/^\uFEFF/, '')) }]
  } catch (e) {
    throw e instanceof Unreadable ? e : new Unreadable('The app could not open this file. It may be damaged or locked with a password.')
  }
  const got = readBores(pages)
  for (const r of got) {
    const at = kind === 'pdf' ? `, page ${pageList(r.pages ?? [])}` : r.sheet ? `, sheet ${r.sheet}` : ''
    r.bore = { ...r.bore, file: `${file.name.slice(0, 60)}${at}`, read: r.bore.layers }
  }
  if (got.length) return { got, report }
  const none = 'No table of layers was found. It needs a row of titles with a depth and a soil description, and the layers below it.'
  if (!report) throw new Unreadable(none)
  const scans = report.scans
  return { got, report, error: !scans.length ? none : `${scans.length === report.pages ? 'Every page of this report is a picture' : `Pages ${pageList(scans)} of this report are pictures`}, which the app cannot read. Type the layers yourself, with the page in view below.` }
}

export const TEMPLATE = `${['Borehole', 'From (m)', 'To (m)', 'Soil description', 'SPT N', 'cu (kN/m2)', 'Friction angle (deg)', 'Unit weight (kN/m3)', 'mv (m2/MN)'].join(',')}\r\n`
