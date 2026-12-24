import type { Member, ReportMeta } from './api'
import type { Form } from './shared'

/** One saved design. */
/** The pages: one per member, and the whole building. */
export type PageName = Member | 'building'

export interface Item { member: PageName; form: Form; meta: ReportMeta }

export const PAGE_NAMES: PageName[] = ['building', 'beam', 'slab', 'column', 'footing', 'wall']
export const FILE_KIND = 'rc-design-suite'
export const title = (m: string) => m === 'wall' ? 'Retaining wall' : m[0].toUpperCase() + m.slice(1)
export const sameItem = (a: Item, member: PageName, mark?: string) => a.member === member && a.meta.member === mark

/** Only text goes into a form, whatever the file holds. */
function strings(x: unknown): Record<string, string> {
  return x && typeof x === 'object' ? Object.fromEntries(Object.entries(x).filter(([, v]) => typeof v === 'string')) as Record<string, string> : {}
}

/** Saved designs from a file or from this browser; anything unreadable is dropped. */
export function readItems(x: unknown): Item[] {
  if (!Array.isArray(x)) return []
  return x.filter((i) => i && PAGE_NAMES.includes(i.member) && strings(i.meta).member)
    .map((i) => ({ member: i.member, form: strings(i.form), meta: strings(i.meta) }))
}
