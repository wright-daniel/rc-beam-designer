import assert from 'node:assert/strict'
import { test } from 'node:test'
import { gridOf, gridText } from '../src/grid.ts'
import { FAR, dropAt, keptAt, nudge, spotOf, turns } from '../src/placing.ts'

const grid = (more = {}) => gridOf({ xs: '6,4,4', ys: '5,4', floors: '3', lifts: '0,0,top,0,6', ...more })
const lift = { id: 'A1-B2/e', bay: [0, 0], room: [[0, 0], [0, 0]], end: 'top', side: 0, start: 0, zone: 2.13, run: 1.93, whole: false, count: 1, need: [2.13, 1.93], people: 6, kg: 408, car: [1.1, 1.0], well: [1.9, 1.7], levels: [{ level: 1 }] }

test('a place is against a wall, or leaves 0.8 m on both sides, as in the engine', () => {
  assert.deepEqual([0.3, 0.6, 1.7, 3.5].map((v) => Number(spotOf(v, 2.13, 6).toFixed(2))), [0, 0.8, 1.7, 3.87])
  assert.equal(spotOf(1, 3, 4), 1) // 1 m is left: only the two walls
  assert.equal(nudge(0, 1, 2.13, 6), 0.8)
  assert.equal(nudge(0, -1, 2.13, 6), 0)
})

test('against the far wall it stays there when the room changes', () => {
  assert.equal(keptAt(3.87, 2.13, 6), FAR)
  assert.equal(keptAt(0, 2.13, 6), 0)
})

test('old lifts and stairs are written as before, new places come back the same', () => {
  for (const f of [{ lifts: '0,0,top,0,6' }, { lifts: '0,0,top,0,6,concrete' }, { lifts: '0,0,top,1,6,brick,3' }, { lifts: '0,0,left,0,0,concrete,1,1.2' }, { lifts: '0,0,left,0,0,brick,1,0' }, { stairs: '0,0,1,dog,top,1,0,0' }, { stairs: '0,0,1,dog,top,1,0,0,99' }]) {
    const back = gridText(grid(f))
    for (const [k, v] of Object.entries(f)) assert.equal(back[k], v)
  }
})

test('dragging: along the wall, to the other wall, to another room and onto another lift', () => {
  const g = grid({ lifts: '0,0,top,0,6;2,0,top,0,6', stairs: '1,0,1,dog,top,0,0,0;1,0,2,dog,top,0,0,0' })
  assert.deepEqual([dropAt(g, lift, 1, 3.6, 0.9)].map((d) => [d.end, d.start]), [['top', 2.55]])
  assert.equal(dropAt(g, lift, 1, 3.1, 0.9).start, (6 - 2.13) / 2) // pulled to the middle
  assert.equal(dropAt(g, lift, 1, 3.6, 4.2).end, 'bottom')
  assert.match(dropAt(g, lift, 1, 8, 1), /stair in that room/)
  assert.equal(dropAt(g, lift, 1, 12, 1).joins, true)
  assert.deepEqual(dropAt(g, lift, 1, 1, 8).room, { i: 0, j: 1, p: 0, q: 1 })
  assert.equal(typeof dropAt(g, lift, 1, -3, 1), 'string')
})

test('turning goes round the room and stays as near as it can', () => {
  const to = turns(grid(), lift)
  assert.deepEqual(to.map((t) => t.end), ['right', 'bottom', 'left'])
  assert.ok(to.every((t) => t.at === 0))
})
