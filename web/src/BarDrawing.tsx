import type { BuildingLoads, Part } from './api'
import { drawingOf } from './barDrawing'
import type { Drawing } from './barDrawing'
import type { Picture } from './footingSection'

const ANCHOR = { left: 'start', center: 'middle', right: 'end' } as const

/** A drawing of boxes, lines, bars and words. */
export function PictureView({ picture: p, label }: { picture: Picture; label: string }) {
  return (
    <svg viewBox={`0 0 ${p.w} ${p.h}`} role="img" aria-label={label}>
      {p.boxes.map((b, n) => <rect key={n} className={b.ink} x={b.x} y={b.y} width={b.w} height={b.h} />)}
      {p.lines.map((l, n) => <line key={n} className={l.ink} x1={l.at[0]} y1={l.at[1]} x2={l.at[2]} y2={l.at[3]} />)}
      {p.dots?.map((d, n) => <circle key={n} className={`dot ${d.ink}`} cx={d.x} cy={d.y} r={d.r} />)}
      {p.texts.map((t, n) => <text key={n} x={t.x} y={t.y} textAnchor={ANCHOR[t.align]}>{t.text}</text>)}
      {p.marks?.map((m, n) => <g key={n} className="mark"><circle cx={m.x} cy={m.y} r={6.5} /><text x={m.x} y={m.y + 3.2} textAnchor="middle">{m.n}</text></g>)}
    </svg>
  )
}

/** The bars of a beam or a column: from the side, cut through, and what each number means. */
export function BarDrawingView({ drawing: d }: { drawing: Drawing }) {
  return (
    <>
      <PictureView picture={d.picture} label={`${d.name} with its bars: ${d.list.join('. ')}`} />
      <ol className="bar-list">{d.list.map((t) => <li key={t}>{t}</li>)}</ol>
      <p className="row-note">{d.note}</p>
    </>
  )
}

/** The same as a card of a design page. */
export function BarsCard({ drawing }: { drawing: Drawing | null }) {
  return drawing && <section className="card bar-drawing"><h2>Where the bars go</h2><BarDrawingView drawing={drawing} /></section>
}

/** The same for a part of the building, to fold away. */
export function PartBars({ part, loads }: { part?: Part; loads: BuildingLoads }) {
  const drawing = part && drawingOf(part, loads)
  if (!drawing) return null
  return <details className="footing-cut" open><summary>Drawing of the bars</summary><BarDrawingView drawing={drawing} /></details>
}
