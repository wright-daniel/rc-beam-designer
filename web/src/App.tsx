import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { IN_BROWSER } from './api'
import { BeamPage } from './Beam'
import { BuildingPage } from './Building'
import { ColumnPage } from './Column'
import { FootingPage } from './Footing'
import { WallPage } from './Wall'
import { ProjectBar } from './Project'
import { SlabPage } from './Slab'
import { Shortcuts, Toast } from './Shortcuts'
import { useKeys } from './keys'
import { toast } from './toast'
import { PAGE_NAMES, readItems, sameItem, title } from './saved'
import type { Item, PageName } from './saved'
import type { PageProps } from './shared'
import './App.css'

type EngineState = 'loading' | 'ready' | 'failed'

const ENGINE_LABEL: Record<EngineState, string> = {
  loading: 'Loading the design engine…',
  ready: 'Engine ready · runs in your browser',
  failed: 'The design engine could not load. Reload the page to try again.',
}

/** In the in-browser build, start loading the engine at once and report its state. */
function useEngineStatus(): { state: EngineState; detail?: string } | null {
  const [status, setStatus] = useState<{ state: EngineState; detail?: string } | null>(
    IN_BROWSER ? { state: 'loading' } : null)
  useEffect(() => {
    if (!IN_BROWSER) return
    let live = true
    import('./engine')
      .then((m) => m.loadEngine())
      .then(
        () => live && setStatus({ state: 'ready' }),
        (err) => live && setStatus({ state: 'failed', detail: err instanceof Error ? err.message : String(err) }),
      )
    return () => { live = false }
  }, [])
  return status
}

type PageState = NonNullable<PageProps['saved']>

/** What the page keeps across a reload: the forms, the report details and the saved designs. */
export interface Saved extends PageState {
  slab?: PageState
  column?: PageState
  footing?: PageState
  wall?: PageState
  building?: PageState
  member?: PageName
  items?: Item[]
}

const PAGES = { building: BuildingPage, beam: BeamPage, slab: SlabPage, column: ColumnPage, footing: FootingPage, wall: WallPage }

/** A page is started afresh (new key) when its form is filled in from outside. */
interface Start { key: number; saved?: PageState; note?: string }

/** The next free name: B1 becomes B2. */
function freeMark(items: Item[], member: PageName, mark = '') {
  let next = mark
  while (items.some((i) => sameItem(i, member, next))) {
    const [, head, n] = /^(.*?)(\d*)$/.exec(next)!
    next = `${head}${Number(n || 1) + 1}`
  }
  return next
}

export default function App(props: { saved?: Saved; onChange?: (s: Saved) => void } = {}) {
  const { saved, onChange } = props
  const [member, setMember] = useState<PageName>(saved?.member ?? 'beam')
  const [items, setItems] = useState<Item[]>(() => readItems(saved?.items))
  const [message, setMessage] = useState('')
  const [starts, setStarts] = useState<Record<PageName, Start>>(() => ({
    building: { key: 0, saved: saved?.building }, beam: { key: 0, saved }, slab: { key: 0, saved: saved?.slab }, column: { key: 0, saved: saved?.column }, footing: { key: 0, saved: saved?.footing }, wall: { key: 0, saved: saved?.wall },
  }))
  const engine = useEngineStatus()
  const kept = useRef<Saved>({ ...saved })
  const keep = useCallback((part: Saved) => {
    kept.current = { ...kept.current, ...part }
    onChange?.(kept.current)
  }, [onChange])
  // The beam's form sits at the top level, where it was before the other pages existed.
  const keepers = useMemo(() => Object.fromEntries(
    PAGE_NAMES.map((m) => [m, (s: PageState) => keep(m === 'beam' ? s : { [m]: s })])) as Record<PageName, (s: PageState) => void>, [keep])
  const pageOf = (m: PageName): PageState => (m === 'beam' ? { form: kept.current.form, meta: kept.current.meta } : kept.current[m]) ?? {}

  function go(m: PageName) {
    setMember(m)
    keep({ member: m })
  }

  function changeItems(next: Item[], text: string) {
    setItems(next)
    keep({ items: next })
    setMessage(text)
  }

  function start(m: PageName, page: PageState, note?: string) {
    setStarts((s) => ({ ...s, [m]: { key: s[m].key + 1, saved: page, note } }))
    go(m)
    window.scrollTo({ top: 0, behavior: 'smooth' })
  }

  function save(m: PageName) {
    const { form, meta } = pageOf(m)
    const mark = meta?.member?.trim()
    if (!form || !mark) return toast('Type a name for this design first, then save it.')
    const item = { member: m, form, meta: { ...meta, member: mark } }
    const at = items.findIndex((i) => sameItem(i, m, mark))
    changeItems(at < 0 ? [...items, item] : items.map((i, k) => (k === at ? item : i)), `${mark} ${at < 0 ? 'saved' : 'updated'}. Change the name to start another one.`)
    toast(`${mark} ${at < 0 ? 'saved' : 'updated'}. It is in the list at the top.`)
  }

  const send: PageProps['onSend'] = (to, change, note, fresh) => {
    const { form, meta } = pageOf(to)
    start(to, { form: change(form ?? {}), meta: { ...meta, member: fresh ? freeMark(items, to, meta?.member) : meta?.member } }, note)
  }

  function load(found: Item[]) {
    const rest = items.filter((i) => !found.some((f) => sameItem(i, f.member, f.meta.member)))
    changeItems([...rest, ...found], `Opened ${found.length} ${found.length === 1 ? 'design' : 'designs'}. Press a name to see it.`)
  }

  const loadingEngine = engine?.state === 'loading'
  useKeys(true, (e) => {
    if ((e.ctrlKey || e.metaKey) && !e.altKey && !e.shiftKey && e.key.toLowerCase() === 's') {
      e.preventDefault()
      save(member)
    }
  })

  return (
    <div className="app">
      <header>
        <div>
          <h1>RC Design Suite</h1>
          <p className="subtitle">Buildings, beams, slabs, columns, footings and retaining walls · IS 456:2000 · IS 13920:2016</p>
        </div>
        {engine && (
          <div className={`engine-status ${engine.state}`} role="status">
            <p>{ENGINE_LABEL[engine.state]}</p>
            {engine.detail && <p className="engine-detail">Details: {engine.detail}</p>}
          </div>
        )}
      </header>

      <ProjectBar items={items} message={message} say={setMessage} onLoad={load}
        onOpen={(i) => start(i.member, { form: i.form, meta: i.meta }, `${i.meta.member} opened. Press Design to see its results.`)}
        onRemove={(gone) => changeItems(items.filter((i) => i !== gone), `${gone.meta.member} removed.`)} />

      <nav className="view-switch members" aria-label="What to design">
        {PAGE_NAMES.map((m) => (
          <button key={m} type="button" aria-pressed={member === m} onClick={() => go(m)}>{title(m)}</button>
        ))}
        <Shortcuts />
      </nav>

      {/* All stay mounted, so switching does not lose a design. */}
      {PAGE_NAMES.map((m) => {
        const Page = PAGES[m]
        return (
          <div key={m} hidden={member !== m}>
            <Page key={starts[m].key} saved={starts[m].saved} note={starts[m].note} onChange={keepers[m]} loadingEngine={loadingEngine} active={member === m}
              onSave={() => save(m)} onSend={send} />
          </div>
        )
      })}

      <Toast />
      <footer>
        Preliminary design aid. Results must be checked and signed by a qualified structural engineer.
        Open source under AGPL-3.0.
      </footer>
    </div>
  )
}
