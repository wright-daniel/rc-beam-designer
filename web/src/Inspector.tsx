import { useEffect, useState } from 'react'
import type { BuildingDesign, BuildingLoads, Demand, Impacts, Part } from './api'
import { Compare } from './Compare'
import { floorName } from './grid'
import { BANDS, bandOf, css, standOn, titleOf } from './impact'
import type { Pick } from './grid'
import type { Route, Stage } from './loadPath'
import { nearby } from './nearby'
import { fmt } from './shared'
import { LOOK_NAMES, lookOf, partKey } from './status'
import type { Parts } from './status'
import { answer, concreteOf, facts as sizeFacts, failing, judge, name, shortOf, smaller, steelOf } from './why'
import type { Smaller } from './why'

const KIND: Record<Pick['kind'], string> = { slab: 'Slab', beam: 'Beam', column: 'Column', balcony: 'Balcony', stair: 'Stair', lift: 'Lift', tank: 'Water tank', tie: 'Beam in the ground' }

interface Tried { size: number[]; design: BuildingDesign | null }

/** Other sizes for one part. Each is designed with the whole building before it is shown. */
function OtherSizes({ kind, id, size, auto, now, design, cost, onUse }: {
  kind: 'beam' | 'column'; id: string; size: number[]; auto: number[]; now: BuildingDesign
  design: (id: string, size: number[], live: () => boolean) => Promise<BuildingDesign | null>
  cost: (d: BuildingDesign) => number; onUse: (id: string, size: number[]) => void
}) {
  const [tried, setTried] = useState<Tried[]>([])
  const [open, setOpen] = useState<string | null>(null)
  const sizes = nearby(kind, size, auto)
  const of = `${kind} ${id} ${sizes.join(';')}`
  useEffect(() => {
    let live = true
    void (async () => {
      for (const s of nearby(kind, size, auto)) {
        const d = await design(id, s, () => live).catch(() => null)
        if (!live) return
        setTried((t) => [...t, { size: s, design: d }])
      }
    })()
    return () => { live = false }
    // The panel is made anew for every design, so this runs once.
    // oxlint-disable-next-line react-hooks/exhaustive-deps
  }, [of])
  const mine = now.parts.find((p) => p.kind === kind && p.id === id)
  const before = new Set(failing(now).map(name))
  const say = (n: number, unit: string, digits = 0) => (Math.abs(n) < 0.5 * 10 ** -digits ? 'same' : `${n > 0 ? '+' : '−'}${unit === '₹' ? '₹' : ''}${fmt(Math.abs(n), digits)}${unit === '₹' ? '' : ` ${unit}`}`)
  const rows = tried.flatMap(({ size: s, design: d }) => {
    const part = d?.parts.find((p) => p.kind === kind && p.id === id)
    return d && part ? [{ s, d, part, more: cost(d) - cost(now), worse: failing(d).map(name).filter((n) => !before.has(n)), left: failing(d).length }] : []
  })
  const good = rows.filter((r) => r.part.state === 'ok' && !r.worse.length)
  const best = tried.length === sizes.length && good.length ? good.reduce((a, b) => (b.more < a.more ? b : a)) : null
  return (
    <div className="others">
      <h4>Other sizes, each checked with the whole building</h4>
      {rows.map(({ s, d, part, more, worse, left }) => {
        const key = s.join(' × ')
        return (
          <div key={key} className="other">
            <button type="button" className="other-head" aria-expanded={open === key} onClick={() => setOpen(open === key ? null : key)}>
              <strong>{key} mm</strong>
              <span className={`look ${lookOf(part)}`}>{part.state === 'ok' ? `Passes, ${fmt(100 * (part.use ?? 0), 0)}% used` : LOOK_NAMES[lookOf(part)]}</span>
              <span>{say(more, '₹')}</span>
              {best && best.s === s && (mine?.state !== 'ok' || best.more < 0) && <span className="tag">{mine?.state !== 'ok' ? 'Cheapest that passes' : 'Cheaper'}</span>}
            </button>
            {worse.length > 0 && <p className="too-small">It makes {worse.slice(0, 3).join(', ')}{worse.length > 3 ? ` and ${worse.length - 3} more` : ''} fail or need a closer look.</p>}
            {open === key && (
              <>
                <Compare rows={[
                  ['Size', `${size.join(' × ')} mm`, `${key} mm`],
                  ...part.bars.map((b, k): [string, string, string] => [b.label, mine?.bars[k]?.label === b.label ? mine.bars[k].text : mine?.bars.find((x) => x.label === b.label)?.text ?? '–', b.text]),
                  ['Concrete, whole building', `${fmt(concreteOf(now), 1)} m³`, `${fmt(concreteOf(d), 1)} m³`],
                  ['Steel, whole building', `${fmt(steelOf(now), 0)} kg`, `${fmt(steelOf(d), 0)} kg`],
                  ['Parts needing attention', String(before.size), String(left)],
                ]} />
                {part.state !== 'ok' && <p className="row-note">{part.reason}</p>}
                <button type="button" onClick={() => onUse(id, s)}>Use {key} mm</button>
              </>
            )}
          </div>
        )
      })}
      {tried.length < sizes.length ? <p className="row-note" role="status">Checking {sizes[tried.length].join(' × ')} mm… ({tried.length + 1} of {sizes.length})</p>
        : <p className="row-note">Tap a size to compare it. Costs are for the whole building at your rates.{kind === 'column' ? ' The first number is the side across the plan, the second the side down it.' : ''}</p>}
    </div>
  )
}

/** Seconds after which no further size is tried. */
const LONGEST = 120

/** Why a beam or column has its size: what it carries, and what goes wrong one size smaller, found by designing the building again. */
function WhySize({ part, size, now, design, cost }: {
  part: Part; size: number[]; now: BuildingDesign
  design: (id: string, size: number[], live: () => boolean) => Promise<BuildingDesign | null>; cost: (d: BuildingDesign) => number
}) {
  const kind = part.kind as 'beam' | 'column'
  const [tried, setTried] = useState<Smaller[]>([])
  const [state, setState] = useState<'busy' | 'done' | 'stopped'>(part.state === 'ok' ? 'busy' : 'done')
  useEffect(() => {
    if (part.state !== 'ok') return
    let live = true
    const until = Date.now() + LONGEST * 1000
    void (async () => {
      for (const s of smaller(kind, size)) {
        const d = await design(part.id, s, () => live && Date.now() < until).catch(() => null)
        if (!live) return
        const seen = d && judge(now, d, kind, part.id, s, cost(d) - cost(now))
        if (!seen) { setState('stopped'); return }
        setTried((t) => [...t, seen])
        if (!seen.passes) break
      }
      setState('done')
    })()
    return () => { live = false }
    // The panel is made anew for every design, so this runs once.
    // oxlint-disable-next-line react-hooks/exhaustive-deps
  }, [])
  const next = smaller(kind, size)[tried.length]
  return (
    <div className="others">
      <h4>Why {size.join(' × ')} mm</h4>
      <ul className="notes small">{sizeFacts(now.loads, part).map((t) => <li key={t}>{t}</li>)}</ul>
      {part.state !== 'ok' && <p className="too-small">This size does not pass yet. {shortOf(part)} Tap Other sizes to see which ones do.</p>}
      {tried.map((t) => <p key={t.size.join()} className={t.passes ? '' : 'too-small'}><strong>At {t.size.join(' × ')} mm:</strong> {t.text}</p>)}
      {state === 'busy' && next && <p className="row-note" role="status">Trying {next.join(' × ')} mm on the whole building…</p>}
      {state === 'done' && part.state === 'ok' && <p>{answer(tried, true)}</p>}
      {state === 'stopped' && <p className="row-note">{answer(tried, false)} The next smaller size could not be checked in time.</p>}
    </div>
  )
}

const STAGES: Record<Stage, string> = { slab: 'Slab', beam: 'Beams', column: 'Columns', footing: 'Foundation' }

/** The way of a load down to the soil. */
function Way({ way, onPick }: { way: Route; onPick: (p: Pick, level?: number) => void }) {
  const stages = (Object.keys(STAGES) as Stage[]).map((s) => ({ s, stops: way.stops.filter((x) => x.stage === s) })).filter((x) => x.stops.length)
  return (
    <div className="way">
      <h4>Where its load goes</h4>
      {way.from.length > 0 && <p className="row-note"><strong>What it carries:</strong> {way.from.map((f) => `${f.name} ${fmt(f.load, 0)} kN`).join(', ')}.</p>}
      <ol>
        {stages.map(({ s, stops }) => (
          <li key={s}><strong>{STAGES[s]}</strong>
            <ul>
              {stops.slice(0, 12).map((x) => (
                <li key={x.key}>
                  <button type="button" className={`link look ${lookOf(x.part)}`} title={LOOK_NAMES[lookOf(x.part)]} onClick={() => onPick(x.pick, x.level)}>{s === 'beam' ? `${x.name}, over ${floorName(x.level!).toLowerCase()} floor` : x.name}</button>
                  {' '}{fmt(x.load, 0)} kN{x.gives.length > 0 && s !== 'column' ? `, to ${x.gives.map((g) => `${g.to} (${fmt(g.load, 0)})`).join(', ')}` : ''}
                </li>
              ))}
              {stops.length > 12 && <li>and {stops.length - 12} more</li>}
            </ul>
          </li>
        ))}
        <li><strong>Soil</strong> <span>{way.soil}</span></li>
      </ol>
      <p className={way.open.length ? 'too-small' : 'row-note'}>{way.open.length ? 'Not settled yet along this way:' : 'Every step along this way was worked out and passes.'}</p>
      {way.open.length > 0 && <ul className="notes small">{way.open.slice(0, 6).map((t) => <li key={t}>{t}</li>)}{way.open.length > 6 && <li>and {way.open.length - 6} more</li>}</ul>}
      <p className="row-note">Loads are what each part carries in all, dead and live together, without safety factors. The 3D view shows only the parts on this way in full colour.</p>
    </div>
  )
}

const amount = (d: Demand, unit: string) => (d.need === undefined ? `${fmt(d.pu!, 0)} kN with ${fmt(d.mx!, 0)} and ${fmt(d.my!, 0)} kN·m` : unit ? `${fmt(d.need, 0)} ${unit}` : '')
/** What the earthquake asks of the part, next to the building's own loads. */
function InQuake({ impact, picked }: { impact: Impacts; picked: Pick }) {
  const id = picked.kind === 'lift' ? picked.id.replace(/e$/, 'w') : picked.id
  const rows = impact.parts.filter((x) => (x.kind === 'footing' ? picked.kind === 'column' && standOn(x).includes(id) : x.id === id && (x.kind === picked.kind || (x.kind === 'core' && picked.kind === 'lift'))))
  const left = impact.left.find((x) => x.id === id && x.kind === picked.kind)
  if (!rows.length) return left ? <p className="row-note"><strong>In an earthquake:</strong> {left.why}</p> : null
  return (
    <div className="in-quake">
      <h4>In an earthquake</h4>
      {rows.map((x) => (
        <div key={x.kind}>
          <p>{rows.length > 1 && <strong>{x.kind === 'footing' ? `${titleOf(x)}: ` : 'The column: '}</strong>}{x.why}</p>
          <div className="table-scroll"><table>
            <thead><tr><th>What it must resist</th><th>Own loads only</th><th>With the earthquake</th><th>It can take</th></tr></thead>
            <tbody>{x.actions.map((a) => (
              <tr key={a.name}><td>{a.name}</td>
                <td>{fmt(100 * a.steady.use, 0)}%<small>{amount(a.steady, a.unit)}</small></td>
                <td><b style={{ borderBottomColor: css(BANDS[bandOf(a.quake.use)].colour) }}>{fmt(100 * a.quake.use, 0)}%</b><small>{amount(a.quake, a.unit)}</small></td>
                <td>{a.quake.can === undefined ? `${fmt(a.quake.canX!, 0)} or ${fmt(a.quake.canY!, 0)} kN·m` : a.unit ? `${fmt(a.quake.can, 0)} ${a.unit}` : '100%'}</td></tr>
            ))}</tbody>
          </table></div>
        </div>
      ))}
      <p className="row-note">With the load factors of IS 456, except the pressure on the soil and the loads on piles. Each figure is the worst floor and direction, with 30% of the other direction at the same time.{picked.kind === 'beam' || picked.kind === 'column' ? ' The stirrups and ties are designed for more shear than this: what comes when the beams reach their full strength (IS 13920), in zones III to V.' : ''}{rows.some((x) => x.quake >= 0.75) && (picked.kind === 'beam' || picked.kind === 'column') ? ' For more reserve, tap Other sizes. Each one is checked on the whole building first.' : ''}</p>
    </div>
  )
}

/** What was tapped in 3D, right under the picture: what it is, what acts on it, and what can be done. */
export function Inspector({ loads, design, parts, picked, level, way, following, onFollow, onPick, onClose, onFull, onSize, tryOne, cost, impact }: {
  impact: Impacts | null
  loads: BuildingLoads; design: BuildingDesign | null; parts: Parts; picked: Pick; level: number
  way: Route | null; following: boolean; onFollow: (on: boolean) => void
  onPick: (p: Pick, level?: number) => void; onClose: () => void; onFull: () => void
  onSize: (id: string, size: number[]) => void; tryOne: (id: string, size: number[], live: () => boolean) => Promise<BuildingDesign | null>; cost: (d: BuildingDesign) => number
}) {
  const [others, setOthers] = useState(false)
  const [why, setWhy] = useState(false)
  const beam = picked.kind === 'beam' ? loads.beams.find((b) => b.id === picked.id) : undefined
  const column = picked.kind === 'column' ? loads.columns.find((c) => c.id === picked.id) : undefined
  const balcony = picked.kind === 'balcony' ? loads.balconies.find((b) => b.id === picked.id) : undefined
  const part = parts.get(partKey(picked.kind, picked.id, balcony?.storey))
  const send = (k: string) => Number(part?.send[k]) || 0
  const row = beam?.levels.find((l) => l.level === level) ?? beam?.levels[0] ?? column?.storeys.find((s) => s.level === level) ?? column?.storeys.at(-1)
  const facts: [string, string][] = []
  if (part?.size) facts.push(['Size', part.size])
  if (row) facts.push([beam ? `Load, over ${floorName(row.level).toLowerCase()} floor` : `Load, ${floorName(row.level).toLowerCase()} floor`, `${fmt(row.dead + row.live, 0)} kN (dead ${fmt(row.dead, 0)}, live ${fmt(row.live, 0)})`])
  if (beam && part?.send.moments === 'frame') facts.push(['Bending, with load factors', `${fmt(send('frSag'), 0)} kN·m in the span, ${fmt(send('frHog'), 0)} at the columns`], ['Shear, with load factors', `${fmt(send('frV'), 0)} kN`])
  if (column && part?.send.eqMode === 'given') facts.push(['Bending in an earthquake', `${fmt(send('eqMx'), 0)} and ${fmt(send('eqMy'), 0)} kN·m, ${floorName(send('storey')).toLowerCase()} floor`])
  for (const b of part?.bars.slice(0, 4) ?? []) facts.push([b.label, b.text])
  const look = lookOf(part)
  const size = beam ? [beam.b, beam.D] : column && [column.b, column.D]
  return (
    <section className="inspector" aria-label="The part you tapped">
      <div className="inspector-head">
        <strong>{KIND[picked.kind]} {picked.id.replace(/\/.*/, '')}</strong>
        <span className={`look ${look}`}>{LOOK_NAMES[look]}{part?.use !== null && part?.use !== undefined ? `, ${fmt(100 * part.use, 0)}% used` : ''}</span>
        <button type="button" className="link" onClick={onClose}>Close</button>
      </div>
      {part && part.state !== 'ok' && <p>{part.fails[0]?.name ? `Decided by: ${part.fails.slice(0, 2).map((f) => f.name).join('; ')}.` : part.reason}</p>}
      <dl className="shake-facts">{facts.map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}</dl>
      {impact && <InQuake impact={impact} picked={picked} />}
      <div className="inspector-do">
        {size && part && <button type="button" className="secondary" aria-pressed={why} disabled={!design} onClick={() => setWhy(!why)}>Why this size</button>}
        {size && <button type="button" className="secondary" aria-pressed={others} disabled={!design} onClick={() => setOthers(!others)}>Other sizes</button>}
        {picked.kind !== 'tie' && <button type="button" className="secondary" aria-pressed={following} onClick={() => onFollow(!following)}>Where its load goes</button>}
        <button type="button" className="secondary" onClick={onFull}>Full details</button>
      </div>
      {why && size && part && design && <WhySize key={`${picked.kind} ${picked.id} ${size.join()}`} part={part} size={size} now={design} design={tryOne} cost={cost} />}
      {others && size && (design ? <OtherSizes key={`${picked.kind} ${picked.id} ${size.join()}`} kind={beam ? 'beam' : 'column'} id={picked.id} size={size} auto={beam ? beam.auto : [column!.auto, column!.auto]} now={design} design={tryOne} cost={cost} onUse={onSize} />
        : <p className="row-note" role="status">Checking the whole building again…</p>)}
      {following && (way ? <Way way={way} onPick={onPick} /> : <p className="row-note">This part has no load of its own to follow. Tap a slab, beam or column.</p>)}
    </section>
  )
}
