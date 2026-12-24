// The page's side of the in-browser engine, used when the page is built with
// VITE_ENGINE=browser (npm run build:browser). The engine runs in workers: one
// answers what the user does, a second one looks ahead (ideas, fixes, other
// layouts), so that neither the page nor the first ever waits for it.

import type { EngineCall } from './api'
import type { Answer, Ask } from './engine.worker'
import type { Reply } from './runtime'

export type Lane = 'now' | 'ahead'
/** An engine that says nothing for this long is stopped, and a new one is started the next time. */
const SILENT = 90_000
type Call = (fn: EngineCall, args: string[]) => Promise<string>

const base = () => document.baseURI

/** The engine in a worker of its own. onStop: it broke down, so the next call needs a new one. */
function inWorker(onStop: () => void): Promise<Call> {
  return new Promise((resolve, reject) => {
    const worker = new Worker(new URL('./engine.worker.ts', import.meta.url), { type: 'module' })
    const waiting = new Map<number, { resolve: (reply: string) => void; reject: (e: Error) => void }>()
    const post = (a: Ask) => worker.postMessage(a)
    let next = 0
    let silence: ReturnType<typeof setTimeout> | undefined
    const heard = () => {
      clearTimeout(silence)
      if (waiting.size) silence = setTimeout(() => stop('The engine did not answer'), SILENT)
    }
    const stop = (why: string) => {
      clearTimeout(silence)
      worker.terminate()
      onStop()
      reject(new Error(why))
      for (const w of waiting.values()) w.reject(new Error(why))
      waiting.clear()
    }
    worker.onerror = (e) => stop(e.message || 'The engine stopped')
    worker.onmessage = ({ data }: MessageEvent<Answer>) => {
      if ('ready' in data) {
        return resolve((fn, args) => new Promise((resolve, reject) => {
          waiting.set(++next, { resolve, reject })
          heard()
          post({ id: next, fn, args })
        }))
      }
      if ('failed' in data) return stop(data.failed)
      const w = waiting.get(data.id)
      waiting.delete(data.id)
      heard()
      if ('reply' in data) w?.resolve(data.reply)
      else w?.reject(new Error(data.error))
    }
    post({ base: base() })
  })
}

async function onPage(): Promise<Call> {
  const run = await (await import('./runtime')).boot(base())
  return async (fn, args) => run(fn, args)
}

const engines: Partial<Record<Lane, Promise<Call>>> = {}

/** Start loading the engine. */
export function loadEngine(): Promise<Call> {
  engines.now ??= inWorker(() => { delete engines.now }).catch((err) => {
    console.error('The engine could not start in a worker:', err)
    return onPage()
  }).catch((err) => {
    delete engines.now
    throw err
  })
  return engines.now
}

/** The second engine, started when first needed and once the first is ready. Small devices do with one. */
async function ahead(): Promise<Call> {
  const first = await loadEngine()
  const { deviceMemory = 8, hardwareConcurrency = 4 } = navigator as Navigator & { deviceMemory?: number }
  if (deviceMemory < 4 || hardwareConcurrency < 4) return first
  engines.ahead ??= inWorker(() => { delete engines.ahead }).catch(() => first)
  return engines.ahead
}

export async function callEngine<T>(lane: Lane, fn: EngineCall, ...args: string[]): Promise<Reply<T>> {
  const call = await (lane === 'ahead' ? ahead() : loadEngine())
  return JSON.parse(await call(fn, args)) as Reply<T>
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
