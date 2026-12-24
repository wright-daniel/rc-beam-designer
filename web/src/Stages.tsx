import type { BuildingDesign } from './api'

/** The four stages of the page, always in reach. Nothing is hidden: each button only goes to its part. */
export function Stages({ design, bad, warnings }: { design: BuildingDesign | null; bad: number; warnings: number }) {
  const go = (id: string) => (document.getElementById(id) ?? document.getElementById('suggestions'))?.scrollIntoView({ behavior: 'smooth', block: 'start' })
  const stages: { id: string; name: string; note: string; bad?: boolean }[] = [
    { id: 'design', name: 'Design', note: 'Plan, loads' },
    { id: 'explore', name: 'Explore', note: '3D view' },
    { id: 'improve', name: 'Improve', note: bad ? `${bad} to fix` : 'Options', bad: bad > 0 },
    { id: 'review', name: 'Review', note: !design ? 'Checking…' : warnings ? `${warnings} to look at` : 'Checks, cost' },
  ]
  return (
    <nav className="stages" aria-label="Parts of this page">
      {stages.map((s) => <button key={s.id} type="button" onClick={() => go(s.id)}><strong>{s.name}</strong><span className={s.bad ? 'bad' : ''}>{s.note}</span></button>)}
    </nav>
  )
}
