import assert from 'node:assert/strict'
import { test } from 'node:test'
import { cutCorner, gridOf, gridText, setFloors, slantsOf, squareCorner, storeys } from '../src/grid.ts'

const form = { xs: '3,4,4', ys: '3,4', floors: '3', storeyHeight: '3', off: '', open: '', splits: '', partitions: '', balconies: '', bumps: '', slants: '', sizes: '', heights: '', goneColumns: '', goneBeams: '', stairs: '', lifts: '', tanks: '', tieSet: '' }
const room = { i: 0, j: 0, p: 0, q: 0 }

test('a corner room is cut on every floor, named like the engine names it, and squared again', () => {
  const g = gridOf(form)
  const cut = cutCorner(g, room)
  assert.equal(storeys(cut, 0, 0), 0)
  assert.deepEqual(Object.keys(cut.slants), ['tl,0,0,0,0,1', 'tl,0,0,0,0,2', 'tl,0,0,0,0,3'])
  assert.equal(slantsOf(cut)[0].beam, 'A2-B1/d')
  assert.equal(slantsOf(cut)[0].slab, 'A1-B2/v')
  const back = squareCorner(cut, 'A2-B1/d')
  assert.deepEqual([Object.keys(back.slants).length, storeys(back, 0, 0)], [0, 3])
})
test('it is kept in the saved text, and goes with its floor', () => {
  const cut = cutCorner(gridOf(form), room)
  const again = gridOf({ ...form, ...gridText(cut) })
  assert.deepEqual(again.slants, cut.slants)
  assert.equal(Object.keys(setFloors(again, 2).slants).length, 2)
})
test('a room that is no corner, or too sharp, is not cut', () => {
  assert.equal(cutCorner(gridOf(form), { i: 1, j: 0, p: 1, q: 0 }), null)
  assert.equal(cutCorner(gridOf({ ...form, xs: '1.2,4,4', ys: '5,4' }), room), null)
})
