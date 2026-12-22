// In-browser engine: runs the Python design engine with Pyodide, so the page
// works with no server. Used when the page is built with VITE_ENGINE=browser
// (npm run build:browser). The Python runtime loads from jsDelivr, pinned to
// one version; the engine's own .py files are served next to the page under
// engine/, listed in engine/files.json.

const PYODIDE_VERSION = '314.0.8'
const RUNTIMES = [
  `https://cdn.jsdelivr.net/pyodide/v${PYODIDE_VERSION}/full/`,
  `https://cdn.jsdelivr.net/npm/pyodide@${PYODIDE_VERSION}/`,
]

interface Pyodide {
  FS: { mkdirTree(path: string): void; writeFile(path: string, data: string): void }
  runPython(code: string): unknown
  globals: { get(name: string): (...args: string[]) => string }
}

type Reply<T> = { ok: true; data: T } | { ok: false; errors: { field: string | null; message: string }[] }

let ready: Promise<Pyodide> | null = null

function asset(path: string): string {
  return new URL(path, document.baseURI).href
}

async function loadRuntime(): Promise<Pyodide> {
  let last: unknown
  for (const indexURL of RUNTIMES) {
    try {
      const mod = (await import(/* @vite-ignore */ `${indexURL}pyodide.mjs`)) as {
        loadPyodide(options: { indexURL: string }): Promise<Pyodide>
      }
      return await mod.loadPyodide({ indexURL })
    } catch (err) {
      last = err
    }
  }
  throw last
}

async function fetchText(path: string): Promise<string> {
  const r = await fetch(asset(path))
  if (!r.ok) throw new Error(`${path}: ${r.status}`)
  return r.text()
}

async function boot(): Promise<Pyodide> {
  const files = fetchText('engine/files.json').then(async (list) => {
    const names = JSON.parse(list) as string[]
    return Promise.all(names.map(async (name) => [name, await fetchText(`engine/${name}`)] as const))
  })
  const [py, sources] = await Promise.all([loadRuntime(), files])
  for (const [name, text] of sources) {
    const dir = name.split('/').slice(0, -1).join('/')
    py.FS.mkdirTree(`/engine/${dir}`)
    py.FS.writeFile(`/engine/${name}`, text)
  }
  py.runPython(`
import sys
sys.path.insert(0, '/engine')
from service import browser as _rc_browser
def rc_design(beam): return _rc_browser.design(beam)
`)
  return py
}

/** Start loading the engine (about 12 MB, cached by the browser after the first visit). */
export function loadEngine(): Promise<Pyodide> {
  ready ??= boot().catch((err) => {
    ready = null
    throw err
  })
  return ready
}

export async function callEngine<T>(fn: 'rc_design', ...args: string[]): Promise<Reply<T>> {
  const py = await loadEngine()
  return JSON.parse(py.globals.get(fn)(...args)) as Reply<T>
}

interface Downloads {
  save(request: { filename: string; data: Uint8Array }): Promise<unknown>
}

declare global {
  interface Window {
    claude?: { use(name: 'downloads'): Promise<Downloads | null> }
  }
}

/** Save a generated file: through Claude's download prompt inside Claude, else a normal browser download. */
export async function saveFile(filename: string, data: Uint8Array<ArrayBuffer>): Promise<void> {
  if (window.claude) {
    const downloads = await window.claude.use('downloads')
    if (!downloads) throw new Error('Downloads are not available in this view.')
    try {
      await downloads.save({ filename, data })
    } catch (err) {
      const code = (err as { code?: string }).code
      if (code === 'declined') return
      if (code === 'rate_limited') throw new Error('A download is already waiting for you to confirm.')
      throw new Error('This file could not be saved here.')
    }
    return
  }
  const url = URL.createObjectURL(new Blob([data]))
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  document.body.appendChild(a)
  a.click()
  a.remove()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}
