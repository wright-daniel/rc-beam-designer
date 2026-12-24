// Runs the engine away from the page, so that the page never waits for a design.
import type { EngineCall } from './api'
import { boot, describe } from './runtime'
import type { Run } from './runtime'

export type Ask = { base: string } | { id: number; fn: EngineCall; args: string[] }
export type Answer = { ready: true } | { failed: string } | { id: number; reply: string } | { id: number; error: string }

const page = self as unknown as { onmessage: (e: MessageEvent<Ask>) => void; postMessage: (a: Answer) => void }
let run: Run | null = null

page.onmessage = ({ data }) => {
  if ('base' in data) {
    boot(data.base).then((r) => { run = r; page.postMessage({ ready: true }) }, (err: unknown) => page.postMessage({ failed: err instanceof Error ? err.message : describe(err) }))
    return
  }
  try {
    page.postMessage({ id: data.id, reply: run!(data.fn, data.args) })
  } catch (err) {
    page.postMessage({ id: data.id, error: describe(err) })
  }
}
