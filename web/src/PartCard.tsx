import { useEffect, useState } from 'react'
import { partAdvice } from './api'
import { NoAnswer } from './Compare'
import type { BuildingBeam, BuildingLoads, Changes, EconomyData, GroundBeam, Lift, Member, Part, Stair, Suggestions, Tank, Wall } from './api'
import { NEW_BALCONY, cutCorner, cutRange, floorName, piecesOf, roomAt, sizeOf, slantsOf, squareCorner } from './grid'
import type { Grid, LiftWish, Pick, StairWish, TankWish } from './grid'
import { PartBars } from './BarDrawing'
import { FootingSection } from './FootingSection'
import { StairSection } from './StairSection'
import { PictureView } from './BarDrawing'
import { liftPicture, wallPicture } from './liftDrawing'
import type { Edit } from './Plan'
import { MOST_LIFTS, keptAt, flat as lying, spotOf } from './placing'
import type { Standing } from './placing'
import { fmt } from './shared'
import type { Form } from './shared'
import { LOOK_NAMES, lookOf, partKey } from './status'
import type { Parts } from './status'
import { NumberBox } from './ui'

export function Row({ name, dead, live, unit, look }: { name: string; dead: number; live: number; unit: string; look?: string }) {
  return (
    <tr className={look}>
      <td>{name}</td>
      <td className="num">{fmt(dead)}</td>
      <td className="num">{fmt(live)}</td>
      <td className="num">{fmt(dead + live)} <span className="unit">{unit}</span></td>
    </tr>
  )
}

const range = (from: number, to: number, step: number) => Array.from({ length: Math.floor((to - from) / step) + 1 }, (_, k) => from + k * step)
const WIDTHS = [230, 300, 350, 400, 450, 500, 600]
const DEPTHS = range(250, 1200, 50)
const SIDES = range(300, 1200, 50)
const SLABS = range(100, 300, 10)

/** Sizes in mm: the automatic one, or one chosen by hand. */
function SizeRow({ id, lists, names, size, auto, mine, onSize, note }: {
  id: string; lists: number[][]; names: string[]; size: number[]; auto: number[]; mine: boolean; onSize: (id: string, size: number[] | null) => void; note?: string
}) {
  return (
    <div className="size-row">
      <div className="size-boxes">
        {lists.map((list, k) => (
          <label key={names[k]}>{names[k]}
            <select value={size[k]} onChange={(e) => onSize(id, size.map((s, n) => (n === k ? Number(e.target.value) : s)))}>
              {[...new Set([...list, size[k]])].sort((a, b) => a - b).map((o) => <option key={o} value={o}>{o} mm</option>)}
            </select>
          </label>
        ))}
        {mine && <button type="button" className="secondary" onClick={() => onSize(id, null)}>Use automatic</button>}
      </div>
      <p className="row-note">{mine ? `Your size. The software would use about ${auto.join(' × ')} mm.` : 'The software chose this size. It grows and shrinks with the load.'} {note}</p>
    </div>
  )
}

/** Who designed a part, whether it passes, its bars, and each limit it breaks. */
function Result({ part, title }: { part: Part | undefined; title?: string }) {
  const look = lookOf(part)
  if (!part) return <div className="result wait" role="status">{title && <strong>{title}: </strong>}Checking it again…</div>
  return (
    <div className={`result ${look}`}>
      <strong>{title && `${title}: `}{part.state === 'ok' ? `${LOOK_NAMES[look]}.` : `${part.mine ? 'Your size' : 'Software’s size'}. ${LOOK_NAMES[look]}`}</strong>
      {part.use !== null && part.state === 'ok' && <span> Uses {fmt(100 * part.use, 0)}% of its strength.{part.big && ' That is much bigger than it needs to be.'}</span>}
      {part.fails.length > 0 && (
        <ul>
          {part.fails.slice(0, 4).map((f) => (
            <li key={f.name}><b>{f.name}</b>{f.required !== null && f.provided !== null && f.required !== f.provided && `: now ${fmt(f.provided, 2)}, limit ${fmt(f.required, 2)} ${f.unit}`}</li>
          ))}
          {part.fails.length > 4 && <li>and {part.fails.length - 4} more, listed in its full design</li>}
        </ul>
      )}
      {part.state !== 'ok' && !part.fails.length && <p>{part.reason}</p>}
      {part.bars.length > 0 && <dl>{part.bars.map((b) => <div key={b.label}><dt>{b.label}</dt><dd>{b.text}</dd></div>)}</dl>}
    </div>
  )
}

/** Form changes for the building that match a change on a design page, or null if the building page has no box for it. */
function asBuilding(part: Part, c: Changes): { id?: string; size?: number[]; form?: Form } | null {
  const now = (k: string) => Number(c[k] ?? part.send[k])
  const only = (...keys: string[]) => Object.keys(c).every((k) => keys.includes(k)) && Object.keys(c).length > 0
  const form = c.fck ? { fck: String(c.fck) } : undefined
  if (part.kind === 'beam' && only('b', 'D', 'fck')) return { id: part.id, size: [now('b'), now('D')], form }
  if (part.kind === 'column' && only('b', 'D', 'fck')) return { id: part.id, size: [now('D'), now('b')], form } // across the plan, then down it
  if (part.kind === 'slab' && only('D', 'fck')) return { id: 'slab', size: [now('D')], form }
  return null
}

/** Fixes for a part that fails, or cheaper sizes for one that passes. */
function Advice({ part, onUse }: { part: Part; onUse: (u: { id?: string; size?: number[]; form?: Form }, label: string) => void }) {
  const [got, setGot] = useState<{ suggestions: Suggestions | null; economy: EconomyData | null } | null>(null)
  const key = JSON.stringify([part.kind, part.send])
  useEffect(() => {
    let live = true
    const wait = setTimeout(() => {
      const [kind, send] = JSON.parse(key)
      partAdvice(kind, send).then((r) => { if (live) setGot(r) }, () => {})
    }, 200)
    return () => { live = false; clearTimeout(wait) }
  }, [key])
  if (!got) return <p className="row-note">Looking for a better size…</p>
  const { suggestions: fix, economy } = got
  const options = (fix?.options ?? economy?.options ?? []).map((o) => ({
    title: o.title, changes: o.changes, caution: o.caution, cost: o.cost,
    why: typeof o.why === 'string' ? o.why : o.why.filter((w) => w.text).map((w) => w.text).slice(0, 2).join(' '),
  })).filter((o) => fix || asBuilding(part, o.changes)).filter((o, n, all) => { // some options come to the same here
    const size = JSON.stringify(asBuilding(part, o.changes))
    return size === 'null' || all.findIndex((x) => JSON.stringify(asBuilding(part, x.changes)) === size) === n
  })
  if (!fix && !options.length) return economy ? <p className="row-note">Good value: no nearby size is clearly cheaper and still passes.</p> : null
  return (
    <div className="advice">
      <h3>{fix ? 'How to make it safe' : `Safe, but about ${fmt(100 * (economy?.saving ?? 0), 0)}% cheaper is possible`}</h3>
      {fix?.problems.slice(0, 2).map((p) => <p key={p.name}>{p.text}</p>)}
      {fix?.outcome ? <NoAnswer outcome={fix.outcome} /> : fix?.none && <p>{fix.none}</p>}
      {options.map((o) => {
        const use = asBuilding(part, o.changes)
        return (
          <div key={o.title} className="idea">
            <strong>{o.title}</strong>{o.cost !== null && <span className="row-note"> about ₹{fmt(o.cost, 0)}</span>}
            {part.kind === 'column' && use?.size && use.size[0] !== use.size[1] && <p className="row-note">On the plan: {use.size[0]} mm across and {use.size[1]} mm down.</p>}
            <p>{o.why}</p>
            {o.caution && <p className="row-note">{o.caution}</p>}
            {use && <button type="button" className="secondary" onClick={() => onUse(use, `${part.kind === 'slab' ? 'All slabs' : part.id.replace('/s', ' (extra beam)')}: ${o.title}`)}>Use this{part.kind === 'slab' ? ' for all slabs' : ''}</button>}
          </div>
        )
      })}
    </div>
  )
}

const total = (m: { dead: number; live: number }) => m.dead + m.live
const most = (b: BuildingBeam) => Math.max(...b.levels.map(total))

/** Copy one size to parts like it. Each one is then checked on its own. */
/** What the frame analysis found for this part. */
function Forces({ part }: { part?: Part }) {
  if (!part) return null
  const n = (k: string) => Number(part.send[k]) || 0
  if (part.kind === 'beam' && part.send.moments === 'frame') {
    return <p className="row-note">Frame analysis, with load factors: bending {fmt(n('frSag'), 0)} kN·m in the span and {fmt(n('frHog'), 0)} kN·m at the columns, shear {fmt(n('frV'), 0)} kN.</p>
  }
  if (part.kind === 'column' && part.send.eqMode === 'given') {
    return (
      <p className="row-note">Frame analysis: the {floorName(n('storey')).toLowerCase()} floor decides its bars. There it carries {fmt(n('pDead') + n('pLive'), 0)} kN,
        and the earthquake bends it by {fmt(Math.max(n('eqMx'), n('eqMy')), 0)} kN·m.</p>
    )
  }
  return null
}

function Similar({ loads, beam, column, onSizes }: {
  loads: BuildingLoads; beam?: BuildingBeam; column?: BuildingLoads['columns'][number]; onSizes: (ids: string[], size: number[]) => void
}) {
  const [off, setOff] = useState<string[]>([])
  const near = (a: number, b: number, by: number) => Math.abs(a - b) <= by * Math.max(a, b)
  const size = beam ? [beam.b, beam.D] : [column!.b, column!.D]
  const kind = beam ? loads.beams.filter((b) => b.id !== beam.id && 'bay' in b === 'bay' in beam) : loads.columns.filter((c) => c.id !== column!.id)
  const alike = beam ? (kind as BuildingBeam[]).filter((b) => near(b.span, beam.span, 0.15) && near(most(b), most(beam), 0.25))
    : (kind as BuildingLoads['columns']).filter((c) => near(total(c.footing), total(column!.footing), 0.25))
  if (!kind.length) return null
  const chosen = alike.filter((m) => !off.includes(m.id)).map((m) => m.id)
  const what = beam ? 'beam' : 'column'
  return (
    <div className="similar">
      <h3>Use this size for others</h3>
      {alike.length > 0 ? (
        <>
          <p className="row-note">These {what}s have a similar {beam ? 'length and load' : 'load'}. Tap one to leave it out.</p>
          <div className="picks">
            {alike.map((m) => (
              <button key={m.id} type="button" aria-pressed={!off.includes(m.id)} onClick={() => setOff((o) => (o.includes(m.id) ? o.filter((x) => x !== m.id) : [...o, m.id]))}>{m.id.replace('/s', '')}</button>
            ))}
          </div>
        </>
      ) : <p className="row-note">No other {what} has a similar {beam ? 'length and load' : 'load'}.</p>}
      <div className="size-boxes">
        {alike.length > 0 && <button type="button" className="secondary" disabled={!chosen.length} onClick={() => onSizes(chosen, size)}>Use it for {chosen.length} similar</button>}
        <button type="button" className="secondary" onClick={() => onSizes(kind.map((m) => m.id), size)}>Use it for all {kind.length} other {what}s</button>
      </div>
    </div>
  )
}

/** What happens if a part is taken out, before it is. */
export interface Trial { grid: Grid; label: string; lines: string[]; refused: boolean }

function Remove({ options, onTry, onDo }: { options: { text: string; grid: Grid; label: string }[]; onTry: (grid: Grid, label: string) => Promise<Trial>; onDo: Edit }) {
  const [trial, setTrial] = useState<Trial | null>(null)
  const [busy, setBusy] = useState(false)
  async function go(o: { grid: Grid; label: string }) {
    setBusy(true)
    try { setTrial(await onTry(o.grid, o.label)) } finally { setBusy(false) }
  }
  if (!trial) {
    return <div className="size-boxes">{options.map((o) => <button key={o.text} type="button" className="secondary danger" disabled={busy} onClick={() => go(o)}>{busy ? 'Working it out…' : o.text}</button>)}</div>
  }
  return (
    <div className="trial" role="status">
      <h3>{trial.refused ? 'This one has to stay' : 'If you take it out'}</h3>
      <ul className="notes">{trial.lines.map((l) => <li key={l}>{l}</li>)}</ul>
      <div className="size-boxes">
        {!trial.refused && <button type="button" onClick={() => onDo(trial.grid, trial.label)}>Take it out</button>}
        <button type="button" className="secondary" onClick={() => setTrial(null)}>{trial.refused ? 'OK' : 'Keep it'}</button>
      </div>
    </div>
  )
}

const WALLS: Record<Wall, string> = { top: 'Top', bottom: 'Bottom', left: 'Left', right: 'Right' }

/** A number that is used once it is typed in full: at Enter, or on leaving the box. */
function LateBox({ value, onDone, ...box }: { label: string; value: number; low: number; high: number; placeholder: string; onDone: (v: number) => void }) {
  const [typed, setTyped] = useState(value)
  const done = () => { if (typed !== value) onDone(typed) }
  return <div onBlur={done} onKeyDown={(e) => { if (e.key === 'Enter') done() }}><NumberBox {...box} value={value || null} onChange={(v) => setTyped(v ?? 0)} /></div>
}

/** Where along its wall a lift or stair stands: against either side wall, in the middle, or at a typed distance. And a quarter turn. */
function PlaceRow({ s, grid, busy, onAt, onTurn }: { s: Standing; grid: Grid; busy: boolean; onAt: (at: number, label: string) => void; onTurn: () => void }) {
  const [w, h] = sizeOf(grid, { i: s.room[0][0], j: s.room[0][1], p: s.room[1][0], q: s.room[1][1] })
  const across = lying(s.end) ? w : h, rest = across - s.zone
  const [low, high] = lying(s.end) ? ['left', 'right'] : ['upper', 'lower']
  const go = (to: number, label: string) => { const start = spotOf(to, s.zone, across); onAt(keptAt(start, s.zone, across), label) }
  return (
    <>
      <div className="place-row">
        {rest > 0.01 && <>
          <button type="button" className="secondary" disabled={busy || s.start < 0.01} onClick={() => go(0, `against the ${low} wall`)}>To the {low} wall</button>
          {rest >= 1.6 && <button type="button" className="secondary" disabled={busy || Math.abs(s.start - rest / 2) < 0.01} onClick={() => go(rest / 2, 'in the middle')}>Middle</button>}
          <button type="button" className="secondary" disabled={busy || s.start > rest - 0.01} onClick={() => go(rest, `against the ${high} wall`)}>To the {high} wall</button>
        </>}
        <button type="button" className="secondary" disabled={busy} onClick={onTurn}>Turn</button>
        {rest >= 1.6 && <LateBox key={s.start} label={`From the ${low} wall`} value={Math.round(s.start * 100) / 100} low={0} high={Math.round(rest * 100) / 100} placeholder="0" onDone={(v) => go(v, `${v} m from the ${low} wall`)} />}
      </div>
      <p className="row-note">{rest < 0.01 ? 'It fills this room from wall to wall. A wider room, or a smaller size, leaves space to move it.' : 'You can also drag it on the floor plan, to another room too.'}
        {rest > 0.01 && ' It stands against a wall, or leaves at least 0.8 m of floor on each side.'}</p>
    </>
  )
}

function StairCard({ stair, loads, grid, level, part, onStair, onDelete, onTurn }: {
  stair: Stair; loads: BuildingLoads; grid: Grid; level: number; part?: Part; onDelete: () => void; onTurn: (s: Standing) => Promise<boolean>
  onStair: (st: Stair, on: number[], wish: StairWish, label: string) => Promise<boolean>
}) {
  const [busy, setBusy] = useState(false)
  const [tries, setTries] = useState(0)
  const levels = stair.levels.map((l) => l.level)
  const g = (stair.levels.find((l) => l.level === level) ?? stair.levels[0]).geometry
  const wish = grid.stairs[`${stair.bay.join(',')},${levels[0]}`]
  if (!wish) return null
  const name = stair.id.replace('/u', '')
  const dog = stair.kind === 'dog'
  const high = grid.floors
  const roof = levels.includes(high)
  async function change(to: Partial<StairWish>, label: string, on = levels) {
    setBusy(true)
    try { await onStair(stair, on, { ...wish, ...to }, `Stair in ${name}: ${label}`) } finally { setBusy(false); setTries((n) => n + 1) }
  }
  const flat = stair.end === 'top' || stair.end === 'bottom'
  const [w, h] = sizeOf(grid, { i: stair.room[0][0], j: stair.room[0][1], p: stair.room[1][0], q: stair.room[1][1] })
  const here = keptAt(stair.start, stair.zone, flat ? w : h) // changing the flights leaves it where it is
  return (
    <section className="card part">
      <h2>{part?.title ?? 'Stair'} in room {name}</h2>
      <p className="row-note">{g.risers} steps of {fmt(g.rise * 1000, 0)} mm up and {fmt(g.tread * 1000, 0)} mm deep, {fmt(g.width, 2)} m wide, {levels.length > 1 ? `from the ${floorName(levels[0]).toLowerCase()} floor up ${levels.length} floors` : `up from the ${floorName(levels[0]).toLowerCase()} floor`}. The floor above has an opening of {fmt(stair.zone, 2)} × {fmt(stair.run, 2)} m.</p>
      <PlaceRow s={stair} grid={grid} busy={busy} onAt={(at, label) => change({ at }, label)} onTurn={() => { setBusy(true); void onTurn(stair).finally(() => setBusy(false)) }} />
      <Result part={part} />
      <StairSection stair={stair} shape={g} />
      <div className="size-boxes" key={tries}>
        <label>Kind
          <select disabled={busy} value={stair.kind} onChange={(e) => change({ kind: e.target.value as StairWish['kind'], landing: 0 }, e.target.value === 'dog' ? 'dog-legged' : 'straight')}>
            <option value="dog">Dog-legged, turns half-way</option>
            <option value="straight">Straight</option>
          </select>
        </label>
        <label>{dog ? 'Half-way landing at' : 'Foot at'}
          <select disabled={busy} value={stair.end} onChange={(e) => change({ end: e.target.value as Wall }, `${WALLS[e.target.value as Wall].toLowerCase()} wall`)}>
            {(Object.keys(WALLS) as Wall[]).map((w) => <option key={w} value={w}>{WALLS[w]} wall</option>)}
          </select>
        </label>
        {dog && <label>First flight on the
          <select disabled={busy} value={stair.side} onChange={(e) => change({ side: Number(e.target.value) as 0 | 1, at: here }, 'other side first')}>
            <option value={0}>{flat ? 'Left' : 'Top'}</option>
            <option value={1}>{flat ? 'Right' : 'Bottom'}</option>
          </select>
        </label>}
        <LateBox label="Width" value={wish.width} low={0.8} high={4} placeholder={`Auto, ${fmt(g.width, 2)}`} onDone={(v) => change({ width: v }, v ? `${v} m wide` : 'automatic width')} />
        {g.landing > 0 && <LateBox label="Landing" value={wish.landing} low={0.8} high={4} placeholder={`Auto, ${fmt(g.landing, 2)}`} onDone={(v) => change({ landing: v }, v ? `landing ${v} m deep` : 'automatic landing')} />}
        {!roof && levels.includes(high - 1) && <button type="button" className="secondary" disabled={busy} onClick={() => change({}, 'goes on to the roof', [...levels, high])}>Go on to the roof</button>}
        <button type="button" className="secondary danger" disabled={busy} onClick={onDelete}>Remove the stair</button>
      </div>
      <p className="row-note">Empty boxes are automatic. {stair.whole ? 'It takes the whole room.' : 'The rest of the room keeps its floor, with a beam along the open side.'} Its weight goes to that beam{dog ? ', to a beam under the half-way landing and on to the two columns there' : ' and to the beam or strip of concrete at its foot'}.
        {loads.stairs.length > 0 && ' In an earthquake a stair also acts as a brace, which an engineer must check.'}</p>
    </section>
  )
}

function LiftCard({ lift, loads, grid, part, core, onLift, onDeep, onDelete, onTurn }: {
  lift: Lift; loads: BuildingLoads; grid: Grid; part?: Part; core?: Part; onDelete: () => void; onDeep: (m: number) => void; onTurn: (s: Standing) => Promise<boolean>
  onLift: (l: Lift, wish: LiftWish, label: string) => Promise<boolean>
}) {
  const [busy, setBusy] = useState(false)
  const wish = grid.lifts[lift.bay.join(',')]
  if (!wish) return null
  const name = lift.id.replace('/e', '')
  const count = lift.count ?? 1
  async function change(to: Partial<LiftWish>, label: string) {
    setBusy(true)
    try { await onLift(lift, { ...wish, ...to }, `Lift in ${name}: ${label}`) } finally { setBusy(false) }
  }
  return (
    <section className="card part">
      <h2>{count > 1 ? `${count} lifts` : 'Lift'} in room {name}</h2>
      <p className="row-note">{count > 1 ? `${count} side by side in one well, each for` : 'For'} {lift.people} people or {lift.kg} kg, from the ground to the {floorName(lift.levels.length).toLowerCase()} floor. Every floor has an opening of {fmt(lift.zone, 2)} × {fmt(lift.run, 2)} m.</p>
      <PlaceRow s={lift} grid={grid} busy={busy} onAt={(at, label) => change({ at }, label)} onTurn={() => { setBusy(true); void onTurn(lift).finally(() => setBusy(false)) }} />
      <Result part={part} />
      {part?.needs && <div className="export-buttons"><button type="button" onClick={() => onDeep(part.needs!)}>Put the footings {part.needs} m deep</button></div>}
      {part && (
        <details className="footing-cut" open>
          <summary>Lift seen from the side</summary>
          <PictureView picture={liftPicture(lift, part, loads.tall)} label={`Lift well with a pit ${lift.pit} m deep, ${lift.levels.length} doors, and ${fmt(lift.up, 2)} m above the roof`} />
        </details>
      )}
      {lift.core && (
        <>
          <h3>Concrete walls</h3>
          <Result part={core} />
          {core && (
            <details className="footing-cut" open>
              <summary>The walls cut level, with their bars</summary>
              <PictureView picture={wallPicture(lift, core)} label={`Concrete walls ${core.wallThick} mm thick on the back and both sides of the lift, with their bars`} />
            </details>
          )}
        </>
      )}
      <div className="size-boxes">
        <label>Walls round it
          <select disabled={busy} value={wish.walls ?? 'brick'} onChange={(e) => change({ walls: e.target.value === 'concrete' ? 'concrete' : undefined }, `${e.target.value} walls`)}>
            <option value="brick">Brick</option>
            <option value="concrete">Concrete, to stiffen the building</option>
          </select>
        </label>
        <label>Size
          <select disabled={busy} value={wish.people} onChange={(e) => change({ people: Number(e.target.value) }, Number(e.target.value) ? `${e.target.value} people` : 'usual size')}>
            <option value={0}>Usual size</option>
            {[4, 6, 8, 10, 13].map((n) => <option key={n} value={n}>{n} people</option>)}
          </select>
        </label>
        <label>Back of the lift at
          <select disabled={busy} value={lift.end} onChange={(e) => change({ end: e.target.value as Wall }, `${WALLS[e.target.value as Wall].toLowerCase()} wall`)}>
            {(Object.keys(WALLS) as Wall[]).map((w) => <option key={w} value={w}>{WALLS[w]} wall</option>)}
          </select>
        </label>
        <label>Lifts side by side
          <select disabled={busy} value={count} onChange={(e) => change({ count: Number(e.target.value) }, `${e.target.value} side by side`)}>
            {Array.from({ length: MOST_LIFTS }, (_, n) => n + 1).map((n) => <option key={n} value={n}>{n === 1 ? 'One lift' : `${n} lifts`}</option>)}
          </select>
        </label>
        <button type="button" className="secondary danger" disabled={busy} onClick={onDelete}>Remove the lift{count > 1 && 's'}</button>
      </div>
      {lift.core ? <p className="row-note">The door is opposite the back. The concrete walls take part of the earthquake and the wind off the columns and beams, and stand on one slab under the whole building (raft). They cost more than brick, and most buildings of up to 10 floors do not need them. They work best near the middle of the plan: at a side, the building twists in an earthquake. The beam over the door, the beams that meet the walls and the ties are in the list above; an engineer must check them.</p>
        : <p className="row-note">The door is opposite the back. Its walls stand on the beams of each floor, and the lift hangs from the top. Both go on to the columns and footings. The pit is a concrete box on its own in the ground.</p>}
      <p className="row-note">These are usual sizes. Every maker needs a little more or less, so get your lift maker’s drawing before you build.{count > 1 && ' Side by side they share one well, with a steel beam between them at every floor and no wall. Ask the fire office whether it wants a wall between them.'}</p>
    </section>
  )
}

function TieCard({ tie, loads, part, onSize, onDelete }: { tie: GroundBeam; loads: BuildingLoads; part?: Part; onSize: (id: string, size: number[] | null) => void; onDelete: () => void }) {
  const forces = part?.forces
  return (
    <section className="card part">
      <h2>{tie.name} {tie.id.replace(/\/[te]$/, '')}</h2>
      <p className="row-note">{tie.why} {fmt(tie.span, 2)} m long. {tie.kind === 'strap' ? 'Its underside is level with the underside of the footings.' : tie.kind === 'plinth' ? 'Its top is level with the ground.' : `It lies just above the footings${part?.levels ? `, with its top ${fmt(-part.levels.top, 2)} m below the ground` : ''}.`}</p>
      <Result part={part} />
      <PartBars part={part} loads={loads} />
      {forces && <p className="row-note">With load factors: bending {fmt(forces.sag, 0)} kN·m in the span and {fmt(forces.hog, 0)} kN·m at the columns, shear {fmt(forces.shear, 0)} kN{forces.axial ? `, and a pull or push of ${fmt(forces.axial, 0)} kN in an earthquake` : ''}.</p>}
      {tie.kind === 'strap' ? <p className="row-note">The app sets its size with the footing. It goes away if you give the footing more room outside the columns.</p> : <SizeRow id={tie.id} lists={[WIDTHS, DEPTHS]} names={['Width', 'Depth']} size={[tie.b, tie.D]} auto={tie.auto} mine={tie.mine} onSize={onSize} />}
      {tie.id.endsWith('/t') && tie.at && <div className="size-boxes"><button type="button" className="secondary danger" onClick={onDelete}>Take this beam out</button></div>}
    </section>
  )
}

/** Why a footing is, or is not, in the middle under its column. */
function FootingPlace({ part }: { part: Part }) {
  if (!part.off || !part.lean) return null
  const [x, y] = part.off
  const where = [x ? `${Math.abs(x)} mm to the ${x > 0 ? 'right' : 'left'}` : '', y ? `${Math.abs(y)} mm to the ${y > 0 ? 'bottom' : 'top'} of the plan` : ''].filter(Boolean).join(' and ')
  const lean = Math.max(...part.lean)
  return (
    <p className="row-note"><strong>{where ? 'Why it is off the middle: ' : 'Why it is in the middle: '}</strong>
      {part.line === 'strap' ? `the plot line is close, so it reaches ${where} instead. A strap beam to the next column keeps it from tipping.`
        : part.line === 'lean' ? `the everyday load presses about ${lean} mm to one side of the column, because the beams on its sides are not equal. The footing is moved ${where}, part of the way, and is checked for loads on both sides. That costs less.`
          : part.line === 'narrow' ? 'the plot line is close, so it is kept narrow that way and longer the other way.'
            : where ? `it reaches ${where}.`
              : lean < 50 ? `the everyday load presses only about ${lean} mm from the column, too little to matter. An earthquake pushes both ways, so moving the footing one way would make the other way worse.`
                : `the everyday load presses about ${lean} mm to one side, but a moved footing did not come out cheaper here. An earthquake pushes both ways.`}
    </p>
  )
}

/** The chosen part: its load, size, checks and advice, and the way to its design page. */
const TANK_SIZES = { plastic: [500, 1000, 1500, 2000, 3000, 5000, 10000], concrete: [2000, 3000, 5000, 7500, 10000, 15000] }

function TankCard({ tank, grid, part, onTank, onDelete }: { tank: Tank; grid: Grid; part?: Part; onDelete: () => void; onTank: (t: Tank, wish: TankWish, label: string) => Promise<boolean> }) {
  const [busy, setBusy] = useState(false)
  const wish = grid.tanks[tank.bay.join(',')]
  if (!wish) return null
  const name = tank.id.replace('/w', '')
  async function change(to: TankWish, label: string) {
    setBusy(true)
    try { await onTank(tank, to, `Water tank on ${name}: ${label}`) } finally { setBusy(false) }
  }
  return (
    <section className="card part">
      <h2>Water tank on room {name}</h2>
      <p className="row-note">{tank.litres} litres, {fmt(tank.dead + tank.water, 0)} kN when full, {fmt(tank.tall, 2)} m above the roof.</p>
      <Result part={part} />
      <div className="size-boxes">
        <label>Litres
          <select disabled={busy} value={wish.litres} onChange={(e) => change({ ...wish, litres: Number(e.target.value) }, Number(e.target.value) ? `${e.target.value} litres` : 'one day of water')}>
            <option value={0}>One day of water</option>
            {TANK_SIZES[wish.kind].map((n) => <option key={n} value={n}>{n}</option>)}
          </select>
        </label>
        <label>Made of
          <select disabled={busy} value={wish.kind} onChange={(e) => {
            const kind = e.target.value as TankWish['kind']
            void change({ kind, litres: TANK_SIZES[kind].includes(wish.litres) ? wish.litres : TANK_SIZES[kind].find((n) => n >= tank.litres) ?? TANK_SIZES[kind].at(-1)! }, kind === 'plastic' ? 'a bought tank' : 'concrete')
          }}>
            <option value="plastic">Plastic, bought</option>
            <option value="concrete">Concrete, cast on site</option>
          </select>
        </label>
        <button type="button" className="secondary danger" disabled={busy} onClick={onDelete}>Remove the tank</button>
      </div>
      <p className="row-note">It stands on two beams of the room, so the roof slab carries none of it. The beams, columns and footings below are designed with it full, also in an earthquake.</p>
    </section>
  )
}

export function PartCard({ loads, grid, picked, level, parts, pro, open, onSize, onSizes, onUse, onGrid, onTry, onStair, onLift, onDeep, onTank, onDelete, onTurn }: {
  loads: BuildingLoads; grid: Grid; picked: Pick | null; level: number; parts: Parts; pro: boolean; open: (to: Member, send: Changes, name: string) => void
  onSize: (id: string, size: number[] | null) => void; onSizes: (ids: string[], size: number[]) => void
  onUse: (u: { id?: string; size?: number[]; form?: Form }, label: string) => void; onGrid: Edit; onTry: (grid: Grid, label: string) => Promise<Trial>
  onStair: (st: Stair, on: number[], wish: StairWish, label: string) => Promise<boolean>; onDelete: () => void
  onTank: (t: Tank, wish: TankWish, label: string) => Promise<boolean>
  onLift: (l: Lift, wish: LiftWish, label: string) => Promise<boolean>; onDeep: (m: number) => void; onTurn: (s: Standing) => Promise<boolean>
}) {
  const balcony = picked?.kind === 'balcony' ? loads.balconies.find((b) => b.id === picked.id && b.storey === level) ?? loads.balconies.find((b) => b.id === picked.id && b.storey === level + 1 && b.bump) : undefined
  const slab = picked?.kind === 'slab' ? loads.slabs.find((s) => s.id === picked.id) : undefined
  const beam = picked?.kind === 'beam' ? loads.beams.find((b) => b.id === picked.id) : undefined
  const column = picked?.kind === 'column' ? loads.columns.find((c) => c.id === picked.id) : undefined
  const head = <thead><tr><th /><th className="num">Dead</th><th className="num">Live</th><th className="num">Together</th></tr></thead>
  if (balcony) {
    const name = balcony.id.replace('/b', '')
    const [i, j] = balcony.from
    const key = `${j === balcony.to[1] ? 'x' : 'y'},${i},${j},${level}`
    const part = parts.get(partKey('balcony', balcony.id, balcony.storey))
    if (balcony.bump) {
      return (
        <section className="card part">
          <h2>Floor past beam {name}</h2>
          <p className="row-note">The wall you drew steps out {fmt(balcony.out * 1000, 0)} mm here. Columns that close to each other cannot be built, so the beam runs straight on and the {balcony.D} mm slab sticks out past it{balcony.bump === 'wall' ? ' and carries the wall at its edge' : ' as the roof'}.</p>
          <div className="size-boxes">
            <NumberBox key={key} label="How far it sticks out" value={balcony.out} low={0.3} high={Math.min(2, balcony.limit)} onChange={(v) => { if (v) onGrid({ ...grid, bumps: { ...grid.bumps, [key]: v } }, `Floor past ${name}: ${v} m`, `bump-${key}`) }} />
          </div>
          <Result part={part} />
          <div className="table-wrap"><table>{head}<tbody><Row name={balcony.bump === 'wall' ? 'With its wall' : 'With its edge'} dead={balcony.dead} live={balcony.live} unit="kN/m²" /></tbody></table></div>
          <div className="export-buttons"><button type="button" onClick={() => open('slab', part?.send ?? balcony.send, `floor past ${name}`)}>Design this part</button></div>
        </section>
      )
    }
    const out = grid.balconies[key] ?? balcony.out
    const setOut = (v: number) => onGrid({ ...grid, balconies: { ...grid.balconies, [key]: v } }, `Balcony ${name}: ${v} m out`, `balcony-${key}`)
    return (
      <section className="card part">
        <h2>Balcony at {name}</h2>
        <p className="row-note">{fmt(balcony.length, 2)} m long, {balcony.D} mm thick, on the {floorName(level).toLowerCase()} floor. It hangs from beam {name}, with no columns.</p>
        <div className="size-boxes">
          <NumberBox key={key} label="How far it sticks out" value={out} low={0.5} high={balcony.limit} onChange={(v) => { if (v) setOut(v) }} />
          {out !== NEW_BALCONY && balcony.limit >= NEW_BALCONY && <button type="button" className="secondary" onClick={() => setOut(NEW_BALCONY)}>Use {NEW_BALCONY} m</button>}
        </div>
        <p className="row-note">
          Up to {balcony.limit} m here: {balcony.limit < 2.5 ? 'its top bars must run back into the room for one and a half times its depth, and this room is short.' : 'beyond that it needs beams of its own.'} Up to 1.5 m is the economical range, because doubling the depth makes it bend four times as much.
        </p>
        {out > balcony.limit && <p className="too-small">This is deeper than the limit here. Make it {balcony.limit} m or less.</p>}
        <Result part={part} />
        <div className="table-wrap"><table>{head}<tbody><Row name="With its railing" dead={balcony.dead} live={balcony.live} unit="kN/m²" /></tbody></table></div>
        <div className="export-buttons"><button type="button" onClick={() => open('slab', part?.send ?? balcony.send, `balcony ${name}`)}>Design this balcony</button></div>
        <p className="row-note">Its main bars go at the top and run back into the room.</p>
      </section>
    )
  }
  const stair = picked?.kind === 'stair' ? loads.stairs.find((s) => s.id === picked.id) : undefined
  if (stair) return <StairCard key={stair.id} stair={stair} loads={loads} grid={grid} level={level} part={parts.get(partKey('stair', stair.id))} onStair={onStair} onDelete={onDelete} onTurn={onTurn} />
  const lift = picked?.kind === 'lift' ? loads.lifts.find((l) => l.id === picked.id) : undefined
  if (lift) return <LiftCard key={lift.id} lift={lift} loads={loads} grid={grid} part={parts.get(partKey('lift', lift.id))} core={parts.get(partKey('core', lift.id.replace(/e$/, 'w')))} onLift={onLift} onDeep={onDeep} onDelete={onDelete} onTurn={onTurn} />
  const tank = picked?.kind === 'tank' ? loads.tanks.find((t) => t.id === picked.id) : undefined
  if (tank) return <TankCard key={tank.id} tank={tank} grid={grid} part={parts.get(partKey('tank', tank.id))} onTank={onTank} onDelete={onDelete} />
  const tie = picked?.kind === 'tie' ? loads.ties.find((t) => t.id === picked.id) : undefined
  if (tie) return <TieCard tie={tie} loads={loads} part={parts.get(partKey('tie', tie.id))} onSize={onSize} onDelete={onDelete} />
  if (!slab && !beam && !column) {
    return (
      <section className="card empty part">
        <h2>Tap any part</h2>
        <p>Tap a slab, beam, column, stair, lift or tank on the plan or in 3D to see its load and its checks, change its size, or take it out.</p>
      </section>
    )
  }
  const inner = beam && 'bay' in beam ? beam : undefined
  const byLift = inner && loads.lifts.some((l) => String(l.bay) === String(inner.bay))
  const byStair = inner && loads.stairs.some((s) => String(s.bay) === String(inner.bay))
  const frame = beam && 'from' in beam ? beam : undefined
  const room = inner?.id.replace('/s', '')
  const cutKey = inner ? `${inner.bay.join(',')},${level}` : ''
  const cut = inner && grid.splits[cutKey]
  const whole = inner && cut ? sizeOf(grid, roomAt(grid, inner.bay[0], inner.bay[1], level))[cut.dir === 'x' ? 1 : 0] : 0
  const [low, high] = cutRange(whole, false)
  const part = parts.get(slab ? partKey('slab', slab.id) : beam ? partKey('beam', beam.id) : partKey('column', column!.id))
  const footing = column && parts.get(partKey('footing', `${column.id}/f`))
  const sinks = footing && loads.settle?.feet.find((f) => f.id === footing.id)
  const shared = (footing?.columns?.length ?? 0) > 1
  const over = (n: number, roof: boolean) => `Over ${floorName(n).toLowerCase()} floor${roof ? ', roof' : ''}`
  const mark = (n: number) => (n === level ? 'now' : undefined)
  const here = floorName(level).toLowerCase()
  const name = (slab ?? beam ?? column)!.id.replace(/\/.*/, '')
  const [first, last] = name.split('-').map((n) => [n.charCodeAt(0) - 65, Number(n.slice(1)) - 1])
  const cutOff = slab && !slab.triangle && !slab.strip && last ? cutCorner(grid, { i: first[0], j: first[1], p: last[0] - 1, q: last[1] - 1 }) : null
  const leave = column ? [
    { text: 'Take this column out', label: `Took out column ${column.id}`, grid: { ...grid, goneColumns: { ...grid.goneColumns, [column.at.join(',')]: 1 } } },
    ...(level > 1 && column.storeys.length >= level ? [{ text: `Only from the ${here} floor up`, label: `Took out column ${column.id} from the ${here} floor up`, grid: { ...grid, goneColumns: { ...grid.goneColumns, [column.at.join(',')]: level } } }] : []),
  ] : frame?.slant ? [{ text: 'Take the slanted wall out', label: `Took out the slanted wall ${name}`, grid: { ...grid, slants: Object.fromEntries(slantsOf(grid).filter((t) => t.beam !== frame.id).map((t) => [t.key, true as const])) } }] : frame && !frame.long ? [{
    text: `Take this beam out, over the ${here} floor`, label: `Took out beam ${frame.id}, ${here} floor`,
    grid: { ...grid, goneBeams: { ...grid.goneBeams, ...piecesOf(frame.from[0], frame.from[1], frame.to[0], frame.to[1], level) } },
  }] : []
  return (
    <section className="card part">
      <h2>{slab ? `Slab ${name}${slab.triangle ? ', behind a slanted wall' : ''}` : frame?.slant ? `Slanted beam ${name}` : inner ? `${byLift ? 'Beam at the lift' : byStair ? 'Beam at the stair' : 'Extra beam'} in room ${room}` : beam ? `Beam ${beam.id}` : `Column ${column!.id}`}</h2>
      <p className="row-note">
        {slab?.triangle && `A triangle with sides of ${fmt(slab.lx, 2)} and ${fmt(slab.ly, 2)} m, ${loads.slab} mm thick. It rests on the slanted beam and on the two straight beams behind it, and is designed as the square slab with the same circle inside.`}
        {slab && !slab.triangle && `${slab.cut ? 'Larger half ' : ''}${fmt(slab.lx, 2)} × ${fmt(slab.ly, 2)} m, ${loads.slab} mm thick`}
        {beam && `${fmt(beam.span, 2)} m long${frame?.slant ? ', from column to column, under the slanted outside wall. The slab on its one side twists it, and its bars and stirrups are designed for that too. How it links the two directions of an earthquake is not worked out: an engineer should look at that.' : inner ? '. It rests on the beams at its ends, not on columns.' : frame?.long ? '. Other beams rest on it.' : ''}`}
        {column && `${fmt(total(column.footing), 0)} kN on its footing, ${column.storeys.length} storey${column.storeys.length > 1 ? 's' : ''} high`}
      </p>
      <Result part={part} />
      <Forces part={part} />
      {(beam || column) && <PartBars part={part} loads={loads} />}
      {column && footing && <Result part={footing} title={footing.shape ? `One slab under the whole building${footing.piles ? `, on ${footing.piles.length} piles` : ' (raft)'}` : shared ? `Its footing, shared by ${footing.columns!.join(', ')}` : footing.piles ? `Its ${footing.piles.length} piles and their cap` : 'Its footing'} />}
      {column && footing && !shared && !footing.piles && <FootingPlace part={footing} />}
      {column && sinks && <p className={`row-note${sinks.high > sinks.limit ? ' too-small' : ''}`}>Estimated to sink {loads.settle!.short && 'at least '}{sinks.low < sinks.high && `${sinks.low} to `}{sinks.high} mm, from the layers in {sinks.bore}. About {sinks.limit} mm is allowed. A soil engineer must confirm it.</p>}
      {column && footing?.pile && loads.piles && (
        <p className="row-note">The pile that carries most holds {fmt(footing.pile.most, 0)} kN{loads.piles.aim ? `. A pile test has to prove ${fmt(loads.piles.aim, 0)} kN, as the soil known now gives about ${fmt(loads.piles.known ?? 0, 0)} kN` : `, and ${fmt(loads.piles.safe, 0)} kN is allowed${loads.piles.given ? ' by your soil report' : ', worked out from the soil near the surface'}`}.
          {' '}Before building, have the soil bored to well below the piles and test-load one pile.</p>
      )}
      {column && footing?.shape && (
        <p className="row-note">{loads.raft === 'walls' ? 'The concrete lift walls need a raft to stand on. ' : loads.raft === 'needed' ? 'Separate or shared footings would touch or not pass on this soil, so the app chose a raft. ' : loads.raft === 'piles' ? 'Caps under single columns would touch, so one slab joins them. ' : ''}It spreads the load of all columns over {footing.piles ? 'all the piles' : `${fmt(footing.area!, 0)} m² of ground`}.
          {' '}The bars run both ways, at the bottom and at the top. An engineer should confirm it with a plate analysis before building.</p>
      )}
      {column && footing && <FootingSection part={footing} loads={loads} grid={grid} />}
      {slab && <SizeRow id="slab" lists={[SLABS]} names={['Thickness of all slabs']} size={[loads.slab]} auto={[loads.slabAuto]} mine={loads.slabMine} onSize={onSize} />}
      {beam && <SizeRow id={beam.id} lists={[WIDTHS, DEPTHS]} names={['Width', 'Depth']} size={[beam.b, beam.D]} auto={beam.auto} mine={beam.mine} onSize={onSize}
        note={beam.levels.length > 1 ? 'It has one size on every floor.' : ''} />}
      {column && <SizeRow id={column.id} lists={[SIDES, SIDES]} names={['Across the plan', 'Down the plan']} size={[column.b, column.D]} auto={[column.auto, column.auto]} mine={column.mine} onSize={onSize}
        note="Make the two sides different for a rectangular column, for example to hide it in a wall." />}
      {inner && cut && (
        <>
          <div className="size-boxes">
            <NumberBox key={`${cutKey}${cut.dir}`} label={cut.dir === 'x' ? 'From the top wall' : 'From the left wall'} value={Math.round(cut.at * whole * 100) / 100} low={low} high={high}
              onChange={(v) => { if (v) onGrid({ ...grid, splits: { ...grid.splits, [cutKey]: { ...cut, at: Math.round((v / whole) * 1e4) / 1e4 } } }, `Moved the extra beam in ${room}`, `cut-${cutKey}`) }} />
            <button type="button" className="secondary" onClick={() => onGrid({ ...grid, splits: { ...grid.splits, [cutKey]: { ...cut, at: 0.5 } } }, `Extra beam in ${room} to the middle`)}>Middle</button>
            <button type="button" className="secondary" onClick={() => onGrid({ ...grid, splits: { ...grid.splits, [cutKey]: { ...cut, dir: cut.dir === 'x' ? 'y' : 'x' } } }, `Turned the extra beam in ${room}`)}>Turn it</button>
          </div>
          <p className="row-note">The other part is {fmt(whole * (1 - cut.at), 2)} m.</p>
        </>
      )}
      {part && (part.mine || part.state !== 'ok' || pro) && <Advice key={`advice ${part.kind} ${part.id}`} part={part} onUse={onUse} />}
      {pro && (beam || column) && <Similar key={`similar ${beam?.id ?? column!.id}`} loads={loads} beam={beam} column={column} onSizes={onSizes} />}
      <div className="table-wrap">
        <table>
          {head}
          <tbody>
            {slab && <Row name="Roof" {...slab.roof} unit="kN/m²" />}
            {slab?.floor && <Row name="Floors below it" {...slab.floor} unit="kN/m²" />}
            {beam && [...beam.levels].reverse().map((l) => <Row key={l.level} look={mark(l.level)} name={over(l.level, l.roof)} dead={l.dead} live={l.live} unit="kN" />)}
            {column && [...column.storeys].reverse().map((s) => <Row key={s.level} look={mark(s.level)} name={`${floorName(s.level)} floor`} dead={s.dead} live={s.live} unit="kN" />)}
            {column && <Row name="Footing" dead={column.footing.dead} live={column.footing.live} unit="kN" />}
          </tbody>
        </table>
      </div>
      <div className="export-buttons">
        {slab && <button type="button" onClick={() => open('slab', part?.send ?? slab.send, `slab ${slab.id}`)}>Open its full design</button>}
        {beam && <button type="button" onClick={() => open('beam', part?.send ?? beam.send, `beam ${beam.id}`)}>Open its full design</button>}
        {column && <button type="button" onClick={() => open('column', part?.send ?? column.send, `column ${column.id}`)}>Open its full design</button>}
        {column && !shared && footing?.line !== 'pile' && footing?.line !== 'strap' && footing?.line !== 'stuck' && <button type="button" className="secondary" onClick={() => open('footing', footing?.send ?? column.footing.send, `column ${column.id}`)}>Open its footing</button>}
      </div>
      {beam && beam.levels.some((l) => l.points.length > 0) && <p className="row-note">It also holds the end of an extra beam, or a column above, as a point load.</p>}
      {cutOff && <div className="size-boxes"><button type="button" className="secondary" onClick={() => onGrid(cutOff, `Cut the corner off room ${name}`)}>Cut this corner off with a slanted wall</button></div>}
      {(slab?.triangle || frame?.slant) && <div className="size-boxes"><button type="button" className="secondary" onClick={() => onGrid(squareCorner(grid, picked!.id), `Made corner ${name} square`)}>Make this corner square again</button></div>}
      {leave.length > 0 && <Remove key={`remove ${picked!.id} ${level}`} options={leave} onTry={onTry} onDo={onGrid} />}
    </section>
  )
}
