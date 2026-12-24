// A lift: its well on the plan, and seen from the side. Shared by the page, the report and the AutoCAD file.
import type { Lift, Part } from './api'
import type { Ink, Picture } from './footingSection'
import { HALF_WALL, placer } from './stairShape'

/** Clear inside of the well and the car in it, as [left, top, right, bottom] on the plan in m. */
export function wellLines(l: Lift, X: number[], Y: number[]) {
  const { rect } = placer(l, X, Y)
  const [wide, deep] = l.well, [cw, cd] = l.car
  const side = HALF_WALL + (wide - cw) / 2
  const front = HALF_WALL + deep - 0.12 // the car stands close to the door
  return {
    opening: rect(0, l.run, 0, l.zone), inside: rect(HALF_WALL, HALF_WALL + deep, HALF_WALL, HALF_WALL + wide),
    car: rect(front - cd, front, side, side + cw), door: rect(l.run - 0.04, l.run + 0.04, HALF_WALL + wide / 2 - 0.4, HALF_WALL + wide / 2 + 0.4),
  }
}

/** The well cut from back to front, with its pit, floors and the slab on top. */
export function liftPicture(l: Lift, part: Part, tall: number[]): Picture {
  const floors = tall.slice(0, l.levels.length)
  const high = floors.reduce((a, b) => a + b, 0) + l.up
  const floor = part.floor ?? 200
  const low = l.pit + floor / 1000 + 0.1
  const s = Math.min(300 / (high + low + 0.5), 34)
  const [left, top] = [92, 14]
  const deep = l.well[1]
  const X = (m: number) => left + 10 + m * s
  const Z = (m: number) => top + (high + 0.15 - m) * s
  const p: Picture = { w: 330, h: Z(-low) + 26, boxes: [], lines: [], texts: [], stretched: false }
  const box = (ink: Ink, x1: number, z1: number, x2: number, z2: number) => p.boxes.push({ ink, x: X(x1), y: Z(z1), w: (x2 - x1) * s, h: (z1 - z2) * s })
  const line = (ink: Ink, ...at: [number, number, number, number]) => p.lines.push({ ink, at })
  const text = (x: number, y: number, t: string, align: 'left' | 'center' | 'right' = 'left') => p.texts.push({ x, y: y + 3.5, text: t, align })
  box('earth', -0.6, 0, deep + 0.6, -low)
  box('bed', -0.3, -low + 0.1, deep + 0.3, -low)
  box('concrete', -0.2, -l.pit, deep + 0.2, -l.pit - floor / 1000)
  for (const x of [-0.2, deep]) box('concrete', x, 0, x + 0.2, -l.pit)
  let at = 0
  floors.forEach((h, k) => {
    const next = at + h
    box('bed', -0.23, next - 0.3, 0, at)
    box('bed', deep, next - 0.3, deep + 0.23, at + 2.1) // over the door
    for (const x of [-0.23, deep]) box('concrete', x, next, x + 0.23, next - 0.3)
    line('size', X(deep + 0.23), Z(at), X(deep + 0.9), Z(at))
    text(X(deep + 0.95), Z(at), `${k ? `${['', '1st', '2nd', '3rd'][k] ?? `${k}th`} floor` : 'Ground'}, door`)
    at = next
  })
  line('size', X(deep + 0.23), Z(at), X(deep + 0.9), Z(at))
  text(X(deep + 0.95), Z(at), 'Roof')
  if (l.up > 0.01) for (const x of [-0.23, deep]) box('bed', x, high, x + 0.23, at)
  box('concrete', -0.23, high + 0.15, deep + 0.23, high)
  // The car at the ground floor, on its ropes.
  const front = deep - 0.12
  box('concrete', front - l.car[1], 2.2, front, 0)
  line('link', X(front - l.car[1] / 2), Z(high), X(front - l.car[1] / 2), Z(2.2))
  text(X(front - l.car[1] / 2), Z(1.1), 'Car', 'center')
  const size = (from: number, to: number, words: string[]) => {
    const x = X(-0.7)
    line('size', x, Z(from), x, Z(to))
    for (const m of [from, to]) line('size', x - 3, Z(m), x + 3, Z(m))
    words.forEach((w, k) => text(x - 5, (Z(from) + Z(to)) / 2 + 11 * (k - (words.length - 1) / 2), w, 'right'))
  }
  size(-l.pit, 0, ['Pit', `${l.pit.toFixed(2)} m`])
  const last = at - floors[floors.length - 1]
  size(last, high, ['Top floor to', `slab ${(high - last).toFixed(2)} m`])
  const y = Z(-low) + 12
  line('size', X(0), y - 4, X(deep), y - 4)
  text(X(deep / 2), y + 5, `${deep.toFixed(2)} m clear`, 'center')
  return p
}
