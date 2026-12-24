// In-browser engine: runs the Python design engine with Pyodide, so the page
// works with no server. Used when the page is built with VITE_ENGINE=browser
// (npm run build:browser). The Python runtime loads from jsDelivr, pinned to
// one version; the engine's own .py files are served next to the page under
// engine/, listed in engine/files.json.

import type { EngineCall } from './api'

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

function describe(err: unknown): string {
  if (err instanceof Error) return `${err.name}: ${err.message}`
  if (err && typeof err === 'object' && 'type' in err) return `${String((err as Event).type)} event`
  return String(err)
}

/** Fails a step that hangs, so the page can say which step stopped. */
function withTimeout<T>(p: Promise<T>, ms: number, step: string): Promise<T> {
  return new Promise<T>((resolve, reject) => {
    const t = setTimeout(() => reject(new Error(`${step} took longer than ${ms / 1000} s`)), ms)
    p.then((v) => { clearTimeout(t); resolve(v) }, (e) => { clearTimeout(t); reject(e) })
  })
}

type LoadPyodide = (options: { indexURL: string }) => Promise<Pyodide>

/** The classic script build, for pages where a module import is refused. */
function classicScript(src: string): Promise<LoadPyodide> {
  return new Promise((resolve, reject) => {
    const s = document.createElement('script')
    s.src = src
    s.onload = () => {
      const fn = (globalThis as { loadPyodide?: LoadPyodide }).loadPyodide
      if (fn) resolve(fn)
      else reject(new Error('loadPyodide missing after script load'))
    }
    s.onerror = () => reject(new Error(`script ${src} failed to load`))
    document.head.appendChild(s)
  })
}

async function loadRuntime(): Promise<Pyodide> {
  const failures: string[] = []
  const attempts: { label: string; indexURL: string; get: () => Promise<LoadPyodide> }[] = []
  for (const indexURL of RUNTIMES) {
    const host = new URL(indexURL).pathname.split('/')[1]
    attempts.push({
      label: `${host} module`, indexURL,
      get: async () => ((await import(/* @vite-ignore */ `${indexURL}pyodide.mjs`)) as { loadPyodide: LoadPyodide }).loadPyodide,
    })
  }
  attempts.push({ label: 'pyodide script', indexURL: RUNTIMES[0], get: () => classicScript(`${RUNTIMES[0]}pyodide.js`) })
  for (const a of attempts) {
    try {
      const load = await withTimeout(a.get(), 20000, 'Loading the runtime script')
      return await withTimeout(load({ indexURL: a.indexURL }), 45000, 'Starting the runtime')
    } catch (err) {
      failures.push(`${a.label}: ${describe(err)}`)
      console.error('Python runtime failed:', a.label, err)
    }
  }
  throw new Error(`Python runtime: ${failures.join(' | ')}`)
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
  }).catch((err) => { throw new Error(`Engine files: ${describe(err)}`) })
  const [py, sources] = await Promise.all([loadRuntime(), withTimeout(files, 30000, 'Engine files')])
  for (const [name, text] of sources) {
    const dir = name.split('/').slice(0, -1).join('/')
    py.FS.mkdirTree(`/engine/${dir}`)
    py.FS.writeFile(`/engine/${name}`, text)
  }
  try {
    py.runPython(`
import sys
sys.path.insert(0, '/engine')
from service import browser as _rc_browser
def rc_design(beam): return _rc_browser.design(beam)
def rc_design_slab(slab): return _rc_browser.design_slab(slab)
def rc_design_column(column): return _rc_browser.design_column(column)
def rc_design_footing(footing): return _rc_browser.design_footing(footing)
def rc_building(building): return _rc_browser.building_loads(building)
def rc_ideas(building): return _rc_browser.building_ideas(building)
def rc_fixes(building): return _rc_browser.building_fixes(building)
def rc_rearrange(building): return _rc_browser.rearrange_building(building)
def rc_columns(building): return _rc_browser.building_columns(building)
def rc_design_building(building): return _rc_browser.design_building(building)
def rc_part_advice(part): return _rc_browser.part_advice(part)
def rc_sketch(sketch): return _rc_browser.building_from_sketch(sketch)
def rc_describe(text): return _rc_browser.describe_building(text)
`)
  } catch (err) {
    throw new Error(`Starting the engine: ${describe(err).slice(0, 400)}`)
  }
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

export async function callEngine<T>(fn: EngineCall, ...args: string[]): Promise<Reply<T>> {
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
