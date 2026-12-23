import type { BuildingLoads, Part } from './api'

/** How a part is shown on the plan, in 3D and in lists. */
export type Look = 'ok' | 'mine' | 'check' | 'fail' | 'wait'

export const LOOK_NAMES: Record<Look, string> = {
  ok: 'Software’s size, passes', mine: 'Your size, passes', check: 'Needs a closer look', fail: 'Does not pass', wait: 'Being checked',
}
/** The same colours as --st-* in App.css. */
export const LOOK_COLOURS: Record<Look, number> = { ok: 0x2f9e5b, mine: 0x8b5cf6, check: 0xe0a100, fail: 0xd63a2f, wait: 0x9aa4b2 }

export const partKey = (kind: Part['kind'], id: string, storey?: number) => `${kind} ${id}${storey ? ` ${storey}` : ''}`

/** Every part by its key. Empty while a change is being checked. */
export type Parts = Map<string, Part>
export const partsOf = (list: Part[]): Parts => new Map(list.flatMap((p) => (p.columns ?? [null]).map((c) => [c ? partKey(p.kind, `${c}/f`) : partKey(p.kind, p.id, p.storey), p] as const)))

/** Every footing once, as edges on the plan in m: from its design, or a rough square until that is there. */
export function footingsOf(columns: BuildingLoads['columns'], parts: Parts | null, at: (c: BuildingLoads['columns'][number]) => [number, number]) {
  const seen = new Set<Part>()
  return columns.flatMap((c) => {
    const part = parts?.get(partKey('footing', `${c.id}/f`))
    if (part && seen.has(part)) return []
    if (part) seen.add(part)
    const [x, y] = at(c), half = c.footing.side / 2000
    const [x1, y1, x2, y2] = part?.rect ?? [x - half, y - half, x + half, y + half]
    return [{ id: c.id, part, x: x1, y: y1, w: x2 - x1, h: y2 - y1 }]
  })
}

export const lookOf = (p: Part | undefined): Look => (!p ? 'wait' : p.state !== 'ok' ? p.state : p.mine ? 'mine' : 'ok')
