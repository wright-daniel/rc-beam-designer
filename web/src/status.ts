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

/** The outer edge of a slab made of rectangles that lie side by side, as lines from one point to another. */
export function edgeOf(shape: [number, number, number, number][]): [number, number, number, number][] {
  const out: [number, number, number, number][] = []
  for (const [along, across] of [[0, 1], [1, 0]]) {
    const cuts = [...new Set(shape.flatMap((r) => [r[along], r[along + 2]]))].sort((a, b) => a - b)
    for (const at of new Set(shape.flatMap((r) => [r[across], r[across + 2]]))) {
      let open: [number, number, number, number] | null = null
      cuts.slice(1).forEach((z, n) => {
        const mid = (cuts[n] + z) / 2
        const inside = (v: number) => shape.some((r) => r[along] < mid && r[along + 2] > mid && r[across] < v && r[across + 2] > v)
        if (inside(at - 1e-4) === inside(at + 1e-4)) { open = null; return }
        if (open) { open[along + 2] = z; return }
        open = along === 0 ? [cuts[n], at, z, at] : [at, cuts[n], at, z]
        out.push(open)
      })
    }
  }
  return out
}

/** Every footing once, as rectangles on the plan in m: from its design, or a rough square until that is there. */
export function footingsOf(columns: BuildingLoads['columns'], parts: Parts | null, at: (c: BuildingLoads['columns'][number]) => [number, number]) {
  const seen = new Set<Part>()
  return columns.flatMap((c) => {
    const part = parts?.get(partKey('footing', `${c.id}/f`))
    if (part && seen.has(part)) return []
    if (part) seen.add(part)
    const [x, y] = at(c), half = c.footing.side / 2000
    const pieces = part?.shape ?? [part?.rect ?? [x - half, y - half, x + half, y + half]]
    return pieces.map(([x1, y1, x2, y2], n) => ({ id: c.id, key: `${c.id}/${n}`, part, x: x1, y: y1, w: x2 - x1, h: y2 - y1 }))
  })
}

/** The lift, or its concrete walls if those are worse off. */
export function liftPart(parts: Parts | null, id: string): Part | undefined {
  const [lift, core] = [parts?.get(partKey('lift', id)), parts?.get(partKey('core', id.replace(/e$/, 'w')))]
  return core && core.state !== 'ok' && lift?.state !== 'fail' ? core : lift
}
export const lookOf = (p: Part | undefined): Look => (!p ? 'wait' : p.state !== 'ok' ? p.state : p.mine ? 'mine' : 'ok')
