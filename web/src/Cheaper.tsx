import { useEffect, useState } from 'react'
import { findCheaper, type BuildingInput, type Cheaper as Found, type Quantities } from './api'
import { CompareBuilding, CompareCost, StillOpen } from './Compare'
import { amounts as totals, whyCheaper, type Estimate } from './cost'
import { AIMS, bestFor, gain, kindsOf, type Aim, type Now, type Priced } from './savings'
import { costChange, fmt } from './shared'

/** Seconds after which the search for one aim ends with the best it has. */
const LONGEST = 180
const ALL = Object.keys(AIMS) as Aim[]
type End = 'done' | 'stopped' | 'failed'

/** Better versions of the building that still pass every check, searched for when asked: cheaper, with less material, or easier to build. */
export function Cheaper({ input, amounts, cost, bad, onApply }: {
  input: () => BuildingInput
  /** Quantities of the building as it is, null while it is being checked. */
  amounts: Quantities | null
  /** The cost of these quantities at the user's own prices. */
  cost: (q: Quantities) => Estimate
  bad: number
  onApply: (set: Partial<BuildingInput>, label: string) => void
}) {
  const [aim, setAim] = useState<Aim>('cost')
  const [found, setFound] = useState<Partial<Record<Aim, Found>>>({})
  const [ends, setEnds] = useState<Partial<Record<Aim, End>>>({})
  /** Aims still to search for; the first is being worked on. */
  const [queue, setQueue] = useState<Aim[]>([])
  const [time, setTime] = useState(0)
  const doing = queue[0]
  useEffect(() => {
    if (!doing) return
    let live = true
    const began = Date.now()
    const end = (how: End) => { live = false; setEnds((e) => ({ ...e, [doing]: how })); setTime(0); setQueue((q) => q.slice(1)) }
    const keep = (r: Found) => setFound((f) => ({ ...f, [doing]: r }))
    findCheaper(input(), doing, () => live, keep).then((r) => { if (r && live) { keep(r); end('done') } }).catch(() => { if (live) end('failed') })
    const tick = setInterval(() => { setTime(Math.round((Date.now() - began) / 1000)); if (live && Date.now() - began > LONGEST * 1000) end('stopped') }, 1000)
    return () => { live = false; clearInterval(tick) }
    // The input is new on every drawing of the page. This is made again when the building changes.
    // oxlint-disable-next-line react-hooks/exhaustive-deps
  }, [doing])
  const search = (aims: Aim[]) => { setTime(0); setEnds((e) => Object.fromEntries(Object.entries(e).filter(([k]) => !aims.includes(k as Aim)))); setQueue(aims) }
  const stop = () => { setEnds((e) => ({ ...e, ...Object.fromEntries(queue.filter((q) => found[q] || q === doing).map((q) => [q, 'stopped'])) })); setQueue([]) }

  const before = amounts && cost(amounts)
  const ease = ALL.map((a) => found[a]?.ease).find(Boolean)
  const now: Now | null = amounts && before && ease ? { quantities: amounts, ease, total: before.total } : null
  // The search uses usual prices. What counts here are the prices of this user.
  const all: Priced[] = !now ? [] : ALL.flatMap((a) => found[a]?.plans ?? []).map((p) => { const then = cost(p.quantities); return { ...p, then, mine: then.total } })
  const plans = now && found[aim] ? bestFor(aim, all, now) : []
  const mine = ends[aim], busy = doing === aim
  const looked = ALL.filter((a) => found[a])
  const left = ALL.filter((a) => ends[a] !== 'done')
  return (
    <div className="idea" id="cheaper" aria-live="polite">
      <h3>Save money or material, and keep it safe</h3>
      <p>Choose what matters most. The app designs the whole building again for each try, and keeps only what passes every check.</p>
      <div className="floors aims" role="group" aria-label="What matters most">
        {ALL.map((a) => <button key={a} type="button" aria-pressed={a === aim} onClick={() => setAim(a)}>{AIMS[a].name}</button>)}
      </div>
      <p className="row-note">{AIMS[aim].says}</p>
      {bad > 0 ? <p className="row-note">First fix the {bad} part{bad > 1 ? 's' : ''} that need{bad > 1 ? '' : 's'} attention. Then the search can start.</p>
        : !doing && (
          <div className="panel-buttons">
            {mine !== 'done' && <button type="button" disabled={!amounts} onClick={() => search([aim])}>{mine === 'stopped' ? 'Search on' : 'Find savings'}</button>}
            {left.length > 0 && !(left.length === 1 && left[0] === aim) && <button type="button" className="secondary" disabled={!amounts} onClick={() => search(left)}>Compare all three</button>}
          </div>
        )}
      {doing && (
        <div className="searching">
          <p>{AIMS[doing].name}: {found[doing]?.tried ?? 0} version{found[doing]?.tried === 1 ? '' : 's'} tried in {time} second{time === 1 ? '' : 's'}. {queue.length > 1 ? `Then ${queue.slice(1).map((q) => AIMS[q].name.toLowerCase()).join(' and ')}. ` : ''}It stops by itself after {LONGEST / 60} minutes{queue.length > 1 ? ' for each' : ''} at most.</p>
          <progress aria-label="Looking for savings" />
          <button type="button" className="secondary" onClick={stop}>Stop</button>
        </div>
      )}
      {mine === 'failed' && <p className="too-small" role="alert">This could not be worked out. Try again.</p>}
      {mine === 'stopped' && <p role="status">Stopped after {found[aim]?.tried ?? 0} version{found[aim]?.tried === 1 ? '' : 's'}. {plans.length ? 'These are the best so far.' : 'Nothing better was found yet.'}</p>}
      {mine === 'done' && !plans.length && <p role="status">Nothing better found. {found[aim]?.tried ?? 0} other versions were designed in full, and none is better for this aim and passes every check.</p>}
      {now && looked.length > 1 && <Aims now={now} rows={looked.map((a) => ({ aim: a, plan: bestFor(a, all, now)[0] }))} chosen={aim} onChoose={setAim} />}
      {plans.length > 0 && now && before && (
        <div className="trial">
          <h3>{busy ? 'Best so far' : plans.length > 1 ? `${plans.length} ways. Choose one` : 'What would change'}</h3>
          <div className="plans">
            {plans.map((p, k) => (
              <div key={JSON.stringify(p.set)} className={k ? 'plan' : 'plan best'}>
                <strong>{gain(aim, p, now)}{k === 0 && plans.length > 1 && <span className="tag">{aim === 'cost' ? 'Cheapest' : 'Best'}</span>}</strong>
                <ul className="notes">{p.steps.map((s) => <li key={s}>{s}</li>)}</ul>
                {p.whys.map((w) => <p key={w} className="row-note">{w}</p>)}
                {whyCheaper(now.quantities, p.quantities, before, p.then) && <p>{whyCheaper(now.quantities, p.quantities, before, p.then)}</p>}
                <CompareCost now={before} then={p.then} />
                <CompareBuilding rows={p.rows} open={false} />
                {before.missing.length > 0 && <p className="row-note">Some prices are missing, so this cost is not certain yet.</p>}
                <p className="result-line">All parts pass. About {costChange(p.mine - now.total)}.</p>
                <StillOpen items={p.open} />
                <button type="button" className={k ? 'secondary' : ''} onClick={() => onApply(p.set, `${AIMS[aim].name}: ${p.steps.join(', ').toLowerCase()}`)}>Use this version</button>
              </div>
            ))}
          </div>
          <p className="row-note">Costs are for the structure, at the prices you chose. Loads, soil and earthquake settings, and sizes you chose by hand with the columns where they are, stay the same. Concrete weaker than M25 is not offered, because IS 456 asks for M25 where concrete touches the ground.{aim === 'build' ? ' A footing that carries several columns keeps its own size.' : ''}</p>
        </div>
      )}
    </div>
  )
}

/** The best version of each aim beside the building as it is. */
function Aims({ now, rows, chosen, onChoose }: { now: Now; rows: { aim: Aim; plan?: Priced }[]; chosen: Aim; onChoose: (a: Aim) => void }) {
  const lakh = (v: number) => fmt(v / 1e5, 1), whole = (v: number) => Math.round(v).toLocaleString('en-IN')
  const line = (total: number, q: Quantities, kinds: number) => { const a = totals(q); return <><td>{lakh(total)}</td><td>{whole(a.m3)}</td><td>{fmt(a.kg / 1000, 1)}</td><td>{kinds}</td></> }
  return (
    <table className="compare aim-table">
      <caption>All of these pass every check</caption>
      <thead><tr><th scope="col">Version</th><th scope="col">₹ lakh</th><th scope="col">Concrete, m³</th><th scope="col">Steel, t</th><th scope="col">Different sizes</th></tr></thead>
      <tbody>
        <tr><th scope="row">Now</th>{line(now.total, now.quantities, kindsOf(now.ease))}</tr>
        {rows.map(({ aim, plan }) => (
          <tr key={aim} className={aim === chosen ? 'chosen' : ''}>
            <th scope="row"><button type="button" className="link" onClick={() => onChoose(aim)}>{AIMS[aim].name}</button></th>
            {plan ? line(plan.mine, plan.quantities, kindsOf(plan.ease)) : <td colSpan={4}>Nothing better than now</td>}
          </tr>
        ))}
      </tbody>
    </table>
  )
}
