import type { Part } from './api'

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
export const partsOf = (list: Part[]): Parts => new Map(list.map((p) => [partKey(p.kind, p.id, p.storey), p]))

/** Side of a footing in m, as a square of the same area: from its design, or `rough` until that is there. */
export function footingSide(p: Part | undefined, rough: number): number {
  const [l, b] = (p?.size ?? '').split(' × ').map(parseFloat)
  return l && b ? Math.sqrt(l * b) / 1000 : rough / 1000
}

export const lookOf = (p: Part | undefined): Look => (!p ? 'wait' : p.state !== 'ok' ? p.state : p.mine ? 'mine' : 'ok')
