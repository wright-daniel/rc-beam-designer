// A lift: its well on the plan, and seen from the side. Shared by the page, the report and the AutoCAD file.
import type { Lift, Part } from './api'
import type { Ink, Picture } from './footingSection'
import { HALF_WALL, placer } from './stairShape'

/** Clear inside of the well and the cars in it, as [left, top, right, bottom] on the plan in m. */
export function wellLines(l: Lift, X: number[], Y: number[]) {
  const { rect } = placer(l, X, Y)
  const [wide, deep] = l.well, [cw, cd] = l.car
  const count = l.count ?? 1, step = (wide + 2 * HALF_WALL) / count
  const all = Array.from({ length: count }, (_, n) => n)
  const middle = (n: number) => (n + 0.5) * step
  const front = HALF_WALL + deep - 0.12 // the car stands close to the door
  const t = (l.core?.thick ?? 0) / 1000
  /** Concrete walls: at the back, then on both sides. Their inner faces are the clear inside of the well. */
  const walls = t ? [rect(HALF_WALL - t, HALF_WALL, HALF_WALL - t, HALF_WALL + wide + t), rect(HALF_WALL, HALF_WALL + deep, HALF_WALL - t, HALF_WALL), rect(HALF_WALL, HALF_WALL + deep, HALF_WALL + wide, HALF_WALL + wide + t)] : []
  return {
    walls, opening: rect(0, l.run, 0, l.zone), inside: rect(HALF_WALL, HALF_WALL + deep, HALF_WALL, HALF_WALL + wide),
    cars: all.map((n) => rect(front - cd, front, middle(n) - cw / 2, middle(n) + cw / 2)), doors: all.map((n) => rect(l.run - 0.04, l.run + 0.04, middle(n) - 0.4, middle(n) + 0.4)),
    /** The doors again, just inside the well, where the beam in front does not hide them on the plan. */
    sills: all.map((n) => rect(l.run - 0.26, l.run - 0.13, middle(n) - 0.4, middle(n) + 0.4)),
    /** Steel beams between lifts that stand side by side. */
    between: all.slice(1).map((n) => rect(HALF_WALL, HALF_WALL + deep, n * step - 0.04, n * step + 0.04)),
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
  const back = (l.core?.thick ?? 0) / 1000 // concrete runs up from the raft in one piece
  let at = 0
  floors.forEach((h, k) => {
    const next = at + h
    if (!back) box('bed', -0.23, next - 0.3, 0, at)
    box('bed', deep, next - 0.3, deep + 0.23, at + 2.1) // over the door
    for (const x of back ? [deep] : [-0.23, deep]) box('concrete', x, next, x + 0.23, next - 0.3)
    line('size', X(deep + 0.23), Z(at), X(deep + 0.9), Z(at))
    text(X(deep + 0.95), Z(at), `${k ? `${['', '1st', '2nd', '3rd'][k] ?? `${k}th`} floor` : 'Ground'}, door`)
    at = next
  })
  line('size', X(deep + 0.23), Z(at), X(deep + 0.9), Z(at))
  text(X(deep + 0.95), Z(at), 'Roof')
  if (l.up > 0.01) for (const x of back ? [deep] : [-0.23, deep]) box('bed', x, high, x + 0.23, at)
  if (back) box('concrete', -back, high, 0, -low)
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

/** Concrete lift walls cut level, with the back wall at the top and the door at the bottom, in mm from the outer corner. */
export function wallCut(l: Lift, p: Part) {
  const t = p.wallThick ?? l.core?.thick ?? 200
  const [B, H] = [l.well[0] * 1000 + 2 * t, l.well[1] * 1000 + t]
  const [n, big] = p.ends ?? [4, 12], [dia, gap] = p.upright ?? [10, 200], zone = p.zone ?? t, cover = 35
  const walls: [number, number, number, number][] = [[0, 0, B, t], [0, t, t, H], [B - t, t, B, H]]
  const dots: { x: number; y: number; dia: number }[] = []
  /** Pairs of bars on both faces of a wall: across it at two places, along it from a to z. */
  const row = (size: number, places: number[], put: (along: number, across: number) => [number, number]) => {
    for (const at of places) for (const face of [cover, t - cover]) { const [x, y] = put(at, face); dots.push({ x, y, dia: size }) }
  }
  const spread = (a: number, z: number, count: number) => Array.from({ length: count }, (_, k) => a + ((z - a) * (count === 1 ? 0.5 : k / (count - 1))))
  const between = (a: number, z: number) => { const k = Math.max(Math.ceil((z - a) / gap) - 1, 0); return Array.from({ length: k }, (_, m) => a + ((z - a) * (m + 1)) / (k + 1)) }
  const pairs = n / 2
  // Corners: the bars lie in the back wall, over the corner. Ends: in the side walls, at the door.
  row(big, spread(cover, zone - cover, pairs), (u, v) => [u, v])
  row(big, spread(B - zone + cover, B - cover, pairs), (u, v) => [u, v])
  row(big, spread(H - zone + cover, H - cover, pairs), (v, u) => [u, v])
  row(big, spread(H - zone + cover, H - cover, pairs), (v, u) => [B - u, v])
  row(dia, between(zone - cover, B - zone + cover), (u, v) => [u, v])
  row(dia, between(t - cover, H - zone + cover), (v, u) => [u, v])
  row(dia, between(t - cover, H - zone + cover), (v, u) => [B - u, v])
  const c = cover - 15
  /** Level bars, close to both faces. */
  const links: [number, number, number, number][] = [[c, c, B - c, t - c], [c, c, t - c, H - c], [B - t + c, c, B - c, H - c]]
  const rings: [number, number, number, number][] = p.ties ? [[c, c, zone, t - c], [B - zone, c, B - c, t - c], [c, H - zone, t - c, H - c], [B - t + c, H - zone, B - c, H - c]] : []
  return { B, H, t, zone, walls, dots, links, rings }
}

/** The same as a picture for the page and the report. */
export function wallPicture(l: Lift, part: Part): Picture {
  const cut = wallCut(l, part)
  const s = Math.min(230 / cut.B, 200 / cut.H)
  const [left, top] = [(330 - cut.B * s) / 2, 26]
  const p: Picture = { w: 330, h: top + cut.H * s + 30, boxes: [], lines: [], dots: [], texts: [], stretched: false }
  for (const [a, b, c, d] of cut.walls) p.boxes.push({ ink: 'concrete', x: left + a * s, y: top + b * s, w: (c - a) * s, h: (d - b) * s })
  for (const [a, b, c, d] of [...cut.links, ...cut.rings]) for (const at of [[a, b, c, b], [c, b, c, d], [c, d, a, d], [a, d, a, b]]) p.lines.push({ ink: 'link', at: at.map((v, k) => (k % 2 ? top : left) + v * s) as [number, number, number, number] })
  p.dots = cut.dots.map((o) => ({ ink: 'bar', x: left + o.x * s, y: top + o.y * s, r: Math.max((o.dia * s) / 2, 1.3) }))
  const y = top - 10
  p.lines.push({ ink: 'size', at: [left, y, left + cut.B * s, y] })
  p.texts.push({ x: 165, y: y - 4, text: `Back wall, ${(cut.B / 1000).toFixed(2)} m outside, ${cut.t} mm thick`, align: 'center' })
  const x = left - 10
  p.lines.push({ ink: 'size', at: [x, top, x, top + cut.H * s] })
  p.texts.push({ x: x - 4, y: top + (cut.H * s) / 2, text: `${(cut.H / 1000).toFixed(2)} m`, align: 'right' }, { x: 165, y: top + cut.H * s + 14, text: 'Door', align: 'center' })
  return p
}
