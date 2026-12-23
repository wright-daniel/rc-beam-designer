import { useState } from 'react'
import type { Member, PassOn } from './api'
import { fmt } from './shared'
import type { Form, PageProps } from './shared'

const UNITS: Record<string, string> = { dead: 'kN/m', live: 'kN/m', torsion: 'kN·m/m', pDead: 'kN', pLive: 'kN' }
const NAMES: Record<string, string> = {
  dead: 'Dead load', live: 'Live load', torsion: 'Twisting moment', pDead: 'Dead load', pLive: 'Live load', mxDead: 'Dead moment', mxLive: 'Live moment',
}
const AXES = ['mxDead', 'mxLive', 'myDead', 'myLive']
const text = (v: number) => String(Math.round(v * 100) / 100)

/** Hands the loads of a finished design to the page of the member that carries it. */
export function PassOnCard({ data, from, onSend }: { data?: PassOn | null; from: string; onSend: PageProps['onSend'] }) {
  const [at, setAt] = useState(0)
  const [counts, setCounts] = useState<Record<number, number>>({})
  const [side, setSide] = useState<'x' | 'y'>('x')
  if (!data) return null
  const pick = Math.min(at, data.ways.length - 1)
  const way = data.ways[pick]
  const count = counts[pick] ?? way.count?.value ?? 1
  const share = data.to === 'column' && count > 1 ? 0.5 : 1 // the column above takes the other half
  const loads: Record<string, number> = {}
  for (const [k, v] of Object.entries(way.add)) loads[k] = v * count
  for (const [k, v] of Object.entries(way.joint)) loads[k.replace('mx', `m${side}`)] = v * share
  const shown = Object.entries(loads).filter(([, v]) => v > 0)
  const to: Member = data.to

  function send(add: boolean) {
    onSend(to, (form: Form) => {
      const next = { ...form }
      if (!add) {
        for (const [k, v] of Object.entries(way.set)) next[k] = typeof v === 'number' ? text(v) : v
        if (Object.keys(way.joint).length) for (const k of AXES) next[k] = ''
      }
      for (const [k, v] of Object.entries(loads)) {
        const total = v + (add ? Number(form[k]) || 0 : 0)
        next[k] = total === 0 && AXES.includes(k) ? '' : text(total)
      }
      return next
    }, `Loads ${add ? 'added' : 'filled in'} from ${from}: ${way.label.toLowerCase()}. Check the other boxes, then press Design.`, !add)
  }

  return (
    <section className="card pass-on">
      <h2>Next: the {to} that carries it</h2>
      {data.ways.length > 1 && (
        <div className="ways" role="radiogroup" aria-label={`Which ${to}`}>
          {data.ways.map((w, i) => (
            <label key={w.label} className="check">
              <input type="radio" name={`way-${to}`} checked={i === pick} onChange={() => setAt(i)} />
              <span>{w.label}</span>
            </label>
          ))}
        </div>
      )}
      <p className="row-note">{way.why}</p>
      <div className="meta-grid">
        {way.count && (
          <label className="field">
            <span className="field-label">{way.count.label}</span>
            <span className="field-input">
              <select name="count" value={count} onChange={(e) => setCounts({ ...counts, [pick]: Number(e.target.value) })}>
                {Array.from({ length: way.count.max }, (_, i) => i + 1).map((n) => <option key={n}>{n}</option>)}
              </select>
            </span>
          </label>
        )}
        {to === 'column' && (
          <label className="field">
            <span className="field-label">This beam runs along the column's</span>
            <span className="field-input">
              <select name="side" value={side} onChange={(e) => setSide(e.target.value as 'x' | 'y')}>
                <option value="x">Depth</option>
                <option value="y">Width</option>
              </select>
            </span>
          </label>
        )}
      </div>
      {shown.length > 0 && (
        <dl className="summary">
          {shown.map(([k, v]) => <div key={k}><dt>{NAMES[k.replace('my', 'mx')]}</dt><dd>{fmt(v, 2)} {UNITS[k] ?? 'kN·m'}</dd></div>)}
        </dl>
      )}
      <div className="export-buttons">
        <button type="button" onClick={() => send(false)}>Fill in the {to} page</button>
        {Object.keys(way.add).length > 0 && (
          <button type="button" className="secondary" onClick={() => send(true)}>Add to the loads already there</button>
        )}
      </div>
      <ul className="notes row-note">{data.notes.map((n) => <li key={n}>{n}</li>)}</ul>
    </section>
  )
}
