import { useEffect, useRef, useState } from 'react'
import { inBox, useKeys } from './keys'
import { hideToast, onToast } from './toast'
import type { Note } from './toast'

const KEYS: [string, [string, string][]][] = [
  ['Everywhere', [['Ctrl + Z', 'Undo'], ['Ctrl + Y', 'Redo (also Ctrl + Shift + Z)'], ['Ctrl + S', 'Save this design'], ['?', 'Show this list']]],
  ['Floor plan and 3D view', [
    ['Delete', 'Take out the chosen column, beam, balcony, stair, lift, tank or room'], ['Esc', 'Choose nothing'], ['P  R  S  B  T  L  W', 'Parts, Rooms, Split, Balcony, Stairs, Lift, Water tank'], ['[   ]', 'One floor down or up'],
  ]],
  ['Drawing the walls', [
    ['V  R  W  P  E  H', 'Select, Room, Wall, Wall by wall, Erase, Move the sheet'], ['J  T  X', 'Join, Trim, Extend'], ['End, Enter or right-click', 'End walls drawn corner by corner, and keep them'], ['Backspace', 'Take back the last corner'], ['Delete', 'Remove the chosen walls'], ['Ctrl + A', 'Choose every wall'], ['Shift + click', 'Choose one more wall'], ['Double-click', 'Choose all walls joined to one'], ['Arrow keys', 'Move the chosen walls'],
    ['+   −   0', 'Zoom in, zoom out, whole paper'], ['Space + drag', 'Move the paper'], ['Esc', 'Stop and go back to Select; again to choose nothing'],
  ]],
]

/** The "?" button and its list of keys. */
export function Shortcuts() {
  const box = useRef<HTMLDialogElement>(null)
  useKeys(true, (e) => { if (e.key === '?' && !inBox(e.target)) { e.preventDefault(); box.current?.showModal() } })
  return (
    <>
      <button type="button" className="secondary keys-button" aria-label="Keyboard shortcuts" title="Keyboard shortcuts (?)" onClick={() => box.current?.showModal()}>?</button>
      <dialog ref={box} className="keys" aria-label="Keyboard shortcuts" onClick={(e) => { if (e.target === box.current) box.current?.close() }}>
        <div>
          <h2>Keyboard shortcuts</h2>
          {KEYS.map(([name, rows]) => (
            <section key={name}>
              <h3>{name}</h3>
              <dl>{rows.map(([k, what]) => <div key={k}><dt><kbd>{k}</kbd></dt><dd>{what}</dd></div>)}</dl>
            </section>
          ))}
          <p className="row-note">On a Mac, use Cmd in place of Ctrl.</p>
          <button type="button" onClick={() => box.current?.close()}>Close</button>
        </div>
      </dialog>
    </>
  )
}

export function Toast() {
  const [note, setNote] = useState<Note | null>(null)
  useEffect(() => { onToast(setNote) }, [])
  return (
    <div className="toast-place" role="status">
      {note && (
        <div className="toast">
          <span>{note.text}</span>
          {note.act && <button type="button" onClick={() => { hideToast(); note.act!.go() }}>{note.act.label}</button>}
        </div>
      )}
    </div>
  )
}
