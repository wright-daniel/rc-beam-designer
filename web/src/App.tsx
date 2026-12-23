import { useCallback, useEffect, useRef, useState } from 'react'
import { IN_BROWSER } from './api'
import type { Member } from './api'
import { BeamPage } from './Beam'
import { SlabPage } from './Slab'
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

/** What the page keeps across a reload inside Claude: the forms and the report details. */
export interface Saved extends PageState {
  slab?: PageState
  member?: Member
}

export default function App(props: { saved?: Saved; onChange?: (s: Saved) => void } = {}) {
  const { saved, onChange } = props
  const [member, setMember] = useState<Member>(saved?.member ?? 'beam')
  const engine = useEngineStatus()
  const kept = useRef<Saved>({ ...saved })
  const keep = useCallback((part: Saved) => {
    kept.current = { ...kept.current, ...part }
    onChange?.(kept.current)
  }, [onChange])
  const keepBeam = useCallback((s: PageState) => keep(s), [keep])
  const keepSlab = useCallback((slab: PageState) => keep({ slab }), [keep])
  const loadingEngine = engine?.state === 'loading'

  return (
    <div className="app">
      <header>
        <div>
          <h1>RC Design Suite</h1>
          <p className="subtitle">Beams and slabs · IS 456:2000 · IS 13920:2016</p>
        </div>
        {engine && (
          <div className={`engine-status ${engine.state}`} role="status">
            <p>{ENGINE_LABEL[engine.state]}</p>
            {engine.detail && <p className="engine-detail">Details: {engine.detail}</p>}
          </div>
        )}
      </header>

      <nav className="view-switch members" aria-label="What to design">
        {(['beam', 'slab'] as const).map((m) => (
          <button key={m} type="button" aria-pressed={member === m} onClick={() => { setMember(m); keep({ member: m }) }}>
            {m === 'beam' ? 'Beam' : 'Slab'}
          </button>
        ))}
      </nav>

      {/* Both stay mounted, so switching does not lose a design. */}
      <div hidden={member !== 'beam'}><BeamPage saved={saved} onChange={keepBeam} loadingEngine={loadingEngine} /></div>
      <div hidden={member !== 'slab'}><SlabPage saved={saved?.slab} onChange={keepSlab} loadingEngine={loadingEngine} /></div>

      <footer>
        Preliminary design aid. Results must be checked and signed by a qualified structural engineer.
        Open source under AGPL-3.0.
      </footer>
    </div>
  )
}
