/** Layers of soil from a borehole, as typed. The engine's rules are in borehole.py. Kept apart from the boxes, so that a file can fill them later. */
export interface Layer { bottom: string; kind: string; n: string; cu: string; phi: string; unit: string }
export type LayerInput = [number | null, string, number | null, number | null, number | null, number | null]

export const LAYER_KINDS: Record<string, string> = {
  fill: 'Filled ground', softClay: 'Soft clay', clay: 'Clay', stiffClay: 'Stiff clay', blackCotton: 'Black cotton soil',
  silt: 'Silt or very fine sand', looseSand: 'Loose sand', sand: 'Sand', gravel: 'Gravel', rock: 'Rock',
}
export const isClay = (kind: string) => ['softClay', 'clay', 'stiffClay', 'blackCotton'].includes(kind)
export const isSand = (kind: string) => ['silt', 'looseSand', 'sand', 'gravel'].includes(kind)
const FIELDS = ['bottom', 'kind', 'n', 'cu', 'phi', 'unit'] as const

export const layersOf = (text: string): Layer[] => (text || '').split(';').filter(Boolean).map((row) => {
  const cells = row.split(',')
  return Object.fromEntries(FIELDS.map((f, k) => [f, cells[k] ?? ''])) as unknown as Layer
})
export const layersText = (list: Layer[]) => list.map((l) => FIELDS.map((f) => l[f]).join(',')).join(';')
/** For the engine. A strength that does not belong to the kind of soil is left out. */
export const layersInput = (text: string): LayerInput[] => layersOf(text).map((l) => {
  const n = (v: string) => (v === '' ? null : Number(v))
  return [n(l.bottom), l.kind, n(l.n), isClay(l.kind) ? n(l.cu) : null, isSand(l.kind) ? n(l.phi) : null, n(l.unit)]
})

/** What is wrong with the layers, or not known, in plain words. problems stop them from being used; gaps do not. */
export function reviewLayers(list: Layer[]): { problems: string[]; gaps: string[] } {
  const problems: string[] = [], gaps: string[] = []
  let last = 0
  list.forEach((l, k) => {
    const name = `Layer ${k + 1}`, bottom = Number(l.bottom)
    if (!l.bottom) problems.push(`${name}: how deep does it go?`)
    else if (bottom <= last) problems.push(`${name} must end deeper than ${last} m, where the one above it ends.`)
    else if (bottom > 80) problems.push(`${name}: at most 80 m.`)
    const range = (v: string, low: number, high: number, what: string) => { if (v !== '' && !(Number(v) >= low && Number(v) <= high)) problems.push(`${name}: ${what} must be ${low} to ${high}.`) }
    range(l.n, 0, 200, 'the N-value')
    if (isClay(l.kind)) range(l.cu, 5, 500, 'the shear strength')
    if (isSand(l.kind)) range(l.phi, 20, 45, 'the friction angle')
    range(l.unit, 13, 24, 'the unit weight')
    if (isClay(l.kind) && !l.cu) gaps.push(`${name} has no shear strength, so piles get nothing from it.`)
    if (isSand(l.kind) && !l.phi && !l.n) gaps.push(`${name} has no N-value or friction angle, so piles get nothing from it.`)
    if (l.kind === 'fill') gaps.push(`${name} is fill, which carries nothing and can drag on piles.`)
    last = Math.max(last, bottom || 0)
  })
  return { problems, gaps }
}
