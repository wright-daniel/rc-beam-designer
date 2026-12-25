import type { Basis } from './api'

/** Where a value came from, in words. */
export const SOURCES: Record<Basis['rows'][number]['from'], string> = { report: 'Soil report', input: 'Your input', worked: 'Worked out', code: 'Indian Standard', assumed: 'Assumed by the app' }
export const STATUS: Record<Basis['codes'][number]['status'], string> = { checked: 'Compared', confirm: 'To confirm' }
