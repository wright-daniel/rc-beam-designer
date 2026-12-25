import type { BuildingDesign, BuildingInput } from './api'

/** Designs a whole building, or null if nobody waits for it any more. */
export type Design = (b: BuildingInput) => Promise<BuildingDesign | null>
type Change = Partial<BuildingInput>
export interface Fresh { set: Change; design: BuildingDesign }

/** Parts that fail. An estimate still has to be proved, but it is not a failure. */
export const failing = (d: BuildingDesign) => d.parts.filter((p) => p.state !== 'ok' && !p.estimate)

/** How deep the footings must go to lie under every lift pit, in m, or 0 if none is in the way. */
export const pitDepth = (d: BuildingDesign) => Math.max(0, ...d.parts.map((p) => p.needs ?? 0))

/** The design with footings under the lift pits. Deeper footings can grow, so it looks again. */
export async function underPits(b: BuildingInput, set: Change, design: Design): Promise<Fresh | null> {
  let got = await design({ ...b, ...set })
  for (let turn = 0; got && pitDepth(got) && turn < 3; turn += 1) {
    set = { ...set, footDepth: pitDepth(got) }
    got = await design({ ...b, ...set })
  }
  return got && { set, design: got }
}

/** A pile load typed from a soil report belongs to the site, not to the building that stood there before. */
const proved = (b: BuildingInput) => b.foot === 'pile' && !!b.pileSafe
const plain = (b: BuildingInput) => b.lifts.map((l) => l.slice(0, 5))
const walled = (b: BuildingInput) => b.lifts.some((l) => l[5] === 'concrete')

/** Footings under the columns, joined or as a raft only where they have to be, and brick round the lifts. */
export const ordinary = (b: BuildingInput): Change => ({ foot: 'auto', ...(walled(b) ? { lifts: plain(b) } : {}) })

/** The foundation of a new plan, whatever the building before it stood on: the ordinary one if it passes,
 * then the lift walls that were there, and piles only if nothing nearer the surface carries it. */
export async function freshFoundation(b: BuildingInput, design: Design): Promise<Fresh | null> {
  if (proved(b)) return underPits(b, {}, design)
  const first = ordinary(b)
  const best = await underPits(b, first, design)
  if (!best || !failing(best.design).length) return best
  const others: Change[] = [...(walled(b) ? [{ foot: 'auto' }] : []),
    ...(failing(best.design).some((p) => p.kind === 'footing') && b.soilKind !== 'rock' ? [{ ...first, foot: 'pile' }] : [])]
  let chosen = best
  for (const other of others) {
    const got = await underPits(b, other, design)
    if (!got) return null
    if (failing(got.design).length < failing(chosen.design).length) chosen = got
    if (!failing(chosen.design).length) break
  }
  return chosen
}

/** What the building stands on, in a few words. */
export function standsOn({ loads, parts }: BuildingDesign): string {
  if (loads.raft === 'piles') return 'One slab on piles'
  if (loads.raft && loads.raft !== 'impossible') return 'Raft'
  if (loads.piles) return 'Piles'
  const shared = parts.filter((p) => p.kind === 'footing' && (p.columns?.length ?? 0) > 1).length
  return shared ? `Footings, ${shared} of them shared` : 'Separate footings'
}

const NAMES: Record<string, string> = { slab: 'slab', balcony: 'balcony', beam: 'beam', column: 'column', footing: 'footing', tie: 'ground beam', stair: 'stair', lift: 'lift', core: 'lift wall', tank: 'water tank' }

/** Which parts fail, and why the first one does. */
export function whyFails(d: BuildingDesign): string {
  const bad = failing(d)
  if (!bad.length) return ''
  const kinds = [...new Set(bad.map((p) => p.kind))].map((k) => { const n = bad.filter((p) => p.kind === k).length; return `${n} ${NAMES[k]}${n > 1 ? 's' : ''}` })
  return `${kinds.join(', ')}. ${bad[0].reason}`
}

/** Why a new building stands on piles, or nothing if it does not. */
export function whyPiles({ loads }: BuildingDesign): string {
  if (!loads.piles) return ''
  const { sbc, source } = loads.ground
  return `It stands on piles, because the building is too heavy for footings or a raft on soil that carries ${sbc} kN/m²${source === 'assumed' ? '. That value is only assumed: type the one from a soil report, as firmer soil may need no piles' : ''}.`
}
