const step = (v: number) => 50 * Math.round(v / 50)

/** Columns close to this one: a little smaller and larger, and the same area with other sides. First across the plan, then down it. */
function columnSizes([b, D]: number[], auto: number[]): number[][] {
  const thin = Math.max(300, Math.min(b, D) - (b === D ? 100 : 0))
  const long = Math.max(step((b * D) / thin), thin + 150)
  const turned = b === D ? [[thin, long], [long, thin]] : [[D, b], [step(Math.sqrt(b * D)), step(Math.sqrt(b * D))]]
  return [[b - 50, D - 50], [b + 50, D + 50], [b + 100, D + 100], ...turned, auto]
    .filter((s) => Math.min(...s) >= 300 && Math.max(...s) <= 1200 && Math.min(...s) >= 0.45 * Math.max(...s)) // IS 13920 Cl. 7.1
}

const beamSizes = ([b, D]: number[], auto: number[]) => [[b, D - 50], [b, D + 50], [b, D + 100], [b < 300 ? 300 : b + 50, D - 50], auto]
  .filter((s) => s[1] >= 250 && s[1] <= 1200 && s[0] <= s[1])

/** Sizes close to the one in use, in mm. */
export function nearby(kind: 'beam' | 'column', size: number[], auto: number[]): number[][] {
  const seen = new Set([size.join()])
  return (kind === 'column' ? columnSizes : beamSizes)(size, auto).filter((s) => {
    if (seen.has(s.join())) return false
    seen.add(s.join())
    return true
  })
}
