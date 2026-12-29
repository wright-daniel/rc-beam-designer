import type { BuildingDesign } from './api'
import type { Tab, Tone } from './dashboard'

/** Where a building stands. The app never says that an engineer has approved it: only an engineer can. */
export type StageKey = 'checking' | 'incomplete' | 'correct' | 'review' | 'checked'
export interface Reason { text: string; /** The step of the page and the card there that settle it. */ to?: [Tab, string?] }
export interface Status { key: StageKey; name: string; tone?: Tone; says: string; reasons: Reason[] }

const many = (n: number, one: string, more = `${one}s`) => `${n} ${n === 1 ? one : more}`

/** missing: a box is empty or marked red. wind: whether a wind speed was chosen. */
export function statusOf(design: BuildingDesign | null, { missing, wind }: { missing: boolean; wind: boolean }): Status {
  if (!design) return missing ? { key: 'incomplete', name: 'Design incomplete', tone: 'look', says: 'Something is still needed before the building can be checked. Look for the boxes marked red.', reasons: [] }
    : { key: 'checking', name: 'Checking', says: 'Every part is being checked.', reasons: [] }
  const { loads, parts } = design
  const whole = loads.whole ?? [], settle = loads.settle
  const bad = parts.filter((p) => p.state !== 'ok' && !p.estimate).length
  const wrong: Reason[] = [
    ...(bad ? [{ text: `${many(bad, 'part does', 'parts do')} not pass`, to: ['improve', 'improve'] as [Tab, string] }] : []),
    ...whole.filter((x) => x.state === 'bad').map((x) => ({ text: `${x.name}: ${x.text}`, to: ['review', 'f-checks'] as [Tab, string] })),
    ...(settle?.state === 'over' ? [{ text: `The building sinks too much or too unevenly. ${settle.text}`, to: ['improve', 'f-foundations'] as [Tab, string] }] : []),
  ]
  const { source } = loads.ground
  const open: Reason[] = [
    ...(source !== 'report' ? [{ text: { own: 'The soil strength was typed without a soil report', layers: 'The soil strength is worked out from the layers. A soil engineer must confirm it', assumed: 'The soil strength is assumed. A soil test is needed' }[source], to: ['design', 'f-soil'] as [Tab, string] }] : []),
    ...(parts.some((p) => p.estimate) ? [{ text: 'The foundation is an estimate that a test on site has to prove', to: ['improve', 'f-foundations'] as [Tab, string] }] : []),
    ...(settle && settle.state !== 'ok' && settle.state !== 'over' ? [{ text: settle.doubt ? 'Soft clay below could sink the building too much. Have it tested' : settle.state === 'none' ? 'How much the building sinks is not worked out: it needs the soil layers' : 'How much the building sinks is only partly known', to: ['design', 'f-soil'] as [Tab, string] }] : []),
    ...(!wind ? [{ text: 'The wind speed is assumed. Choose the one for your place', to: ['design', 'f-ground'] as [Tab, string] }] : []),
    ...(loads.tall.length > 1 && !loads.stairs.length ? [{ text: 'No stairs are drawn. Their opening and weight change the parts around them', to: ['design'] as [Tab] }] : []),
    ...whole.filter((x) => x.state === 'look').map((x) => ({ text: `${x.name}: ${x.text}`, to: ['review', 'f-checks'] as [Tab, string] })),
  ]
  if (wrong.length) return { key: 'correct', name: 'Needs correction', tone: 'bad', says: `${many(wrong.length, 'thing')} to put right first.`, reasons: [...wrong, ...open] }
  if (open.length) return { key: 'review', name: 'Needs review', tone: 'look', says: `No part fails. ${many(open.length, 'thing')} still to confirm.`, reasons: open }
  return { key: 'checked', name: 'Checks completed', tone: 'ok', says: 'Every check of this app passes. A structural engineer still has to review it.', reasons: [] }
}

export const LAST = 'Only a structural engineer can approve a building. The app checks what it can, and never says that it is ready to build.'
