// Where the parts of a designed building stand on its plan, for drawings of it.

import type { BuildingBeam, BuildingDesign, BuildingInput } from './api'
import { floorName } from './grid'

export const onColumns = (b: BuildingBeam): b is Extract<BuildingBeam, { from: unknown }> => 'from' in b

/** m from the first grid line to line k. */
export const gridAt = (gaps: number[], k: number) => gaps.slice(0, k).reduce((a, b) => a + b, 0)

/** Storeys whose slab has the same beams and columns under it share one drawing. */
export function layouts(design: BuildingDesign) {
  const { beams, columns, stairs, tall } = design.loads
  const seen = new Map<string, number[]>()
  for (let k = 1; k <= tall.length; k++) {
    const key = JSON.stringify([beams.filter((b) => b.levels.some((l) => l.level === k)).map((b) => b.id), columns.filter((c) => c.storeys.length >= k).map((c) => c.id),
      stairs.filter((s) => s.levels.some((l) => l.level === k)).map((s) => s.id)])
    seen.set(key, [...(seen.get(key) ?? []), k])
  }
  return [...seen.values()]
}

export function storeyNames(storeys: number[]): string {
  const list = storeys.map((k) => floorName(k).toLowerCase())
  return `${list.length > 1 ? `${list.slice(0, -1).join(', ')} and ${list.at(-1)}` : list[0]} floor${list.length > 1 ? 's' : ''}`
}

/** Every grid line in m from the first. */
export const gridLines = (gaps: number[]) => Array.from({ length: gaps.length + 1 }, (_, k) => gridAt(gaps, k))

/** x and y of both ends in m, or null where the beam is not on this storey. */
export function beamEnds(b: BuildingBeam, input: BuildingInput, storey: number): [number, number, number, number] | null {
  const X = (k: number) => gridAt(input.xs, k)
  const Y = (k: number) => gridAt(input.ys, k)
  if (onColumns(b)) return [X(b.from[0]), Y(b.from[1]), X(b.to[0]), Y(b.to[1])]
  const cut = b.cuts.find((c) => c.level === storey)
  if (!cut) return null
  const [x, y] = [X(b.bay[0]), Y(b.bay[1])]
  const [dx, dy] = [X(cut.room[1][0] + 1) - x, Y(cut.room[1][1] + 1) - y]
  return cut.dir === 'x' ? [x, y + cut.share * dy, x + dx, y + cut.share * dy] : [x + cut.share * dx, y, x + cut.share * dx, y + dy]
}

/** The grid lines with columns on them, and the outermost two. */
export const columnLines = (design: BuildingDesign, input: BuildingInput, axis: 0 | 1) =>
  [...new Set([0, (axis ? input.ys : input.xs).length, ...design.loads.columns.map((c) => c.at[axis])])].sort((a, b) => a - b)
