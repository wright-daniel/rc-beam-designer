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
