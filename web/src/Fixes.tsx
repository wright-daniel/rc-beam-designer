import { useEffect, useState } from 'react'
import type { BuildingInput, FixOption, FixProgress, Fixes as Found, Part } from './api'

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
  const plan = found && found !== 'failed' ? found.plan : found ? null : soFar.plan
  const waited = Math.max(0, Math.round((now - asked) / 1000))
  const issues = found && found !== 'failed' ? found.issues : []
  const left = (n: number) => (n ? `${n} part${n > 1 ? 's' : ''} would still need attention` : 'every part would pass its own checks')
  const option = (o: FixOption, k: number) => (
    <div key={o.title} className="fix-option">
      <strong>{o.title}{k === 0 && <span className="tag">Recommended</span>}</strong>
      <p>{o.why}</p>
      <p className="row-note">With it, {left(o.left)}. {o.change[0].toUpperCase() + o.change.slice(1)}.</p>
      <button type="button" className={k ? 'secondary' : ''} onClick={() => onApply(o.set, o.title)}>Apply</button>
    </div>
  )
  return (
    <section className="card fixes" aria-live="polite">
      <h2>Your building needs a few changes</h2>
      <p>{bad} part{bad > 1 ? 's need' : ' needs'} attention. The software can look for changes and test each one on the whole building first.</p>
      <div className="size-boxes">
        <button type="button" aria-pressed={want === 'all'} onClick={() => ask('all')}>Fix recommended issues</button>
        <button type="button" className="secondary" aria-pressed={want === 'each'} onClick={() => ask('each')}>Review one by one</button>
      </div>
      {busy && (
        <div className="searching">
          <p>Trying changes on the whole building: {soFar.tried} tried in {waited} second{waited === 1 ? '' : 's'}. It stops by itself after {LONGEST / 60} minutes at most.</p>
          <progress aria-label="Trying changes" />
          <button type="button" className="secondary" onClick={() => setStopped(true)}>Stop</button>
        </div>
      )}
      {want && !found && stopped && <p role="status">{soFar.tried ? `Stopped after ${soFar.tried} change${soFar.tried === 1 ? '' : 's'}.` : 'Stopped before the first change was tested.'} {want === 'each' ? 'The list of single problems was not finished.' : soFar.plan ? 'This is the best one found.' : soFar.tried ? 'None of them helped so far.' : ''} <button type="button" className="link" onClick={retry}>Search on</button></p>}
      {found === 'failed' && <p className="too-small" role="alert">This could not be worked out. Check the boxes marked red, then try again. <button type="button" className="link" onClick={retry}>Try again</button></p>}
      {want === 'all' && found !== 'failed' && (plan ? (
        <div className="trial" role="status">
          <h3>{busy ? 'The best change so far' : 'What would change'}</h3>
          <ul className="notes">{plan.steps.map((s) => <li key={s}>{s}</li>)}</ul>
          <p><strong>{found ? found.before : bad} → {plan.left}</strong> parts need attention. {plan.change[0].toUpperCase() + plan.change.slice(1)}.</p>
          {plan.left > 0 && <p className="row-note">These would stay: {plan.still.join(', ')}{plan.left > plan.still.length ? ' and more' : ''}. Look at them one by one.</p>}
          <div className="size-boxes">
            <button type="button" onClick={() => onApply(plan.set, `Fixed: ${plan.steps.join(', ')}`)}>Apply these changes</button>
            <button type="button" className="secondary" onClick={() => setWant(null)}>Not now</button>
          </div>
          <p className="row-note">Everything is checked again afterwards. Undo brings your version back.</p>
        </div>
      ) : found && <p>No change of sizes, columns or footings helps here. Look at the problems one by one to see why.</p>)}
      {want === 'each' && found && found !== 'failed' && issues.map((i) => (
        <div key={i.title + i.part.id} className="idea">
          <h3>{i.title}</h3>
          <p>{i.why} <button type="button" className="link" onClick={() => onPick(i.part.kind, i.part.id)}>Show it</button></p>
          {i.options.length ? i.options.map(option) : <p className="row-note">No change the software can make solves this one. {i.part.kind === 'lift' ? 'Move the lift, or ask an engineer.' : 'Shorten the span, reduce the load, or ask an engineer.'}</p>}
        </div>
      ))}
    </section>
  )
}
