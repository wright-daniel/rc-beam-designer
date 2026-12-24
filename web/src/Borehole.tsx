import type { BuildingLoads } from './api'
import { LAYER_KINDS, isClay, isSand, layersOf, layersText, reviewLayers } from './layers'
import type { Layer } from './layers'
import { fmt } from './shared'
import type { Form } from './shared'

const BY = { cu: 'shear strength', phi: 'friction angle', n: 'N-value' }
const COLOUR: Record<string, string> = {
  fill: '#a8a29e', softClay: '#c4a484', clay: '#b08968', stiffClay: '#8d6748', blackCotton: '#57534e', silt: '#d6c7a1', looseSand: '#ecd9a0', sand: '#e0bf6b', gravel: '#c9a227', rock: '#78828f',
}

/** The ground cut open: layers, water, a footing, and a pile if there is one. */
function Section({ list, footDepth, water, piles }: { list: Layer[]; footDepth: number; water: number | null; piles: BuildingLoads['piles'] }) {
  const deep = Math.max(...list.map((l) => Number(l.bottom) || 0), footDepth + (piles?.length ?? 0) + 1)
  const H = 260, y = (m: number) => 8 + (m / deep) * H
  const tops = list.map((_, k) => (k ? Number(list[k - 1].bottom) || 0 : 0))
  return (
    <svg className="bore" viewBox={`0 0 330 ${H + 20}`} role="img" aria-label={`Ground cut open, ${list.length} layers down to ${fmt(Number(list.at(-1)!.bottom) || 0, 1)} m`}>
      {list.map((l, k) => {
        const bottom = Number(l.bottom) || tops[k], high = y(bottom) - y(tops[k])
        if (high <= 0) return null
        return (
          <g key={k}>
            <rect x={36} y={y(tops[k])} width={150} height={high} fill={COLOUR[l.kind]} opacity={0.85} />
            <text x={30} y={y(bottom) + 3} textAnchor="end">{fmt(bottom, 1)}</text>
            {high > 11 && <text x={194} y={(y(tops[k]) + y(bottom)) / 2 + 4}>{LAYER_KINDS[l.kind]}{l.n && `, N ${l.n}`}</text>}
          </g>
        )
      })}
      <line className="ground-line" x1={30} x2={192} y1={y(0)} y2={y(0)} />
      <path className="bore-part" d={`M104 ${y(0)}h14v${y(footDepth) - y(0) - 7}h20v7h-54v-7h20z`} />
      {piles && [90, 126].map((x) => <rect key={x} className="bore-part" x={x} width={7} y={y(footDepth)} height={y(footDepth + piles.length) - y(footDepth)} />)}
      {water !== null && water < deep && <><line className="bore-water" x1={36} x2={186} y1={y(water)} y2={y(water)} /><text x={40} y={y(water) - 3} className="bore-water-text">water</text></>}
    </svg>
  )
}

/** The layers a borehole found, typed from the soil report and confirmed by the user before they are used. */
export function Borehole({ form, set, loads }: { form: Form; set: (changes: Form) => void; loads: BuildingLoads | null }) {
  const list = layersOf(form.layers)
  const { problems, gaps } = reviewLayers(list)
  const save = (next: Layer[]) => set({ layers: layersText(next), layersOk: '' })
  const change = (k: number, to: Partial<Layer>) => save(list.map((l, n) => (n === k ? { ...l, ...to } : l)))
  const box = (k: number, f: Exclude<keyof Layer, 'kind'>, label: string, unit: string) => (
    <label>{label}
      <span className="field-input"><input type="number" inputMode="decimal" step="any" min={0} value={list[k][f]} aria-label={`${label}, layer ${k + 1}`}
        onKeyDown={(e) => { if (['-', '+', 'e', 'E', ','].includes(e.key)) e.preventDefault() }} onChange={(e) => change(k, { [f]: e.target.value.replace('-', '') })} />{unit && <span className="unit">{unit}</span>}</span>
    </label>
  )
  const used = form.layersOk === 'yes'
  const bored = used ? loads?.piles?.bored : undefined
  return (
    <details className="ground" open={list.length > 0 || undefined}>
      <summary>Layers from a borehole {list.length > 0 && `(${list.length}, ${used ? 'in use' : 'not used yet'})`}</summary>
      <p className="row-note">Copy the layers from the soil report, from the top down. Leave a box empty if the report does not give it. The app never fills in a value for you; a layer without a strength carries nothing.</p>
      {list.map((l, k) => (
        <div key={k} className="layer">
          <div className="layer-head"><strong>Layer {k + 1}</strong><button type="button" className="link" onClick={() => save(list.filter((_, n) => n !== k))}>Remove</button></div>
          <div className="layer-boxes">
            <label>Soil <select value={l.kind} aria-label={`Soil, layer ${k + 1}`} onChange={(e) => change(k, { kind: e.target.value, cu: isClay(e.target.value) ? l.cu : '', phi: isSand(e.target.value) ? l.phi : '' })}>{Object.entries(LAYER_KINDS).map(([v, name]) => <option key={v} value={v}>{name}</option>)}</select></label>
            {box(k, 'bottom', 'Down to', 'm')}
            {l.kind !== 'rock' && box(k, 'n', 'N-value (SPT)', '')}
            {isClay(l.kind) && box(k, 'cu', 'Shear strength', 'kN/m²')}
            {isSand(l.kind) && box(k, 'phi', 'Friction angle', '°')}
            {l.kind !== 'rock' && box(k, 'unit', 'Unit weight', 'kN/m³')}
          </div>
        </div>
      ))}
      <button type="button" className="secondary add-layer" disabled={list.length >= 20} onClick={() => save([...list, { bottom: '', kind: 'clay', n: '', cu: '', phi: '', unit: '' }])}>{list.length ? 'Add the next layer' : 'Add the first layer'}</button>
      {list.length > 0 && (
        <>
          <Section list={list} footDepth={Number(form.footDepth) || 1.5} water={form.water === '' ? null : Number(form.water)} piles={loads?.piles ?? null} />
          {problems.length > 0 ? <ul className="notes small too-small">{problems.map((t) => <li key={t}>{t}</li>)}</ul>
            : <label className="check"><input type="checkbox" checked={used} onChange={(e) => set({ layersOk: e.target.checked ? 'yes' : '' })} /><span>I have checked these against the soil report. Use them.</span></label>}
          {!bored && gaps.length > 0 && <ul className="notes small">{gaps.map((t) => <li key={t}>{t}</li>)}</ul>}
          {bored && loads?.piles && (
            <>
              <p className="row-note">One pile, {loads.piles.dia} mm wide and {fmt(loads.piles.length, 1)} m long, {loads.piles.given ? 'carries what you typed from the report' : `may carry ${fmt(loads.piles.safe, 0)} kN`}. At failure these layers would give:</p>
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
          {used && !loads?.piles && <p className="row-note">Footings use the safe bearing capacity above, which the report must give. The layers are used for piles, and to warn about weak soil at or under the footings.</p>}
        </>
      )}
    </details>
  )
}
