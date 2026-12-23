import { useRef, useState } from 'react'
import type { DesignResponse, CalcStep } from './api'

/** Engine text is plain ASCII; show it with the symbols used on paper. */
function pretty(text: string) {
  return text
    .replace(/tau_c,max/g, 'τc,max').replace(/tau_bd/g, 'τbd').replace(/tau_/g, 'τ')
    .replace(/phi_st/g, 'φst').replace(/\bphi\b/g, 'φ').replace(/\brho,/g, 'ρ')
    .replace(/<=/g, '≤').replace(/>=/g, '≥').replace(/sqrt\(/g, '√(').replace(/\bpi\b/g, 'π')
    .replace(/x10\^/g, '×10^').replace(/\^2/g, '²').replace(/\^3/g, '³').replace(/\^6/g, '⁶')
    .replace(/ x /g, ' × ').replace(/mm2/g, 'mm²').replace(/kN\.m/g, 'kN·m').replace(/m3\b/g, 'm³')
}

function digits(v: number) {
  const a = Math.abs(v)
  return a >= 100 ? 0 : a >= 10 ? 1 : a >= 1 ? 2 : 3
}

function show(v: number) {
  return v.toLocaleString('en-IN', { maximumFractionDigits: digits(v) })
}

/** Close enough for hand work: within 2%, or a rounding of the shown value. */
function isRight(answer: number, v: number) {
  return Math.abs(answer - v) <= Math.max(Math.abs(v) * 0.02, 0.5 * 10 ** -digits(v))
}

function Step({ step, n, tryIt }: { step: CalcStep; n: number; tryIt: boolean }) {
  const [answer, setAnswer] = useState('')
  const [result, setResult] = useState<'right' | 'wrong' | 'shown' | null>(null)
  // Only steps with a formula can be worked out by hand.
  const quiz = tryIt && step.value !== null && step.formula !== null
  const open = !quiz || result === 'right' || result === 'shown'
  const unit = step.unit ? pretty(step.unit) : ''
  return (
    <li className="learn-step">
      <div className="learn-head">
        <h3>{n}. {pretty(step.label)}</h3>
        {step.clause && <span className="clause">{step.clause}</span>}
      </div>
      {step.why && <p className="why">{step.why}</p>}
      {step.formula && <div className="formula">{pretty(step.formula)}</div>}
      {step.substitution && <div className="working">{step.formula && /^[\d(]/.test(step.substitution) ? '= ' : ''}{pretty(step.substitution)}</div>}
      {quiz && !open && (
        <form className="try" onSubmit={(e) => {
          e.preventDefault()
          if (answer !== '') setResult(isRight(Number(answer), step.value!) ? 'right' : 'wrong')
        }}>
          <label>
            <span className="visually-hidden">Your answer for {pretty(step.label)}</span>
            <input type="number" step="any" inputMode="decimal" placeholder="Your answer" value={answer}
              onChange={(e) => { setAnswer(e.target.value); setResult(null) }} />
          </label>
          <span className="unit">{unit}</span>
          <button type="submit">Check</button>
          <button type="button" className="secondary" onClick={() => setResult('shown')}>Show answer</button>
          <span role="status">{result === 'wrong' && <span className="error-text">Not quite. Check the units and try again.</span>}</span>
        </form>
      )}
      {open && step.value !== null && (
        <div className="answer" role={quiz ? 'status' : undefined}>
          = {show(step.value)} {unit}{result === 'right' && <span className="right"> Correct</span>}
        </div>
      )}
      {open && step.note && <p className="step-note">{pretty(step.note)}</p>}
    </li>
  )
}

export function Learn({ data }: { data: DesignResponse }) {
  const [at, setAt] = useState(0)
  const [tryIt, setTryIt] = useState(false)
  const top = useRef<HTMLElement>(null)
  const sections = data.steps
  const sec = sections[at]
  const go = (i: number) => {
    setAt(i)
    top.current?.scrollIntoView({ block: 'start' })
  }
  return (
    <section className="card learn" ref={top}>
      <div className="learn-bar">
        <label className="field">
          <span className="field-label">Part {at + 1} of {sections.length}</span>
          <span className="field-input">
            <select value={at} onChange={(e) => setAt(Number(e.target.value))}>
              {sections.map((s, i) => <option key={s.title} value={i}>{i + 1}. {s.title}</option>)}
            </select>
          </span>
        </label>
        <label className="check">
          <input type="checkbox" checked={tryIt} onChange={(e) => setTryIt(e.target.checked)} />
          <span>Hide answers, let me work them out</span>
        </label>
      </div>
      <h2>{sec.title}</h2>
      {sec.intro && <p className="intro">{sec.intro}</p>}
      <ol className="learn-steps">
        {sec.steps.map((s, i) => <Step key={`${at}-${i}-${tryIt}`} step={s} n={i + 1} tryIt={tryIt} />)}
      </ol>
      <div className="learn-nav">
        <button type="button" className="secondary" disabled={at === 0} onClick={() => go(at - 1)}>Back</button>
        <button type="button" disabled={at === sections.length - 1} onClick={() => go(at + 1)}>
          {at === sections.length - 1 ? 'Last part' : `Next: ${sections[at + 1].title}`}
        </button>
      </div>
    </section>
  )
}
