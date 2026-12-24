import { useState } from 'react'
import { compareWalls } from './api'
import type { WallComparison, WallInput, WallResponse } from './api'
import { fmt } from './shared'

const STATE = { ok: 'Checked', fails: 'Does not pass', assumed: 'Assumed', open: 'Not checked here' } as const

/** What a retaining wall needs checked, and which of it was done. */
export function GroundChecks({ rows }: { rows: WallResponse['ground'] }) {
  return (
    <section className="card">
      <h2>The wall and its ground</h2>
      <ul className="ground-checks">
        {rows.map((r) => <li key={r.name}><strong>{r.name}</strong><span className={`state is-${r.state}`}>{STATE[r.state]}</span><p>{r.text}</p></li>)}
      </ul>
    </section>
  )
}

/** The three kinds of wall on the same ground, each at its cheapest size. */
export function CompareWalls({ input, onUse }: { input: WallInput; onUse: (kind: string) => void }) {
  const [found, setFound] = useState<WallComparison | null>(null)
  const [busy, setBusy] = useState(false)
  const [failed, setFailed] = useState(false)
  async function go() {
    setBusy(true)
    setFailed(false)
    try { setFound(await compareWalls(input)) } catch { setFailed(true) } finally { setBusy(false) }
  }
  const now = input.kind ?? 'cantilever'
  const best = found?.rows.find((r) => r.kind === found.best)
  return (
    <section className="card">
      <h2>Kinds of wall side by side</h2>
      <p>The same earth held by a cantilever, a gravity and a counterfort wall, each at the cheapest size that passes.</p>
      {!found && <button type="button" className="secondary" disabled={busy} onClick={() => void go()}>{busy ? 'Working them out…' : 'Compare kinds of wall'}</button>}
      {failed && <p className="too-small">That did not work. Try again.</p>}
      {found && (
        <>
          <ul className="kinds">
            {found.rows.map((r) => (
              <li key={r.kind} className={now === r.kind ? 'now' : ''}>
                <div className="kind-head">
                  <button type="button" className="link" aria-pressed={now === r.kind} onClick={() => onUse(r.kind)}>{r.name}</button>
                  {best === r && <span className="tag">Recommended</span>}
                  {r.passes && <span className="kind-cost">₹{fmt(r.cost, 0)}</span>}
                </div>
                <p className={r.passes ? 'kind-ok' : 'too-small'}>{r.passes ? 'All checks pass' : `No size passes: ${r.fails.join(', ').toLowerCase()}`}</p>
                <dl>
                  <div><dt>Size</dt><dd>{r.size}</dd></div>
                  <div><dt>Concrete, steel</dt><dd>{fmt(r.concrete, 1)} m³, {r.steel ? `${fmt(r.steel, 0)} kg` : 'no steel'}</dd></div>
                  <div><dt>Digging</dt><dd>{fmt(r.dig, 1)} m³</dd></div>
                </dl>
                <p className="row-note">{r.limit}</p>
              </li>
            ))}
          </ul>
          <p className="row-note">For one metre of wall, at rough prices. {best ? 'Recommended: the cheapest one that passes every check made here.' : 'None of them passes, so none is recommended.'} Tap a name to design it.</p>
        </>
      )}
    </section>
  )
}
