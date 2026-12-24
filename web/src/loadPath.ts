import type { BuildingBeam, BuildingLoads, Part, Source, Spot } from './api'
import { roomName as nameOf } from './grid'
import type { Pick } from './grid'
import { partKey } from './status'
import type { Parts } from './status'

export type Stage = 'slab' | 'beam' | 'column' | 'footing'
export interface Stop {
  key: string; stage: Stage; id: string; name: string; level?: number; part?: Part; pick: Pick
  /** Dead and live load that it hands on, kN without load factors, and what it goes to. */
  gives: { to: string; load: number }[]
  /** All it carries at its foot or ends, kN. */
  load: number
}
export interface Route {
  start: string
  stops: Stop[]
  /** What brings the load to the part that was chosen. */
  from: { name: string; load: number }[]
  /** What the footings stand on. */
  soil: string
  /** What is not settled along the way. Empty: every step was worked out and passes. */
  open: string[]
}

const roomName = ([[i, j], [p, q]]: [Spot, Spot]) => nameOf({ i, j, p, q })
const clean = (id: string) => id.replace(/\/.*/, '')
const sum = (s: Source) => s[2] + s[3]
const WORD: Record<string, string> = { slab: 'Slab', balcony: 'Balcony', beam: 'Beam', extra: 'Extra beam', wall: 'Walls on it', own: 'Its own weight', stair: 'Stair', lift: 'Lift', tank: 'Water tank' }
const say = (s: Source) => `${WORD[s[0]] ?? s[0]}${s[1] ? ` ${clean(s[1])}` : ''}`

/** The key by which the 3D view finds a part that lies on the way. */
export const litKey = (stage: Stage, id: string, level?: number) => `${stage} ${id}${level ? ` ${level}` : ''}`

/** Follow the load of a part down to the soil. level: the floor that is open. Null where a part has no load of its own to follow. */
export function route(loads: BuildingLoads, parts: Parts, picked: Pick, level: number): Route | null {
  const rowOf = (b: BuildingBeam, on: number) => b.levels.find((l) => l.level === on)
  const roomOf = (b: BuildingBeam, on: number) => {
    const cut = 'bay' in b ? b.cuts.find((c) => c.level === on) : undefined
    return cut && roomName(cut.room)
  }
  const stops = new Map<string, Stop>()
  const open = new Set<string>()
  const bases = new Set<Part>()

  /** Parts that name this one as a source: [what, name] at a level. */
  function beamsOver(what: string, name: string, on: number) {
    return loads.beams.flatMap((b) => (rowOf(b, on)?.src ?? []).filter((s) => s[0] === what && s[1] === name).map((s) => ({ b, load: sum(s) })))
  }
  function addBeam(b: BuildingBeam, on: number) {
    const key = litKey('beam', b.id, on)
    if (stops.has(key)) return
    const row = rowOf(b, on)!
    const stop: Stop = { key, stage: 'beam', id: b.id, level: on, name: clean(b.id), part: parts.get(partKey('beam', b.id)), pick: { kind: 'beam', id: b.id }, gives: [], load: row.dead + row.live }
    stops.set(key, stop)
    const room = roomOf(b, on)
    for (const to of beamsOver(room ? 'extra' : 'beam', room ?? b.id, on)) {
      stop.gives.push({ to: `beam ${clean(to.b.id)}`, load: to.load })
      addBeam(to.b, on)
    }
    for (const c of loads.columns) {
      const got = c.storeys.find((s) => s.level === on)?.src?.filter((s) => s[0] === 'beam' && s[1] === b.id) ?? []
      if (!got.length) continue
      stop.gives.push({ to: `column ${c.id}`, load: got.reduce((t, s) => t + sum(s), 0) })
      addColumn(c.id, on)
    }
    const passed = stop.gives.reduce((t, g) => t + g.load, 0)
    if (Math.abs(passed - stop.load) > 0.02 * stop.load + 0.5) open.add(`Only ${passed.toFixed(0)} of the ${stop.load.toFixed(0)} kN on beam ${clean(b.id)} could be followed further.`)
  }
  function addColumn(id: string, on: number) {
    const c = loads.columns.find((x) => x.id === id)!
    const key = litKey('column', id)
    const old = stops.get(key)
    if (old) { old.level = Math.max(old.level!, on); return }
    const load = c.footing.dead + c.footing.live
    const base = parts.get(partKey('footing', `${id}/f`))
    stops.set(key, { key, stage: 'column', id, level: on, name: id, part: parts.get(partKey('column', id)), pick: { kind: 'column', id }, gives: [{ to: 'its footing', load }], load })
    addFooting(id, load, base)
  }
  function addFooting(id: string, load: number, base?: Part) {
    if (base && bases.has(base)) return
    if (base) bases.add(base)
    const over = base?.columns ?? [id]
    const all = over.reduce((t, n) => { const c = loads.columns.find((x) => x.id === n); return t + (c ? c.footing.dead + c.footing.live : 0) }, 0) || load
    const key = litKey('footing', id)
    stops.set(key, { key, stage: 'footing', id, name: base?.shape ? 'One slab under everything' : over.length > 1 ? `Shared by ${over.join(', ')}` : clean(id), part: base, pick: { kind: 'column', id }, gives: [], load: all })
  }

  const rooms = loads.slabs.find((s) => s.id === picked.id)
  let start = '', from: Route['from'] = []
  const through = (what: string, name: string, on: number) => { const found = beamsOver(what, name, on); found.forEach((f) => addBeam(f.b, on)); return found }
  if (picked.kind === 'slab' && rooms) {
    const area = rooms.triangle ? { level: rooms.levels!.includes(level) ? level : rooms.levels![0], room: null } : rooms.areas.find((a) => a.level === level) ?? rooms.areas[0]
    if (!area) return null
    const name = area.room ? roomName(area.room) : rooms.id
    const found = beamsOver('slab', name, area.level)
    const load = found.reduce((t, f) => t + f.load, 0)
    start = `Slab ${clean(name)}`
    stops.set(litKey('slab', rooms.id, area.level), { key: litKey('slab', rooms.id, area.level), stage: 'slab', id: rooms.id, level: area.level, name: clean(name), part: parts.get(partKey('slab', rooms.id)), pick: picked, load,
      gives: found.map((f) => ({ to: `beam ${clean(f.b.id)}`, load: f.load })) })
    if (!found.length) open.add('No beam was found that takes the load of this slab.')
    found.forEach((f) => addBeam(f.b, area.level))
  } else if (picked.kind === 'beam') {
    const b = loads.beams.find((x) => x.id === picked.id)
    if (!b) return null
    const on = rowOf(b, level) ? level : b.levels[0].level
    start = `Beam ${clean(b.id)}`
    from = (rowOf(b, on)!.src ?? []).map((s) => ({ name: say(s), load: sum(s) }))
    addBeam(b, on)
  } else if (picked.kind === 'column') {
    const c = loads.columns.find((x) => x.id === picked.id)
    if (!c) return null
    const row = c.storeys.find((s) => s.level === level) ?? c.storeys[c.storeys.length - 1]
    const above = c.storeys.find((s) => s.level === row.level + 1)
    start = `Column ${c.id}`
    from = [...(above ? [{ name: 'The column above', load: above.dead + above.live }] : []), ...(row.src ?? []).map((s) => ({ name: say(s), load: sum(s) }))]
    addColumn(c.id, row.level)
  } else if (picked.kind === 'balcony') {
    const x = loads.balconies.find((v) => v.id === picked.id)
    if (!x) return null
    start = `Balcony ${clean(x.id)}`
    if (!through('balcony', clean(x.id), x.storey - 1).length) open.add('No beam was found that takes the load of this balcony.')
  } else if (picked.kind === 'stair' || picked.kind === 'lift' || picked.kind === 'tank') {
    const found = Array.from({ length: loads.tall.length }, (_, k) => through(picked.kind, clean(picked.id), k + 1)).flat()
    if (!found.length) return null
    start = `${WORD[picked.kind]} ${clean(picked.id)}`
  } else return null

  for (const s of stops.values()) {
    const what = `${s.stage[0].toUpperCase()}${s.stage.slice(1)} ${s.stage === 'footing' ? `of ${s.id}` : s.name}`
    if (!s.part) open.add(`${what} is still being checked.`)
    else if (s.part.estimate) open.add(`${what} is an estimate that a test must prove.`)
    else if (s.part.state !== 'ok') open.add(`${what} ${s.part.state === 'fail' ? 'does not pass its checks' : 'needs a closer look'}.`)
  }
  if (loads.ground.source !== 'report') open.add(`The soil strength is ${loads.ground.source === 'assumed' ? 'only assumed' : loads.ground.source === 'layers' ? 'estimated from the soil layers' : 'not from a soil report'}.`)
  const deep = loads.piles ? `Piles hand it to the soil around and under them, at most ${loads.piles.safe} kN each.` : `Soil that may be pressed with ${Math.round(loads.ground.sbc)} kN/m².`
  const order: Stage[] = ['slab', 'beam', 'column', 'footing']
  return { start, from: from.filter((f) => f.load > 0.05), stops: [...stops.values()].sort((a, b) => order.indexOf(a.stage) - order.indexOf(b.stage)), soil: deep, open: [...open] }
}

/** The parts that the 3D view lights up, by litKey. */
export function litOf(r: Route): Set<string> {
  return new Set(r.stops.flatMap((s) => (s.stage === 'column' ? Array.from({ length: s.level! }, (_, k) => litKey('column', s.id, k + 1))
    : s.stage === 'footing' ? (s.part?.columns ?? [s.id]).map((c) => litKey('footing', c)) : [s.key])))
}
