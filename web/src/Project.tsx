import { useRef, useState } from 'react'
import type { ChangeEvent } from 'react'
import type { ReportMeta } from './api'
import { FILE_KIND, PAGE_NAMES, readItems, title } from './saved'
import type { Item } from './saved'

/** The name of this design and the button that keeps it. */
export function SaveRow({ meta, setMeta, onSave, note }: { meta: ReportMeta; setMeta: (m: ReportMeta) => void; onSave: () => void; note?: string }) {
  return (
    <>
      {note && <p className="from-note" role="status">{note}</p>}
      <div className="save-row">
        <label className="field">
          <span className="field-label">Name</span>
          <span className="field-input">
            <input name="mark" value={meta.member ?? ''} maxLength={40} onChange={(e) => setMeta({ ...meta, member: e.target.value })} />
          </span>
        </label>
        <button type="button" className="secondary" disabled={!meta.member?.trim()} onClick={onSave}>Save</button>
      </div>
    </>
  )
}

/** The saved designs, and saving them all to a file or opening one. */
export function ProjectBar({ items, message, onOpen, onRemove, onLoad, say }: {
  items: Item[]; message: string; onOpen: (i: Item) => void; onRemove: (i: Item) => void; onLoad: (i: Item[]) => void; say: (m: string) => void
}) {
  const file = useRef<HTMLInputElement>(null)
  const [removing, setRemoving] = useState<Item | null>(null)

  async function save() {
    try {
      const { saveFile } = await import('./engine')
      const name = (items.find((i) => i.meta.project)?.meta.project ?? 'rc-designs').replace(/[^\w-]+/g, '-').slice(0, 60)
      await saveFile(`${name}.json`, new TextEncoder().encode(JSON.stringify({ kind: FILE_KIND, version: 1, items }, null, 1)))
    } catch (err) {
      say(err instanceof Error ? err.message : 'The file could not be saved.')
    }
  }

  async function open(e: ChangeEvent<HTMLInputElement>) {
    const chosen = e.target.files?.[0]
    e.target.value = ''
    if (!chosen) return
    try {
      const data = JSON.parse(await chosen.text())
      const found = data?.kind === FILE_KIND ? readItems(data.items) : []
      if (!found.length) throw new Error()
      onLoad(found)
    } catch {
      say('That file has no designs from this app in it.')
    }
  }

  return (
    <section className="card project" aria-label="Saved designs">
      <div className="project-head">
        <h2>Saved designs</h2>
        <div className="project-buttons">
          <button type="button" className="secondary" disabled={!items.length} onClick={save}>Save all to a file</button>
          <button type="button" className="secondary" onClick={() => file.current?.click()}>Open a file</button>
          <input ref={file} type="file" accept=".json,application/json" hidden onChange={open} aria-label="Open a file of designs" />
        </div>
      </div>
      {items.length === 0 && <p className="row-note">Give a design a name and press Save. It stays in this browser, on this device.</p>}
      {PAGE_NAMES.filter((m) => items.some((i) => i.member === m)).map((m) => (
        <div key={m} className="saved-line">
          <span className="saved-kind">{title(m)}s</span>
          {items.filter((i) => i.member === m).map((i) => (
            <span key={i.meta.member} className="saved">
              <button type="button" onClick={() => onOpen(i)}>{i.meta.member}</button>
              <button type="button" aria-label={`Remove ${i.meta.member}`} onClick={() => setRemoving(i)}>×</button>
            </span>
          ))}
        </div>
      ))}
      {removing && (
        <div className="project-buttons" role="alert">
          <span>Remove {removing.meta.member} from the list?</span>
          <button type="button" className="secondary" onClick={() => { onRemove(removing); setRemoving(null) }}>Remove</button>
          <button type="button" className="secondary" onClick={() => setRemoving(null)}>Keep</button>
        </div>
      )}
      <p className="row-note" role="status">{message}</p>
    </section>
  )
}
