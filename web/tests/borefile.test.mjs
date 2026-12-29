// Soil layers from a file are copied as they stand. What cannot be read stays empty and is named.
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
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

test('sample rows give the smallest N, and say that the ends of the layers are taken from the samples', () => {
  const [got] = read('Depth (m),Description of strata,N value,Cohesion (kg/cm2)\n1.5,Soft silty clay,4,0.2\n3.0,,3,0.3\n4.5,,5,\n6.0,Stiff clay,R,1\n7.5,,5/8/12,')
  assert.deepEqual(cells(got), [['6', 'softClay', '3', '19.614', '', '', ''], ['7.5', 'stiffClay', '', '98.07', '', '', '']])
  assert.ok(got.notes.some((t) => t.includes('depths of samples')))
  assert.ok(got.notes.some((t) => t.includes('refused')) && got.notes.some((t) => t.includes('5/8/12')))
  assert.ok(layers.reviewLayers(layers.layersOf(got.bore.layers)).problems.length === 0) // cannot be used before the user fills them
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
  const bytes = new Uint8Array(readFileSync(new URL('files/borehole.xlsx', import.meta.url))) // made with openpyxl
  const [got, none] = file.readBores(await file.xlsxPages(bytes))
  assert.equal(got.bore.name, 'BH-7')
  assert.deepEqual(cells(got).map((r) => r.slice(0, 3)), [['2.4', 'softClay', '3'], ['6.1', 'sand', '18']])
  assert.equal(none, undefined)
  await assert.rejects(file.readFile(new File(['hello'], 'x.xlsx')), /not an Excel file/)
  await assert.rejects(file.readFile(new File(['a,b\n1,2'], 'x.csv')), /No table of layers/)
})

// The next tables are made up, but laid out like tables in real reports.
const flat = (str, x, y, width = str.length * 4.5) => ({ str, x, y, width, height: 9 })
const upwards = (str, x, y, width = str.length * 4.5) => ({ str, x, y, width, height: 9, turn: 1 })

test('titles written upwards, words in the middle of their rows, and a table that goes on over the page', () => {
  const titles = (name, extra = []) => [flat(`TEST RESULTS (${name})`, 200, 500), flat('SPT', 232, 470), flat('Soil Description', 110, 440), flat('Density and Moisture', 330, 470, 90),
    upwards('Bore hole depth', 82, 380), upwards('Soil classification', 195, 380), upwards('Observed', 225, 380), upwards('Corrected', 253, 380), upwards('Moisture', 340, 380), upwards('Content (%)', 351, 380), upwards('Bulk Density', 380, 380), upwards('(gm/cc)', 391, 380), ...extra]
  const row = (y, depth, symbol, n, corrected, moist, unit) => [flat(depth, 74, y, 17), flat(symbol, 188, y, 10), flat(n, 218, y, 8), flat(corrected, 240, y, 20), flat(`${moist} ${unit}`, 335, y, 55)]
  const one = [...titles('BH-1'), ...row(350, '1.00', 'CI', '-', '-', '20.1', '1.85'), ...row(327, '1.50', '-', '9', '12.9', '20.3', '1.90'), flat('Silty clay of', 110, 343), flat('medium plasticity', 105, 332),
    ...row(304, '3.00', '-', '13', '15.5', '23.3', '1.80'), ...row(281, '4.50', 'MI', '17', '16.9', '17.1', '1.92'), ...row(258, '6.00', '-', '19', '16.2', '21.3', '1.95'), flat('Clayey silt', 110, 281), flat('SOIL LAB LTD.', 670, 20)]
  const two = [...titles('BH-1'), ...row(350, '7.50', 'MI', '22', '16.2', '19.1', '1.96'), ...row(327, '9.00', '-', '33', '19.6', '17.6', '1.97'), flat('Clayey silt', 110, 338)]
  const water = [flat('BORE HOLE NO.', 200, 700), flat('DEPTH OF WATER TABLE (m)', 330, 700), flat('BH-1', 236, 680), flat('1.60', 380, 680), flat('BH-2', 236, 660), flat('2.40', 380, 660)]
  const got = file.readBores([water, one, two].map((p) => ({ name: '', rows: file.pageRows(p) })))
  assert.equal(got.length, 1)
  assert.deepEqual([got[0].bore.name, got[0].bore.water], ['BH-1', '1.6'])
  assert.deepEqual(cells(got[0]), [['3', 'clay', '9', '', '', '18.149', ''], ['9', 'silt', '13', '', '', '17.658', '']]) // the N observed, not the corrected one
  assert.deepEqual(got[0].said, ['Silty clay of medium plasticity', 'Clayey silt'])
})

test('a sideways page, one title over two depths, and blows of a cone test', () => {
  const page = (titles) => [flat('Bore Hole', 600, 530), flat('Job No.', 680, 530), flat('4', 625, 512, 5), flat('Water table depth -', 440, 490), flat('2.30 m', 586, 490), ...titles,
    ...[['0.00', '0.75', '17', 370], ['0.75', '1.50', '22', 330], ['1.50', '3.00', 'N>50', 290], ['3.00', '6.00', 'N>50', 250]].flatMap(([a, b, n, y]) => [flat(a, 92, y, 20), flat(b, 127, y, 20), flat(n, 262, y)]), flat('Soft clay stone', 190, 350), flat('Hard rock', 200, 270)]
  const upright = page([upwards('DEPTH FROM N.S.L.', 118, 400), upwards('(m)', 129, 400), upwards('DESCRIPTION OF STRATA', 215, 400), upwards('OBSERVED DCPT VALUE', 270, 400)])
  const down = (str, x) => ({ ...flat(str, x, 480), turn: -1 })
  const sideways = page([down('DEPTH FROM N.S.L.', 118), down('(m)', 107), down('DESCRIPTION OF STRATA', 215), down('OBSERVED DCPT VALUE', 270)]).map((p) => ({ ...p, x: -p.y, y: p.x, turn: p.turn ? undefined : 1 }))
  for (const items of [upright, sideways]) {
    const [got] = file.readBores([{ name: '', rows: file.pageRows(items) }])
    assert.deepEqual([got.bore.name, got.bore.water], ['BH-4', '2.3'])
    assert.deepEqual(cells(got).map((r) => r.slice(0, 3)), [['1.5', '', ''], ['6', 'rock', '']]) // clay stone is not clay
    assert.ok(got.notes.some((t) => t.includes('cone test')))
  }
  // Turned pages: a line that runs up the page is read as a flat one.
  const [piece] = file.piecesOf([{ str: 'N', transform: [0, 9, -9, 0, 100, 50], width: 6, height: 9 }], [0, 1, 1, 0, 0, 0], 600)
  assert.equal(piece.turn, undefined)
})

test('prose is no table, and pages are listed shortly', () => {
  const rows = file.pageRows([flat('The depth of foundation in this soil is taken', 50, 700), flat('1.50', 60, 680), flat('and the bearing capacity is 12.5', 100, 680), flat('0.80', 60, 660), flat('for the shape', 100, 660)])
  assert.equal(file.readBores([{ name: '', rows }]).length, 0)
  assert.equal(file.pageList([3, 13, 14, 15, 20, 21]), '3, 13 to 15, 20, 21')
})

test('blows beside their sum, words that go on, a legend, and a test that bounced', () => {
  const [got] = read('Depth (m),Description,Type,N value\n1.5,Medium stiff to stiff,SPT,3 4 5 9\n3,Silty clay,SPT,4 5 6 11\n4.5,Dense sand,SPT,9 14 17 31\n6,,SPT,Hammer rebound\n,VST with,,\n')
  assert.deepEqual(cells(got).map((r) => r.slice(0, 3)), [['4.5', 'clay', '9'], ['6', 'sand', '31']])
  assert.ok(got.notes.some((n) => /refused/.test(n)))
  // Two samples aren't enough to tell a sum from a list of blows.
  assert.equal(cells(read('Depth (m),Description,N value\n1.5,Clay,3 4 5 9\n3,Sand,4 5 6 11\n')[0])[0][2], '')
  // Neither are blows without their sum.
  assert.equal(cells(read('Depth (m),Description,N value\n1,Clay,3 4 5\n2,Clay,4 5 6\n3,Sand,5 8 12\n')[0])[0][2], '')
})

test('a borehole printed twice counts once, and its fuller table is used', () => {
  const page = (all) => ({ name: 'BH-2', rows: file.csvRows(all) })
  const got = file.readBores([page('Depth (m),Description,N value\n3,Clay,8\n7,Sand,22\n'), page('Depth (m),Description,N value,Cohesion (t/m2)\n3,Clay,8,4\n7,Sand,22,\n')])
  assert.equal(got.length, 1)
  assert.equal(cells(got[0])[0][3], '39.24')
  assert.ok(got[0].notes.some((n) => /more than once/.test(n)))
})

test('units under the titles, and a weight in g/cc that does not say so', () => {
  const [got] = read('Depth,Description,N,Dry density,Bulk density,Cohesion\nm,-,-,g/cc,g/cc,t/m2\n4,Clay,9,1.5,1.8,3\n')
  assert.deepEqual(cells(got)[0], ['4', 'clay', '9', '29.43', '', '17.658', ''])
  assert.equal(cells(read('Depth (m),Description,Unit weight\n4,Clay,1.8\n')[0])[0][5], '17.658')
})

test('sideways titles, and the bottom of a layer on its own line', () => {
  const cell = (text, x0, x1, y, up) => ({ text, x0, x1, y, h: 9, ...(up ? { up } : {}) })
  const rows = [[cell('Location: BH-5', 38, 110, 760)], [cell('Engineering Description of Soil', 123, 264, 700)],
    [cell('R.L of Layer (m)', 46, 57, 640, true), cell('Depth of SPT below E.G.L (m)', 270, 309, 640, true), cell('0-15 cm', 318, 329, 640, true), cell('N-Value', 379, 390, 640, true)],
    [cell('1.00', 285, 299, 600), cell('11', 322, 330, 600), cell('24', 383, 391, 600), cell('o', 400, 404, 600)], [cell('Brownish hard', 170, 219, 585)], [cell('silty clay', 170, 221, 570), cell('2.00', 285, 299, 570), cell('31', 383, 391, 570)],
    [cell('3.20', 46, 60, 540)], [cell('Bore Hole Terminated at a depth of 3.20m', 146, 503, 500)], [cell('6', 302, 308, 460)]]
  const [got] = file.readBores([{ name: '', rows }])
  assert.equal(got.bore.name, 'BH-5')
  assert.deepEqual(cells(got).map((r) => r.slice(0, 3)), [['3.2', 'stiffClay', '24']])
})

test('a table that goes on over the page without its titles', () => {
  const row = (y, depth, words, n) => [flat(depth, 60, y, 18), flat(words, 150, y), flat(n, 320, y, 12)]
  const one = [flat('Log of BH-1', 60, 760), flat('Depth (m)', 50, 720), flat('Description of soil', 150, 720), flat('N', 320, 720, 8), ...row(690, '1.5', 'Brown clay', '9'), ...row(660, '3.0', 'Brown clay', '8'), ...row(630, '6.0', 'Grey sand', '14')]
  const next = [flat('Report 12 of the soil laboratory', 60, 800), ...row(720, '9.0', 'Dense grey sand', '35'), ...row(690, '12.0', 'Very dense grey sand', '52'), flat('Borehole termination depth 12 m', 150, 660), flat('13', 300, 40, 9)]
  const pages = (...list) => list.map((p) => ({ name: '', rows: file.pageRows(p) }))
  const [got] = file.readBores(pages(one, next))
  assert.equal(got.bore.layers, '1.5,clay,9,,,;3,clay,8,,,;6,sand,14,,,;9,sand,35,,,;12,sand,52,,,')
  assert.deepEqual(got.pages, [1, 2])
  assert.doesNotMatch(got.said.join(), /laboratory|termination/i)
  const other = [flat('Results of the other tests', 60, 800), ...row(720, '1.5', 'Brown clay', '22'), ...row(690, '3.0', 'Brown clay', '24')]
  assert.equal(file.readBores(pages(one, other))[0].bore.layers, '1.5,clay,9,,,;3,clay,8,,,;6,sand,14,,,') // starts at the top again
  assert.equal(file.readBores(pages(one, other, next))[0].bore.layers, '1.5,clay,9,,,;3,clay,8,,,;6,sand,14,,,') // not the next page
})
