import type { FootPart, SoftSoil } from './api'
import { floorName } from './grid'
import type { Pick } from './grid'
import { fmt } from './shared'

const NAMES = { beam: 'Beam', column: 'Column', footing: 'Footing' }
/** Rounded up when it is over, so that 100.3% does not read as 100%. */
const percent = (use: number) => `${use > 1 ? Math.ceil(100 * use - 0.05) : Math.floor(100 * use + 0.5)}%`

/** What changes in an earthquake when the footings turn and sink a little. */
export default function SoftGround({ look, onFeet, onShow }: {
  look: SoftSoil | null | undefined; onFeet: (feet: 'held' | 'soil') => void; onShow: (p: Pick, level: number) => void
}) {
  if (look === undefined) return <p className="row-note" role="status">Letting the footings turn and sink a little…</p>
  if (!look) return <p className="row-note" role="status">This could not be worked out. Tap another view and come back to try again.</p>
  if (look.why) return <p>{look.why} The picture shows the same movement as before.</p>
  const [held, soft, stiff] = look.cases!, over = look.over!
  const worst = Math.max(soft.drift, stiff.drift), far = worst > look.limit!
  const row = (name: string, tell: (c: typeof held) => string) => <tr key={name}><td>{name}</td>{[held, stiff, soft].map((c) => <td key={String(c.times)}>{tell(c)}</td>)}</tr>
  const item = (p: FootPart) => (
    <li key={`${p.kind} ${p.id}`}>
      <button type="button" onClick={() => onShow({ kind: p.kind === 'beam' ? 'beam' : 'column', id: p.id.replace(/\/.*/, '') }, p.storey)}>
        <strong>{NAMES[p.kind]} {p.id.replace(/\/.*/, '')}</strong> <span className="ranking-use">{percent(p.soft)}</span>
        <small>{p.kind === 'footing' ? '' : `${floorName(p.storey)} floor. `}{p.governs}. With the feet held firmly: {percent(p.held)}.</small>
      </button>
    </li>
  )
  return (
    <div className="soft-ground">
      <p><strong>On softer soil the roof moves {fmt(soft.roof, 0)} mm to each side, instead of {fmt(held.roof, 0)} mm with feet held firmly.</strong> The blue outline is the building with its feet held firmly. The coloured one stands on softer soil: its footings turn and sink a little, so it leans further and the beams get more to carry.</p>
      <p className={over.length || far ? 'too-small' : ''} role="status"><strong>
        {over.length ? `${over.length} of ${look.count} parts would be asked for more than their strength.` : look.designed ? 'This building is designed for both, and every part checked here is strong enough.' : `All ${look.count} parts checked here stay within their strength.`}
        {far ? ' The building would also move too far sideways.' : ''}
      </strong></p>
      <div className="table-scroll"><table>
        <thead><tr><th /><th>Held firmly</th><th>Firmer soil</th><th>Softer soil</th></tr></thead>
        <tbody>
          {row('Roof moves to each side', (c) => `${fmt(c.roof, 0)} mm`)}
          {row('Most bent floor, of the limit', (c) => percent(c.drift / look.limit!))}
          {held.period && row('One swing takes', (c) => `${fmt(Math.max(c.period!.x, c.period!.y), 2)} s`)}
        </tbody>
      </table></div>
      {(over.length > 0 || far) && !look.designed && <p><button type="button" onClick={() => onFeet('soil')}>Design for this too</button></p>}
      {look.designed && <p><button type="button" className="secondary" onClick={() => onFeet('held')}>Go back to feet held firmly</button></p>}
      <h4>{over.length ? 'Parts that go over' : 'Parts that change most'}</h4>
      <ol className="ranking">{(over.length ? over.slice(0, 8) : look.most!).map(item)}</ol>
      {over.length > 8 && <p className="row-note">And {over.length - 8} more.</p>}
      <p className="row-note">
        An estimate. The soil is taken as springs of {fmt(look.stiff!, 0)} kN/m³ from its safe pressure, once half and once twice as stiff, because this is never known well. A soil engineer can give the real figure.
        {look.left!.length ? ` Not checked again: ${look.left!.join(' and ')}.` : ''} Sliding feet and soil that turns to liquid are not included.
      </p>
    </div>
  )
}
