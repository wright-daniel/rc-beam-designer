import { useEffect, useMemo, useState } from 'react'
import type { BuildingDesign } from './api'
import { gridOf } from './grid'
import { fmt } from './shared'
import type { Form } from './shared'
import { toast } from './toast'
import { MAX_VERSIONS, designOnly, factsOf, nextName, partChanges, readHistory, sameDesign, verdict } from './versions'
import type { History, Version } from './versions'

const NOW = 'As it is now'
const when = (at: string) => (at ? new Date(at).toLocaleString('en-IN', { day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' }) : '')
const few = (ids: string[]) => (ids.length > 6 ? `${ids.slice(0, 5).join(', ')} and ${ids.length - 5} more` : ids.join(', '))

/** The columns, beams and balconies of the ground floor's ceiling, small. Columns in `marked` stand out. */
function SmallPlan({ form, design, marked, name }: { form: Form; design: BuildingDesign; marked: Set<string>; name: string }) {
  const g = gridOf(form)
  const along = (gaps: number[]) => gaps.reduce((at, gap) => [...at, at[at.length - 1] + gap], [0])
  const [xs, ys] = [along(g.xs), along(g.ys)]
  const [w, h] = [xs[xs.length - 1], ys[ys.length - 1]]
  const thick = Math.max(w, h) / 45
  return (
    <svg className="small-plan" viewBox={`${-2 * thick} ${-2 * thick} ${w + 4 * thick} ${h + 4 * thick}`} role="img" aria-label={`Columns and beams of ${name}`}>
      {design.loads.beams.map((b) => 'from' in b && <line key={b.id} x1={xs[b.from[0]]} y1={ys[b.from[1]]} x2={xs[b.to[0]]} y2={ys[b.to[1]]} strokeWidth={thick / 2.5} />)}
      {design.loads.columns.map((c) => <rect key={c.id} className={marked.has(c.id) ? 'changed-part' : ''} x={xs[c.at[0]] - thick / 1.6} y={ys[c.at[1]] - thick / 1.6} width={thick * 1.25} height={thick * 1.25} />)}
    </svg>
  )
}

/** Versions of this building: keep one, open it again, and see two side by side. */
export function Versions({ form, text, onText, stepsSince, onOpen, onKept, design, cost, says }: {
  form: Form
  /** The versions as kept with the building's name (versions.ts). */
  text?: string; onText: (t: string) => void
  /** What was done since a version was kept or opened. */
  stepsSince: string[]
  onKept: (name: string) => void
  onOpen: (v: Version) => void
  design: (f: Form, live: () => boolean) => Promise<BuildingDesign | null>
  /** Rupees for a whole design, at the prices chosen now. */
  cost: (d: BuildingDesign) => number
  /** A box and its value in words, or null if it has none. */
  says: (k: string, v: string) => [string, string] | null
}) {
  const history = useMemo(() => readHistory(text), [text])
  const { list } = history
  const [name, setName] = useState('')
  const [note, setNote] = useState('')
  const [picked, setPicked] = useState<[string, string] | null>(null)
  const put = (h: History) => onText(JSON.stringify(h))
  const twin = list.find((v) => sameDesign(v.form, form))
  const full = list.length >= MAX_VERSIONS

  function keep() {
    const called = name.trim() || nextName(list)
    if (list.some((v) => v.name === called) || called === NOW) return toast(`There is already a version called ${called}. Type another name.`)
    put({ from: called, list: [...list, { name: called, note: note.trim(), at: new Date().toISOString(), form: designOnly(form), from: history.from, steps: stepsSince.slice(-15) }] })
    setName('')
    setNote('')
    onKept(called)
    toast(`${called} kept. Change anything you like; you can compare or go back at any time.`)
  }
  function remove(v: Version) {
    put({ ...history, list: list.filter((x) => x !== v) })
    toast(`${v.name} removed.`, { label: 'Undo', go: () => put(history) })
  }

  // The last version against the building as it is, or against the one before if nothing changed since.
  const names = [...list.map((v) => v.name), NOW]
  const usual: [string, string] = twin && list.length > 1 ? [(list.filter((v) => v !== twin).pop() as Version).name, twin.name] : [list[list.length - 1]?.name ?? NOW, NOW]
  const pair = picked && picked.every((n) => names.includes(n)) ? picked : usual
  const [open, setOpen] = useState(false)

  return (
    <section className="card versions" id="versions">
      <h2>Versions</h2>
      <p className="row-note">Keep the building as it is now, try something else, then see the two side by side.</p>
      <div className="version-new">
        <label className="field"><span className="field-label">Name</span><span className="field-input"><input value={name} maxLength={40} placeholder={nextName(list)} onChange={(e) => setName(e.target.value)} /></span></label>
        <label className="field"><span className="field-label">Why you keep it <em>optional</em></span><span className="field-input"><input value={note} maxLength={160} placeholder="Client wants a bigger hall" onChange={(e) => setNote(e.target.value)} /></span></label>
        <button type="button" disabled={full || !!twin} onClick={keep}>Keep this version</button>
      </div>
      {twin ? <p className="row-note" role="status">The building is now the same as {twin.name}.</p> : full && <p className="row-note">{MAX_VERSIONS} versions are the most a building can have. Remove one first.</p>}
      {list.length > 0 && (
        <ul className="version-list">
          {list.map((v) => (
            <li key={v.name}>
              <div><strong>{v.name}</strong> <span className="row-note">{when(v.at)}</span>{v.note && <p className="row-note">{v.note}</p>}</div>
              <div className="version-buttons">
                <button type="button" className="secondary" disabled={v === twin} onClick={() => { put({ ...history, from: v.name }); onOpen(v) }}>Open</button>
                <button type="button" className="secondary" aria-label={`Remove ${v.name}`} onClick={() => remove(v)}>Remove</button>
              </div>
            </li>
          ))}
        </ul>
      )}
      {list.length > 0 && (list.length > 1 || !twin) && (open ? (
        <>
          <div className="version-pick">
            {([0, 1] as const).map((n) => (
              <label key={n}>{n ? 'with' : 'Compare'}
                <select value={pair[n]} onChange={(e) => setPicked(n ? [pair[0], e.target.value] : [e.target.value, pair[1]])}>{names.map((x) => <option key={x}>{x}</option>)}</select>
              </label>
            ))}
          </div>
          {pair[0] === pair[1] ? <p className="row-note">Choose two different ones.</p>
            : <SideBySide key={pair.join('|')} names={pair} forms={pair.map((n) => list.find((v) => v.name === n)?.form ?? form) as [Form, Form]} design={design} cost={cost} says={says}
              led={pair[1] === NOW ? { from: history.from, steps: stepsSince, note: '' } : (list.find((v) => v.name === pair[1]) as Version)} />}
        </>
      ) : <button type="button" className="secondary" onClick={() => setOpen(true)}>Compare side by side</button>)}
    </section>
  )
}

function SideBySide({ names, forms, design, cost, says, led }: {
  names: [string, string]; forms: [Form, Form]; led: { from: string; steps: string[]; note: string }
  design: (f: Form, live: () => boolean) => Promise<BuildingDesign | null>; cost: (d: BuildingDesign) => number; says: (k: string, v: string) => [string, string] | null
}) {
  const of = JSON.stringify(forms.map(designOnly))
  const [got, setGot] = useState<{ of: string; both: [BuildingDesign, BuildingDesign] | null } | null>(null)
  useEffect(() => {
    let live = true
    void (async () => {
      const both: BuildingDesign[] = []
      for (const f of forms) {
        const d = await design(f, () => live).catch(() => null)
        if (!live) return
        if (!d) return setGot({ of, both: null })
        both.push(d)
      }
      setGot({ of, both: both as [BuildingDesign, BuildingDesign] })
    })()
    return () => { live = false }
    // The design function is new on every drawing of the page; `of` says when the answer changes.
    // oxlint-disable-next-line react-hooks/exhaustive-deps
  }, [of])
  if (got?.of !== of) return <p className="row-note" role="status">Designing both in full…</p>
  if (!got.both) return <p className="too-small" role="alert">One of these could not be worked out. Open it to see which box is marked red.</p>

  const [a, b] = got.both.map((d) => factsOf(d, cost(d)))
  const [ga, gb] = forms.map(gridOf)
  const sameLines = ga.xs.join() === gb.xs.join() && ga.ys.join() === gb.ys.join()
  const changes = sameLines ? partChanges(...got.both) : []
  const marked = new Set(changes.filter((c) => c.kind === 'column').flatMap((c) => c.ids))
  const boxes = Object.keys({ ...forms[0], ...forms[1] }).flatMap((k) => {
    const [p, q] = [forms[0][k] ?? '', forms[1][k] ?? '']
    const [was, is] = [says(k, p), says(k, q)]
    return p !== q && was && is ? [[was[0], was[1], is[1]] as const] : []
  })
  const more = (p: number, q: number) => (Math.abs(q - p) < 0.005 * Math.max(p, q) ? 'same' : `${q > p ? '+' : '−'}${fmt(100 * Math.abs(q / p - 1), 0)}%`)
  const count = (p: number, q: number) => (p === q ? 'same' : `${q > p ? '+' : '−'}${Math.abs(q - p)}`)
  const passes = (f: typeof a) => (f.bad ? `${f.bad} of ${f.parts} need attention` : `All ${f.parts} pass`)
  const rows: [string, string, string, string][] = [
    ['Parts', passes(a), passes(b), ''],
    ['Construction cost', `₹${fmt(a.cost, 0)}`, `₹${fmt(b.cost, 0)}`, more(a.cost, b.cost)],
    ['Cost per m² of floor', `₹${fmt(a.cost / a.area, 0)}`, `₹${fmt(b.cost / b.area, 0)}`, more(a.cost / a.area, b.cost / b.area)],
    ['Floors', String(a.floors), String(b.floors), count(a.floors, b.floors)],
    ['Floor area', `${fmt(a.area, 0)} m²`, `${fmt(b.area, 0)} m²`, more(a.area, b.area)],
    ['Concrete', `${fmt(a.concrete)} m³`, `${fmt(b.concrete)} m³`, more(a.concrete, b.concrete)],
    ['Steel', `${fmt(a.steel, 0)} kg`, `${fmt(b.steel, 0)} kg`, more(a.steel, b.steel)],
    ['Columns', String(a.columns), String(b.columns), count(a.columns, b.columns)],
    ['Beams', String(a.beams), String(b.beams), count(a.beams, b.beams)],
    ...(a.drift !== null && b.drift !== null ? [['Movement in an earthquake, of the limit', `${fmt(100 * a.drift, 0)}%`, `${fmt(100 * b.drift, 0)}%`, more(a.drift, b.drift)] as [string, string, string, string]] : []),
    ...Object.keys({ ...a.sizes, ...b.sizes }).map((k): [string, string, string, string] => [`${k}, sizes`, a.sizes[k] ?? 'none', b.sizes[k] ?? 'none', a.sizes[k] === b.sizes[k] ? 'same' : '']),
  ]
  return (
    <div className="side-by-side">
      <p className={a.bad || b.bad ? 'verdict-line warn' : 'verdict-line'} role="status">{verdict(a, b, names)}</p>
      <div className="small-plans">
        {names.map((n, k) => <figure key={n}><SmallPlan form={forms[k]} design={got.both![k]} marked={marked} name={n} /><figcaption>{n}</figcaption></figure>)}
      </div>
      {marked.size > 0 && <p className="row-note">Columns in orange are not the same in both.</p>}
      <table className="compare versions-table">
        <thead><tr><th scope="col">Compared</th><th scope="col">{names[0]}</th><th scope="col">{names[1]}</th></tr></thead>
        <tbody>{rows.map(([what, p, q, d]) => <tr key={what} className={d === 'same' ? 'alike' : ''}><th scope="row">{what}</th><td>{p}</td><td>{q}{d && d !== 'same' && <span className="by"> {d}</span>}</td></tr>)}</tbody>
      </table>
      {boxes.length > 0 && (
        <details open><summary>What was chosen differently ({boxes.length})</summary>
          <table className="compare"><thead><tr><th scope="col">Choice</th><th scope="col">{names[0]}</th><th scope="col">{names[1]}</th></tr></thead>
            <tbody>{boxes.map(([what, p, q]) => <tr key={what}><th scope="row">{what}</th><td>{p || 'empty'}</td><td>{q || 'empty'}</td></tr>)}</tbody></table>
        </details>
      )}
      {changes.length > 0 && (
        <details><summary>Parts that are not the same ({changes.reduce((n, c) => n + c.ids.length, 0)})</summary>
          <table className="compare"><thead><tr><th scope="col">Parts</th><th scope="col">{names[0]}</th><th scope="col">{names[1]}</th></tr></thead>
            <tbody>{changes.map((c) => <tr key={`${c.kind}${c.now}${c.then}`}><th scope="row">{c.name} {few(c.ids)}</th><td>{c.now}</td><td>{c.then}</td></tr>)}</tbody></table>
        </details>
      )}
      {!sameLines && <p className="row-note">The column lines are not in the same places, so single parts cannot be set against each other. The sizes in the table show the smallest and the largest.</p>}
      {(led.note || led.steps.length > 0) && (
        <details><summary>How {names[1] === NOW ? 'the building as it is now' : names[1]} came about</summary>
          {led.note && <p>{led.note}</p>}
          {led.steps.length > 0 && <><p className="row-note">Steps since {led.from || 'the start'}:</p><ol className="notes small">{led.steps.map((s, n) => <li key={n}>{s}</li>)}</ol></>}
        </details>
      )}
      <p className="row-note">Both are designed again now, with today's rules of the app and the prices chosen under Construction cost, so that the comparison is fair.</p>
    </div>
  )
}
