// Another column layout in the 3D view: what is new, what changes size and what is taken away, by place and not by name.
import assert from 'node:assert/strict'
import { after, before, test } from 'node:test'
import { fileURLToPath } from 'node:url'
import { createServer } from 'vite'

let vite, preview, grids
before(async () => {
  vite = await createServer({ configFile: false, root: fileURLToPath(new URL('..', import.meta.url)), server: { middlewareMode: true, watch: null }, logLevel: 'error', appType: 'custom' })
  preview = await vite.ssrLoadModule('/src/preview.ts')
  grids = await vite.ssrLoadModule('/src/grid.ts')
})
after(() => vite?.close())

/** One storey: columns on every line, a beam along the top wall in each span. */
function row(xs, beam = [230, 450], parts = []) {
  const name = (i) => grids.nodeName(i, 0)
  const columns = [0, ...xs].map((_, i) => ({ id: name(i), at: [i, 0], b: 300, D: 300, storeys: [{ level: 1 }] }))
  const beams = xs.map((_, i) => ({ id: `${name(i)}-${name(i + 1)}`, from: [i, 0], to: [i + 1, 0], b: beam[0], D: beam[1], levels: [{ level: 1 }] }))
  return { grid: { xs, ys: [4] }, heights: [3], design: { loads: { columns, beams }, parts } }
}

test('the same layout changes nothing', () => {
  const d = preview.differences(row([4, 4]), row([4, 4]))
  assert.deepEqual([d.gone.length, d.added, d.taken], [0, { columns: 0, beams: 0 }, { columns: 0, beams: 0 }])
  assert.equal(d.of({ kind: 'beam', id: 'A1-B1' }, 1), 'same')
})

test('a column taken out leaves an outline, and the longer beam in its line is a change of size, not a new beam', () => {
  const d = preview.differences(row([4, 4]), row([8], [230, 700]))
  assert.deepEqual(d.taken, { columns: 1, beams: 0 })
  assert.deepEqual(d.added, { columns: 0, beams: 0 })
  assert.deepEqual([d.gone[0].from, d.gone[0].to], [[4, 0, 0], [4, 3, 0]])
  assert.equal(d.of({ kind: 'beam', id: 'A1-B1' }, 1), 'size')
})

test('a column in a new place is new although it has the name of an old one', () => {
  const d = preview.differences(row([4, 4]), row([3, 5]))
  assert.equal(d.of({ kind: 'column', id: 'B1' }, 1), 'new')
  assert.equal(d.of({ kind: 'column', id: 'A1' }, 1), 'same')
  assert.deepEqual([d.taken.columns, d.added.columns], [1, 1])
})

test('only what fails is red', () => {
  const then = row([3, 5], undefined, [{ kind: 'column', id: 'B1', state: 'fail' }, { kind: 'footing', id: 'A1/f', state: 'fail' }])
  const colour = preview.tinted(preview.differences(row([4, 4]), then), then.design)
  assert.equal(colour({ kind: 'column', id: 'B1' }, 1, false), preview.TINTS.fail)
  assert.equal(colour({ kind: 'column', id: 'A1' }, 1, true), preview.TINTS.fail)
  assert.equal(colour({ kind: 'column', id: 'A1' }, 1, false), preview.TINTS.same)
  assert.equal(colour({ kind: 'column', id: 'C1' }, 1, true), preview.TINTS.foot)
})
