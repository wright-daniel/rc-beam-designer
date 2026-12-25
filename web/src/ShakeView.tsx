import { useEffect, useMemo, useRef, useState } from 'react'
import type { ComponentProps } from 'react'
import { softSoil } from './api'
import type { BuildingDesign, BuildingInput, Impact, Impacts, SoftSoil } from './api'
import { Motion, enlarge, enlargeBoth } from './bend'
import { floorName } from './grid'
import { BANDS, FLOW, bandOf, css, flowColour, pushDown, ranked, standOn, titleOf, usedOn } from './impact'
import type { Band, Order } from './impact'
import type { Pick } from './grid'
import Scene, { BESIDE } from './Scene'
import SoftGround from './SoftGround'
import { fmt } from './shared'

const SPEEDS: [number, string][] = [[0.125, 'Very slow'], [0.25, 'Slow'], [0.5, 'Half speed'], [1, 'Real time']]
const MANY: Record<Impact['kind'], string> = { beam: 'Beams', column: 'Columns', core: 'Lift walls', footing: 'Foundations' }
type Mode = 'move' | 'use' | 'flow' | 'storey' | 'soil'
const MODES: Record<Mode, string> = { move: 'Movement', use: 'Most affected parts', flow: 'Where the push goes', storey: 'Most bent floor', soil: 'If the soil gives way' }
type Way = 'x' | 'y'
const ALONG: Record<Way, string> = { x: 'across', y: 'down the plan' }

/** The 3D view. With a design, the calculated earthquake moves the building. */
export default function ShakeView({ design, impact, onShow, input, onFeet, ...view }: ComponentProps<typeof Scene> & { design: BuildingDesign | null; impact: Impacts | null; onShow: (p: Pick, level: number) => void; input: () => BuildingInput; onFeet: (feet: 'held' | 'soil') => void }) {
  const [motion] = useState(() => new Motion())
  const both = design?.loads.frame!.sway.directions
  const [mode, setMode] = useState<Mode>('move')
  const [got, setGot] = useState<{ of: BuildingDesign; look: SoftSoil | null } | null>(null)
  const soft = mode === 'soil' && got?.of === design ? got!.look : undefined
  const shake = useMemo(() => {
    if (!both) return null
    const two = soft?.picture
    return { x: { picture: two?.soft.x ?? both.x.picture!, push: both.x.push }, y: { picture: two?.soft.y ?? both.y.picture!, push: both.y.push }, motion, beside: two?.held }
  }, [both, motion, soft])
  const asking = mode === 'soil'
  useEffect(() => {
    if (!asking || !design || got?.of === design && got.look) return
    let live = true
    softSoil(input(), () => live).then((look) => { if (live && look) setGot({ of: design, look }) }).catch(() => { if (live) setGot({ of: design, look: null }) })
    return () => { live = false }
  // The form belongs to the design that is shown.
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [asking, design])
  const [chosen, setDir] = useState<Way | null>(null)
  const dir = chosen ?? (both && both.y.drift > both.x.drift ? 'y' : 'x')
  const worst = both?.[dir].storeys.reduce((a, b) => (b.ratio > a.ratio ? b : a)).level
  const known = useMemo(() => new Map<string, Impact>(impact?.parts.flatMap((x) => (x.kind === 'footing' ? standOn(x) : [x.id.replace(/\/.*/, '')]).map((id) => [`${x.kind} ${id}`, x] as const))), [impact])
  /** Footings of one column are found by that column, as a tap on them is. */
  const heat = useMemo(() => {
    const uses = soft?.uses
    if (uses) return (part: Pick, on: number, footing: boolean) => {
      const x = uses[`${footing ? 'footing' : part.kind} ${part.id}`]
      return BANDS[bandOf(x && (x.levels && !footing ? x.levels[on] : x.use), x?.state === 'fail')].colour
    }
    if (!both || !impact || mode === 'move' || mode === 'soil') return null
    const find = (part: Pick, footing: boolean) => (part.kind === 'lift' ? known.get(`core ${part.id.replace(/e$/, 'w')}`) : known.get(`${footing ? 'footing' : part.kind} ${part.id}`))
    if (mode === 'flow') {
      const most = both[dir].push.map((_, k) => Math.max(...impact.parts.map((x) => x.carries?.[dir][k] ?? 0)))
      return (part: Pick, on: number, footing: boolean) => {
        const x = find(part, footing)
        return x?.carries ? flowColour(x.carries[dir][on - 1] / (most[on - 1] || 1)) : x?.kind === 'core' ? FLOW.deep : FLOW.none
      }
    }
    return (part: Pick, on: number, footing: boolean) => {
      const x = find(part, footing)
      return BANDS[bandOf(x && (footing ? x.quake : usedOn(x, on)), x?.state === 'fail')].colour
    }
  }, [both, impact, mode, dir, known, soft])
  const alone = useMemo(() => (mode === 'storey' && worst ? view.heights.map((_, k) => k + 1).filter((n) => n !== worst) : null), [mode, worst, view.heights])
  return (
    <>
      <Scene {...view} hidden={alone ?? view.hidden} heat={heat ?? view.heat} shake={shake} />
      {design && <Panel design={design} impact={impact} mode={mode} onMode={setMode} dir={dir} onDir={setDir} onShow={onShow} picked={view.picked} heights={view.heights} motion={motion} soft={soft} onFeet={onFeet} />}
    </>
  )
}

const Legend = ({ marks }: { marks: [string, string][] }) => <p className="heat-key">{marks.map(([colour, name]) => <span key={name}><i style={{ background: colour }} />{name}</span>)}</p>
const USE_KEY = (Object.keys(BANDS) as Band[]).map((b) => [css(BANDS[b].colour), BANDS[b].name] as [string, string])

/** The buttons and figures of the earthquake. */
function Panel({ design, impact, mode, onMode, dir, onDir, onShow, picked, heights, motion, soft, onFeet }: {
  design: BuildingDesign; impact: Impacts | null; mode: Mode; onMode: (m: Mode) => void; dir: Way; onDir: (d: Way) => void
  onShow: (p: Pick, level: number) => void; picked: Pick | null; heights: number[]; motion: Motion; soft: SoftSoil | null | undefined; onFeet: (feet: 'held' | 'soil') => void
}) {
  const { directions, limit } = design.loads.frame!.sway
  const high = heights.reduce((a, b) => a + b, 0)
  const roofs = soft?.cases?.map((c) => c.roof / 1000)
  const usual = roofs ? enlargeBoth(Math.max(...roofs), roofs[0], high) : enlarge(Math.max(...(['x', 'y'] as const).map((d) => directions[d].storeys.at(-1)!.far)) / 1000, high)
  const [playing, setPlaying] = useState(() => !window.matchMedia('(prefers-reduced-motion: reduce)').matches)
  const [speed, setSpeed] = useState(0.25)
  const [back, setBack] = useState(false)
  const [own, setOwn] = useState<number | null>(null)
  const slider = useRef<HTMLInputElement>(null)
  const larger = own ?? usual
  const one = directions[dir]
  const period = Math.max(one.period, ...(soft?.cases ?? []).map((c) => c.period?.[dir] ?? 0))
  useEffect(() => { motion.set({ dir, larger, playing, speed, back, period }) }, [dir, larger, playing, speed, back, period, motion])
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
  const waiting = <p className="row-note" role="status">Working out what the earthquake asks of each part…</p>
  function pick(x: Impact, storey: number) {
    setPlaying(false)
    onDir(x.way)
    const id = x.kind === 'footing' ? standOn(x)[0] : x.id.replace(/\/.*/, '')
    onShow(x.kind === 'core' ? { kind: 'lift', id: id.replace(/w$/, 'e') } : { kind: x.kind === 'footing' ? 'column' : x.kind, id }, storey)
  }
  return (
      <div className="shake">
        <div className="view-switch small" role="group" aria-label="What the earthquake view shows">
          {(Object.keys(MODES) as Mode[]).map((m) => <button key={m} type="button" aria-pressed={mode === m} onClick={() => onMode(m)}>{MODES[m]}</button>)}
        </div>
        <div className="view-switch small" role="group" aria-label="Way the ground shakes">
          <button type="button" aria-pressed={dir === 'x'} onClick={() => onDir('x')}>Shake across</button>
          <button type="button" aria-pressed={dir === 'y'} onClick={() => onDir('y')}>Shake down the plan</button>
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
        {(mode === 'move' || mode === 'storey') && (
          <dl className="shake-facts">
            {mode === 'move' && <div><dt>Roof moves</dt><dd>{fmt(roof.far, 1)} mm to each side</dd></div>}
            <div><dt>Most bent floor</dt><dd>{floorName(worst.level)}: {fmt(worst.move, 1)} mm over its height</dd></div>
            <div><dt>Limit for that</dt><dd>{fmt(limit * 1000 * heights[worst.level - 1], 1)} mm, so {fmt(100 * share, 0)}% is used{share > 1 ? '. Too much' : ''}</dd></div>
            {mode === 'move' && <>
              <div><dt>Push at the ground</dt><dd>{fmt(one.base, 0)} kN</dd></div>
              <div><dt>Twisting</dt><dd>{one.twist > 1.01 ? `One side of a floor moves up to ${fmt(one.twist, 2)} times as far as the other${one.twist > 1.5 ? ', more than the 1.5 that counts as regular' : ''}` : 'Both sides of each floor move alike'}</dd></div>
              <div><dt>Checks</dt><dd className={bad ? 'too-small' : ''}>{bad ? `${bad} of ${design.parts.length} parts need attention` : `All ${design.parts.length} parts pass`}</dd></div>
            </>}
          </dl>
        )}
        {mode === 'storey' && <p className="row-note">Only this floor is shown. The colours are how much of its strength each part uses there in an earthquake.</p>}
        {(mode === 'use' || mode === 'storey') && (impact ? <>
          <Legend marks={USE_KEY} />
          <Ranking key={mode === 'storey' ? worst.level : 'all'} impact={impact} storey={mode === 'storey' ? worst.level : undefined} picked={picked} onPick={pick} />
        </> : waiting)}
        {mode === 'soil' && soft?.uses && <Legend marks={[[css(BESIDE), 'Blue outline: feet held firmly'], ...USE_KEY]} />}
        {mode === 'soil' && <SoftGround look={soft} onFeet={onFeet} onShow={(p, on) => { setPlaying(false); onShow(p, on) }} />}
        {mode === 'flow' && (impact ? <Flow design={design} impact={impact} dir={dir} onPick={pick} /> : waiting)}
        <p className="row-note">This shows the calculated response to the earthquake push in the Indian code (IS 1893). It is not a recording or a simulation of a real earthquake. The code uses a reduced push and lets the bars stretch, so a strong earthquake can move the building several times as far. Red arrows are the push on each floor.{soft?.picture ? '' : ' The pale frame is where the building stands.'}</p>
      </div>
  )
}

/** The parts the earthquake asks most of. */
function Ranking({ impact, storey, picked, onPick }: { impact: Impacts; storey?: number; picked: Pick | null; onPick: (x: Impact, storey: number) => void }) {
  const [order, setOrder] = useState<Order>('most')
  const [kind, setKind] = useState<Impact['kind'] | 'all'>('all')
  const [count, setCount] = useState(6)
  const rows = ranked(impact.parts, order, kind, storey)
  const kinds = (Object.keys(MANY) as Impact['kind'][]).filter((k) => ranked(impact.parts, 'most', k, storey).length)
  return (
    <>
      <div className="shake-row">
        <label>Show <select value={kind} onChange={(e) => { setKind(e.target.value as Impact['kind'] | 'all'); setCount(6) }}><option value="all">All kinds</option>{kinds.map((k) => <option key={k} value={k}>{MANY[k]}</option>)}</select></label>
        <label>First <select value={order} onChange={(e) => setOrder(e.target.value as Order)}><option value="most">Closest to the limit</option><option value="adds">Changed most by the earthquake</option></select></label>
      </div>
      <ol className="ranking">
        {rows.slice(0, count).map((x) => {
          const use = storey === undefined ? x.quake : usedOn(x, storey)!, on = storey ?? x.storey, id = x.kind === 'footing' ? standOn(x)[0] : x.id.replace(/\/.*/, '')
          const open = picked?.id === (x.kind === 'core' ? id.replace(/w$/, 'e') : id) && picked.kind === (x.kind === 'core' ? 'lift' : x.kind === 'footing' ? 'column' : x.kind)
          return (
            <li key={`${x.kind} ${x.id}`}>
              <button type="button" aria-pressed={open} style={{ borderLeftColor: css(BANDS[bandOf(use, x.state === 'fail')].colour) }} onClick={() => onPick(x, on)}>
                <strong>{titleOf(x)}</strong> <span className="ranking-use">{fmt(100 * use, 0)}%</span>
                <small>{x.kind === 'footing' ? '' : `${floorName(on)} floor. `}{storey === undefined ? `${x.governs}, shaking ${ALONG[x.way]}. ` : ''}Without an earthquake: {fmt(100 * x.steady, 0)}%.{x.state === 'ok' ? '' : ' A check needs attention.'}</small>
              </button>
            </li>
          )
        })}
      </ol>
      {rows.length > count && <button type="button" className="link" onClick={() => setCount(count + 12)}>Show more ({rows.length - count} left)</button>}
      <p className="row-note">A percentage is how much of its strength a part uses at the earthquake loads of the code. Up to 100% passes. It is not the chance that the part gets damaged. Tap a part to stop the movement and see why.</p>
    </>
  )
}

/** The push from the roof down to the ground, and the columns that take most of it. */
function Flow({ design, impact, dir, onPick }: { design: BuildingDesign; impact: Impacts; dir: Way; onPick: (x: Impact, storey: number) => void }) {
  const one = design.loads.frame!.sway.directions[dir]
  const rows = pushDown(one.push)
  const columns = impact.parts.filter((x) => x.carries)
  return (
    <>
      <Legend marks={[[css(FLOW.deep), 'Takes most of the push on its floor'], [css(FLOW.pale), 'Takes little of it'], [css(FLOW.none), 'Passes it on to the columns']]} />
      <div className="table-scroll"><table className="flow">
        <thead><tr><th>Floor</th><th className="num">Push on its slab</th><th className="num">Passes down through it</th><th>Column that takes most</th></tr></thead>
        <tbody>
          {rows.map(({ level, push, through }) => {
            const most = columns.reduce<Impact | null>((a, x) => ((x.carries![dir][level - 1] ?? 0) > (a?.carries![dir][level - 1] ?? 0) ? x : a), null)
            return (
              <tr key={level}><td>{floorName(level)}</td><td className="num">{fmt(push, 0)} kN</td><td className="num">{fmt(through, 0)} kN</td>
                <td>{most && <><button type="button" className="link" onClick={() => onPick(most, level)}>{most.id}</button> {fmt(most.carries![dir][level - 1], 0)} kN</>}</td></tr>
            )
          })}
        </tbody>
      </table></div>
      <p className="row-note">Each slab hands its push to the columns{one.walls ? ` and the concrete lift walls, which take up to ${fmt(100 * one.walls, 0)}% of it` : ''}. The push adds up on the way down, and the footings pass it to the soil. The slabs are taken as stiff plates that can do this. A column's own figure also counts twisting and 30% of the other direction, so the columns add up to more than the push. No safety factors here.</p>
    </>
  )
}
