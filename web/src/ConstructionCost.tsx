import { useState } from 'react'
import type { BuildingDesign, ReportMeta } from './api'
import { ALL_IN, CITIES, ELSEWHERE, PERCENTS, STATUS, byKind, canMix, estimate, nameOf, placeOf, priceOf, quoteProblem, quotesOf, todayText, unitOf } from './cost'
import type { Estimate, Key, Percents, Price } from './cost'
import { KIND_NAMES, amounts } from './quantities'
import { fmt } from './shared'
import type { Form } from './shared'
import { NumberBox } from './ui'

const money = (v: number) => `₹${Math.round(v).toLocaleString('en-IN')}`
const near = (v: number) => (v >= 1e7 ? `₹${fmt(v / 1e7, 2)} crore` : v >= 1e5 ? `₹${fmt(v / 1e5, 1)} lakh` : money(v))
const each = (v: number) => (v < 100 ? fmt(v, v % 1 ? 1 : 0) : Math.round(v).toLocaleString('en-IN'))
const day = (iso: string) => new Date(`${iso}T00:00`).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' })
const TABS = { overview: 'Overview', prices: 'Material prices', bill: 'Quantities', save: 'Save money' }
type Tab = keyof typeof TABS
type Set = (field: string, value: string) => void

/** What the frame of the building costs to build, from its own design and dated prices. */
export function ConstructionCost({ design, form, set, meta, onCompare, onRange }: {
  design: BuildingDesign; form: Form; set: Set; meta: ReportMeta; onCompare: () => void; onRange: () => void
}) {
  const [tab, setTab] = useState<Tab>('overview')
  const q = design.loads.quantities
  // The amounts before the last change of the building, to say what the change costs.
  const [seen, setSeen] = useState({ now: q, before: undefined as typeof q })
  if (seen.now !== q) setSeen({ now: q, before: JSON.stringify(seen.now?.kinds) === JSON.stringify(q?.kinds) ? seen.before : seen.now })
  if (!q) return null
  const today = todayText()
  const e = estimate(q, form, today)
  const change = seen.before ? e.total - estimate(seen.before, form, today).total : 0
  const bad = design.parts.some((p) => p.state !== 'ok')
  return (
    <section className="card quantities-card" id="cost">
      <h2>Construction cost</h2>
      <div className="floors" role="group" aria-label="Construction cost">
        {(Object.keys(TABS) as Tab[]).map((t) => <button key={t} type="button" aria-pressed={tab === t} onClick={() => setTab(t)}>{TABS[t]}</button>)}
      </div>
      {bad && <p className="notice">Some parts still fail. Put them right first, because their sizes will change this cost.</p>}
      {tab === 'overview' && <Overview e={e} area={design.loads.total.area} change={change} form={form} set={set} />}
      {tab === 'prices' && <Prices e={e} form={form} set={set} today={today} />}
      {tab === 'bill' && <Bill e={e} design={design} meta={meta} today={today} />}
      {tab === 'save' && <Save e={e} design={design} change={change} onCompare={onCompare} onRange={onRange} />}
    </section>
  )
}

const changed = (v: number) => (Math.abs(v) < 500 ? null : `Your last change made it ${near(Math.abs(v))} ${v > 0 ? 'dearer' : 'cheaper'}.`)

function Overview({ e, area, change, form, set }: { e: Estimate; area: number; change: number; form: Form; set: Set }) {
  const rows: [string, number | null][] = [['Material', e.material], ['Labour', e.labour], ['Machines', e.equipment], ...(e.allIn ? [['Work at your builder’s own rates', e.allIn] as [string, number]] : []), ['Delivery', e.delivery],
    [`Contractor’s overheads and profit, ${e.percent.overhead}%`, e.overhead], [`GST on the contractor’s bill, ${e.percent.tax}%`, e.tax], [`Kept aside for surprises, ${e.percent.contingency}%`, e.contingency]]
  const quoted = e.shopping.filter((s) => s.price.status === 'yours')
  const share = quoted.reduce((a, s) => a + s.cost, 0) / (e.shopping.reduce((a, s) => a + s.cost, 0) || 1)
  return (
    <>
      <p className="big-cost"><strong>{near(e.total)}</strong> for the concrete frame, floors, stairs and footings, in {e.place}.</p>
      <p>Likely between <strong>{near(e.low)}</strong> and <strong>{near(e.high)}</strong>. That is about {money(e.total / area)} for each m² of floor ({money(e.total / area / 10.764)} per sq ft).{changed(change) ? ` ${changed(change)}` : ''}</p>
      <p className="row-note">{share > 0.6 ? `An estimate mostly from your own prices (${fmt(100 * share, 0)}%).` : `A first estimate. ${quoted.length ? `Only ${fmt(100 * share, 0)}% of it uses your own prices.` : 'It uses public price lists, not quotes from your suppliers.'}`}</p>
      {e.missing.length > 0 && <p className="notice" role="alert">No price for {e.missing.map((k) => nameOf(k).toLowerCase()).join(', ')}, so the cost is too low. Add one under Material prices.</p>}
      <div className="table-wrap"><table>
        <tbody>
          {rows.filter(([, v]) => v !== 0).map(([name, v]) => <tr key={name}><td>{name}</td><td className="num">{v === null ? 'not known' : money(v)}</td></tr>)}
          <tr className="total"><td>Total</td><td className="num">{money(e.total)}</td></tr>
        </tbody>
      </table></div>
      <details open>
        <summary>What is not certain</summary>
        <ul className="cost-notes">
          <li>Prices: {near(e.fromPrices)} up or down, if every price is at the end of its range at once.</li>
          <li>Amounts: {near(e.fromAmounts)} up or down, if waste is none or double.</li>
          {e.guesses.map((g) => <li key={g}>{g}</li>)}
          {e.notes.map((n) => <li key={n}>{n}</li>)}
        </ul>
      </details>
      <details>
        <summary>Change what is added on top</summary>
        <div className="rates">
          {(Object.keys(PERCENTS) as (keyof Percents)[]).map((k) => {
            const { field, label, usual, high, hint } = PERCENTS[k]
            return <div key={k}><NumberBox label={label} unit="%" low={0} high={high} value={form[field] ? Number(form[field]) : null} placeholder={String(usual)} onChange={(v) => set(field, v === null ? '' : String(v))} /><span className="hint">{hint}</span></div>
          })}
          <div><NumberBox label="Delivery to your site" unit="₹" low={0} high={1e7} value={form.delivery ? Number(form.delivery) : null} placeholder="not known" onChange={(v) => set('delivery', v === null ? '' : String(v))} /><span className="hint">Type 0 if it is in your prices</span></div>
        </div>
      </details>
    </>
  )
}

const SPARE: Key[] = ['cement53', 'ppc', 'msand', 'brick', 'flyash', 'aac', 'wire', 'section']

function Prices({ e, form, set, today }: { e: Estimate; form: Form; set: Set; today: string }) {
  const [adding, setAdding] = useState<Key | null>(null)
  const used = e.shopping.map((s) => s.key)
  const spare = SPARE.map((k) => priceOf(k, form, today)).filter((p) => p.status !== 'missing')
  const elsewhere = form.city === ELSEWHERE
  const row = (p: Price) => <PriceRow key={p.key} p={p} form={form} set={set} today={today} open={adding === p.key} toggle={() => setAdding((k) => (k === p.key ? null : p.key))} />
  return (
    <>
      <div className="range-boxes">
        <label className="number-box">Where you build<span className="field-input"><select value={form.city || CITIES[0]} onChange={(ev) => set('city', ev.target.value)}>{[...CITIES, ELSEWHERE].map((c) => <option key={c}>{c}</option>)}</select></span></label>
        {elsewhere && <label className="number-box">Your town<span className="field-input"><input value={form.town} maxLength={60} placeholder="Town or district" onChange={(ev) => set('town', ev.target.value)} /></span></label>}
        {elsewhere && <label className="number-box">Nearest price list<span className="field-input"><select value={form.nearCity || CITIES[0]} onChange={(ev) => set('nearCity', ev.target.value)}>{CITIES.map((c) => <option key={c}>{c}</option>)}</select></span></label>}
        <label className="number-box">Concrete<span className="field-input"><select value={e.mix} onChange={(ev) => set('mix', ev.target.value)}><option value="ready">Ready-mix truck</option><option value="site" disabled={!canMix(e.grade)}>Mixed on site</option></select></span></label>
      </div>
      <p className="notice">These prices are not live. Each one shows its source and the date it is for, and the newest one that can be trusted is used. Prices from your own suppliers are the best: add them here, and they are used for {placeOf(form)} for 90 days.</p>
      <div className="table-wrap">
        <table className="prices">
          <thead><tr><th>Material or work</th><th className="num">Now</th><th className="num">Before</th><th>From</th><th /></tr></thead>
          <tbody>{used.map((k) => row(priceOf(k, form, today)))}</tbody>
        </table>
      </div>
      <details>
        <summary>Prices of other materials, not used in this cost</summary>
        <div className="table-wrap"><table className="prices"><tbody>{spare.map(row)}</tbody></table></div>
      </details>
      <details open={Object.values(ALL_IN).some((a) => form[a.field])}>
        <summary>My builder gave one rate for material and labour together</summary>
        <div className="rates">
          {Object.values(ALL_IN).map(({ field, label, unit, low, high }) => <NumberBox key={field} label={label} unit={unit} low={low} high={high} value={form[field] ? Number(form[field]) : null} placeholder="not used" onChange={(v) => set(field, v === null ? '' : String(v))} />)}
        </div>
        <p className="row-note">These replace the separate prices for that work. Overheads and profit are not added to them again.</p>
      </details>
    </>
  )
}

function PriceRow({ p, form, set, today, open, toggle }: { p: Price; form: Form; set: Set; today: string; open: boolean; toggle: () => void }) {
  const [price, setPrice] = useState('')
  const [supplier, setSupplier] = useState('')
  const [date, setDate] = useState(today)
  const [said, setSaid] = useState<{ text: string; stop: boolean } | null>(null)
  const all = quotesOf(form)
  const place = placeOf(form)
  const mine = all.filter((x) => x.key === p.key && x.place === place).sort((a, b) => (a.date < b.date ? 1 : -1))
  const other = all.filter((x) => x.key === p.key && x.place !== place)
  const move = p.before ? p.range[0] / p.before.price - 1 : null
  // A price that looks odd is kept if the user says so.
  const odd = !!said && !said.stop
  function add() {
    const quote = { key: p.key, price: Number(price), date, place, ...(supplier.trim() && { supplier: supplier.trim().slice(0, 60) }) }
    const { stop, look } = quoteProblem(quote, all, today)
    if (stop || (look && !odd)) return setSaid({ text: stop ?? look!, stop: !!stop })
    set('quotes', JSON.stringify([...all, quote]))
    setPrice('')
    setSaid(null)
  }
  return (
    <>
      <tr>
        <td>{nameOf(p.key)}<span className="row-note">for each {unitOf(p.key)}</span></td>
        <td className="num"><strong>₹{each(p.range[0])}</strong>{p.ranged && p.range[1] !== p.range[2] && <span className="row-note">{each(p.range[1])} to {each(p.range[2])}</span>}</td>
        <td className="num was">{p.before ? <>₹{each(p.before.price)}<span className="row-note">{move! > 0 ? '+' : move! < 0 ? '−' : ''}{fmt(100 * Math.abs(move!), 1)}% since {day(p.before.date)}</span></> : 'not known'}</td>
        <td><span className={`tag price-${p.status}`}>{STATUS[p.status]}</span><span className="row-note">{p.url ? <a href={p.url} target="_blank" rel="noreferrer">{p.source}</a> : p.source}{p.date && `, ${day(p.date)}`}{p.note ? `. ${p.note}.` : ''}</span>
          {p.others.length > 0 && <details className="others"><summary>{p.others.length} other price{p.others.length > 1 ? 's' : ''}</summary><ul>{p.others.map((o) => <li key={o.source}>₹{each(o.price)}, <a href={o.url} target="_blank" rel="noreferrer">{o.source}</a>, {day(o.date)}.{o.note ? ` ${o.note}.` : ''}</li>)}</ul></details>}</td>
        <td><button type="button" className="link" aria-expanded={open} onClick={toggle}>{open ? 'Close' : mine.length ? `My prices (${mine.length})` : 'Add my price'}</button></td>
      </tr>
      {open && (
        <tr className="quote-row"><td colSpan={5}>
          <form className="range-boxes" onSubmit={(ev) => { ev.preventDefault(); add() }}>
            <label className="number-box">Price, ₹ for each {unitOf(p.key)}<span className="field-input"><input type="number" inputMode="decimal" step="any" min={0} value={price} aria-label={`My price of ${nameOf(p.key)}`} onKeyDown={(ev) => { if (['-', '+', 'e', 'E'].includes(ev.key)) ev.preventDefault() }} onChange={(ev) => { setPrice(ev.target.value.replace('-', '')); setSaid(null) }} /></span></label>
            <label className="number-box">Supplier <em>optional</em><span className="field-input"><input value={supplier} maxLength={60} onChange={(ev) => setSupplier(ev.target.value)} /></span></label>
            <label className="number-box">Date of the price<span className="field-input"><input type="date" max={today} value={date} onChange={(ev) => { setDate(ev.target.value); setSaid(null) }} /></span></label>
            <button type="submit" className="secondary">{odd ? 'Add it anyway' : 'Add'}</button>
          </form>
          {said && <p className="error-text" role="alert">{said.text}</p>}
          {mine.length > 0 && <ul className="cost-notes">{mine.map((x) => (
            <li key={`${x.date}${x.price}${x.supplier ?? ''}`}>₹{each(x.price)} on {day(x.date)}{x.supplier ? `, ${x.supplier}` : ''} <button type="button" className="link" onClick={() => set('quotes', JSON.stringify(all.filter((o) => o !== x)))}>Remove</button></li>
          ))}</ul>}
          <p className="row-note">{mine.length > 1 ? 'The middle one of your recent prices is used. ' : mine.length === 1 ? 'Three prices from different suppliers give a safer figure. ' : ''}{other.length ? `You also have ${other.length} for other places, which are not used here.` : 'Ask for the price with GST, for the same grade.'}</p>
        </td></tr>
      )}
    </>
  )
}

function Bill({ e, design, meta, today }: { e: Estimate; design: BuildingDesign; meta: ReportMeta; today: string }) {
  const [file, setFile] = useState<'busy' | string | null>(null)
  const q = design.loads.quantities!
  const t = amounts(q)
  async function excel() {
    setFile('busy')
    try {
      const [{ buildCostXlsx }, { saveFile }] = await Promise.all([import('./quantities'), import('./engine')])
      const made = await buildCostXlsx(q, e, design.loads.total.area, meta, today)
      await saveFile(made.filename, made.bytes)
      setFile(null)
    } catch (err) { setFile(err instanceof Error ? err.message : 'The file could not be made. Try again.') }
  }
  return (
    <>
      <div className="table-wrap"><table>
        <thead><tr><th>Work</th><th className="num">Measured</th><th className="num">Rate</th><th className="num">Cost</th></tr></thead>
        <tbody>
          {e.items.map((i) => <tr key={i.id}><td>{i.name}<span className="row-note">{i.from}{i.extra ? `, ${i.extra}% extra bought` : ''}</span></td><td className="num">{fmt(i.amount, i.digits)} {i.unit}</td><td className="num">₹{each(i.rate)}</td><td className="num">{money(i.cost)}</td></tr>)}
          <tr className="total"><td colSpan={3}>Before overheads, tax and allowances</td><td className="num">{money(e.material + e.labour + e.equipment + e.allIn)}</td></tr>
        </tbody>
      </table></div>
      <h3>To buy and hire</h3>
      <div className="table-wrap"><table>
        <thead><tr><th>What</th><th className="num">Amount</th><th className="num">Price</th><th className="num">Cost</th></tr></thead>
        <tbody>{e.shopping.map((s) => <tr key={s.key}><td>{nameOf(s.key)}</td><td className="num">{fmt(s.amount, s.amount < 100 ? 1 : 0)} {unitOf(s.key).replace(/^50 kg bag$/, 'bag')}{unitOf(s.key) === 'm³' || unitOf(s.key) === 'kg' ? '' : 's'}</td><td className="num">₹{each(s.price.range[0])}</td><td className="num">{money(s.cost)}</td></tr>)}</tbody>
      </table></div>
      <p className="row-note">With the extra for waste. Shuttering, machines and small things are not in this list.</p>
      <h3>By part of the building</h3>
      <div className="table-wrap"><table>
        <thead><tr><th>Part</th><th className="num">Concrete</th><th className="num">Shuttering</th><th className="num">Steel</th></tr></thead>
        <tbody>
          {t.kinds.filter((k) => k.concrete > 0).map((k) => <tr key={k.kind}><td>{KIND_NAMES[k.kind]}</td><td className="num">{fmt(k.concrete, 1)} m³</td><td className="num">{fmt(k.form, 0)} m²</td><td className="num">{fmt(k.steel, 0)} kg</td></tr>)}
          <tr className="total"><td>Total</td><td className="num">{fmt(t.concrete, 1)} m³</td><td className="num">{fmt(t.form, 0)} m²</td><td className="num">{fmt(t.steel, 0)} kg</td></tr>
        </tbody>
      </table></div>
      <details>
        <summary>Steel by bar size</summary>
        <div className="table-wrap"><table>
          <thead><tr><th>Bar</th><th className="num">Measured</th><th className="num">To buy, with {e.percent.laps}% extra</th></tr></thead>
          <tbody>{t.byDia.map((d) => <tr key={d.dia}><td>{d.dia} mm</td><td className="num">{fmt(d.kg, 0)} kg</td><td className="num">{fmt(d.kg * (1 + e.percent.laps / 100), 0)} kg</td></tr>)}</tbody>
        </table></div>
      </details>
      <p className="row-note">Slabs are measured over the whole floor, beams below the slab and between columns, columns from the footing to the roof, so nothing is counted twice. {fmt(q.earth.left, 0)} m³ of soil is left over after filling back.</p>
      <div className="export-buttons"><button type="button" disabled={file === 'busy'} onClick={() => void excel()}>{file === 'busy' ? 'Making the file…' : 'Download the cost and quantities (Excel)'}</button></div>
      {file && file !== 'busy' && <p className="error-text" role="alert">{file}</p>}
    </>
  )
}

function Save({ e, design, change, onCompare, onRange }: { e: Estimate; design: BuildingDesign; change: number; onCompare: () => void; onRange: () => void }) {
  const kinds = byKind(design.loads.quantities!, e)
  const most = kinds[0]?.cost || 1
  const big = design.parts.filter((p) => p.big)
  return (
    <>
      <p>Where the money goes. Digging is shared out over the parts.{changed(change) ? ` ${changed(change)}` : ''}</p>
      <ul className="cost-bars">{kinds.map((k) => <li key={k.kind}><span>{KIND_NAMES[k.kind]}</span><span className="bar"><i style={{ width: `${(100 * k.cost) / most}%` }} /></span><span className="num">{near(k.cost)}</span></li>)}</ul>
      <h3>Ways to spend less and stay safe</h3>
      <ul className="cost-notes">
        <li>{big.length ? `${big.length} part${big.length > 1 ? 's are' : ' is'} larger than needed: ${big.slice(0, 6).map((p) => p.id.split('/')[0]).join(', ')}. Tap one on the plan to see a cheaper size.` : 'No part is much larger than it needs to be.'}</li>
        <li><button type="button" className="link" onClick={onCompare}>Compare column layouts</button>. The same rooms with fewer or more columns.</li>
        <li><button type="button" className="link" onClick={onRange}>Choose how many columns</button>. See what each number costs.</li>
        <li>Get three quotes for steel and concrete. They are {fmt((100 * e.shopping.filter((s) => s.key === 'steel' || s.key.startsWith('rmc')).reduce((a, s) => a + s.cost, 0)) / (e.total || 1), 0)}% of this cost.</li>
      </ul>
      <p className="row-note">Every layout is designed and checked in full before its cost is shown. The cheapest is only recommended if all its parts pass.</p>
    </>
  )
}
