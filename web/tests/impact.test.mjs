import assert from 'node:assert/strict'
import { test } from 'node:test'
import { FLOW, bandOf, css, flowColour, pushDown, ranked, standOn, titleOf, usedOn } from '../src/impact.ts'

const part = (id, kind, quake, adds, levels) => ({ id, kind, quake, adds, levels, steady: quake - adds, state: 'ok' })
const parts = [part('A2', 'column', 0.6, 0.5, { 1: 0.6, 2: 0.2 }), part('A10', 'column', 0.9, 0.1, { 1: 0.9 }), part('A1-A2', 'beam', 0.7, 0.3, { 1: 0.5, 2: 0.7 }), part('A2/f', 'footing', 0.95, 0.05), part('S1w', 'core', 0.4, 0.4)]

test('the limit of the code is where the colour turns red', () => {
  assert.deepEqual([0, 0.49, 0.5, 0.75, 1, 1.01].map((u) => bandOf(u)), ['low', 'low', 'some', 'high', 'high', 'over'])
  assert.equal(bandOf(undefined), 'none')
  assert.equal(bandOf(0.2, true), 'over')
})
test('the list runs by use, or by what the earthquake adds', () => {
  assert.deepEqual(ranked(parts, 'most', 'all').map((x) => x.id), ['A2/f', 'A10', 'A1-A2', 'A2', 'S1w'])
  assert.deepEqual(ranked(parts, 'adds', 'column').map((x) => x.id), ['A2', 'A10'])
})
test('one floor lists only what stands on it, by its use there', () => {
  assert.deepEqual(ranked(parts, 'most', 'all', 2).map((x) => [x.id, usedOn(x, 2)]), [['A1-A2', 0.7], ['S1w', 0.4], ['A2', 0.2]])
})
test('a foundation is named after what it is, and belongs to every column on it', () => {
  const foot = (id, form, columns) => ({ ...part(id, 'footing', 0.9, 0.4), form, columns })
  assert.equal(titleOf(foot('A1-B1/f', 'shared', ['A1', 'B1'])), 'Shared footing A1-B1')
  assert.equal(titleOf(foot('A1-C3/f', 'raft', ['A1', 'C3'])), 'Raft')
  assert.equal(titleOf(foot('A1/f', 'piles', ['A1'])), 'Piles under A1')
  assert.equal(titleOf(parts[0]), 'Column A2')
  assert.deepEqual(standOn(foot('A1-B1/f', 'shared', ['A1', 'B1'])), ['A1', 'B1'])
  assert.deepEqual(standOn(part('A2/f', 'footing', 0.9, 0.1)), ['A2'])
})
test('the push adds up from the roof down', () => {
  assert.deepEqual(pushDown([10, 20, 30]), [{ level: 3, push: 30, through: 30 }, { level: 2, push: 20, through: 50 }, { level: 1, push: 10, through: 60 }])
})
test('the blue goes from pale to deep', () => {
  assert.equal(flowColour(0), FLOW.pale)
  assert.equal(flowColour(1.2), FLOW.deep)
  assert.equal(css(0x00ff), '#0000ff')
})
