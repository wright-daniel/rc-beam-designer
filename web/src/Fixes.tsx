import { useEffect, useState } from 'react'
import type { BuildingInput, FixOption, Fixes as Found, Part } from './api'

/** What needs attention, and changes that put it right: all together, or one problem at a time. */
export function Fixes({ bad, find, onApply, onPick }: {
  bad: number
  /** Look for changes, each tried on the whole building. */
  find: (live: () => boolean, show: (f: Found) => void) => Promise<void>
  onApply: (set: Partial<BuildingInput>, label: string) => void
  onPick: (kind: Part['kind'], id: string) => void
}) {
  const [want, setWant] = useState<'all' | 'each' | null>(null)
  const [found, setFound] = useState<Found | 'failed' | null>(null)
  const [again, setAgain] = useState(0)
  useEffect(() => {
    // Looks ahead, before it is asked, once the building has been left alone for a moment.
    let live = true
    const wait = setTimeout(() => { find(() => live, setFound).catch(() => { if (live) setFound('failed') }) }, 300)
    return () => { live = false; clearTimeout(wait) }
  }, [find, again])
  const plan = found && found !== 'failed' ? found.plan : null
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
        <button type="button" aria-pressed={want === 'all'} onClick={() => setWant('all')}>Fix recommended issues</button>
        <button type="button" className="secondary" aria-pressed={want === 'each'} onClick={() => setWant('each')}>Review one by one</button>
      </div>
      {want && !found && <p role="status">Trying changes on the whole building. A big building can take a minute…</p>}
      {found === 'failed' && <p className="too-small" role="alert">This could not be worked out. Check the boxes marked red, then try again. <button type="button" className="link" onClick={() => { setFound(null); setAgain(again + 1) }}>Try again</button></p>}
      {want === 'all' && found && found !== 'failed' && (plan ? (
        <div className="trial" role="status">
          <h3>What would change</h3>
          <ul className="notes">{plan.steps.map((s) => <li key={s}>{s}</li>)}</ul>
          <p><strong>{found.before} → {plan.left}</strong> parts need attention. {plan.change[0].toUpperCase() + plan.change.slice(1)}.</p>
          {plan.left > 0 && <p className="row-note">These would stay: {plan.still.join(', ')}{plan.left > plan.still.length ? ' and more' : ''}. Look at them one by one.</p>}
          <div className="size-boxes">
            <button type="button" onClick={() => onApply(plan.set, `Fixed: ${plan.steps.join(', ')}`)}>Apply these changes</button>
            <button type="button" className="secondary" onClick={() => setWant(null)}>Not now</button>
          </div>
          <p className="row-note">Everything is checked again afterwards. Undo brings your version back.</p>
        </div>
      ) : <p>No change of sizes, columns or footings helps here. Look at the problems one by one to see why.</p>)}
      {want === 'each' && found && found !== 'failed' && issues.map((i) => (
        <div key={i.title + i.part.id} className="idea">
          <h3>{i.title}</h3>
          <p>{i.why} <button type="button" className="link" onClick={() => onPick(i.part.kind, i.part.id)}>Show it</button></p>
          {i.options.length ? i.options.map(option) : <p className="row-note">No change the software can make solves this one. Shorten the span, reduce the load, or ask an engineer.</p>}
        </div>
      ))}
    </section>
  )
}
