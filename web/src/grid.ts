import type { Form } from './shared'

/** Gaps between column lines (m) and the bays without a slab. */
export interface Grid { xs: number[]; ys: number[]; off: number[][] }

export interface Pick { kind: 'slab' | 'beam' | 'column'; id: string }

export const MAX_BAYS = 8

/** Column names as on a drawing: letters across, numbers down. */
export const nodeName = (i: number, j: number) => `${String.fromCharCode(65 + i)}${j + 1}`

const numbers = (s: string) => (s ?? '').split(',').map(Number).filter((n) => n > 0).slice(0, MAX_BAYS)

/** The form keeps the grid as text, like every other box, so it is saved the same way. */
export function gridOf(f: Form): Grid {
  const xs = numbers(f.xs), ys = numbers(f.ys)
  const grid = { xs: xs.length ? xs : [4], ys: ys.length ? ys : [4] }
  const off = (f.off ?? '').split(';').filter(Boolean).map((p) => p.split(',').map(Number)).filter(([i, j]) => i < grid.xs.length && j < grid.ys.length)
  return { ...grid, off: off.length < grid.xs.length * grid.ys.length ? off : [] }
}

export const gridText = (g: Grid): Form => ({ xs: g.xs.join(','), ys: g.ys.join(','), off: g.off.map((o) => o.join(',')).join(';') })
