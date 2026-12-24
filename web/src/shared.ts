import limits from '../../input_limits.json'
import { ApiError, IN_BROWSER } from './api'
import type { Member, ReportMeta, Status } from './api'

export type Form = Record<string, string>

/** [lowest, highest, unit] for each number typed in; the engine uses the same file. */
export type Limits = Record<string, (string | number)[]>
export const LIMITS: Record<Member | 'building', Limits> = limits

/** Common IS 1786 bar sizes, mm. */
export const BARS = [8, 10, 12, 16, 20, 25, 32]
export const CONCRETE = [15, 20, 25, 30, 35, 40, 45, 50]
export const STEEL = [250, 415, 500, 550]

export const EXPOSURE: Record<string, string> = {
  mild: 'Mild (dry, indoors)',
  moderate: 'Moderate (sheltered from heavy rain)',
  severe: 'Severe (heavy rain, wetting and drying)',
  very_severe: 'Very severe (sea spray)',
  extreme: 'Extreme (tidal zone, chemicals)',
}

export const STATUS_LABEL: Record<Status, string> = {
  SAFE: 'Safe',
  UNSAFE: 'Unsafe',
  'DETAILING REQUIRED': 'Detailing required',
  'NOT EVALUATED': 'Not evaluated',
}

export function statusClass(s: Status) {
  return s === 'SAFE' ? 'ok' : s === 'UNSAFE' ? 'bad' : s === 'DETAILING REQUIRED' ? 'warn' : 'muted'
}

export function fmt(n: number | null | undefined, digits = 1) {
  if (n === null || n === undefined || Number.isNaN(n)) return '—'
  return n.toLocaleString('en-IN', { maximumFractionDigits: digits, minimumFractionDigits: 0 })
}

/** Props of a member's page. Forms are kept by App so a reload can restore them. */
export interface PageProps {
  saved?: { form?: Form; meta?: ReportMeta }
  onChange: (s: { form: Form; meta: ReportMeta }) => void
  loadingEngine: boolean
  /** Is this the page on screen? Keys go to it. */
  active: boolean
  /** Where the loads in the form came from. */
  note?: string
  onSave: () => void
  onSend: (to: Member, change: (form: Form) => Form, note: string, fresh: boolean) => void
}

/** Sort a failed design into messages beside fields and one general message. */
export function readErrors(err: unknown, known: Form): { fields: Record<string, string>; general: string | null } {
  if (!(err instanceof ApiError)) {
    return {
      fields: {},
      general: IN_BROWSER
        ? 'The design engine could not start in this browser. Reload the page to try again.'
        : 'Could not reach the design server. Is the API running?',
    }
  }
  const fields: Record<string, string> = {}
  const other: string[] = []
  for (const f of err.fields) {
    if (f.field && f.field in known) fields[f.field] = f.message
    else other.push(f.message)
  }
  return { fields, general: other.length ? other.join(' ') : null }
}

/** "₹4,300 more than now", or what it saves. */
export function costChange(more: number | null) {
  if (more === null) return ''
  if (Math.abs(more) < 1) return 'costs the same as now'
  return more > 0 ? `₹${fmt(more, 0)} more than now` : `₹${fmt(-more, 0)} less than now`
}

/** The moments that act together with those of the other direction, when a frame analysis gave them. */
export const withs = (f: Form) => ({
  ...(f.eqMxWith !== '' && f.eqMxWith != null ? { mxWith: Number(f.eqMxWith) } : {}), ...(f.eqMyWith !== '' && f.eqMyWith != null ? { myWith: Number(f.eqMyWith) } : {}),
})
