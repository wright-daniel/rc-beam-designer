// Lines and rooms that catch what is drawn already.
import assert from 'node:assert/strict'
import { after, before, test } from 'node:test'
import { fileURLToPath } from 'node:url'
import { createServer } from 'vite'

let vite, s
before(async () => {
  vite = await createServer({ configFile: false, root: fileURLToPath(new URL('..', import.meta.url)), server: { middlewareMode: true, watch: null }, logLevel: 'error', appType: 'custom' })
  s = await vite.ssrLoadModule('/src/snap.ts')
})
after(() => vite?.close())
const box = [[1, 1, 5, 1], [5, 1, 5, 5], [1, 5, 5, 5], [1, 1, 1, 5]]

test('a point near a corner is on the corner, before any wall', () => assert.deepEqual(s.catchPoint([5.3, 4.7], box, 0.5, 0.5), { at: [5, 5], by: 'corner' }))
test('where two walls cross is a corner too', () => assert.deepEqual(s.catchPoint([3.1, 2.9], [[0, 3, 6, 3], [3, 0, 3, 6]], 0.5, 0.4), { at: [3, 3], by: 'corner' }))
test('beside a wall a point is on the wall', () => assert.deepEqual(s.catchPoint([5.4, 3.1], box, 0.5, 0.5), { at: [5, 3], by: 'wall' }))
test('further off it lines up with a wall end', () => assert.deepEqual(s.catchPoint([8.1, 5.2], [[1, 5.2, 4.3, 5.2]], 0.5, 0.4), { at: [8, 5.2], by: 'line' }))
test('elsewhere it goes to the squares', () => assert.deepEqual(s.catchPoint([8.1, 8.2], box, 0.5, 0.5), { at: [8, 8], by: 'squares' }))
test('a finger reaches further than a mouse, and less when zoomed in', () => {
  assert.ok(s.reachOf(0.02, 0.1, true) > s.reachOf(0.02, 0.1, false))
  assert.ok(s.reachOf(0.004, 0.1, true) < 0.12)
  assert.ok(s.reachOf(0.05, 0.5, true) <= 0.6)
})
test('a smaller room shares the wall of the bigger one beside it', () => assert.deepEqual(s.attachRoom(box, [5.5, 2, 8, 4.5]), { room: [5, 2, 8, 4.5], sides: 1 }))
test('it attaches whichever way it was drawn, and when it overlaps a little', () => assert.deepEqual(s.attachRoom(box, [8, 4.5, 4.6, 2]), { room: [8, 4.5, 5, 2], sides: 1 }))
test('a room between two others attaches to both', () => assert.deepEqual(s.attachRoom([...box, [9, 0, 9, 9]], [5.4, 2, 8.6, 4]).room, [5, 2, 9, 4]))
test('a room across a passage stays where it is', () => assert.deepEqual(s.attachRoom(box, [6, 2, 8, 4]), { room: [6, 2, 8, 4], sides: 0 }))
test('a room past the end of a wall is not beside it', () => assert.equal(s.attachRoom(box, [5.5, 6, 8, 9]).sides, 0))

test('a point near a slanted wall is on it', () => assert.deepEqual(s.catchPoint([2.1, 1.9], [[0, 0, 4, 4]], 0.5, 0.5), { at: [2, 2], by: 'wall' }))
