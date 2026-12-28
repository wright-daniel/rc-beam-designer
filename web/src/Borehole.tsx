import { useEffect, useRef, useState } from 'react'
import type { Bearing, BuildingLoads, Settle, Traced } from './api'
import { LAYER_KINDS, PLACES, sourceOf, boreName, boresForm, boresOf, isClay, isSand, layersOf, layersText, reviewLayers, sticks } from './layers'
import type { Bore, Layer } from './layers'
import { fmt } from './shared'
import { saveFile } from './engine'
import type { Read, Report } from './boreFile'
import type { Form } from './shared'
import { pressures } from './pressures'

const BY = { cu: 'shear strength', phi: 'friction angle', n: 'N-value' }
const COLOUR: Record<string, string> = {
  fill: '#a8a29e', softClay: '#c4a484', clay: '#b08968', stiffClay: '#8d6748', blackCotton: '#57534e', silt: '#d6c7a1', looseSand: '#ecd9a0', sand: '#e0bf6b', gravel: '#c9a227', rock: '#78828f',
}
const SPOT = { l: 12, m: 50, r: 88, t: 12, b: 56 } as const

/** The ground cut open: layers with what the report gives, water, a footing or cap, and a pile if there is one. */
function Section({ list, footDepth, water, piles }: { list: Layer[]; footDepth: number; water: number | null; piles: BuildingLoads['piles'] }) {
  const deep = Math.max(...list.map((l) => Number(l.bottom) || 0), footDepth + (piles?.length ?? 0) + 1)
  const H = Math.max(260, list.length * 34), y = (m: number) => 16 + (m / deep) * H
  const tops = list.map((_, k) => (k ? Number(list[k - 1].bottom) || 0 : 0))
  // Names keep apart even where layers are thin.
  const at: number[] = []
  list.forEach((l, k) => at.push(Math.max((y(tops[k]) + y(Number(l.bottom) || tops[k])) / 2 - 2, k ? at[k - 1] + 27 : 0)))
  const high = Math.max(H + 24, (at.at(-1) ?? 0) + 20)
  const toe = piles ? footDepth + piles.length : 0
  return (
    <svg className="bore" viewBox={`0 0 360 ${high}`} role="img" aria-label={`Ground cut open, ${list.length} layers down to ${fmt(Number(list.at(-1)!.bottom) || 0, 1)} m`}>
      {list.map((l, k) => {
        const bottom = Number(l.bottom) || tops[k], tall = y(bottom) - y(tops[k])
        if (tall <= 0) return null
        const facts = [l.n && `N ${l.n}`, l.cu && `cu ${l.cu}`, l.phi && `φ ${l.phi}°`, l.unit && `γ ${l.unit}`, l.mv && `mv ${l.mv}`].filter(Boolean).join(', ')
        return (
          <g key={k}>
            <rect x={36} y={y(tops[k])} width={130} height={tall} fill={COLOUR[l.kind] ?? '#cbd5e1'} opacity={0.85} />
            <text x={30} y={y(bottom) + 4} textAnchor="end">{fmt(bottom, 1)}</text>
            <path className="bore-lead" d={`M166 ${(y(tops[k]) + y(bottom)) / 2}L174 ${at[k]}`} />
            <text x={177} y={at[k] + 1}>{LAYER_KINDS[l.kind] ?? 'Not chosen yet'}</text>
            <text x={177} y={at[k] + 14} className="bore-facts">{facts || (l.kind === 'rock' ? '' : 'nothing given')}</text>
          </g>
        )
      })}
      <line className="ground-line" x1={30} x2={172} y1={y(0)} y2={y(0)} />
      <text x={30} y={y(0) + 4} textAnchor="end">0</text>
      <path className="bore-part" d={`M94 ${y(0)}h14v${y(footDepth) - y(0) - 7}h20v7h-54v-7h20z`} />
      {piles && [80, 116].map((x) => <rect key={x} className="bore-part" x={x} width={7} y={y(footDepth)} height={y(toe) - y(footDepth)} />)}
      {piles && <text className="bore-toe" x={101} y={y(toe) + 12} textAnchor="middle">toe {fmt(toe, 1)} m</text>}
      {water !== null && water < deep && <><line className="bore-water" x1={36} x2={166} y1={y(water)} y2={y(water)} /><text x={164} y={y(water) - 3} textAnchor="end" className="bore-water-text">water {fmt(water, 1)}</text></>}
    </svg>
  )
}

/** The plan with a dot for every borehole. */
function Places({ bores, now }: { bores: Bore[]; now: number }) {
  if (!bores.some((o) => o.place)) return null
  return (
    <svg className="bore-places" viewBox="0 0 100 68" role="img" aria-label={`Boreholes on the plan: ${bores.map((o, k) => `${boreName(o, k)}, ${o.place ? PLACES[o.place]?.toLowerCase() : 'place not given'}`).join('; ')}`}>
      <rect x={6} y={6} width={88} height={56} />
      {bores.map((o, k) => {
        if (!PLACES[o.place]) return null
        const x = o.place.includes('l') ? SPOT.l : o.place.includes('r') ? SPOT.r : SPOT.m, yy = o.place.includes('t') ? SPOT.t : o.place.startsWith('b') ? SPOT.b : 34
        return <g key={k} className={k === now ? 'now' : ''}><circle cx={x} cy={yy} r={5.5} /><text x={x} y={yy + 2.7} textAnchor="middle">{k + 1}</text></g>
      })}
    </svg>
  )
}

/** The pages of the report beside the boxes, to compare with or to type from. */
function Pages({ report }: { report: Report }) {
  const [page, setPage] = useState(report.scans[0] ?? 1), [turn, setTurn] = useState(0), [big, setBig] = useState(false)
  const on = useRef<HTMLCanvasElement>(null)
  useEffect(() => { let last = false; const paper = document.createElement('canvas')
    void report.draw(page, turn, paper).then(() => { const c = on.current; if (last || !c) return; c.width = paper.width; c.height = paper.height; c.getContext('2d')!.drawImage(paper, 0, 0) }).catch(() => {})
    return () => { last = true } }, [report, page, turn])
  const go = (n: number) => setPage(Math.min(report.pages, Math.max(1, n || 1)))
  return (
    <div className="bore-page">
      <div className="bore-page-bar">
        <button type="button" className="secondary" disabled={page === 1} onClick={() => go(page - 1)} aria-label="Page before">‹</button>
        <label>Page <input type="number" min={1} max={report.pages} value={page} onChange={(e) => go(Number(e.target.value))} /> of {report.pages}</label>
        <button type="button" className="secondary" disabled={page === report.pages} onClick={() => go(page + 1)} aria-label="Next page">›</button>
        <button type="button" className="secondary" onClick={() => setTurn((turn + 90) % 360)}>Turn</button>
        <button type="button" className="secondary" aria-pressed={big} onClick={() => setBig(!big)}>{big ? 'Smaller' : 'Larger'}</button>
      </div>
      <div className="bore-paper" tabIndex={0} role="region" aria-label="Page of the report"><canvas ref={on} className={big ? 'big' : ''} role="img" aria-label={`Page ${page} of the report`} /></div>
    </div>
  )
}

/** Fills the boxes from a table in a file. The file is read on this device, and nothing is used before the user confirms it. */
function FromFile({ typed, now, onRead }: { typed: boolean; now: Read | undefined; onRead: (got: Read[], add: boolean) => void }) {
  const [state, setState] = useState<{ busy?: boolean; error?: string; waiting?: Read[]; file?: string; report?: Report }>({})
  const input = useRef<HTMLInputElement>(null)
  async function open(file: File | undefined) {
    if (!file) return
    setState({ busy: true })
    try {
      const { got, report, error } = await (await import('./boreFile')).readFile(file)
      if (error) return setState({ error, report, file: file.name })
      if (typed) return setState({ waiting: got, file: file.name, report })
      onRead(got, false)
      setState({ file: file.name, report })
    } catch (e) { setState({ error: e instanceof Error ? e.message : String(e) }) }
  }
  const use = (add: boolean) => { onRead(state.waiting!, add); setState({ file: state.file, report: state.report }) }
  const template = async () => { const t = (await import('./boreFile')).TEMPLATE; await saveFile('soil-layers.csv', new TextEncoder().encode(`\uFEFF${t}`)) }
  return (
    <div className="bore-file">
      <input ref={input} type="file" hidden accept=".xlsx,.xlsm,.csv,.txt,.pdf" aria-label="File with soil layers" onChange={(e) => { void open(e.target.files?.[0]); e.target.value = '' }} />
      <button type="button" className="secondary" disabled={state.busy} onClick={() => input.current?.click()}>{state.busy ? 'Reading the file…' : 'Fill from a file'}</button>
      <button type="button" className="link" onClick={() => void template().catch(() => {})}>Get an empty table</button>
      <p className="row-note">An Excel, CSV or PDF file with a table of layers. It stays on your device. A scanned page cannot be read, but the app shows it so that you can type from it.</p>
      {state.error && <p className="too-small" role="alert">{state.error}</p>}
      {state.waiting && (
        <div className="bore-choice" role="status">
          <p>{state.file} has {state.waiting.length === 1 ? 'one borehole' : `${state.waiting.length} boreholes`}. You already have layers here.</p>
          <button type="button" onClick={() => use(true)}>Add {state.waiting.length === 1 ? 'it' : 'them'}</button>
          <button type="button" className="secondary" onClick={() => use(false)}>Replace mine</button>
          <button type="button" className="link" onClick={() => setState({})}>Cancel</button>
        </div>
      )}
      {now && (
        <div className="bore-read" role="status">
          <h4>Compare with the report</h4>
          <p className="row-note">The app copied this from the file and can misread a table. Check every number and every kind of soil before you use it.</p>
          <ol>{now.said.map((t, k) => <li key={k}>“{t || 'no words'}” {LAYER_KINDS[layersOf(now.bore.layers)[k].kind] ? `was read as ${LAYER_KINDS[layersOf(now.bore.layers)[k].kind].toLowerCase()}.` : 'fits none of the soils in the list for sure. Choose the soil yourself.'}</li>)}</ol>
          {now.notes.length > 0 && <ul className="notes small">{now.notes.map((t) => <li key={t}>{t}</li>)}</ul>}
        </div>
      )}
      {state.report && <details className="bore-report" open={!!state.error || undefined}><summary>See the pages of the report</summary><Pages report={state.report} /></details>}
    </div>
  )
}

/** The layers that boreholes found, typed from the soil report and confirmed by the user before they are used. */
const EVEN = { ok: 'Fine', open: 'Not sure', over: 'Too uneven' }

/** How differently columns beside each other sink. */
function Uneven({ sink }: { sink: Settle }) {
  const later = Math.max(...sink.feet.map((f) => f.later))
  return (
    <details>
      <summary>Uneven sinking between columns {sink.pairs[0].state !== 'ok' && `(${sink.pairs.filter((x) => x.state !== 'ok').length} to look at)`}</summary>
      <div className="table-wrap"><table>
        <thead><tr><th>Columns</th><th className="num">Apart</th><th className="num">Difference</th><th className="num">Allowed</th><th className="num">Slope</th><th>Result</th></tr></thead>
        <tbody>{sink.pairs.slice(0, 12).map((x) => (
          <tr key={`${x.a}-${x.b}`} className={x.state === 'over' ? 'too-small' : ''}><td>{x.a} – {x.b}</td><td className="num">{fmt(x.gap, 2)} m</td><td className="num">{x.mm} mm</td><td className="num">{fmt(x.limit, 1)} mm</td><td className="num">{x.part ? `1 in ${x.part}` : 'level'}</td><td>{EVEN[x.state]}</td></tr>))}</tbody>
      </table></div>
      <p className="row-note">Uneven sinking cracks walls and bends beams, more than sinking as a whole. The limit for concrete frames is 1 in 667 of the gap (IS 1904 Table 1). “Not sure”: the two ends of the estimate do not agree. {later > 0 && `Up to ${fmt(later, 0)} mm of the sinking comes slowly, in the years after building, because clay squeezes slowly.`} The same soil is taken under all columns; where the boreholes differ, the difference can be larger.</p>
    </details>
  )
}

const HOW = { report: '', worked: 'Worked out', assumed: 'Assumed', missing: 'Not given' }
/** Every value of one borehole: where it came from and what it is used for. */
function Values({ bore, name, rows }: { bore: Bore; name: string; rows: Traced[] }) {
  const mine = rows.filter((x) => x.bore === name)
  if (!mine.length) return null
  return (
    <details>
      <summary>Where each value came from, {name}</summary>
      <div className="table-wrap"><table>
        <thead><tr><th>Layer</th><th>Value</th><th>From</th><th>Used for</th></tr></thead>
        <tbody>{mine.map((x, k) => (
          <tr key={`${x.layer} ${x.what}`}><td>{x.layer !== mine[k - 1]?.layer && <>{x.layer}. {LAYER_KINDS[x.kind]}<small> {fmt(x.top, 1)} to {fmt(x.bottom, 1)} m</small></>}</td>
            <td>{x.what}{x.value && <strong> {x.value}</strong>}</td><td>{x.how === 'report' ? `${x.note}; ${sourceOf(bore, x.layer, x.what)}` : `${HOW[x.how]}${x.note ? `. ${x.note}` : ''}`}</td><td>{x.use}</td></tr>))}</tbody>
      </table></div>
    </details>
  )
}

/** What the layers allow under the footings, beside the figure in use. */
function SafePressure({ look, loads, source, several, set }: { look: Bearing; loads: BuildingLoads; source: string; several: boolean; set: (changes: Record<string, string>) => void }) {
  const four = pressures(loads)
  return (
    <div className="safe-soil">
      <h4>Safe soil pressure</h4>
      <p className={`row-note${look.state === 'low' ? ' too-small' : ''}`} role="status">{look.text}</p>
      {look.value !== null && (source === 'layers'
        ? <p className="row-note">The footings are designed with this estimate. <button type="button" className="link" onClick={() => set({ sbcSource: 'own' })}>Stop using it</button></p>
        : <button type="button" className="secondary" onClick={() => set({ sbcSource: 'layers' })}>Design with {fmt(look.value, 0)} kN/m² instead</button>)}
      {four && (
        <>
          <div className="table-wrap"><table>
            <thead><tr><th>kN/m²{four.footing && `, footing ${four.footing}`}</th><th className="num">Net</th><th className="num">Whole</th><th>From</th></tr></thead>
            <tbody>{four.rows.map((x) => (
              <tr key={x.name}><td>{x.used ? <strong>{x.name}</strong> : x.name}{x.used && <small> in use</small>}{x.note && <small> {x.note}</small>}</td><td className="num">{x.net === null ? '–' : fmt(x.net, 0)}</td><td className="num">{x.whole === null ? '–' : fmt(x.whole, 0)}</td><td>{x.from}</td></tr>))}</tbody>
          </table></div>
          <p className="row-note">These are different things. “Net” is over the weight of the earth dug out; “whole” adds that earth. Soil reports mostly give the net one. {four.note}</p>
        </>
      )}
      {look.rows.length > 0 && (
        <details>
          <summary>For each footing size, and how it is worked out</summary>
          <div className="table-wrap"><table>
            <thead><tr><th>Footing</th><th className="num">Size</th><th className="num">Presses</th><th className="num">Allowed</th><th className="num">By strength</th><th className="num">By sinking</th><th className="num">Fails at</th></tr></thead>
            <tbody>{look.rows.slice(0, 12).map((x) => (
              <tr key={x.id} className={x.over ? 'too-small' : ''}>
                <td>{x.id.split('/')[0]}{several && <small> {x.bore}</small>}</td><td className="num">{fmt(x.size[0], 2)} × {fmt(x.size[1], 2)} m</td><td className="num">{x.press}</td><td className="num"><strong>{x.safe}</strong></td>
                <td className="num">{x.strength}</td><td className="num">{x.sinking ?? '–'}{x.open && ' or less'}</td><td className="num">{x.atFailure}</td>
              </tr>))}</tbody>
          </table></div>
          <p className="row-note">All in kN/m². “Fails at” is where the soil gives way (IS 6403:1981), over and above the weight of the earth dug out. A third of it is safe “by strength”. “By sinking” is the pressure at which the footing alone sinks as much as IS 1904 allows. The smaller counts; “Allowed” adds the earth dug out, because the footing and the earth on it press too. A wide footing presses deeper soil, so the answer changes with its size.</p>
          {look.notes.length > 0 && <ul className="notes small">{look.notes.map((t) => <li key={t}>{t}</li>)}</ul>}
          <p className="row-note">An estimate to compare with, not a soil report. In the reports it was tried on, the engineers often advised less than the strength of the soil alone would allow. A soil engineer must confirm it.</p>
        </details>
      )}
    </div>
  )
}

export function Borehole({ form, set, loads }: { form: Form; set: (changes: Form) => void; loads: BuildingLoads | null }) {
  const bores = boresOf(form)
  const [pick, setPick] = useState(0)
  const [reads, setReads] = useState<Read[]>([])
  const now = Math.min(pick, bores.length - 1), bore = bores[now], list = layersOf(bore.layers)
  const checked = bores.map((o, k) => ({ name: boreName(o, k), ...reviewLayers(layersOf(o.layers)) }))
  const say = (what: 'problems' | 'gaps') => checked.flatMap((c) => c[what].map((t) => (bores.length > 1 ? `${c.name}. ${t}` : t)))
  const problems = [...say('problems'), ...bores.flatMap((o, k) => (k && !o.layers ? [`${boreName(o, k)} has no layers yet.`] : [])), ...(bores.length > 1 && !bores[0].layers ? [`${boreName(bores[0], 0)} has no layers yet.`] : [])]
  const gaps = say('gaps')
  const saveBores = (next: Bore[]) => set({ ...boresForm(next), layersOk: '' })
  function fill(got: Read[], add: boolean) {
    const kept = add ? bores.filter((o) => o.layers) : [], next = [...kept, ...got.map((r) => r.bore)].slice(0, 20)
    setReads(add ? [...reads, ...got] : got)
    saveBores(next)
    setPick(Math.min(kept.length, next.length - 1))
  }
  const edit = (to: Partial<Bore>) => saveBores(bores.map((o, k) => (k === now ? { ...o, ...to } : o)))
  const save = (next: Layer[]) => edit({ layers: layersText(next) })
  const change = (k: number, to: Partial<Layer>) => save(list.map((l, n) => (n === k ? { ...l, ...to } : l)))
  const keys = (e: React.KeyboardEvent) => { if (['-', '+', 'e', 'E', ','].includes(e.key)) e.preventDefault() }
  const box = (k: number, f: Exclude<keyof Layer, 'kind'>, label: string, unit: string) => (
    <label>{label}
      <span className="field-input"><input type="number" inputMode="decimal" step="any" min={0} value={list[k][f]} aria-label={`${label}, layer ${k + 1}`}
        onKeyDown={keys} onChange={(e) => change(k, { [f]: e.target.value.replace('-', '') })} />{unit && <span className="unit">{unit}</span>}</span>
    </label>
  )
  const any = bores.some((o) => o.layers), used = any && form.layersOk === 'yes'
  const bored = used ? loads?.piles?.bored : undefined
  const view = loads?.groundView, sink = loads?.settle, derived = used ? view?.derived[now]?.layers : undefined
  const foot = Number(form.footDepth) || 1.5, water = bores.map((o) => o.water).filter(Boolean).map(Number)
  const top = water.length ? Math.min(...water) : null
  const level = used ? 'Detailed: soil layers from a borehole.' : form.water || form.settlement ? 'Some detail: soil strength, with water or settlement from a report.' : 'Basic: the kind of soil and its strength.'
  return (
    <details className="ground" open={any || undefined}>
      <summary>Layers from a borehole {any && `(${bores.length > 1 ? `${bores.length} boreholes` : list.length}, ${used ? 'in use' : 'not used yet'})`}</summary>
      <p className="row-note"><strong>What the app knows about your ground.</strong> {level} {!used && (view?.lines.join(' ') ?? '')}</p>
      <p className="row-note">This part is optional. Copy the layers from the soil report, from the top down. Leave a box empty if the report does not give it. The app never fills in a value for you; a layer without a strength carries nothing.</p>
      <FromFile typed={any} now={any ? reads.find((r) => r.bore.name === bore.name && layersOf(r.bore.layers).length === list.length) : undefined} onRead={fill} />
      {(any || bores.length > 1) && (
        <div className="bore-tabs" role="group" aria-label="Boreholes">
          {bores.map((o, k) => <button key={k} type="button" className={k === now ? 'on' : ''} aria-pressed={k === now} onClick={() => setPick(k)}>{boreName(o, k)}</button>)}
          {bores.length < 20 && <button type="button" onClick={() => { saveBores([...bores, { name: '', place: '', date: '', water: '', layers: '' }]); setPick(bores.length) }}>+ Another borehole</button>}
        </div>
      )}
      {(any || bores.length > 1) && (
        <div className="layer-boxes">
          <label>Name <input value={bore.name} maxLength={40} placeholder={`Borehole ${now + 1}`} onChange={(e) => edit({ name: e.target.value })} /></label>
          <label>Where on the plan <select value={bore.place} onChange={(e) => edit({ place: e.target.value })}><option value="">Not given</option>{Object.entries(PLACES).map(([v, name]) => <option key={v} value={v}>{name}</option>)}</select></label>
          <label>Date <input type="date" value={bore.date} onChange={(e) => edit({ date: e.target.value })} /></label>
          <label>Ground water at <span className="field-input"><input type="number" inputMode="decimal" step="any" min={0} value={bore.water} aria-label="Ground water in this borehole" onKeyDown={keys} onChange={(e) => edit({ water: e.target.value.replace('-', '') })} /><span className="unit">m</span></span></label>
        </div>
      )}
      {list.map((l, k) => (
        <div key={k} className="layer">
          <div className="layer-head"><strong>Layer {k + 1}</strong><button type="button" className="link" onClick={() => save(list.filter((_, n) => n !== k))}>Remove</button></div>
          <div className="layer-boxes">
            <label>Soil <select value={l.kind} aria-label={`Soil, layer ${k + 1}`} onChange={(e) => change(k, { kind: e.target.value, cu: sticks(e.target.value) ? l.cu : '', mv: isClay(e.target.value) ? l.mv : '', phi: isSand(e.target.value) ? l.phi : '' })}>{!l.kind && <option value="">Choose</option>}{Object.entries(LAYER_KINDS).map(([v, name]) => <option key={v} value={v}>{name}</option>)}</select></label>
            {box(k, 'bottom', 'Down to', 'm')}
            {l.kind !== 'rock' && box(k, 'n', 'N-value (SPT)', '')}
            {sticks(l.kind) && box(k, 'cu', isClay(l.kind) ? 'Shear strength' : 'Cohesion, if tested', 'kN/m²')}
            {isSand(l.kind) && box(k, 'phi', 'Friction angle', '°')}
            {l.kind !== 'rock' && box(k, 'unit', 'Unit weight', 'kN/m³')}
            {isClay(l.kind) && box(k, 'mv', 'Squeeze, mv', 'm²/MN')}
          </div>
        </div>
      ))}
      <button type="button" className="secondary add-layer" disabled={list.length >= 20} onClick={() => save([...list, { bottom: '', kind: 'clay', n: '', cu: '', phi: '', unit: '', mv: '' }])}>{list.length ? 'Add the next layer' : 'Add the first layer'}</button>
      {now > 0 && <button type="button" className="link" onClick={() => { saveBores(bores.filter((_, k) => k !== now)); setPick(now - 1) }}>Remove this borehole</button>}
      {list.length > 0 && (
        <>
          <div className="bore-pictures">
            <Section list={list} footDepth={foot} water={bore.water === '' ? null : Number(bore.water)} piles={loads?.piles ?? null} />
            <Places bores={bores} now={now} />
          </div>
          <dl className="levels">
            <div><dt>Ground</dt><dd>0 m</dd></div>
            <div><dt>Ground water</dt><dd>{top === null ? 'not given' : `${fmt(top, 2)} m down${water.length > 1 ? ', the highest found' : ''}`}</dd></div>
            <div><dt>{loads?.piles ? 'Underside of the caps, where the piles are cut off' : 'Underside of the footings'}</dt><dd>{fmt(foot, 2)} m down</dd></div>
            {loads?.piles && <><div><dt>Pile below the cap</dt><dd>{fmt(loads.piles.length, 1)} m long</dd></div><div><dt>Toe of the piles</dt><dd>{fmt(foot + loads.piles.length, 1)} m down</dd></div></>}
          </dl>
        </>
      )}
      {any && (problems.length > 0 ? <ul className="notes small too-small">{problems.map((t) => <li key={t}>{t}</li>)}</ul>
        : <label className="check"><input type="checkbox" checked={used} onChange={(e) => set({ layersOk: e.target.checked ? 'yes' : '' })} /><span>I have checked these against the soil report. Use them.</span></label>)}
      {any && !bored && gaps.length > 0 && <ul className="notes small">{gaps.map((t) => <li key={t}>{t}</li>)}</ul>}
      {used && view && (
        <div className="bore-says">
          <h4>What this means</h4>
          <ul className="notes small">
            {[...view.lines, ...view.differ].map((t) => <li key={t}>{t}</li>)}
            {sink && <li className={sink.state === 'over' ? 'too-small' : ''}><strong>Sinking.</strong> {sink.text}{sink.missing.map((t) => ` ${t}`)}</li>}
            {view.site.why && <li>{view.site.why}</li>}
          </ul>
          {loads?.bearing?.text && <SafePressure look={loads.bearing} loads={loads} source={loads.ground.source} several={bores.length > 1} set={set} />}
          {loads?.advice && <Values bore={bore} name={boreName(bore, now)} rows={loads.advice.trace} />}
          {sink && sink.pairs.length > 0 && <Uneven sink={sink} />}
          <p className="row-note">See <a href="#foundations">Compare kinds of foundation</a> for the ones worth a look on this soil.</p>
          {derived && derived.some((d) => d.n !== null || d.nq !== null) && (
            <details>
              <summary>Values the app worked out from yours</summary>
              <div className="table-wrap"><table>
                <thead><tr><th>Layer</th><th className="num">N typed</th><th className="num">N corrected</th><th className="num">Nq</th><th className="num">Nγ</th></tr></thead>
                <tbody>{list.map((l, k) => <tr key={k}><td>{k + 1}. {LAYER_KINDS[l.kind]}</td><td className="num">{l.n || '–'}</td>{(['n', 'nq', 'ny'] as const).map((f) => <td key={f} className="num">{derived[k]?.[f] ?? '–'}</td>)}</tr>)}</tbody>
              </table></div>
              <p className="row-note">N corrected for depth and water (IS 2131), only where the unit weights and the water depth are given; if your report already gives corrected values, compare with those. Nq and Nγ come from the friction angle and are used for piles. Sinking uses a stiffness estimated from the N you typed.</p>
            </details>
          )}
        </div>
      )}
      {bored && loads?.piles && (
        <>
          <p className="row-note">One pile, {loads.piles.dia} mm wide and {fmt(loads.piles.length, 1)} m long, {loads.piles.given ? 'carries what you typed from the report' : `may carry ${fmt(loads.piles.safe, 0)} kN`}. At failure {bored.of > 1 ? `the layers in ${bored.name}, the weakest for piles,` : 'these layers'} would give:</p>
          <div className="table-wrap"><table>
            <thead><tr><th>Depth</th><th>Soil</th><th className="num">From</th><th className="num">On its side</th></tr></thead>
            <tbody>
              {bored.layers.map((x) => <tr key={x.top}><td>{fmt(x.top, 1)} to {fmt(x.bottom, 1)} m</td><td>{LAYER_KINDS[x.kind]}</td><td className="num">{x.by ? BY[x.by] : 'nothing given'}</td><td className="num">{fmt(x.skin, 0)} kN</td></tr>)}
              <tr><td colSpan={3}>Under its end</td><td className="num">{fmt(bored.end, 0)} kN</td></tr>
            </tbody>
          </table></div>
          <ul className="notes small">{bored.missing.map((t) => <li key={t}>{t}</li>)}</ul>
        </>
      )}
    </details>
  )
}
