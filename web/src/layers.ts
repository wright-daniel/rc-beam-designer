/** Layers of soil from a borehole, as typed. The engine's rules are in borehole.py. Kept apart from the boxes, so that a file can fill them later. */
export interface Layer { bottom: string; kind: string; n: string; cu: string; phi: string; unit: string; mv: string }
export type LayerInput = [number | null, string, number | null, number | null, number | null, number | null, (number | null)?]

export const LAYER_KINDS: Record<string, string> = {
  fill: 'Filled ground', softClay: 'Soft clay', clay: 'Clay', stiffClay: 'Stiff clay', blackCotton: 'Black cotton soil',
  silt: 'Silt or very fine sand', looseSand: 'Loose sand', sand: 'Sand', gravel: 'Gravel', rock: 'Rock',
}
export const isClay = (kind: string) => ['softClay', 'clay', 'stiffClay', 'blackCotton'].includes(kind)
export const isSand = (kind: string) => ['silt', 'looseSand', 'sand', 'gravel'].includes(kind)
/** Soil that can stick: clay, and silt with clay in it. */
export const sticks = (kind: string) => isClay(kind) || kind === 'silt'
const FIELDS = ['bottom', 'kind', 'n', 'cu', 'phi', 'unit', 'mv'] as const

export const layersOf = (text: string): Layer[] => (text || '').split(';').filter(Boolean).map((row) => {
  const cells = row.split(',')
  return Object.fromEntries(FIELDS.map((f, k) => [f, cells[k] ?? ''])) as unknown as Layer
})
export const layersText = (list: Layer[]) => list.map((l) => FIELDS.map((f) => l[f]).join(',').replace(/,$/, l.mv ? ',' : '')).join(';')
/** For the engine. A strength that does not belong to the kind of soil is left out. */
export const layersInput = (text: string): LayerInput[] => layersOf(text).map((l) => {
  const n = (v: string) => (v === '' ? null : Number(v))
  const row: LayerInput = [n(l.bottom), l.kind, n(l.n), sticks(l.kind) ? n(l.cu) : null, isSand(l.kind) ? n(l.phi) : null, n(l.unit)]
  if (isClay(l.kind) && l.mv) row[6] = n(l.mv)
  return row
})

/** What is wrong with the layers, or not known, in plain words. problems stop them from being used; gaps do not. */
export function reviewLayers(list: Layer[]): { problems: string[]; gaps: string[] } {
  const problems: string[] = [], gaps: string[] = []
  let last = 0
  list.forEach((l, k) => {
    const name = `Layer ${k + 1}`, bottom = Number(l.bottom)
    if (!LAYER_KINDS[l.kind]) problems.push(`${name}: choose the kind of soil.`)
    if (!l.bottom) problems.push(`${name}: how deep does it go?`)
    else if (bottom <= last) problems.push(`${name} must end deeper than ${last} m, where the one above it ends.`)
    else if (bottom > 80) problems.push(`${name}: at most 80 m.`)
    const range = (v: string, low: number, high: number, what: string) => { if (v !== '' && !(Number(v) >= low && Number(v) <= high)) problems.push(`${name}: ${what} must be ${low} to ${high}.`) }
    range(l.n, 0, 200, 'the N-value')
    if (sticks(l.kind)) range(l.cu, 5, 500, 'the shear strength')
    if (isSand(l.kind)) range(l.phi, l.kind === 'silt' && l.cu ? 0 : 20, 45, 'the friction angle')
    range(l.unit, 13, 24, 'the unit weight')
    if (isClay(l.kind)) range(l.mv, 0.01, 5, 'the squeeze mv')
    if (isClay(l.kind) && !l.mv) gaps.push(`${name} has no squeeze value mv, so its slow sinking is not counted.`)
    if (isClay(l.kind) && !l.cu) gaps.push(`${name} has no shear strength, so piles get nothing from it.`)
    if (isSand(l.kind) && !l.phi && !l.n && !(l.kind === 'silt' && l.cu)) gaps.push(`${name} has no N-value or friction angle, so piles get nothing from it.`)
    if (l.kind === 'fill') gaps.push(`${name} is fill, which carries nothing and can drag on piles.`)
    last = Math.max(last, bottom || 0)
  })
  return { problems, gaps }
}

/** Where a borehole stands on the plan, as the user sees it. */
export const PLACES: Record<string, string> = { tl: 'Top left', t: 'Top middle', tr: 'Top right', l: 'Middle left', m: 'Middle', r: 'Middle right', bl: 'Bottom left', b: 'Bottom middle', br: 'Bottom right' }

/** One borehole as typed. The first one lives in the old boxes `layers` and `water`, so that saved buildings keep working. */
export interface Bore {
  name: string; place: string; date: string; water: string; layers: string
  /** Read from a file: its name with the page or sheet, and the layers as they were read, to see what was changed by hand. */
  file?: string; read?: string
}
export type BoreInput = { name: string | null; place: string | null; water: number | null; layers: LayerInput[] }
type Boxes = Record<string, string>

export function boresOf(f: Boxes): Bore[] {
  let more: Partial<Bore>[] = []
  try { const got: unknown = JSON.parse(f.bores || '[]'); if (Array.isArray(got)) more = got } catch { /* not ours */ }
  const text = (v: unknown) => (typeof v === 'string' ? v : '')
  return [{ name: f.boreName || '', place: f.borePlace || '', date: f.boreDate || '', water: f.water || '', layers: f.layers || '', file: f.boreFile || '', read: f.boreRead || '' },
    ...more.slice(0, 19).map((o) => ({ name: text(o.name), place: text(o.place), date: text(o.date), water: text(o.water), layers: text(o.layers), file: text(o.file), read: text(o.read) }))]
}
export const boresForm = ([first, ...more]: Bore[]): Boxes => ({
  boreName: first.name, borePlace: first.place, boreDate: first.date, water: first.water, layers: first.layers, boreFile: first.file ?? '', boreRead: first.read ?? '', bores: more.length ? JSON.stringify(more) : '',
})
export const boreName = (o: Bore, k: number) => o.name || `Borehole ${k + 1}`
/** For the engine: the boreholes after the first. */
export const boresInput = (f: Boxes): BoreInput[] => boresOf(f).map((o, k) => ({ name: boreName(o, k), place: o.place || null, water: o.water ? Number(o.water) : null, layers: layersInput(o.layers) })).slice(1).filter((o) => o.layers.length)

const CELL: Record<string, Exclude<keyof Layer, 'bottom' | 'kind'>> = { 'N-value': 'n', 'Shear strength': 'cu', 'Friction angle': 'phi', 'Squeeze mv': 'mv', 'Unit weight': 'unit' }
/** Where a typed value of a layer came from: a page of a file, or the user. what: its name in ground_advice.py. */
export function sourceOf(o: Bore, layer: number, what: string): string {
  if (!o.file || !o.read) return 'typed by you'
  const [now, was] = [layersOf(o.layers), layersOf(o.read)], f = CELL[what]
  const same = now.length === was.length && now[layer - 1]?.bottom === was[layer - 1]?.bottom && (!f || Number(now[layer - 1][f]) === Number(was[layer - 1][f]))
  return same ? o.file : `changed by you; read from ${o.file}`
}
