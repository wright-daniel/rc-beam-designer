import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import App from './App.tsx'
import type { Saved } from './App.tsx'

// Inside Claude, a new version of the page reloads it; claude.hot hands back
// what the person had typed so the form is not wiped.
interface Hot {
  data?: Saved
  ready?: (start: (data: Saved) => void) => void
  snapshot?: (get: () => Saved) => void
}
const hot = (window as unknown as { claude?: { hot?: Hot } }).claude?.hot

// Elsewhere the forms and saved designs stay in this browser.
const STORE = 'rc-design-suite'

function stored(): Saved {
  try {
    return JSON.parse(localStorage.getItem(STORE) ?? '{}') ?? {}
  } catch {
    return {} // storage is off, or holds something unreadable
  }
}

function store(s: Saved) {
  if (hot) return hot.snapshot?.(() => s)
  try {
    localStorage.setItem(STORE, JSON.stringify(s))
  } catch { /* storage is off or full; saving to a file still works */ }
}

function start(saved: Saved) {
  createRoot(document.getElementById('root')!).render(
    <StrictMode>
      <App saved={saved} onChange={store} />
    </StrictMode>,
  )
}

if (hot?.ready) hot.ready(start)
else start(hot?.data ?? stored())
