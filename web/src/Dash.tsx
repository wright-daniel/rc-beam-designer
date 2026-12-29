import { useState } from 'react'
import type { ReactNode } from 'react'
import type { Panel, Row, Tab } from './dashboard'
import { LAST, type Status } from './stage'

/** The few figures at the top. */
export function Facts({ rows }: { rows: Row[] }) {
  return (
    <dl className="facts" aria-label="At a glance">
      {rows.map((r) => <div key={r.name}><dt>{r.name}</dt><dd className={r.tone && `tone-${r.tone}`}>{r.value}</dd>{r.note && <dd className="note">{r.note}</dd>}</div>)}
    </dl>
  )
}

/** One word for the whole building, and what keeps it from the next one. */
export function StatusLine({ of, onGo }: { of: Status; onGo: (tab: Tab, id: string) => void }) {
  return (
    <details className="status" key={of.key}>
      <summary><strong className={of.tone && `tone-${of.tone}`}>{of.name}</strong> <span>{of.says}</span></summary>
      {of.reasons.length > 0 && <ul>{of.reasons.map(({ text, to }) => <li key={text}>{text} {to && <button type="button" className="link" onClick={() => onGo(to[0], to[1] ?? to[0])}>Go there</button>}</li>)}</ul>}
      <p className="row-note">{LAST}</p>
    </details>
  )
}

const TABS: Record<Tab, string> = { design: 'Design', explore: 'Explore', improve: 'Improve', review: 'Review' }

/** The four steps of the page. */
export function Tabs({ tab, onTab, bad }: { tab: Tab; onTab: (t: Tab) => void; bad: number }) {
  return (
    <nav className="stages" aria-label="Steps">
      {(Object.keys(TABS) as Tab[]).map((t) => <button key={t} type="button" aria-pressed={t === tab} onClick={() => onTab(t)}>{TABS[t]}{t === 'improve' && bad > 0 && <span className="bad">{bad} to fix</span>}</button>)}
    </nav>
  )
}

/** What this step says to this kind of user, with its buttons below. */
export function PanelHead({ of, children }: { of: Panel; children?: ReactNode }) {
  return (
    <div className="panel-head">
      <h2>{of.title}</h2>
      <p>{of.lead}</p>
      {of.rows.length > 0 && <dl className="panel-rows">{of.rows.map((r) => <div key={r.name}><dt>{r.name}</dt><dd className={r.tone && `tone-${r.tone}`}>{r.value}</dd>{r.note && <dd className="note">{r.note}</dd>}</div>)}</dl>}
      {children && <div className="panel-buttons">{children}</div>}
    </div>
  )
}

/** Something deeper that opens when it is wanted. open: from the start; it can still be closed. */
export function Fold({ id, title, note, open, children }: { id: string; title: string; note?: string; open?: boolean; children: ReactNode }) {
  return (
    <details className="fold" id={id} open={open}>
      <summary>{title}{note && <span>{note}</span>}</summary>
      <div className="fold-body">{children}</div>
    </details>
  )
}

/** Files made from the design. Each is made when it is asked for. */
export function Downloads({ files }: { files: { name: string; make: () => Promise<void> }[] }) {
  const [busy, setBusy] = useState<string | null>(null)
  const [failed, setFailed] = useState<string | null>(null)
  function start(name: string, make: () => Promise<void>) {
    setBusy(name)
    setFailed(null)
    make().catch((e: unknown) => setFailed(e instanceof Error ? e.message : 'The file could not be made. Try again.')).finally(() => setBusy(null))
  }
  return (
    <>
      {files.map((f, k) => <button key={f.name} type="button" className={k ? 'secondary' : ''} disabled={busy !== null} onClick={() => start(f.name, f.make)}>{busy === f.name ? 'Making the file…' : f.name}</button>)}
      {failed && <p className="error-text" role="alert">{failed}</p>}
    </>
  )
}
