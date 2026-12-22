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

function start(saved: Saved) {
  createRoot(document.getElementById('root')!).render(
    <StrictMode>
      <App saved={saved} onChange={(s) => hot?.snapshot?.(() => s)} />
    </StrictMode>,
  )
}

if (hot?.ready) hot.ready(start)
else start(hot?.data ?? {})
