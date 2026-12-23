import { useEffect, useRef } from 'react'
import * as THREE from 'three'
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js'
import type { BuildingLoads } from './api'
import { beside, isRoom, storeys } from './grid'
import type { Grid, Pick } from './grid'

const COLOURS = { column: 0x8a94a3, beam: 0xaab3c0, extra: 0xc9a13b, balcony: 0xb9a7e0, slab: 0xd7dce3, floor: 0x9cc3ff, footing: 0x9a7b55, wall: 0xd9a27c, light: 0x4f8f6a, heavy: 0xc0392b, picked: 0x2f7bff }

interface View { scene: THREE.Scene; camera: THREE.PerspectiveCamera; controls: OrbitControls; draw: () => void; model: THREE.Group; size: string }

function clear(group: THREE.Group) {
  group.traverse((o) => {
    if (o instanceof THREE.Mesh || o instanceof THREE.LineSegments) {
      o.geometry.dispose()
      ;(o.material as THREE.Material).dispose()
    }
  })
  group.clear()
}

/** The building in 3D: drag to turn, pinch or scroll to zoom, tap a part to see its loads. */
export default function Scene({ grid, storeyHeight, footDepth, level, below, loads, picked, onPick, walls }: {
  grid: Grid; storeyHeight: number; footDepth: number; level: number; below: boolean; loads: BuildingLoads; picked: Pick | null; onPick: (p: Pick | null, level: number) => void; walls: boolean
}) {
  const box = useRef<HTMLDivElement>(null)
  const view = useRef<View | null>(null)
  const pick = useRef(onPick)
  useEffect(() => { pick.current = onPick }, [onPick])

  useEffect(() => {
    const host = box.current!
    const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true })
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2))
    host.appendChild(renderer.domElement)
    const scene = new THREE.Scene()
    const camera = new THREE.PerspectiveCamera(38, 1, 0.1, 1000)
    scene.add(new THREE.HemisphereLight(0xffffff, 0x8d8d8d, 2.2))
    const sun = new THREE.DirectionalLight(0xffffff, 1.8)
    sun.position.set(-8, 16, 12)
    scene.add(sun)
    const model = new THREE.Group()
    scene.add(model)
    const controls = new OrbitControls(camera, renderer.domElement)
    renderer.domElement.style.touchAction = 'pan-y' // a finger moving up or down still scrolls the page
    controls.maxPolarAngle = Math.PI * 0.56
    const draw = () => renderer.render(scene, camera)
    controls.addEventListener('change', draw)
    view.current = { scene, camera, controls, draw, model, size: '' }

    const fit = new ResizeObserver(() => {
      const { clientWidth: w, clientHeight: h } = host
      if (!w || !h) return // on a hidden page
      renderer.setSize(w, h)
      camera.aspect = w / h
      camera.updateProjectionMatrix()
      draw()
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
      if (hit) pick.current(hit.object.userData.part ?? null, hit.object.userData.level)
    }
    renderer.domElement.addEventListener('pointerdown', down)
    renderer.domElement.addEventListener('pointerup', up)
    return () => {
      fit.disconnect()
      controls.dispose()
      clear(model)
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
    const W = X[X.length - 1], D = Y[Y.length - 1], H = grid.floors * storeyHeight
    const slab = loads.slab / 1000
    const add = (size: [number, number, number], at: [number, number, number], colour: number, on: number, part?: Pick, see = 1) => {
      if (below && on > level) return
      const chosen = part && picked?.kind === part.kind && picked.id === part.id
      const material = new THREE.MeshLambertMaterial({ color: chosen ? COLOURS.picked : colour, transparent: see < 1 && !chosen, opacity: chosen ? 1 : see, depthWrite: see === 1 || !!chosen })
      const mesh = new THREE.Mesh(new THREE.BoxGeometry(...size), material)
      mesh.position.set(at[0] - W / 2, at[1], at[2] - D / 2)
      mesh.userData = { part, level: on }
      v.model.add(mesh)
    }
    // The outcome of the engine is for the last grid it saw; skip parts that a newer grid no longer has.
    const has = (s: [number, number]) => s[0] < X.length && s[1] < Y.length
    const most = Math.max(...loads.columns.map((c) => c.footing.dead + c.footing.live))
    for (const c of loads.columns.filter((c) => has(c.at))) {
      const [px, pz] = [X[c.at[0]], Y[c.at[1]]]
      const s = c.size / 1000
      const part: Pick = { kind: 'column', id: c.id }
      for (const st of c.storeys) {
        const heat = new THREE.Color(COLOURS.light).lerp(new THREE.Color(COLOURS.heavy), (st.dead + st.live) / most).getHex()
        add([s, storeyHeight, s], [px, (st.level - 0.5) * storeyHeight, pz], heat, st.level, part)
      }
      add([s, footDepth, s], [px, -footDepth / 2, pz], COLOURS.column, 1, part)
      add([c.footing.side / 1000, 0.4, c.footing.side / 1000], [px, 0.2 - footDepth, pz], COLOURS.footing, 1, part)
    }
    for (const b of loads.beams) { // extra beams inside rooms, each under the wall it carries or caps
      if (!('bay' in b) || b.bay[0] >= grid.xs.length || b.bay[1] >= grid.ys.length) continue
      const [i, j] = b.bay
      for (const { level: on, dir, share } of b.cuts) {
        const across = dir === 'x'
        const L = across ? grid.xs[i] : grid.ys[j]
        const mid = across ? [X[i] + L / 2, Y[j] + grid.ys[j] * share] : [X[i] + grid.xs[i] * share, Y[j] + L / 2]
        const [bD, bB, h] = [b.D / 1000, b.b / 1000, storeyHeight - b.D / 1000]
        add(across ? [L, bD, bB] : [bB, bD, L], [mid[0], on * storeyHeight - bD / 2 - 0.005, mid[1]], b.small ? COLOURS.heavy : COLOURS.extra, on, { kind: 'beam', id: b.id })
        if (walls && isRoom(grid, i, j, on)) add(across ? [L, h, 0.08] : [0.08, h, L], [mid[0], (on - 1) * storeyHeight + h / 2, mid[1]], COLOURS.wall, on, undefined, 0.35)
      }
    }
    for (const c of loads.balconies.filter((c) => has(c.from) && has(c.to))) {
      const x = c.from[1] === c.to[1]
      const [i, j] = c.from
      const [[a, d]] = beside(x ? 'x' : 'y', i, j)
      const side = storeys(grid, a, d) >= c.storey - 1 ? 1 : -1
      const L = x ? X[c.to[0]] - X[i] : Y[c.to[1]] - Y[j]
      const top = (c.storey - 1) * storeyHeight
      const at = (out: number): [number, number] => (x ? [X[i] + L / 2, Y[j] + side * out] : [X[i] + side * out, Y[j] + L / 2])
      const part: Pick = { kind: 'balcony', id: c.id }
      const [m, e] = [at(c.out / 2), at(c.out - 0.03)]
      add(x ? [L, c.D / 1000, c.out] : [c.out, c.D / 1000, L], [m[0], top - c.D / 2000, m[1]], COLOURS.balcony, c.storey, part)
      add(x ? [L, 1, 0.05] : [0.05, 1, L], [e[0], top + 0.5, e[1]], COLOURS.wall, c.storey, part, 0.45)
    }
    for (const b of loads.beams) {
      if (!('from' in b) || !has(b.from) || !has(b.to)) continue
      const x = b.from[1] === b.to[1]
      const L = x ? X[b.to[0]] - X[b.from[0]] : Y[b.to[1]] - Y[b.from[1]]
      const mid: [number, number] = [(X[b.from[0]] + X[b.to[0]]) / 2, (Y[b.from[1]] + Y[b.to[1]]) / 2]
      const bD = b.D / 1000, bB = b.b / 1000
      const [i, j] = b.from
      const sides = beside(x ? 'x' : 'y', i, j)
      for (const { level: on } of b.levels) {
        const top = on * storeyHeight
        add(x ? [L, bD, bB] : [bB, bD, L], [mid[0], top - bD / 2 - 0.005, mid[1]], b.small ? COLOURS.heavy : COLOURS.beam, on, { kind: 'beam', id: b.id })
        if (walls && sides.filter(([a, c]) => isRoom(grid, a, c, on)).length === 1) { // a room on one side only: an outer wall
          const h = storeyHeight - bD
          add(x ? [L, h, 0.1] : [0.1, h, L], [mid[0], top - storeyHeight + h / 2, mid[1]], COLOURS.wall, on, undefined, 0.35)
        }
      }
    }
    for (const s of loads.slabs.filter((s) => s.bay[0] < grid.xs.length && s.bay[1] < grid.ys.length)) {
      const [i, j] = s.bay
      for (let on = 1; on <= s.storeys; on++) {
        add([grid.xs[i], slab, grid.ys[j]], [X[i] + grid.xs[i] / 2, on * storeyHeight - slab / 2, Y[j] + grid.ys[j] / 2], on === level ? COLOURS.floor : COLOURS.slab, on, { kind: 'slab', id: s.id }, 0.75)
      }
    }
    const ground = new THREE.GridHelper(Math.ceil(Math.max(W, D) * 1.6 / 2) * 2, Math.ceil(Math.max(W, D) * 1.6 / 2) * 2, 0x888888, 0x888888)
    ;(ground.material as THREE.Material).transparent = true
    ;(ground.material as THREE.Material).opacity = 0.25
    v.model.add(ground)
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
  }, [grid, storeyHeight, footDepth, level, below, loads, picked, walls])

  return <div ref={box} className="scene" role="img" aria-label="The building in 3D" />
}
