// Closing small gaps while walls are drawn.
import assert from 'node:assert/strict'
import { after, before, test } from 'node:test'
import { fileURLToPath } from 'node:url'
import { createServer } from 'vite'

let vite, w
before(async () => {
  vite = await createServer({ configFile: false, root: fileURLToPath(new URL('..', import.meta.url)), server: { middlewareMode: true, watch: null }, logLevel: 'error', appType: 'custom' })
  w = await vite.ssrLoadModule('/src/walls.ts')
})
after(() => vite?.close())
const add = (old, fresh) => { const r = w.addJoined(old, fresh); return [w.textOf(r.walls), r.closed] }

test('an end short of a wall grows to it', () => assert.deepEqual(add([[5, 0, 5, 8]], [[1, 4, 4.5, 4]]), ['5,0,5,8;1,4,5,4', 1]))
test('two walls short of their corner both grow to it', () => assert.deepEqual(add([[1, 1, 4, 1]], [[4.5, 1.5, 4.5, 6]]), ['1,1,4.5,1;4.5,1,4.5,6', 1]))
test('walls in one line become one', () => assert.deepEqual(add([[1, 1, 4, 1]], [[4.4, 1, 8, 1]]), ['1,1,8,1', 1]))
test('an old wall grows to a new one across its end', () => assert.deepEqual(add([[1, 4, 4.5, 4]], [[5, 0, 5, 8]]), ['1,4,5,4;5,0,5,8', 1]))
test('a door-wide opening stays open', () => assert.deepEqual(add([[1, 1, 4, 1]], [[4.8, 1, 8, 1]]), ['1,1,4,1;4.8,1,8,1', 0]))
test('walls that meet already are left alone', () => assert.deepEqual(add([[5, 0, 5, 8]], [[1, 4, 5, 4]]), ['5,0,5,8;1,4,5,4', 0]))

test('the length of a slanted wall is along it', () => assert.equal(w.lengthOf([1, 1, 4, 5]), 5))
test('a slanted wall follows the wall its end stands on', () => assert.equal(w.textOf(w.moveWalls([[0, 0, 0, 4], [0, 4, 3, 6]], [0], -1, 0)), '-1,0,-1,4;-1,4,3,6'))
test('making a wall longer takes the slanted wall at its end along', () => assert.equal(w.textOf(w.resizeWall([[0, 0, 4, 0], [4, 0, 6, 2]], 0, 5)), '0,0,5,0;5,0,6,2'))
test('a slanted wall keeps its slope when its length is typed', () => assert.equal(w.textOf(w.resizeWall([[0, 0, 3, 4]], 0, 10)), '0,0,6,8'))
test('a wall is trimmed where a slanted one crosses it', () => assert.equal(w.textOf(w.trimWall([[0, 2, 6, 2], [2, 0, 4, 4]], 0, 5, 2).walls), '0,2,3,2;2,0,4,4'))
test('a slanted wall is found by tapping beside it, and not in the corner of its box', () => {
  assert.equal(w.nearest([[0, 0, 4, 4]], 2.1, 2, 0.3), 0)
  assert.equal(w.nearest([[0, 0, 4, 4]], 3.5, 0.5, 0.3), null)
})
