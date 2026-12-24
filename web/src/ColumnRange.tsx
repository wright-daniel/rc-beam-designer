import { useEffect, useRef, useState } from 'react'
import { columnChoices } from './api'
import type { BuildingDesign, BuildingInput, ColumnChoice } from './api'
import { KIND_NAMES } from './quantities'
import { fmt } from './shared'
import { NumberBox } from './ui'

/** At most this many are designed at once: each is a whole building. */
const MOST = 5

interface Row { columns: number; column: number; deep: number; slab: number; footing: number; concrete: number; steel: number; cost: number; bad: string[] }

function rowOf(d: BuildingDesign, price: (d: BuildingDesign) => number): Row {
  const { loads, parts } = d
  const kinds = loads.quantities?.kinds ?? []
  const failing = parts.filter((p) => p.state !== 'ok')
  return {
    columns: loads.columns.length, column: Math.max(...loads.columns.map((c) => c.size)), deep: Math.max(...loads.beams.map((m) => m.D)), slab: loads.slab,
    footing: Math.max(0, ...parts.map((p) => (p.rect ? 1000 * Math.max(p.rect[2] - p.rect[0], p.rect[3] - p.rect[1]) : 0))),
    concrete: kinds.reduce((a, k) => a + k.concrete, 0), steel: kinds.reduce((a, k) => a + k.steel.reduce((s, d) => s + d.kg, 0), 0), cost: price(d),
    bad: [...new Set(failing.map((p) => (KIND_NAMES[p.kind as keyof typeof KIND_NAMES] ?? 'Other parts').toLowerCase()))],
  }
}

/** Evenly spread, with the first and the last. */
const spread = <T,>(all: T[]) => (all.length <= MOST ? all : Array.from({ length: MOST }, (_, k) => all[Math.round((k * (all.length - 1)) / (MOST - 1))]))

const and = (list: string[]) => (list.length > 1 ? `${list.slice(0, -1).join(', ')} and ${list[list.length - 1]}` : list[0])

/** What another number of columns asks of the rest of the building. */
function meaning(r: Row, now: Row): string {
  const moved = (name: string, a: number, b: number, unit = ' mm') => (Math.abs(a - b) < 1 ? [] : [`${name} go from ${fmt(a, 0)} to ${fmt(b, 0)}${unit}`])
  const sizes = [...moved('the largest columns', now.column, r.column), ...moved('the deepest beams', now.deep, r.deep), ...moved('the slabs', now.slab, r.slab)]
  const steel = now.steel ? r.steel / now.steel - 1 : 0
  const why = r.columns < now.columns ? 'Each column carries more floor and the beams reach further, so' : r.columns > now.columns ? 'Each column carries less floor and the beams are shorter, so' : 'With the same number in other places,'
  const bars = Math.abs(steel) < 0.01 ? 'the steel stays about the same' : `the building needs ${fmt(100 * Math.abs(steel), 0)}% ${steel > 0 ? 'more' : 'less'} steel`
  return `${why} ${and([...sizes, bars])}.`
}

export function ColumnRange({ input, now, design, onChoose, cost }: {
  cost: (d: BuildingDesign) => number
  input: () => BuildingInput; now: BuildingDesign | null
  design: (spacing: number[], live: () => boolean) => Promise<BuildingDesign | null>
  onChoose: (spacing: number[]) => Promise<void>
}) {
  const [all, setAll] = useState<ColumnChoice[] | null>(null)
  const [from, setFrom] = useState<number | null>(null)
  const [to, setTo] = useState<number | null>(null)
  const [tried, setTried] = useState<{ choice: ColumnChoice; row?: Row | null }[] | null>(null)
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState(false)
  const run = useRef(0)
  useEffect(() => () => { run.current = -1 }, [])
  const current = now?.loads.columns.length ?? 0

  async function find() {
    const mine = ++run.current
    const live = () => run.current === mine
    setBusy(true)
    setTried(null)
    setNote('')
    try {
      const can = all ?? await columnChoices(input())
      if (!live()) return
      setAll(can)
      if (!can.length) return setNote('The columns cannot be set out again around a balcony on part of a wall, or a stair or lift that would find no room. Take that out first.')
      const [low, high] = [from ?? can[0].columns, to ?? can[can.length - 1].columns].sort((a, b) => a - b)
      let fit = can.filter((c) => c.columns >= low && c.columns <= high)
      const [least, most] = [can[0].columns, can[can.length - 1].columns]
      if (!fit.length) {
        const gap = (c: ColumnChoice) => Math.max(low - c.columns, c.columns - high)
        fit = [...can].sort((a, b) => gap(a) - gap(b)).slice(0, 2).sort((a, b) => a.columns - b.columns)
        setNote(high < least ? `These rooms need at least ${least} columns. With fewer, a beam would be longer than 7.5 m, or a corner would have nothing under it. The nearest are shown.`
          : low > most ? `More than ${most} columns would stand too close together, so their footings would touch. The nearest are shown.`
            : `No even layout of these rooms gives ${low === high ? low : `${low} to ${high}`} columns. The nearest are shown.`)
      } else if (fit.length > MOST) setNote(`${fit.length} layouts fit your numbers. ${MOST} of them, spread out, are shown. Type a narrower range to see the others.`)
      const list: { choice: ColumnChoice; row?: Row | null }[] = spread(fit).map((choice) => ({ choice }))
      setTried([...list])
      for (const one of list) {
        const d = await design(one.choice.spacing, live).catch(() => null)
        if (!live()) return
        one.row = d ? rowOf(d, cost) : null
        setTried([...list])
      }
    } catch {
      if (live()) setNote('This could not be worked out. Check the boxes marked red, then try again.')
    } finally {
      if (live()) setBusy(false)
    }
  }

  const mine = now && rowOf(now, cost)
  const known = tried?.flatMap((t) => (t.row ? [t.row] : [])) ?? []
  const best = tried?.every((t) => t.row !== undefined) && known.length ? known.reduce((a, b) => (b.bad.length < a.bad.length || (b.bad.length === a.bad.length && b.cost < a.cost) ? b : a)) : null
  return (
    <div className="column-range">
      <div className="range-boxes">
        <NumberBox label="From" unit="columns" low={4} high={200} value={from} placeholder={all ? String(all[0]?.columns ?? '') : 'fewest'} onChange={(v) => setFrom(v && Math.round(v))} />
        <NumberBox label="To" unit="columns" low={4} high={200} value={to} placeholder={all ? String(all[all.length - 1]?.columns ?? '') : 'most'} onChange={(v) => setTo(v && Math.round(v))} />
        <button type="button" className="secondary" disabled={busy || !now} onClick={() => void find()}>{busy ? 'Designing…' : 'Find safe designs'}</button>
      </div>
      <p className="row-note">You have {current} now.{all?.length ? ` These rooms can stand on ${all[0].columns} to ${all[all.length - 1].columns}.` : ''}</p>
      {note && <p className="notice" role="status">{note}</p>}
      {tried?.map(({ choice, row }) => (
        <div key={choice.columns} className="range-row">
          <h4>{choice.columns} columns{row && row === best && known.length > 1 && <span className="tag">Recommended</span>}</h4>
          {row === undefined ? <p>Designing the whole building…</p> : row === null ? <p>This layout could not be designed.</p> : (
            <>
              <dl className="summary">
                <div><dt>Largest column</dt><dd>{row.column} × {row.column} mm</dd></div>
                <div><dt>Deepest beam</dt><dd>{row.deep} mm</dd></div>
                <div><dt>Slab</dt><dd>{row.slab} mm</dd></div>
                <div><dt>Longest footing</dt><dd>{fmt(row.footing / 1000)} m</dd></div>
                <div><dt>Concrete</dt><dd>{fmt(row.concrete, 0)} m³</dd></div>
                <div><dt>Steel</dt><dd>{fmt(row.steel / 1000)} tonnes</dd></div>
                <div><dt>Construction cost</dt><dd>₹{fmt(row.cost / 1e5, 1)} lakh</dd></div>
              </dl>
              {mine && <p>{meaning(row, mine)}</p>}
              <p className={row.bad.length ? 'too-small' : 'fine'}>{row.bad.length ? `Not safe yet: some ${and(row.bad)} still need attention. If you use it, the fixes are offered under Design of the whole building.` : 'Every part passes its checks.'}</p>
              <button type="button" className="secondary" disabled={busy} onClick={() => void onChoose(choice.spacing)}>Use {choice.columns} columns</button>
            </>
          )}
        </div>
      ))}
    </div>
  )
}
