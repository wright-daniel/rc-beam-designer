import type { Outcome } from './api'
import { costChanges, type Estimate } from './cost'

/** What a change does to the sizes: now, and then. */
export function Compare({ rows }: { rows: [string, string, string][] }) {
  if (!rows.length) return null
  return (
    <table className="compare">
      <thead><tr><th scope="col">What changes</th><th scope="col">Now</th><th scope="col">Then</th></tr></thead>
      <tbody>{rows.map(([what, now, then]) => <tr key={what}><th scope="row">{what}</th><td>{now}</td><td>{then}</td></tr>)}</tbody>
    </table>
  )
}

/** The totals of a whole building, with the sizes of its parts to unfold. */
export function CompareBuilding({ rows, open }: { rows: [string, string, string][]; open: boolean }) {
  const total = (r: [string, string, string]) => r[0] === 'Concrete' || r[0] === 'Steel'
  const sizes = rows.filter((r) => !total(r))
  return (
    <>
      {sizes.length > 0 && <details open={open}><summary>Sizes now and then</summary><Compare rows={sizes} /></details>}
      <Compare rows={rows.filter(total)} />
    </>
  )
}

/** Where the money goes, now and then. */
export function CompareCost({ now, then }: { now: Estimate; then: Estimate }) {
  const lakh = (v: number) => (v / 1e5).toFixed(2)
  const less = (d: number) => (Math.abs(d) < 500 ? '0' : `${d < 0 ? '−' : '+'}${lakh(Math.abs(d))}`)
  return (
    <table className="compare money">
      <thead><tr><th scope="col">₹ lakh</th><th scope="col">Now</th><th scope="col">Then</th><th scope="col">Change</th></tr></thead>
      <tbody>{costChanges(now, then).map((r) => <tr key={r.name}><th scope="row">{r.name}</th><td>{lakh(r.now)}</td><td>{lakh(r.then)}</td><td>{less(r.then - r.now)}</td></tr>)}</tbody>
      <tfoot><tr><th scope="row">Total</th><td>{lakh(now.total)}</td><td>{lakh(then.total)}</td><td>{less(then.total - now.total)}</td></tr></tfoot>
    </table>
  )
}

/** What a change leaves to be settled. */
export function StillOpen({ items }: { items: string[] }) {
  if (!items.length) return null
  return <><p className="row-note"><strong>This is an estimate. Have a professional confirm:</strong></p><ul className="notes small">{items.map((t) => <li key={t}>{t}</li>)}</ul></>
}

const ENDING: Record<Outcome['kind'], string> = {
  search: 'The search was not finished',
  limit: 'No size within the limits passes',
  missing: 'Something is not known yet',
  judgement: 'An engineer has to decide this',
  unsupported: 'This ground is too weak for this building',
}

/** Why nothing was found, and what is needed next. */
export function NoAnswer({ outcome }: { outcome: Outcome }) {
  return (
    <div className={`no-answer ${outcome.kind}`}>
      <strong>{ENDING[outcome.kind]}</strong>
      <p>{outcome.text}</p>
      {!!outcome.governing?.length && <p className="row-note">Decided by: {outcome.governing.join('; ')}.</p>}
      {!!outcome.needs?.length && <ul className="notes small">{outcome.needs.map((t) => <li key={t}>{t}</li>)}</ul>}
    </div>
  )
}
