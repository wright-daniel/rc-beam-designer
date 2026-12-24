import { useEffect, useState } from 'react'
import { useFormHistory } from './keys'
import type { FormEvent, ReactNode } from 'react'
import type { Changes, DesignResponse, Member, ReportMeta, Status } from './api'
import { Learn } from './Learn'
import { PassOnCard } from './PassOn'
import { SaveRow } from './Project'
import { Economy, Suggestions } from './Suggestions'
import { readErrors } from './shared'
import type { Form, PageProps } from './shared'
import { BbsTable, ChecksTable, Exports, Notes, Verdict, ViewSwitch } from './ui'

type Response = DesignResponse & { result: { verdictBreakdown: { label: string; status: Status }[] } }

export interface FieldsProps { form: Form; set: (k: string, v: string) => void; errors: Record<string, string> }

/** The form, results and Learn mode of one member. Each member gives its own fields and summary. */
export function MemberPage<T extends Response>(props: PageProps & {
  member: Member; name: string; defaults: Form; mark: string; code: string
  design: (form: Form) => Promise<T>
  fields: (p: FieldsProps) => ReactNode
  summary: (data: T) => ReactNode
  /** Shown under the summary; use() fills in boxes and designs again. */
  more?: (data: T, use: (changes: Changes) => void) => ReactNode
  promise: string
}) {
  const { member, name, defaults, design, saved, onChange, loadingEngine, active } = props
  const [form, setForm] = useState<Form>(() => ({ ...defaults, ...saved?.form }))
  const [data, setData] = useState<T | null>(null)
  const [errors, setErrors] = useState<Record<string, string>>({})
  const [general, setGeneral] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [runs, setRuns] = useState(0)
  const [view, setView] = useState<'design' | 'learn'>('design')
  const [meta, setMeta] = useState<ReportMeta>(() => ({ project: '', member: props.mark, preparedBy: '', ...saved?.meta }))
  useEffect(() => { onChange({ form, meta }) }, [form, meta, onChange])

  useFormHistory(form, setForm, active)
  const set = (k: string, v: string) => setForm((f) => ({ ...f, [k]: v }))

  async function run(form: Form) {
    setBusy(true)
    setErrors({})
    setGeneral(null)
    try {
      setData(await design(form))
      setRuns((n) => n + 1)
    } catch (err) {
      setData(null)
      const { fields, general: message } = readErrors(err, defaults)
      setErrors(fields)
      setGeneral(message)
    } finally {
      setBusy(false)
    }
  }

  function onSubmit(e: FormEvent) {
    e.preventDefault()
    void run(form)
  }

  function onUse(changes: Changes) {
    const next = { ...form, ...Object.fromEntries(Object.entries(changes).map(([k, v]) => [k, String(v)])) }
    setForm(next)
    void run(next)
    window.scrollTo({ top: 0, behavior: 'smooth' })
  }

  return (
    <main>
      <form className="card form" onSubmit={onSubmit}>
        <SaveRow meta={meta} setMeta={setMeta} onSave={props.onSave} note={props.note} />
        {props.fields({ form, set, errors })}
        {general && <div className="form-error">{general}</div>}
        <button type="submit" disabled={busy}>{busy ? (loadingEngine ? 'Loading engine…' : 'Designing…') : `Design ${name}`}</button>
      </form>

      <div className="output">
        <ViewSwitch view={view} setView={setView} />
        {!data && (
          <div className="card empty">
            <h2>Enter the {name} and press Design</h2>
            <p>{view === 'learn'
              ? `Learn mode then walks through the whole design of your ${name}, with the reason, formula and code clause for each step.`
              : props.promise}</p>
          </div>
        )}
        {data && view === 'learn' && <Learn key={runs} data={data} />}
        {data && view === 'design' && (
          <div className="results">
            <Verdict r={data.result} />
            <Suggestions data={data.suggestions} onUse={onUse} busy={busy} />
            <Economy data={data.economy} onUse={onUse} busy={busy} />
            {props.summary(data)}
            {props.more?.(data, onUse)}
            <PassOnCard data={data.passOn} from={meta.member || name} onSend={props.onSend} />
            <Exports member={member} data={data} meta={meta} setMeta={setMeta} />
            {data.svg && (
              <section className="card">
                <h2>Drawing</h2>
                <img className="section-svg wide-svg" alt={`Drawing of the ${name} with its bars`}
                  src={`data:image/svg+xml;charset=utf-8,${encodeURIComponent(data.svg)}`} />
              </section>
            )}
            <section className="card">
              <h2>{props.code} checks</h2>
              <ChecksTable checks={data.result.checks} />
            </section>
            {data.bbs && (
              <section className="card">
                <h2>Bar bending schedule</h2>
                <BbsTable bbs={data.bbs} />
              </section>
            )}
            <Notes data={data} />
          </div>
        )}
      </div>
    </main>
  )
}
