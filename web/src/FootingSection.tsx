import type { BuildingLoads, Part } from './api'
import { PictureView } from './BarDrawing'
import { cutOf, draw, level } from './footingSection'
import type { Grid } from './grid'

/** A footing cut through, with its heights from the ground. */
export function FootingSection({ part, loads, grid }: { part: Part; loads: BuildingLoads; grid: Grid }) {
  const cut = cutOf(part, loads, grid.xs, grid.ys)
  if (!cut) return null
  const p = draw(cut, { top: cut.columns.length > 1 })
  return (
    <details className="footing-cut" open>
      <summary>{cut.raft ? 'Raft' : cut.piles ? 'Pile cap' : 'Footing'} cut through</summary>
      <PictureView picture={p} label={`Section of the ${cut.raft ? 'raft' : cut.piles ? 'pile cap' : 'footing'}. Top ${level(cut.top)}, underside ${level(cut.bottom)}, ${cut.thick} mm thick, ${cut.wide} mm wide.`} />
      <p className="row-note">Heights are from the ground, which is 0. The footing depth you type is down to the underside{cut.raft ? ' of the raft' : cut.piles ? ' of the cap' : ' of the footing'}. The thickness comes from its design. Under it lies {Math.round(cut.bottom - cut.bed)} mm of plain levelling concrete.{cut.piles && ` The piles go on for ${cut.piles.length} m below the cap.`}{p.stretched && ' Heights are drawn larger than widths.'}</p>
    </details>
  )
}
