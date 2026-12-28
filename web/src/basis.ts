import type { Basis } from './api'

/** Where a value came from, in words. */
export const SOURCES: Record<Basis['rows'][number]['from'], string> = { report: 'Soil report', input: 'Your input', worked: 'Worked out', code: 'Indian Standard', assumed: 'Assumed by the app' }
export const STATUS: Record<Basis['codes'][number]['status'], string> = { checked: 'Compared with the print', partly: 'Compared, partly used', confirm: 'To confirm' }

/** "3.20", without false precision where there is far more than enough. */
export const timesSafe = (v: number) => (v >= 10 ? 'over 10' : (Math.floor(v * 100) / 100).toFixed(2))
