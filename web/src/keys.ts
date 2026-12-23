import { useEffect, useRef } from 'react'
import type { Form } from './shared'
import { toast } from './toast'

/** Is the person typing words here? Those boxes keep their own undo. */
const words = (t: EventTarget | null) => t instanceof HTMLTextAreaElement || (t instanceof HTMLInputElement && ['text', 'search', ''].includes(t.type))

/** Is a box or list in use, so that letters and Delete belong to it? */
export const inBox = (t: EventTarget | null) => words(t) || t instanceof HTMLSelectElement || (t instanceof HTMLInputElement && t.type === 'number')

/** Listen for keys while `active`. */
export function useKeys(active: boolean, act: (e: KeyboardEvent) => void) {
  const now = useRef(act)
  useEffect(() => { now.current = act })
  useEffect(() => {
    if (!active) return
    const on = (e: KeyboardEvent) => { if (!e.defaultPrevented && !document.querySelector('dialog[open]')) now.current(e) }
    window.addEventListener('keydown', on)
    return () => window.removeEventListener('keydown', on)
  }, [active])
}

/** Ctrl or Cmd with Z is -1; with Y or Shift + Z is 1. A number box gives up what was half typed in it. */
export function undoKey(e: KeyboardEvent): -1 | 1 | 0 {
  if (!(e.ctrlKey || e.metaKey) || e.altKey || words(e.target)) return 0
  const k = e.key.toLowerCase()
  const way = k === 'z' ? (e.shiftKey ? 1 : -1) : k === 'y' && !e.shiftKey ? 1 : 0
  if (way) {
    e.preventDefault()
    if (e.target instanceof HTMLElement && inBox(e.target)) e.target.blur()
  }
  return way
}

/** Undo and redo for the boxes of a design page. Typing in one box counts as one change. */
export function useFormHistory(form: Form, setForm: (f: Form) => void, active: boolean) {
  const past = useRef({ list: [form], at: 0, box: '', time: 0 })
  useEffect(() => {
    const h = past.current, was = h.list[h.at]
    if (was === form) return
    const box = Object.keys({ ...was, ...form }).filter((k) => was[k] !== form[k]).join()
    if (!box) return
    const same = box === h.box && Date.now() - h.time < 1500 && h.at > 0
    h.list = [...h.list.slice(0, same ? h.at : h.at + 1), form].slice(-100)
    h.at = h.list.length - 1
    h.box = box
    h.time = Date.now()
  }, [form])
  useKeys(active, (e) => {
    const way = undoKey(e), h = past.current
    if (!way) return
    if (!h.list[h.at + way]) return toast(way < 0 ? 'Nothing more to undo.' : 'Nothing to redo.')
    h.at += way
    h.box = ''
    setForm(h.list[h.at])
    toast(way < 0 ? 'Undone. Press Design to see the results again.' : 'Redone. Press Design to see the results again.')
  })
}
