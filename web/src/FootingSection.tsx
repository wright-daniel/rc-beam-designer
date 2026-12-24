import type { BuildingLoads, Part } from './api'
import { cutOf, draw, level } from './footingSection'
import type { Grid } from './grid'

const ANCHOR = { left: 'start', center: 'middle', right: 'end' } as const

/** A footing cut through, with its heights from the ground. */
export function FootingSection({ part, loads, grid }: { part: Part; loads: BuildingLoads; grid: Grid }) {
  const cut = cutOf(part, loads, grid.xs, grid.ys)
  if (!cut) return null
  const p = draw(cut, { top: cut.columns.length > 1 })
  return (
    <details className="footing-cut" open>
      <summary>Footing cut through</summary>
      <svg viewBox={`0 0 ${p.w} ${p.h}`} role="img" aria-label={`Section of the footing. Top ${level(cut.top)}, underside ${level(cut.bottom)}, ${cut.thick} mm thick, ${cut.wide} mm wide.`}>
        {p.boxes.map((b, n) => <rect key={n} className={b.ink} x={b.x} y={b.y} width={b.w} height={b.h} />)}
        {p.lines.map((l, n) => <line key={n} className={l.ink} x1={l.at[0]} y1={l.at[1]} x2={l.at[2]} y2={l.at[3]} />)}
        {p.texts.map((t, n) => <text key={n} x={t.x} y={t.y} textAnchor={ANCHOR[t.align]}>{t.text}</text>)}
      </svg>
      <p className="row-note">Heights are from the ground, which is 0. The footing depth you type is down to the underside of the footing. The thickness comes from its design. Under it lies {Math.round(cut.bottom - cut.bed)} mm of plain levelling concrete.{p.stretched && ' Heights are drawn larger than widths.'}</p>
    </details>
  )
}
