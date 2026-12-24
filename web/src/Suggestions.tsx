import type { Changes, EconomyData, Suggestions as Data } from './api'
import { Compare, NoAnswer, StillOpen } from './Compare'
import { costChange, fmt } from './shared'

/** "at least 45 kN·m": which way the limit goes shows from the side that failed. */
function limit(failed: { required: number | null; provided: number | null }, required: number, unit = '') {
  return `${(failed.provided ?? 0) < (failed.required ?? 0) ? 'at least' : 'at most'} ${fmt(required, 2)} ${unit}`.trim()
}

/** Why a design does not pass, and the cheapest changes that make it pass. */
export function Suggestions({ data, onUse, busy }: { data?: Data | null; onUse: (changes: Changes) => void; busy: boolean }) {
  if (!data) return null
  const several = data.options.length > 1
  return (
    <section className="card suggestions">
      <h2>How to make it safe</h2>
      <h3>What is wrong</h3>
      <ul className="notes">
        {data.problems.map((p) => (
          <li key={p.name}>
            {p.text}
            {p.provided !== null && p.required !== null && (
              <div className="row-note">{p.name}: now {fmt(p.provided, 2)}, must be {limit(p, p.required, p.unit)}</div>
            )}
          </li>
        ))}
      </ul>
      {data.outcome ? <NoAnswer outcome={data.outcome} /> : data.none && <p>{data.none}</p>}
      {data.options.length > 0 && <h3>{several && data.options[0].cost !== null ? 'What you can do, cheapest first' : 'What you can do'}</h3>}
      {data.options.map((o, i) => (
        <div key={o.title} className="option">
          <div className="option-head">
            <strong>{several && `${i + 1}. `}{o.title}</strong>
            {o.cost !== null && <span className="row-note">about ₹{fmt(o.cost, 0)}{o.more !== null && `, ${costChange(o.more)}`}{several && i === 0 && ', the cheapest'}</span>}
          </div>
          {o.checks !== null && <p className="passes">✓ Passes all {o.checks} checks</p>}
          <Compare rows={o.rows} />
          <ul className="notes">
            {o.why.filter((w) => w.text).map((w, n, all) => (
              <li key={w.topic}>
                {all.findIndex((x) => x.text === w.text) === n && w.text}
                {w.after && w.after.provided !== null && w.after.required !== null && w.before.provided !== null && (
                  <div className="row-note">
                    {w.name}: {fmt(w.before.provided, 2)} becomes {fmt(w.after.provided, 2)}, must be {limit(w.before, w.after.required, w.after.unit)}
                  </div>
                )}
              </li>
            ))}
          </ul>
          {o.caution && <p className="row-note">{o.caution}</p>}
          <StillOpen items={o.open} />
          {Object.keys(o.changes).length > 0 && (
            <button type="button" className="secondary" disabled={busy} onClick={() => onUse(o.changes)}>Use this and design again</button>
          )}
        </div>
      ))}
      {data.options.length > 0 && <p className="row-note">Each option was designed again in full before being offered. {data.costNote}</p>}
    </section>
  )
}

const LEVEL = { good: 'Good value', some: 'Could be cheaper', much: 'Bigger than it needs to be' }

/** Whether a safe design is good value, and cheaper sections that also pass. */
export function Economy({ data, onUse, busy }: { data?: EconomyData | null; onUse: (changes: Changes) => void; busy: boolean }) {
  if (!data) return null
  return (
    <section className="card suggestions economy">
      <h2>{LEVEL[data.level]}</h2>
      <p>
        {data.level === 'good' ? 'No nearby size is clearly cheaper and still passes every check.'
          : `It is safe, but about ${fmt(100 * data.saving, 0)}% of its cost can be saved.`}
        {data.use !== null && ` It uses ${fmt(100 * data.use, 0)}% of its strength.`}
      </p>
      {data.options.map((o) => (
        <div key={o.title} className="option">
          <div className="option-head">
            <strong>{o.title}</strong>
            <span className="row-note">about ₹{fmt(o.cost, 0)} instead of ₹{fmt(data.cost, 0)}</span>
          </div>
          <p>{o.why}{o.use !== null && ` It then uses ${fmt(100 * o.use, 0)}% of its strength.`}</p>
          {o.caution && <p className="row-note">{o.caution}</p>}
          <button type="button" className="secondary" disabled={busy} onClick={() => onUse(o.changes)}>Use this and design again</button>
        </div>
      ))}
      {data.options.length > 0 && <p className="row-note">Each option was designed again in full before being offered. {data.costNote}</p>}
    </section>
  )
}
