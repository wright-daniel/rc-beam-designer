// The four pressures of the soil, which are easily mixed up: where it gives way,
// what is safe for its strength, what is safe for sinking, and what the soil
// engineer advised. Each net (over the earth dug out) and whole, in kN/m².

import type { BuildingLoads } from './api'

export interface Pressure { name: string; net: number | null; whole: number | null; from: string; used: boolean; note?: string }

export function pressures(loads: BuildingLoads): { rows: Pressure[]; footing: string; note: string } | null {
  const look = loads.bearing, { ground } = loads
  const own = ground.source === 'report' || ground.source === 'own'
  const worst = look?.rows.length ? look.rows.reduce((a, b) => (b.press / b.safe > a.press / a.safe ? b : a)) : null
  if (!worst && !own) return null
  const rows: Pressure[] = []
  if (worst) {
    const at = `${worst.bore}, layer ${worst.layer}`, { earth } = worst
    rows.push({ name: 'The soil gives way at', net: worst.atFailure, whole: worst.atFailure + earth, from: `Worked out, IS 6403 (${at})`, used: false, note: 'Never design with this one.' },
      { name: 'Safe for its strength', net: worst.strength, whole: worst.strength + earth, from: 'A third of the one above', used: false },
      { name: 'Safe for sinking', net: worst.sinking, whole: worst.sinking === null ? null : worst.sinking + earth, from: worst.sinking === null ? 'Not known: values are missing' : 'Worked out, IS 8009 and IS 1904', used: false, note: worst.open ? 'Part of the ground is not counted, so it can be less.' : undefined })
  }
  if (own) {
    const net = ground.typed ?? null
    rows.push({ name: ground.source === 'report' ? 'Advised by the soil engineer' : 'Typed by you', net, whole: ground.sbc, from: ground.source === 'report' ? 'Your soil report' : 'Not from a soil report', used: true })
  } else rows.push({ name: ground.source === 'layers' ? 'Estimate for all the footings' : 'Assumed by the app', net: null, whole: ground.sbc, from: ground.source === 'layers' ? 'The smaller safe one, for all sizes' : 'A usual value for this kind of soil', used: true })
  if (ground.source !== 'report') rows.push({ name: 'Advised by the soil engineer', net: null, whole: null, from: 'Not given', used: false })
  const least = worst && worst.safe
  const note = !worst ? '' : ground.source !== 'report' ? 'The figure of a soil engineer goes before all of these.'
    : ground.sbc > least! ? `The soil report allows ${ground.sbc} kN/m², more than the ${least} worked out here. The report goes before the app, but ask the soil engineer why.`
      : `The soil report allows ${ground.sbc} kN/m², no more than the ${least} worked out here. The report is used.`
  return { rows, footing: worst ? worst.id.split('/')[0] : '', note }
}
