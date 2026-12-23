/** A short message at the bottom of the screen, seen wherever the page is scrolled to. */
export interface Note { text: string; act?: { label: string; go: () => void } }

let show: (n: Note | null) => void = () => {}
let timer = 0

export function onToast(f: typeof show) { show = f }

export function toast(text: string, act?: Note['act']) {
  show({ text, act })
  clearTimeout(timer)
  timer = window.setTimeout(() => show(null), act ? 9000 : 5000)
}

export function hideToast() {
  clearTimeout(timer)
  show(null)
}
