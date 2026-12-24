// Soil layers from a file are copied as they stand. What cannot be read stays empty and is named.
import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import { after, before, test } from 'node:test'
import { fileURLToPath } from 'node:url'
import { createServer } from 'vite'

let vite, file, layers
before(async () => {
  vite = await createServer({ configFile: false, root: fileURLToPath(new URL('..', import.meta.url)), server: { middlewareMode: true, watch: null }, logLevel: 'silent', appType: 'custom' })
  file = await vite.ssrLoadModule('/src/boreFile.ts')
  layers = await vite.ssrLoadModule('/src/layers.ts')
})
after(() => vite?.close())

const read = (csv) => file.readBores([{ name: 'Sheet1', rows: file.csvRows(csv) }])
const cells = (r) => layers.layersOf(r.bore.layers).map((l) => [l.bottom, l.kind, l.n, l.cu, l.phi, l.unit, l.mv])

test('a plain table with from and to, its water and its name', () => {
  const got = read(`Soil investigation report,,,,,\nBorehole No: BH-02,,Ground water table at 2.0 m,,,\nLayer,From (m),To (m),Soil type,SPT N,γ (kN/m3),φ\n1,0,7,Loose sand,7,17.1,28°\n2,7,14,Medium dense sand,15,18.5,31\n3,14,22,Coarse silty sand,>36,19.2,34\n`)
  assert.equal(got.length, 1)
  assert.equal(got[0].bore.name, 'BH-02')
  assert.equal(got[0].bore.water, '2')
  assert.deepEqual(cells(got[0]).slice(0, 2), [['7', 'looseSand', '7', '', '28', '17.1', ''], ['14', 'sand', '15', '', '31', '18.5', '']])
  assert.equal(layers.layersOf(got[0].bore.layers)[2].kind, 'sand') // "silty" only describes it
  assert.ok(got[0].notes.some((t) => t.includes('">36"')))
})

test('sample rows give the smallest N and no made-up depth', () => {
  const [got] = read('Depth (m),Description of strata,N value,Cohesion (kg/cm2)\n1.5,Soft silty clay,4,0.2\n3.0,,3,0.3\n4.5,,5,\n6.0,Stiff clay,R,1\n7.5,,5/8/12,')
  assert.deepEqual(cells(got), [['', 'softClay', '3', '19.614', '', '', ''], ['', 'stiffClay', '', '98.07', '', '', '']])
  assert.ok(got.notes.some((t) => t.includes('1.5, 3, 4.5 m') && t.includes('does not say where it ends')))
  assert.ok(got.notes.some((t) => t.includes('refused')) && got.notes.some((t) => t.includes('5/8/12')))
  assert.ok(layers.reviewLayers(layers.layersOf(got.bore.layers)).problems.length >= 2) // cannot be used before the user fills them
})

test('unclear soil is left for the user, and blocks the use', () => {
  for (const t of ['Sand and clay', 'Weathered rock', 'Murrum', '']) assert.equal(file.kindOf(t), '')
  for (const [t, k] of [['Clayey silt', 'silt'], ['CH', 'clay'], ['Filled up soil with brick bats', 'fill'], ['Black cotton soil', 'blackCotton'], ['Dense sand with gravel', 'sand'], ['Hard granite', 'rock'], ['Medium stiff clay', 'clay']]) assert.equal(file.kindOf(t), k, t)
  assert.match(layers.reviewLayers(layers.layersOf('3,,5,,,')).problems[0], /choose the kind of soil/)
})

test('boreholes by column, thickness, gaps, units and quoted cells', () => {
  const got = read('BH No;Thickness (m);Soil description;Bulk density (g/cc);N value\nBH-1;2.5;"Clay; grey";1.8;6\nBH-1;3;Sand;1.9;12\nBH-2;4;Gravel;2;40\n')
  assert.deepEqual(got.map((r) => r.bore.name), ['BH-1', 'BH-2'])
  assert.deepEqual(cells(got[0]), [['2.5', 'clay', '6', '', '', '17.658', ''], ['5.5', 'sand', '12', '', '', '18.639', '']])
  const [gap] = read('From,To,Soil\n0,2,Clay\n3,5,Sand\n')
  assert.ok(gap.notes.some((t) => t.includes('starts at 3 m')))
})

test('two rows of titles, and columns that must not pass for others', () => {
  const [got] = read('Depth (m),,Soil,SPT,Corrected,Moisture content\nFrom,To,Description,N value,N,%\n0,3,Clay,9,14,22\n')
  assert.deepEqual(cells(got), [['3', 'clay', '9', '', '', '', '']])
})

test('text of a PDF falls under the right title', () => {
  const at = (str, x, y, width) => ({ str, x, y, width, height: 9 })
  const rows = file.pageRows([at('Log of BH-3', 40, 800, 60), at('Depth', 40, 760, 25), at('(m)', 40, 749, 14), at('Description', 120, 760, 50), at('SPT N', 300, 760, 28), at('0 - 3.5', 38, 720, 30), at('Brown silty', 120, 720, 50), at('clay', 172, 720, 18),
    at('6', 311, 720, 5), at('with roots', 120, 708, 45), at('3.5 - 9', 38, 680, 30), at('Dense sand', 120, 680, 50), at('31', 309, 680, 10),
    at('Hard grey', 120, 650, 45), at('9 - 12', 38, 644, 30), at('clay', 120, 638, 20), at('Note: levels are from the road', 40, 600, 150)])
  const [got] = file.readBores([{ name: '', rows }])
  assert.equal(got.bore.name, 'BH-3')
  assert.deepEqual(cells(got).map((r) => r.slice(0, 3)), [['3.5', 'clay', '6'], ['9', 'sand', '31'], ['12', 'stiffClay', '']])
  assert.deepEqual([got.said[0], got.said[2]], ['Brown silty clay with roots', 'Hard grey clay']) // words above and below the numbers
})

test('titles of a page that wrap over many lines keep their units', () => {
  const at = (str, x, y, width = 40) => ({ str, x, y, width, height: 10 })
  const rows = file.pageRows([at('Bulk', 200, 712), at('Depth (m)', 40, 706), at('Description', 100, 706), at('density', 200, 700), at('(g/cc)', 200, 688), at('Grey', 100, 662), at('0 - 4', 40, 656), at('1.8', 210, 656, 15), at('clay', 100, 650)])
  assert.deepEqual(cells(file.readBores([{ name: '', rows }])[0]), [['4', 'clay', '', '', '', '17.658', '']])
})

test('an Excel file, packed as Excel packs it', async () => {
  const code = `import sys, io, openpyxl
w = openpyxl.Workbook(); s = w.active; s.title = "BH 7"
for r in [["From (m)", "To (m)", "Soil & rock", "SPT N"], [0, 2.4, "Soft clay", 3], [2.4, 6.1, "Sand", 18]]: s.append(r)
w.create_sheet("Empty"); b = io.BytesIO(); w.save(b); sys.stdout.buffer.write(b.getvalue())`
  const bytes = new Uint8Array(execFileSync('python3', ['-c', code]))
  const [got, none] = file.readBores(await file.xlsxPages(bytes))
  assert.equal(got.bore.name, 'BH-7')
  assert.deepEqual(cells(got).map((r) => r.slice(0, 3)), [['2.4', 'softClay', '3'], ['6.1', 'sand', '18']])
  assert.equal(none, undefined)
  await assert.rejects(file.readFile(new File(['hello'], 'x.xlsx')), /not an Excel file/)
  await assert.rejects(file.readFile(new File(['a,b\n1,2'], 'x.csv')), /No table of layers/)
})
