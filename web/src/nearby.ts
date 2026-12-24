/** Sizes close to the one in use, in mm. */
export function nearby(kind: 'beam' | 'column', size: number[], auto: number[]): number[][] {
  const [low, high] = kind === 'column' ? [300, 1200] : [250, 1200]
  const list = kind === 'column' ? [[size[0] - 50], [size[0] + 50], [size[0] + 100], auto]
    : [[size[0], size[1] - 50], [size[0], size[1] + 50], [size[0], size[1] + 100], [size[0] < 300 ? 300 : size[0] + 50, size[1] - 50], auto]
  const seen = new Set([size.join()])
  return list.filter((s) => {
    const fine = s.at(-1)! >= low && s.at(-1)! <= high && s[0] <= 1200 && (kind === 'column' || s[0] <= s[1])
    if (!fine || seen.has(s.join())) return false
    seen.add(s.join())
    return true
  })
}
