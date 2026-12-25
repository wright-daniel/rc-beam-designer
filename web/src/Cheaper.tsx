import { useEffect, useState } from 'react'
import { findCheaper, type BuildingInput, type Cheaper as Found, type Quantities } from './api'
import { CompareBuilding, StillOpen } from './Compare'
import { costChange, fmt } from './shared'

/** Seconds after which the search ends with the best it has. */
const LONGEST = 180

/** Versions of the building that cost less and still pass every check, searched for when asked. */
export function Cheaper({ input, now, price, bad, onApply }: {
  input: () => BuildingInput
  /** Rupees for the building as it is, null while it is being checked. */
  now: number | null
  /** Rupees for these quantities at the user's own prices. */
  price: (q: Quantities) => number
  bad: number
  onApply: (set: Partial<BuildingInput>, label: string) => void
}) {
  const [found, setFound] = useState<Found | null>(null)
  const [state, setState] = useState<'idle' | 'busy' | 'done' | 'stopped' | 'failed'>('idle')
  const [asked, setAsked] = useState(0)
  const [time, setTime] = useState(0)
  useEffect(() => {
    if (state !== 'busy') return
    let live = true
    const began = Date.now()
    findCheaper(input(), () => live, setFound).then((r) => { if (r && live) { setFound(r); setState('done') } }).catch(() => { if (live) setState('failed') })
    const tick = setInterval(() => { setTime(Math.round((Date.now() - began) / 1000)); if (Date.now() - began > LONGEST * 1000) setState('stopped') }, 1000)
    return () => { live = false; clearInterval(tick) }
    // The input is new on every drawing of the page. This is made again when the building changes.
    // oxlint-disable-next-line react-hooks/exhaustive-deps
  }, [state, asked])
  const start = () => { setTime(0); setAsked(asked + 1); setState('busy') }
  // The search uses usual prices. What counts is the saving at the prices of this user.
  const plans = now === null ? [] : (found?.plans ?? []).map((p) => ({ ...p, mine: price(p.quantities) })).filter((p) => p.mine < 0.995 * now).sort((a, b) => a.mine - b.mine)
  const busy = state === 'busy'
  return (
    <div className="idea" id="cheaper" aria-live="polite">
      <h3>Make it cheaper, and keep it safe</h3>
      <p>The app looks for thinner slabs, smaller columns and beams, and a better column layout. It designs the whole building again for each try, and keeps only what passes every check.</p>
      {bad > 0 ? <p className="row-note">First fix the {bad} part{bad > 1 ? 's' : ''} that need{bad > 1 ? '' : 's'} attention. Then the search can start.</p>
        : !busy && state !== 'done' && <button type="button" className="secondary" disabled={now === null} onClick={start}>{state === 'stopped' ? 'Search on' : 'Find savings'}</button>}
      {busy && (
        <div className="searching">
          <p>{found?.tried ?? 0} versions tried in {time} second{time === 1 ? '' : 's'}. It stops by itself after {LONGEST / 60} minutes at most.</p>
          <progress aria-label="Looking for savings" />
          <button type="button" className="secondary" onClick={() => setState('stopped')}>Stop</button>
        </div>
      )}
      {state === 'failed' && <p className="too-small" role="alert">This could not be worked out. Try again.</p>}
      {state === 'stopped' && <p role="status">Stopped after {found?.tried ?? 0} versions. {plans.length ? 'These are the best so far.' : 'Nothing cheaper was found yet.'}</p>}
      {state === 'done' && !plans.length && <p role="status">Nothing cheaper found. {found?.tried ?? 0} other versions were designed in full, and none costs less at your prices and passes every check.</p>}
      {plans.length > 0 && now !== null && (
        <div className="trial">
          <h3>{busy ? 'Best so far' : plans.length > 1 ? `${plans.length} ways to save. Choose one` : 'What would change'}</h3>
          <div className="plans">
            {plans.map((p, k) => (
              <div key={p.steps.join()} className={k ? 'plan' : 'plan best'}>
                <strong>Saves {fmt(100 * (1 - p.mine / now), 0)}%{k === 0 && plans.length > 1 && <span className="tag">Cheapest</span>}</strong>
                <ul className="notes">{p.steps.map((s) => <li key={s}>{s}</li>)}</ul>
                {p.whys.map((w) => <p key={w} className="row-note">{w}</p>)}
                <CompareBuilding rows={p.rows} open={k === 0} />
                <p className="result-line">All parts pass. About {costChange(p.mine - now)}.</p>
                <StillOpen items={p.open} />
                <button type="button" className={k ? 'secondary' : ''} onClick={() => onApply(p.set, `Cheaper: ${p.steps.join(', ').toLowerCase()}`)}>Use this version</button>
              </div>
            ))}
          </div>
          <p className="row-note">Savings are on the cost of the structure, at the prices you chose. Loads, soil and earthquake settings, and sizes you chose by hand with the columns where they are, stay the same. Concrete weaker than M25 is not offered, because IS 456 asks for M25 where concrete touches the ground. Undo brings your version back.</p>
        </div>
      )}
    </div>
  )
}
