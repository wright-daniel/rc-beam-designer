import { useEffect, useRef } from 'react'
import * as THREE from 'three'
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js'
import type { BuildingLoads, Spot } from './api'
import { bender } from './bend'
import type { Bent, Motion, Picture } from './bend'
import { beside, isRoom, storeys } from './grid'
import type { Grid, Pick } from './grid'
import { wellLines } from './liftDrawing'
import { litKey } from './loadPath'
import { fits, floorLeft, pieces, placer } from './stairShape'
import type { Line } from './preview'
import { LOOK_COLOURS, footingsOf, lookOf, liftPart, partKey } from './status'
import type { Parts } from './status'

const COLOURS = { column: 0x8a94a3, beam: 0xaab3c0, extra: 0xc9a13b, balcony: 0xb9a7e0, slab: 0xd7dce3, floor: 0x9cc3ff, footing: 0x9a7b55, tie: 0x7d8794, stair: 0xc7b299, bed: 0xc9c4b8, earth: 0x9c7a4d, wall: 0xd9a27c, door: 0x5b6b80, light: 0x4f8f6a, heavy: 0xc0392b, picked: 0x2f7bff, ghost: 0x7a8699, push: 0xd9480f }

/** What the 3D view shows: everything, the frame, what is in the ground, or only what needs attention. */
export type View3d = 'all' | 'frame' | 'ground' | 'problems'

/** The outline of the building in the other case. */
export const BESIDE = 0x3f7fe0
/** The building in an earthquake: its calculated shape both ways, the push on each floor in kN, and the moving picture.
 *  beside: another shape for the pale outline, which then moves too; without it the outline stands still. */
export interface Shake { x: { picture: Picture; push: number[] }; y: { picture: Picture; push: number[] }; motion: Motion; beside?: Record<'x' | 'y', Picture> }

interface View { scene: THREE.Scene; camera: THREE.PerspectiveCamera; controls: OrbitControls; draw: () => void; model: THREE.Group; size: string; materials: Map<string, THREE.Material>; bending: THREE.Mesh[]; pushes: Record<'x' | 'y', THREE.Group[]> | null }

function clear(group: THREE.Group) {
  group.traverse((o) => {
    if (o instanceof THREE.InstancedMesh) o.dispose()
    if (o instanceof THREE.Mesh || o instanceof THREE.LineSegments) {
      o.geometry.dispose()
    }
  })
  group.clear()
}

/** Boxes of one look as one mesh that can bend. Each corner is stored with how far it moves in both pictures, so the graphics card does the bending. */
function bendable(at: THREE.Matrix4[], of: Bent[], shift: [number, number], moves: ReturnType<typeof bender>[]) {
  const place: number[] = [], normal: number[] = [], index: number[] = [], owner: number[] = []
  const morph: number[][] = moves.map(() => [])
  const p = new THREE.Vector3()
  at.forEach((m, k) => {
    const size = new THREE.Vector3().setFromMatrixScale(m)
    const cuts = (kind: Bent['kind'][], long: number, rest: number) => (kind.includes(of[k].kind) && long >= rest ? 8 : 1)
    const box = new THREE.BoxGeometry(1, 1, 1, cuts(['beam'], size.x, size.z), cuts(['column'], size.y, 0), cuts(['beam'], size.z, size.x))
    const [pos, nor, idx] = [box.getAttribute('position'), box.getAttribute('normal'), box.getIndex()!]
    const first = place.length / 3
    for (let n = 0; n < pos.count; n += 1) {
      p.fromBufferAttribute(pos, n).applyMatrix4(m)
      place.push(p.x, p.y, p.z)
      normal.push(nor.getX(n), nor.getY(n), nor.getZ(n))
      moves.forEach((move, w) => morph[w].push(...move(of[k], p.x + shift[0], p.y, p.z + shift[1])))
    }
    for (let n = 0; n < idx.count; n += 1) index.push(first + idx.getX(n))
    for (let n = 0; n < idx.count / 3; n += 1) owner.push(k)
    box.dispose()
  })
  const g = new THREE.BufferGeometry()
  g.setAttribute('position', new THREE.Float32BufferAttribute(place, 3))
  g.setAttribute('normal', new THREE.Float32BufferAttribute(normal, 3))
  g.setIndex(index)
  g.morphAttributes.position = morph.map((m) => new THREE.Float32BufferAttribute(m, 3))
  g.morphTargetsRelative = true
  return { g, owner }
}

/** The building in 3D: drag to turn, pinch or scroll to zoom, tap a part to see its loads. */
export default function Scene({ grid, heights, footDepth, level, hidden, parts, loads, picked, onPick, walls, show, lit = null, shake = null, heat = null, gone = null }: {
  grid: Grid; heights: number[]; footDepth: number; level: number; hidden: number[]
  /** Colour by what the checks found; null colours columns by load. */
  parts: Parts | null; loads: BuildingLoads; picked: Pick | null; onPick: (p: Pick | null, level: number) => void; walls: boolean; show: View3d
  /** Only these parts in full colour: the way of a load (loadPath.ts). */
  lit?: Set<string> | null
  shake?: Shake | null
  /** A colour of its own for a part on one floor, instead of the colour of its checks. */
  heat?: ((part: Pick, on: number, footing: boolean) => number) | null
  /** Another layout is being looked at: what it leaves out, as faint outlines, and slabs you can see through. */
  gone?: Line[] | null
}) {
  const box = useRef<HTMLDivElement>(null)
  const view = useRef<View | null>(null)
  const pick = useRef(onPick)
  useEffect(() => { pick.current = onPick }, [onPick])

  useEffect(() => {
    const host = box.current!
    const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true })
    renderer.debug.checkShaderErrors = false // the check makes the page wait for the graphics card
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2))
    host.appendChild(renderer.domElement)
    const scene = new THREE.Scene()
    const camera = new THREE.PerspectiveCamera(38, 1, 0.1, 1000)
    scene.add(new THREE.HemisphereLight(0xffffff, 0x8d8d8d, 2.2))
    const sun = new THREE.DirectionalLight(0xffffff, 1.8)
    sun.position.set(-8, 16, 12)
    scene.add(sun)
    const model = new THREE.Group()
    const materials = new Map<string, THREE.Material>()
    scene.add(model)
    const controls = new OrbitControls(camera, renderer.domElement)
    renderer.domElement.style.touchAction = 'pan-y' // a finger moving up or down still scrolls the page
    controls.maxPolarAngle = Math.PI * 0.56
    // At most one drawing for each frame of the screen. A device that cannot keep up gets a coarser picture.
    let due = 0, last = 0, slow = 0
    const draw = () => {
      due ||= requestAnimationFrame((now) => {
        due = 0
        slow = now - last > 40 && now - last < 250 ? slow + 1 : Math.max(slow - 0.2, 0)
        last = now
        if (slow > 6 && renderer.getPixelRatio() > 1) renderer.setPixelRatio(1)
        renderer.render(scene, camera)
      })
    }
    controls.addEventListener('change', draw)
    view.current = { scene, camera, controls, draw, model, size: '', materials, bending: [], pushes: null }

    const fit = new ResizeObserver(() => {
      const { clientWidth: w, clientHeight: h } = host
      if (!w || !h) return // on a hidden page
      renderer.setSize(w, h)
      camera.aspect = w / h
      camera.updateProjectionMatrix()
      renderer.render(scene, camera) // a new size empties the picture
      last = 0
    })
    fit.observe(host)

    let from = [0, 0]
    const down = (e: PointerEvent) => { from = [e.clientX, e.clientY] }
    const up = (e: PointerEvent) => {
      if (Math.hypot(e.clientX - from[0], e.clientY - from[1]) > 6) return // that was a turn
      const r = renderer.domElement.getBoundingClientRect()
      const ray = new THREE.Raycaster()
      ray.setFromCamera(new THREE.Vector2(((e.clientX - r.left) / r.width) * 2 - 1, 1 - ((e.clientY - r.top) / r.height) * 2), camera)
      const hit = ray.intersectObjects(model.children).find((h) => h.object.userData.level)
      const data = hit?.object.userData
      const what = hit && data && (data.owner ? data.items[data.owner[hit.faceIndex!]] : hit.instanceId === undefined ? data : data.items[hit.instanceId])
      if (what) pick.current(what.part ?? null, what.level)
    }
    renderer.domElement.addEventListener('pointerdown', down)
    renderer.domElement.addEventListener('pointerup', up)
    return () => {
      cancelAnimationFrame(due)
      fit.disconnect()
      controls.dispose()
      clear(model)
      for (const m of materials.values()) m.dispose()
      renderer.dispose()
      renderer.domElement.remove()
      view.current = null
    }
  }, [])

  useEffect(() => {
    const v = view.current
    if (!v) return
    clear(v.model)
    const along = (gaps: number[]) => gaps.reduce((out, g) => [...out, out[out.length - 1] + g], [0])
    const X = along(grid.xs), Y = along(grid.ys)
    const W = X[X.length - 1], D = Y[Y.length - 1], tops = heights.reduce((out, h) => [...out, out[out.length - 1] + h], [0]), H = tops[tops.length - 1]
    const slab = loads.slab / 1000
    /** Whether a part fails or needs a closer look. */
    const trouble = (...of: Parameters<typeof partKey>) => { const p = parts?.get(partKey(...of)); return !!p && p.state !== 'ok' }
    /** Kept from one model to the next: new ones would make the graphics card start over at every change. */
    const kept = (look: string, make: () => THREE.Material) => {
      if (!v.materials.has(look)) v.materials.set(look, make())
      return v.materials.get(look)!
    }
    // Boxes that look the same are drawn in one go, which keeps turning a big building smooth.
    const boxes = new Map<string, { material: THREE.Material; at: THREE.Matrix4[]; items: { part?: Pick; level: number }[]; bent: Bent[] }>()
    const alone: { mesh: THREE.Mesh; bent: Bent }[] = []
    const columnAt = new Map(loads.columns.map((c) => [String(c.at), c.id]))
    /** How a part goes along when the building bends. */
    const bentOf = (part: Pick | undefined, on: number, footing: boolean): Bent => {
      if (part?.kind === 'column' && !footing) return { kind: 'column', id: part.id }
      const tie = part?.kind === 'tie' ? loads.ties.find((t) => t.id === part.id) : undefined
      const b = tie?.kind === 'plinth' ? tie : part?.kind === 'beam' ? loads.beams.find((x) => x.id === part.id) : undefined
      if (b && 'from' in b && (b.from[0] === b.to[0] || b.from[1] === b.to[1])) { // a slanted one goes along with its floor
        const along = b.from[1] === b.to[1] ? 'x' : 'y', [start, end] = along === 'x' ? [X[b.from[0]], X[b.to[0]]] : [Y[b.from[1]], Y[b.to[1]]]
        return { kind: 'beam', along, from: columnAt.get(String(b.from)) ?? '', to: columnAt.get(String(b.to)) ?? '', level: tie ? 0 : on, start, end }
      }
      return { kind: footing ? 'fixed' : 'floor' }
    }
    /** Whether a part lies on the way of the load that is being followed. */
    const onWay = (part: Pick | undefined, on: number, footing: boolean) => !lit || !!part && lit.has(part.kind === 'column' ? (footing ? litKey('footing', part.id) : litKey('column', part.id, on)) : litKey(part.kind as 'slab', part.id, on))
    const put = (shape: THREE.BufferGeometry | [number, number, number], at: [number, number, number], colour: number, on: number, part?: Pick, see = 1, footing = false, spin = 0) => {
      if (hidden.includes(on) || (show === 'frame' && footing) || (show === 'ground' && !footing)) return
      if (show === 'problems' && !(part && (footing && part.kind === 'column' ? trouble('footing', `${part.id}/f`) : trouble(part.kind, part.id, part.kind === 'balcony' ? on : undefined)))) see = Math.min(see, 0.1)
      if (!onWay(part, on, footing)) see = Math.min(see, 0.08)
      if (heat && part) colour = heat(part, on, footing)
      if (gone && part?.kind === 'slab') see = Math.min(see, 0.35)
      const chosen = part && picked?.kind === part.kind && picked.id === part.id
      if ((picked?.kind === 'stair' || picked?.kind === 'lift') && !chosen) see = Math.min(see, 0.25) // it stands inside, behind the rest
      const look = `${chosen ? 'chosen' : colour} ${see}`
      const material = kept(look, () => new THREE.MeshLambertMaterial({ color: chosen ? COLOURS.picked : colour, transparent: see < 1 && !chosen, opacity: chosen ? 1 : see, depthWrite: see === 1 || !!chosen }))
      if (Array.isArray(shape)) {
        if (!boxes.has(look)) boxes.set(look, { material, at: [], items: [], bent: [] })
        const same = boxes.get(look)!
        same.at.push(new THREE.Matrix4().makeRotationY(spin).scale(new THREE.Vector3(...shape)).setPosition(at[0] - W / 2, at[1], at[2] - D / 2))
        same.items.push({ part, level: on })
        same.bent.push(bentOf(part, on, footing))
        return
      }
      const mesh = new THREE.Mesh(shape, material)
      mesh.position.set(at[0] - W / 2, at[1], at[2] - D / 2)
      mesh.userData = { part, level: on }
      v.model.add(mesh)
      alone.push({ mesh, bent: bentOf(part, on, footing) })
    }
    const add = (size: [number, number, number], ...rest: Parameters<typeof put> extends [unknown, ...infer R] ? R : never) => put(size, ...rest)
    /** The colour of a part's result, or `plain` when colouring by load. */
    const tint = (plain: number, ...of: Parameters<typeof partKey>) => (parts ? LOOK_COLOURS[lookOf(parts.get(partKey(...of)))] : plain)
    const pale = (c: number) => (parts ? new THREE.Color(c).lerp(new THREE.Color(0xffffff), 0.6).getHex() : c)
    // The outcome of the engine is for the last grid it saw; skip parts that a newer grid no longer has.
    const has = (s: [number, number]) => s[0] < X.length && s[1] < Y.length
    const most = Math.max(...loads.columns.map((c) => c.footing.dead + c.footing.live))
    const rough = Math.min(0.4, footDepth / 2) // a footing until its design is there
    for (const c of loads.columns.filter((c) => has(c.at))) {
      const [px, pz] = [X[c.at[0]], Y[c.at[1]]]
      const [w, d] = [c.b / 1000, c.D / 1000]
      const part: Pick = { kind: 'column', id: c.id }
      for (const st of c.storeys) {
        const heat = new THREE.Color(COLOURS.light).lerp(new THREE.Color(COLOURS.heavy), (st.dead + st.live) / most).getHex()
        const h = heights[st.level - 1]
        add([w, h, d], [px, tops[st.level] - h / 2, pz], tint(heat, 'column', c.id), st.level, part)
      }
      // Below the ground a column ends on top of its footing.
      const down = -(parts?.get(partKey('footing', `${c.id}/f`))?.levels?.top ?? rough - footDepth)
      add([w, down, d], [px, -down / 2, pz], tint(COLOURS.column, 'column', c.id), 1, part, 1, show === 'ground')
    }
    for (const f of footingsOf(loads.columns.filter((c) => has(c.at)), parts, (c) => [X[c.at[0]], Y[c.at[1]]])) {
      const { top, bottom, bed } = f.part?.levels ?? { top: rough - footDepth, bottom: -footDepth, bed: -footDepth }
      if (f.part && bed < bottom) add([f.w + 0.2, bottom - bed, f.h + 0.2], [f.x + f.w / 2, (bottom + bed) / 2, f.y + f.h / 2], COLOURS.bed, 1, undefined, 1, true)
      add([f.w, top - bottom, f.h], [f.x + f.w / 2, (top + bottom) / 2, f.y + f.h / 2], tint(COLOURS.footing, 'footing', `${f.id}/f`), 1, { kind: 'column', id: f.id }, 1, true)
      for (const [u, v] of (f.key.endsWith('/0') && f.part?.piles) || []) {
        const { dia, length } = f.part!.pile!
        put(new THREE.CylinderGeometry(dia / 2000, dia / 2000, length, 14), [u, bottom - length / 2, v], tint(COLOURS.footing, 'footing', `${f.id}/f`), 1, { kind: 'column', id: f.id }, 1, true)
      }
    }
    for (const b of loads.beams) { // extra beams inside rooms, each under the wall it carries or caps
      if (!('bay' in b) || b.bay[0] >= grid.xs.length || b.bay[1] >= grid.ys.length) continue
      const [i, j] = b.bay
      for (const { level: on, dir, share, room: [, [p, q]] } of b.cuts) {
        if (p + 1 >= X.length || q + 1 >= Y.length) continue
        const across = dir === 'x'
        const [w, l] = [X[p + 1] - X[i], Y[q + 1] - Y[j]]
        const L = across ? w : l
        const mid = across ? [X[i] + L / 2, Y[j] + l * share] : [X[i] + w * share, Y[j] + L / 2]
        const [bD, bB, h] = [b.D / 1000, b.b / 1000, heights[on - 1] - b.D / 1000]
        add(across ? [L, bD, bB] : [bB, bD, L], [mid[0], tops[on] - bD / 2 - 0.005, mid[1]], tint(COLOURS.extra, 'beam', b.id), on, { kind: 'beam', id: b.id })
        if (walls && isRoom(grid, i, j, on)) add(across ? [L, h, 0.08] : [0.08, h, L], [mid[0], tops[on - 1] + h / 2, mid[1]], COLOURS.wall, on, undefined, 0.35)
      }
    }
    for (const c of loads.balconies.filter((c) => has(c.from) && has(c.to))) {
      const x = c.from[1] === c.to[1]
      const [i, j] = c.from
      const [[a, d]] = beside(x ? 'x' : 'y', i, j)
      const side = storeys(grid, a, d) >= c.storey - 1 ? 1 : -1
      const L = x ? X[c.to[0]] - X[i] : Y[c.to[1]] - Y[j]
      const top = tops[c.storey - 1]
      const at = (out: number): [number, number] => (x ? [X[i] + L / 2, Y[j] + side * out] : [X[i] + side * out, Y[j] + L / 2])
      const part: Pick = { kind: 'balcony', id: c.id }
      const [m, e] = [at(c.out / 2), at(c.out - 0.03)]
      add(x ? [L, c.D / 1000, c.out] : [c.out, c.D / 1000, L], [m[0], top - c.D / 2000, m[1]], pale(tint(COLOURS.balcony, 'balcony', c.id, c.storey)), c.storey, part)
      if (c.bump !== 'roof') add(x ? [L, 1, 0.05] : [0.05, 1, L], [e[0], top + 0.5, e[1]], COLOURS.wall, c.storey, part, 0.45)
    }
    /** Middle, length and turn of a slanted beam. */
    const tilt = ({ from, to }: { from: Spot; to: Spot }) => {
      const [u, v] = [X[to[0]] - X[from[0]], Y[to[1]] - Y[from[1]]]
      return { mid: [(X[from[0]] + X[to[0]]) / 2, (Y[from[1]] + Y[to[1]]) / 2], long: Math.hypot(u, v), spin: -Math.atan2(v, u) }
    }
    for (const s of loads.slabs.filter((s) => s.triangle?.every(has))) {
      const [a, b, c] = s.triangle!.map(([i, j]) => new THREE.Vector2(X[i], Y[j]))
      for (const on of s.levels!) {
        if (on >= tops.length) continue
        const shape = new THREE.ExtrudeGeometry(new THREE.Shape([a, b, c]), { depth: slab, bevelEnabled: false }).rotateX(Math.PI / 2)
        put(shape, [0, tops[on], 0], pale(tint(COLOURS.slab, 'slab', s.id)), on, { kind: 'slab', id: s.id })
      }
    }
    for (const b of loads.beams) {
      if (!('from' in b) || !has(b.from) || !has(b.to)) continue
      if (b.slant) {
        const { mid, long, spin } = tilt(b)
        for (const { level: on } of b.levels) {
          if (on >= tops.length) continue
          const h = heights[on - 1] - b.D / 1000
          add([long, b.D / 1000, b.b / 1000], [mid[0], tops[on] - b.D / 2000 - 0.005, mid[1]], tint(COLOURS.beam, 'beam', b.id), on, { kind: 'beam', id: b.id }, 1, false, spin)
          if (walls && b.walls!.includes(on)) add([long, h, 0.1], [mid[0], tops[on - 1] + h / 2, mid[1]], COLOURS.wall, on, undefined, 0.35, false, spin)
        }
        continue
      }
      const x = b.from[1] === b.to[1]
      const L = x ? X[b.to[0]] - X[b.from[0]] : Y[b.to[1]] - Y[b.from[1]]
      const mid: [number, number] = [(X[b.from[0]] + X[b.to[0]]) / 2, (Y[b.from[1]] + Y[b.to[1]]) / 2]
      const bD = b.D / 1000, bB = b.b / 1000
      const [i, j] = b.from
      const sides = beside(x ? 'x' : 'y', i, j)
      for (const { level: on } of b.levels) {
        const top = tops[on]
        add(x ? [L, bD, bB] : [bB, bD, L], [mid[0], top - bD / 2 - 0.005, mid[1]], tint(COLOURS.beam, 'beam', b.id), on, { kind: 'beam', id: b.id })
        if (walls && sides.filter(([a, c]) => isRoom(grid, a, c, on)).length === 1) { // a room on one side only: an outer wall
          const h = heights[on - 1] - bD
          add(x ? [L, h, 0.1] : [0.1, h, L], [mid[0], tops[on - 1] + h / 2, mid[1]], COLOURS.wall, on, undefined, 0.35)
        }
      }
    }
    for (const t of loads.ties.filter((t) => has(t.from) && has(t.to))) {
      const x = t.from[1] === t.to[1]
      const L = x ? X[t.to[0]] - X[t.from[0]] : Y[t.to[1]] - Y[t.from[1]]
      // Just above the footings, whose thickness comes with the design.
      const top = parts?.get(partKey('tie', t.id))?.levels?.top ?? (t.kind === 'plinth' ? 0 : rough - footDepth + t.D / 1000)
      const at: [number, number, number] = [(X[t.from[0]] + X[t.to[0]]) / 2, top - t.D / 2000 - 0.005, (Y[t.from[1]] + Y[t.to[1]]) / 2]
      const [tD, tB] = [t.D / 1000, t.b / 1000]
      if (!x && t.from[0] !== t.to[0]) {
        const { long, spin } = tilt(t)
        add([long, tD, tB], at, tint(COLOURS.tie, 'tie', t.id), 1, { kind: 'tie', id: t.id }, 1, true, spin)
        continue
      }
      add(x ? [L, tD, tB] : [tB, tD, L], at, tint(COLOURS.tie, 'tie', t.id), 1, { kind: 'tie', id: t.id }, 1, true)
    }
    const stairs = loads.stairs.filter((st) => fits(st, X, Y))
    for (const st of stairs) {
      const { at } = placer(st, X, Y)
      // Turn each outline, drawn along and up, so that it runs away from its wall.
      const [o, u, a] = [at(0, 0), at(1, 0), at(0, 1)]
      const turn = new THREE.Matrix4().makeBasis(new THREE.Vector3(u[0] - o[0], 0, u[1] - o[1]), new THREE.Vector3(0, 1, 0), new THREE.Vector3(a[0] - o[0], 0, a[1] - o[1]))
      const flip = turn.determinant() < 0
      for (const { level: on, geometry: g } of st.levels) {
        if (on >= tops.length) continue
        const part: Pick = { kind: 'stair', id: st.id }
        for (const p of pieces(g, st.waist, st.side)) {
          const shape = new THREE.ExtrudeGeometry(new THREE.Shape(p.outline.map(([x, y]) => new THREE.Vector2(x, y))), { depth: p.to - p.from, bevelEnabled: false })
          shape.translate(0, 0, p.from).applyMatrix4(turn)
          if (flip) { // a mirrored shape is inside out
            const n = shape.getAttribute('position')
            for (let k = 0; k < n.count; k += 3) {
              const [bx, by, bz] = [n.getX(k + 1), n.getY(k + 1), n.getZ(k + 1)]
              n.setXYZ(k + 1, n.getX(k + 2), n.getY(k + 2), n.getZ(k + 2))
              n.setXYZ(k + 2, bx, by, bz)
            }
            shape.computeVertexNormals()
          }
          put(shape, [o[0], tops[on - 1], o[1]], tint(COLOURS.stair, 'stair', st.id), on, part)
        }
        if (g.kind === 'dog') { // the beam under the half-way landing
          const [b, h] = [st.beam[0] / 1000, st.beam[1] / 1000]
          const { box, down } = placer(st, X, Y)
          const L = down ? box[2] - box[0] : box[3] - box[1]
          const [mx, mz] = at(0, L / 2 - st.start)
          add(down ? [L, h, b] : [b, h, L], [mx, tops[on - 1] + g.flights[0] * g.rise - h / 2 - 0.005, mz], tint(COLOURS.stair, 'stair', st.id), on, part)
        }
      }
    }
    const lifts = (loads.lifts ?? []).filter((l) => fits(l, X, Y))
    for (const l of lifts) {
      const part: Pick = { kind: 'lift', id: l.id }
      const { opening: [a, b, c, d], inside: [e, f, g, h], walls: hard, doors } = wellLines(l, X, Y)
      const worst = liftPart(parts, l.id)
      const colour = worst?.kind === 'core' ? tint(COLOURS.stair, 'core', worst.id) : tint(COLOURS.stair, 'lift', l.id)
      /** Four walls between a clear inside and an outer edge. */
      const walls4 = ([a, b, c, d]: number[], low: number, high: number, on: number, see: number, buried = false) => {
        for (const [x1, z1, x2, z2] of [[a, b, c, f], [a, h, c, d], [a, f, e, h], [g, f, c, h]]) if (high > low) add([x2 - x1, high - low, z2 - z1], [(x1 + x2) / 2, (low + high) / 2, (z1 + z2) / 2], colour, on, part, see, buried)
      }
      // Concrete walls stand on the raft in one piece; only the door side stays light.
      const raft = parts?.get(partKey('footing', `${loads.columns[0]?.id}/f`))?.levels?.top ?? -loads.footDepth
      const stand = (low: number, high: number, on: number, buried = false) => { for (const [x1, z1, x2, z2] of hard) if (high > low) add([x2 - x1, high - low, z2 - z1], [(x1 + x2) / 2, (low + high) / 2, (z1 + z2) / 2], colour, on, part, 1, buried) }
      const round = (low: number, high: number, on: number) => (hard.length ? stand(low, high, on) : walls4([a, b, c, d], low, high, on, 0.55))
      for (const { level: on } of l.levels) if (on < tops.length) {
        round(tops[on - 1], tops[on] - 0.01, on)
        for (const [x1, z1, x2, z2] of doors) add([x2 - x1, 2, z2 - z1], [(x1 + x2) / 2, tops[on - 1] + 1, (z1 + z2) / 2], COLOURS.door, on, part)
      }
      stand(raft, -0.01, 1, true)
      const top = Math.min(l.levels.length, tops.length - 1)
      round(tops[top], tops[top] + l.up, top)
      add([c - a, 0.15, d - b], [(a + c) / 2, tops[top] + l.up + 0.075, (b + d) / 2], colour, top, part)
      const floor = (parts?.get(partKey('lift', l.id))?.floor ?? 200) / 1000
      walls4([e - 0.2, f - 0.2, g + 0.2, h + 0.2], -l.pit, -0.01, 1, 1, true)
      add([g - e + 0.4, floor, h - f + 0.4], [(e + g) / 2, -l.pit - floor / 2, (f + h) / 2], colour, 1, part, 1, true)
    }
    for (const t of (loads.tanks ?? []).filter((t) => fits(t, X, Y) && t.level < tops.length)) {
      const part: Pick = { kind: 'tank', id: t.id }
      const [a, b, c, d] = t.rect
      const [mx, mz, foot] = [(a + c) / 2, (b + d) / 2, tops[t.level]]
      const colour = tint(COLOURS.stair, 'tank', t.id)
      if (t.kind === 'plastic') {
        const [round, high] = t.size
        const thick = t.thick / 1000
        const under = t.tall - high - thick
        for (const near of [true, false]) { // low walls over the two beams
          if (t.flat) add([0.23, under, d - b], [near ? a : c, foot + under / 2, mz], COLOURS.wall, t.level, part)
          else add([c - a, under, 0.23], [mx, foot + under / 2, near ? b : d], COLOURS.wall, t.level, part)
        }
        add([c - a, thick, d - b], [mx, foot + under + thick / 2, mz], colour, t.level, part)
        put(new THREE.CylinderGeometry((round / 2) * 0.96, round / 2, high, 28), [mx, foot + under + thick + high / 2, mz], tint(0x2f4858, 'tank', t.id), t.level, part)
      } else add([c - a, t.tall - 0.1, d - b], [mx, foot + 0.1 + (t.tall - 0.1) / 2, mz], colour, t.level, part)
    }
    for (const s of loads.slabs) {
      for (const { level: on, room: [[i, j], [p, q]] } of s.areas) {
        if (p + 1 >= X.length || q + 1 >= Y.length || on >= tops.length) continue
        const st = [...stairs, ...lifts].find((st) => String(st.room[0]) === `${i},${j}` && st.levels.some((v) => v.level === on))
        for (const [a, b, c, d] of st ? floorLeft(st, X, Y) : [[X[i], Y[j], X[p + 1], Y[q + 1]]]) add([c - a, slab, d - b], [(a + c) / 2, tops[on] - slab / 2, (b + d) / 2], parts ? pale(tint(COLOURS.slab, 'slab', s.id)) : on === level ? COLOURS.floor : COLOURS.slab, on, { kind: 'slab', id: s.id }, on === level ? 0.95 : 0.6)
      }
    }
    const where = new Map((loads?.columns ?? []).map((c) => [c.id, [X[c.at[0]], Y[c.at[1]]] as [number, number]]))
    const moves = shake ? [bender(shake.x.picture, tops, footDepth, where), bender(shake.y.picture, tops, footDepth, where)] : null
    const bending: THREE.Mesh[] = []
    /** Its own size does not count the bending, so nothing may be left out because of it. */
    const free = (mesh: THREE.Mesh) => { mesh.frustumCulled = false; mesh.geometry.boundingSphere = new THREE.Sphere(new THREE.Vector3(), 1e4); mesh.geometry.boundingBox = null; bending.push(mesh) }
    if (moves) {
      for (const { mesh, bent } of alone) {
        const pos = mesh.geometry.getAttribute('position')
        mesh.geometry.morphAttributes.position = moves.map((move) => new THREE.Float32BufferAttribute(Array.from({ length: pos.count }, (_, n) =>
          move(bent, pos.getX(n) + mesh.position.x + W / 2, pos.getY(n) + mesh.position.y, pos.getZ(n) + mesh.position.z + D / 2)).flat(), 3))
        mesh.geometry.morphTargetsRelative = true
        mesh.updateMorphTargets()
        free(mesh)
      }
    }
    const still: THREE.Matrix4[] = [], stillBent: Bent[] = []
    for (const { material, at, items, bent } of boxes.values()) {
      if (moves) {
        const { g, owner } = bendable(at, bent, [W / 2, D / 2], moves)
        const mesh = new THREE.Mesh(g, material)
        mesh.userData = { items, owner, level: 1 }
        free(mesh)
        v.model.add(mesh)
        at.forEach((m, k) => { if (bent[k].kind === 'column' || bent[k].kind === 'beam') { still.push(m); stillBent.push(bent[k]) } })
        continue
      }
      const mesh = new THREE.InstancedMesh(new THREE.BoxGeometry(), material, at.length)
      at.forEach((m, k) => mesh.setMatrixAt(k, m))
      mesh.userData = { items, level: 1 }
      v.model.add(mesh)
    }
    v.bending = bending
    v.pushes = null
    if (shake && show !== 'ground') {
      // The frame where it stands, or as it moves in the other case, pale, to see the movement against.
      if (shake.beside) {
        const look = kept('beside', () => new THREE.MeshLambertMaterial({ color: BESIDE, transparent: true, opacity: 0.45, depthWrite: false }))
        const other = new THREE.Mesh(bendable(still, stillBent, [W / 2, D / 2], [bender(shake.beside.x, tops, footDepth), bender(shake.beside.y, tops, footDepth)]).g, look)
        free(other)
        v.model.add(other)
      } else {
        const ghost = new THREE.InstancedMesh(new THREE.BoxGeometry(), kept('ghost', () => new THREE.MeshLambertMaterial({ color: COLOURS.ghost, transparent: true, opacity: 0.16, depthWrite: false })), still.length)
        still.forEach((m, k) => ghost.setMatrixAt(k, m))
        v.model.add(ghost)
      }
      // An arrow for the push on every floor, as long as the push is large.
      const red = kept('push', () => new THREE.MeshBasicMaterial({ color: COLOURS.push, depthTest: false, transparent: true, opacity: 0.85 }))
      v.pushes = { x: [], y: [] }
      for (const d of ['x', 'y'] as const) {
        const { push, picture } = shake[d], top = Math.max(...push), half = (d === 'x' ? W : D) / 2, thin = Math.max(0.05, H / 160)
        push.forEach((f, k) => {
          if (hidden.includes(k + 1) || f <= 0) return
          const long = Math.max((f / top) * Math.max(W, D) * 0.3, 0.6)
          for (const side of [1, -1]) {
            const arrow = new THREE.Group()
            const rod = new THREE.Mesh(new THREE.CylinderGeometry(thin, thin, long, 10), red)
            rod.position.y = -long / 2 - thin * 5
            const tip = new THREE.Mesh(new THREE.ConeGeometry(thin * 3, thin * 6, 14), red)
            tip.position.y = -thin * 3
            arrow.add(rod, tip)
            rod.renderOrder = tip.renderOrder = 9 // seen through the building as well
            if (d === 'x') arrow.rotation.z = (-side * Math.PI) / 2
            else arrow.rotation.x = (side * Math.PI) / 2
            const [px, py] = picture.at[k], off = -side * (half + 0.5)
            arrow.position.set(d === 'x' ? off : px - W / 2, tops[k + 1], d === 'x' ? py - D / 2 : off)
            arrow.userData = { side }
            v.model.add(arrow)
            v.pushes![d].push(arrow)
          }
        })
      }
    }
    if (gone?.length && show !== 'ground') {
      const box = new THREE.EdgesGeometry(new THREE.BoxGeometry())
      const lines: number[] = [], p = new THREE.Vector3(), corners = box.getAttribute('position')
      for (const { from, to, wide, high } of gone) {
        const [a, b] = [new THREE.Vector3(...from), new THREE.Vector3(...to)]
        const run = b.clone().sub(a), long = run.length()
        const up = Math.abs(run.y) > 0.01
        const m = new THREE.Matrix4().makeRotationY(up ? 0 : -Math.atan2(run.z, run.x)).scale(up ? new THREE.Vector3(wide, long, high) : new THREE.Vector3(long, high, wide)).setPosition((a.x + b.x) / 2 - W / 2, (a.y + b.y) / 2, (a.z + b.z) / 2 - D / 2)
        for (let n = 0; n < corners.count; n += 1) lines.push(...p.fromBufferAttribute(corners, n).applyMatrix4(m).toArray())
      }
      box.dispose()
      const g = new THREE.BufferGeometry()
      g.setAttribute('position', new THREE.Float32BufferAttribute(lines, 3))
      v.model.add(new THREE.LineSegments(g, kept('gone', () => new THREE.LineBasicMaterial({ color: COLOURS.ghost, transparent: true, opacity: 0.55 }))))
    }
    const ground = new THREE.GridHelper(Math.ceil(Math.max(W, D) * 1.6 / 2) * 2, Math.ceil(Math.max(W, D) * 1.6 / 2) * 2, 0x888888, 0x888888)
    ground.material.dispose()
    ground.material = kept('grid', () => new THREE.LineBasicMaterial({ color: 0x888888, transparent: true, opacity: 0.25 })) as THREE.LineBasicMaterial
    v.model.add(ground)
    // The surface of the ground, see-through, so that depths can be judged.
    const earth = new THREE.Mesh(new THREE.PlaneGeometry(W + 4, D + 4), kept('earth', () => new THREE.MeshBasicMaterial({ color: COLOURS.earth, transparent: true, opacity: 0.16, side: THREE.DoubleSide, depthWrite: false })))
    earth.rotation.x = -Math.PI / 2
    v.model.add(earth)
    // Stand back only when the building changes size, so a chosen view stays.
    const size = `${W.toFixed(1)},${D.toFixed(1)},${H.toFixed(1)}`
    if (v.size !== size) {
      const first = !v.size
      const reach = Math.hypot(W, D, H + 1.5)
      const way = first ? new THREE.Vector3(0.75, 0.5, 1) : v.camera.position.clone().sub(v.controls.target)
      v.controls.target.set(0, H / 2 - 0.4, 0)
      v.camera.position.copy(v.controls.target).add(way.normalize().multiplyScalar(reach * 1.75))
      v.controls.update()
      v.size = size
    }
    v.draw()
  }, [grid, heights, footDepth, level, hidden, parts, loads, picked, walls, show, lit, shake, heat, gone])

  // Move the building. Nothing is built anew: only how far the picture goes changes.
  useEffect(() => {
    const v = view.current, m = shake?.motion
    if (!v || !m) return
    let next = 0, last = 0
    const pose = () => {
      for (const mesh of v.bending) {
        mesh.morphTargetInfluences![0] = m.dir === 'x' ? m.at * m.larger : 0
        mesh.morphTargetInfluences![1] = m.dir === 'y' ? m.at * m.larger : 0
      }
      for (const d of ['x', 'y'] as const) for (const arrow of v.pushes?.[d] ?? []) {
        arrow.visible = m.dir === d && m.at * arrow.userData.side > 0.04
        arrow.scale.setScalar(Math.max(Math.abs(m.at), 0.05))
      }
      v.draw()
    }
    const go = (now: number) => {
      next = 0
      m.step(Math.min(last ? (now - last) / 1000 : 0, 0.1))
      last = now
      pose()
      if (m.playing) next = requestAnimationFrame(go)
    }
    const wake = () => { if (!next) { last = 0; next = requestAnimationFrame(go) } }
    m.onWake(wake)
    wake()
    return () => { cancelAnimationFrame(next); m.onWake(null) }
  }, [grid, heights, footDepth, level, hidden, parts, loads, picked, walls, show, lit, shake, heat, gone])

  return <div ref={box} className="scene" role="img" aria-label="The building in 3D" />
}
