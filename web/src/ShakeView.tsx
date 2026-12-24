import { useEffect, useMemo, useRef, useState } from 'react'
import type { ComponentProps } from 'react'
import type { BuildingDesign, Part } from './api'
import { Motion, enlarge } from './bend'
import { floorName } from './grid'
import Scene from './Scene'
import { fmt } from './shared'
import { LOOK_NAMES, lookOf } from './status'

const SPEEDS: [number, string][] = [[0.125, 'Very slow'], [0.25, 'Slow'], [0.5, 'Half speed'], [1, 'Real time']]
const NAME: Partial<Record<Part['kind'], string>> = { beam: 'Beam', column: 'Column', footing: 'Footing', core: 'Lift walls' }

/** The 3D view. With a design, the calculated earthquake moves the building. */
export default function ShakeView({ design, onShow, ...view }: ComponentProps<typeof Scene> & { design: BuildingDesign | null; onShow: (p: Part) => void }) {
  const [motion] = useState(() => new Motion())
  const both = design?.loads.frame!.sway.directions
  const shake = useMemo(() => (both ? { x: { picture: both.x.picture!, push: both.x.push }, y: { picture: both.y.picture!, push: both.y.push }, motion } : null), [both, motion])
  return (
    <>
      <Scene {...view} shake={shake} />
      {design && <Panel design={design} onShow={onShow} heights={view.heights} motion={motion} />}
    </>
  )
}

/** The buttons and figures of the earthquake. */
function Panel({ design, onShow, heights, motion }: { design: BuildingDesign; onShow: (p: Part) => void; heights: number[]; motion: Motion }) {
  const { directions, limit } = design.loads.frame!.sway
  const high = heights.reduce((a, b) => a + b, 0)
  const usual = enlarge(Math.max(...(['x', 'y'] as const).map((d) => directions[d].storeys.at(-1)!.far)) / 1000, high)
  const [dir, setDir] = useState<'x' | 'y'>(() => (directions.y.drift > directions.x.drift ? 'y' : 'x'))
  const [playing, setPlaying] = useState(() => !window.matchMedia('(prefers-reduced-motion: reduce)').matches)
  const [speed, setSpeed] = useState(0.25)
  const [back, setBack] = useState(false)
  const [own, setOwn] = useState<number | null>(null)
  const slider = useRef<HTMLInputElement>(null)
  const larger = own ?? usual
  const one = directions[dir]
  useEffect(() => { motion.set({ dir, larger, playing, speed, back, period: one.period }) }, [dir, larger, playing, speed, back, one.period, motion])
  useEffect(() => {
    motion.onAt((at) => { if (slider.current) slider.current.value = String(Math.round(at * 100)) })
    return () => motion.onAt(null)
  }, [motion])
  function put(at: number) {
    setPlaying(false)
    motion.put(at)
  }
  const worst = one.storeys.reduce((a, b) => (b.ratio > a.ratio ? b : a))
  const roof = one.storeys.at(-1)!
  const share = worst.ratio / limit
  const bad = design.parts.filter((p) => p.state !== 'ok').length
  const hard = design.parts.filter((p) => NAME[p.kind] && p.use !== null).sort((a, b) => b.use! - a.use!).slice(0, 4)
  return (
      <div className="shake">
        <div className="view-switch small" role="group" aria-label="Way the ground shakes">
          <button type="button" aria-pressed={dir === 'x'} onClick={() => setDir('x')}>Shake across</button>
          <button type="button" aria-pressed={dir === 'y'} onClick={() => setDir('y')}>Shake down the plan</button>
        </div>
        <div className="shake-row">
          <button type="button" onClick={() => setPlaying(!playing)}>{playing ? 'Pause' : 'Play'}</button>
          <button type="button" className="secondary" aria-pressed={back} onClick={() => setBack(!back)}>Reverse</button>
          <label>Speed <select value={speed} onChange={(e) => setSpeed(Number(e.target.value))}>{SPEEDS.map(([v, name]) => <option key={v} value={v}>{name}</option>)}</select></label>
        </div>
        <label className="shake-slide">Position
          <input ref={slider} type="range" min={-100} max={100} defaultValue={0} onChange={(e) => put(Number(e.target.value) / 100)} />
        </label>
        <label className="shake-slide">Movement shown {fmt(larger, 0)} times larger
          <input type="range" min={0} max={100} value={Math.round((100 * Math.log(larger)) / Math.log(4 * usual + 1))} onChange={(e) => setOwn(Math.max(1, Math.round((4 * usual + 1) ** (Number(e.target.value) / 100))))} />
        </label>
        <dl className="shake-facts">
          <div><dt>Roof moves</dt><dd>{fmt(roof.far, 1)} mm to each side</dd></div>
          <div><dt>Most bent floor</dt><dd>{floorName(worst.level)}: {fmt(worst.move, 1)} mm over its height</dd></div>
          <div><dt>Limit for that</dt><dd>{fmt(limit * 1000 * heights[worst.level - 1], 1)} mm, so {fmt(100 * share, 0)}% is used{share > 1 ? '. Too much' : ''}</dd></div>
          <div><dt>Push at the ground</dt><dd>{fmt(one.base, 0)} kN</dd></div>
          <div><dt>Checks</dt><dd className={bad ? 'too-small' : ''}>{bad ? `${bad} of ${design.parts.length} parts need attention` : `All ${design.parts.length} parts pass`}</dd></div>
        </dl>
        {hard.length > 0 && <>
          <p className="row-note">Closest to their limit, under all loads together. Tap to see why.</p>
          <div className="picks">{hard.map((p) => <button key={`${p.kind} ${p.id}`} type="button" className={lookOf(p)} title={LOOK_NAMES[lookOf(p)]} onClick={() => onShow(p)}>{NAME[p.kind]} {p.id.replace(/\/.*/, '')}: {fmt(100 * p.use!, 0)}%</button>)}</div>
        </>}
        <p className="row-note">This shows the calculated response to the earthquake push in the Indian code (IS 1893). It is not a recording or a simulation of a real earthquake. The code uses a reduced push and lets the bars stretch, so a strong earthquake can move the building several times as far. Red arrows are the push on each floor. The pale frame is where the building stands.</p>
      </div>
  )
}
