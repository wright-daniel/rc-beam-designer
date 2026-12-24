import { useEffect, useState } from 'react'
import type { BuildingInput, FixOption, FixPlan, FixProgress, Fixes as Found, Part } from './api'
import { CompareBuilding, NoAnswer, StillOpen } from './Compare'
import { costChange } from './shared'

/** Seconds after which the search ends with the best it has. */
const LONGEST = 120

/** What needs attention, and changes that put it right: all together, or one problem at a time. */
export function Fixes({ bad, find, onApply, onPick }: {
  bad: number
  /** Look for changes, each tried on the whole building. */
  find: (live: () => boolean, show: (f: Found) => void, onTurn: (p: FixProgress) => void) => Promise<void>
  onApply: (set: Partial<BuildingInput>, label: string) => void
  onPick: (kind: Part['kind'], id: string) => void
}) {
  const [want, setWant] = useState<'all' | 'each' | null>(null)
  const [found, setFound] = useState<Found | 'failed' | null>(null)
  const [again, setAgain] = useState(0)
  const [soFar, setSoFar] = useState<FixProgress>({ tried: 0, plan: null })
  const [asked, setAsked] = useState(0)
  const [now, setNow] = useState(0)
  /** The search was ended early, by the user or by the clock. */
  const [stopped, setStopped] = useState(false)
  useEffect(() => {
    // Looks ahead, before it is asked, once the building has been left alone for a moment.
    if (stopped) return
    let live = true
    const wait = setTimeout(() => { find(() => live, setFound, setSoFar).catch(() => { if (live) setFound('failed') }) }, 300)
    return () => { live = false; clearTimeout(wait) }
  }, [find, again, stopped])
  const busy = !!want && !found && !stopped
  useEffect(() => {
    if (!busy) return
    const tick = setInterval(() => {
      setNow(Date.now())
      if (Date.now() - asked > LONGEST * 1000) setStopped(true)
    }, 1000)
    return () => clearInterval(tick)
  }, [busy, asked])
  const ask = (what: 'all' | 'each') => { if (!busy) { setAsked(Date.now()); setNow(Date.now()) } setWant(what) }
  const retry = () => { setFound(null); setStopped(false); setAsked(Date.now()); setNow(Date.now()); setAgain(again + 1) }
  const plans: FixPlan[] = found && found !== 'failed' ? found.plans : !found && soFar.plan ? [soFar.plan] : []
  const waited = Math.max(0, Math.round((now - asked) / 1000))
  const issues = found && found !== 'failed' ? found.issues : []
  const left = (n: number, estimate: string | null) => (n ? `${n} part${n > 1 ? 's' : ''} would still need attention` : estimate ? 'every other part would pass its own checks, and a pile test has to prove the foundation' : 'every part would pass its own checks')
  const option = (o: FixOption, k: number) => (
    <div key={o.title} className="fix-option">
      <strong>{o.title}{o.estimate ? <span className="tag estimate">Estimate</span> : k === 0 && !o.left && <span className="tag">Recommended</span>}</strong>
      <p>{o.why}</p>
      <CompareBuilding rows={o.rows} open={false} />
      <p className="result-line">{left(o.left, o.estimate)[0].toUpperCase() + left(o.left, o.estimate).slice(1)}. It costs about {costChange(o.more).replace('costs ', '')}.</p>
      <StillOpen items={o.open} />
      <button type="button" className={k ? 'secondary' : ''} onClick={() => onApply(o.set, o.title)}>Apply</button>
    </div>
  )
  return (
    <section className="card fixes" aria-live="polite">
      <h2>Your building needs a few changes</h2>
      <p>{bad} part{bad > 1 ? 's need' : ' needs'} attention. The software can look for changes and test each one on the whole building first.</p>
      <div className="size-boxes">
        <button type="button" aria-pressed={want === 'all'} onClick={() => ask('all')}>Fix recommended issues</button>
        <button type="button" className="link" aria-pressed={want === 'each'} onClick={() => ask('each')}>or look at them one by one</button>
      </div>
      {busy && (
        <div className="searching">
          <p>Trying changes on the whole building: {soFar.tried} tried in {waited} second{waited === 1 ? '' : 's'}. It stops by itself after {LONGEST / 60} minutes at most.</p>
          <progress aria-label="Trying changes" />
          <button type="button" className="secondary" onClick={() => setStopped(true)}>Stop</button>
        </div>
      )}
      {want && !found && stopped && <p role="status">{soFar.tried ? `Stopped after ${soFar.tried} change${soFar.tried === 1 ? '' : 's'}.` : 'Stopped before the first change was tested.'} {want === 'each' ? 'The list of single problems was not finished.' : soFar.plan ? 'This is the best one found.' : soFar.tried ? 'None of them helped so far, but not every change was tried.' : ''} <button type="button" className="link" onClick={retry}>Search on</button></p>}
      {want && !found && stopped && !soFar.plan && <NoAnswer outcome={{ kind: 'search', text: 'This does not mean that nothing helps. Let the search go on, or look at the red parts on the plan.' }} />}
      {found === 'failed' && <p className="too-small" role="alert">This could not be worked out. Check the boxes marked red, then try again. <button type="button" className="link" onClick={retry}>Try again</button></p>}
      {want === 'all' && plans.length > 0 && (
        <div className="trial" role="status">
          <h3>{busy ? 'The best change so far' : plans.length > 1 ? `${plans.length} ways to do it. Choose one` : 'What would change'}</h3>
          <div className="plans">
            {plans.map((p, k) => (
              <div key={p.steps.join()} className={k ? 'plan' : 'plan best'}>
                {plans.length > 1 && <strong>Choice {k + 1}{p.estimate ? <span className="tag estimate">Estimate</span> : k === 0 && <span className="tag">{p.left ? 'Fewest problems left' : 'Recommended'}</span>}</strong>}
                {plans.length === 1 && p.estimate && <strong><span className="tag estimate">Estimate</span></strong>}
                <ul className="notes">{p.steps.map((s) => <li key={s}>{s}</li>)}</ul>
                {p.whys.map((w) => <p key={w} className="row-note">{w}</p>)}
                <CompareBuilding rows={p.rows} open={k === 0} />
                <p className="result-line">{found && found !== 'failed' ? found.before : bad} → {p.left} parts need attention{p.estimate ? ', and a pile test has to prove the foundation' : ''}. About {costChange(p.more)}.</p>
                {p.left > 0 && <p className="row-note">These would stay: {p.still.join(', ')}{p.left > p.still.length ? ' and more' : ''}. Look at them one by one to see why.</p>}
                <StillOpen items={p.open} />
                <button type="button" className={k ? 'secondary' : ''} onClick={() => onApply(p.set, `Fixed: ${p.steps.join(', ')}`)}>Apply {plans.length > 1 ? `choice ${k + 1}` : 'these changes'}</button>
              </div>
            ))}
          </div>
          <p className="row-note">Each choice was designed again as a whole building, with its loads, footings and cost. {plans.length > 1 ? 'The one that leaves the fewest problems is first, then the cheapest. ' : ''}Undo brings your version back. <button type="button" className="link" onClick={() => setWant(null)}>Not now</button></p>
        </div>
      )}
      {want === 'all' && found && found !== 'failed' && !plans.length && (
        <>
          <p>No change helps every part together. This is what stands in the way:</p>
          {issues.map((i) => i.outcome && <div key={i.title + i.part.id}><h3>{i.title}</h3><NoAnswer outcome={i.outcome} /></div>)}
        </>
      )}
      {want === 'each' && found && found !== 'failed' && issues.map((i) => (
        <div key={i.title + i.part.id} className="idea">
          <h3>{i.title}</h3>
          <p>{i.why} <button type="button" className="link" onClick={() => onPick(i.part.kind, i.part.id)}>Show it</button></p>
          {i.options.map(option)}
          {i.outcome && <NoAnswer outcome={i.outcome} />}
        </div>
      ))}
    </section>
  )
}
