export type Status = 'SAFE' | 'UNSAFE' | 'DETAILING REQUIRED' | 'NOT EVALUATED'

export interface BeamInput {
  b: number
  D: number
  cover: number
  mainBarDia: number
  fck: number
  fy: number
  mu?: number
  vu?: number
  tu?: number
  stirrupDia?: number
  stirrupLegs?: number
  stirrupFy?: number
  dPrime?: number
  span?: number
  supportType?: 'simply_supported' | 'continuous' | 'cantilever'
  supportWidth?: number
  ductile?: boolean
  exposure?: 'mild' | 'moderate' | 'severe' | 'very_severe' | 'extreme'
  loads?: { dead: number; live: number; selfWeight: boolean; torsion?: number; spanPosition?: 'end' | 'interior' }
  sectionType?: 'rectangular' | 'T' | 'L'
  Df?: number
  bf?: number
}

export interface Check {
  name: string
  shortName?: string
  required: number | null
  provided: number | null
  status: Status
  unit?: string
  comparator?: string
  note?: string
  message?: string
  recommendation?: string
}

export interface BarSelection {
  fits: boolean
  notation: string | null
  totalArea: number
  layerCount: number | null
  selectionNote?: string
}

export interface BeamResult {
  verdict: Status
  verdictReason: string
  isDoubly: boolean
  d: number
  muLim: number
  astTotal: number
  asc: number
  xu: number
  xuMax: number
  checks: Record<string, Check>
  verdictBreakdown: { label: string; status: Status }[]
  tensionBars?: BarSelection
  compressionBars?: BarSelection
  topBars?: BarSelection
  flange?: { type: 'T' | 'L'; bw: number; bf: number; Df: number; bfCode: number | null; governs: string }
  flangeNote?: string
  torsion?: { tu: number; mt: number; me1: number; me2: number; ve: number }
  sideFaceBars?: { notation: string; required: number; area: number }
  designSection?: string
  loads?: {
    deadLoad: number; liveLoad: number; selfWeight: number; gk: number; qk: number; wu: number
    muSagging: number; muHogging: number; vu: number; designShear: number
    capacityShear?: { vu: number; gravityShear: number; swayShear: number }
  }
  supportSection?: {
    mu: number; torsion?: { me1: number } | null; label: string; verdict: Status; verdictReason?: string; astTotal: number
    topBars?: BarSelection; bottomBars?: BarSelection
    providedSection?: { muR: number; xu: number; xuMax: number; dProvided: number }
  }
  ductile?: { code: string; notation: string; endSpacing: number; midSpacing: number; endZoneLength: number; advisories: string[] }
  shear?: { notation: string; tauV: number; tauC: number; tauCMax: number; fyv: number } | null
  providedSection?: { dProvided: number; astProvided: number; ascProvided: number; xu: number; xuMax: number; muR: number }
}

export interface Recommendation {
  title: string
  status: Status
  detail?: string
  actions?: [string, string][]
}

export interface CalcStep {
  key: string | null
  label: string
  formula: string | null
  substitution: string | null
  value: number | null
  unit: string
  clause: string | null
  note: string | null
  /** Plain-language reason for the step (Learn mode). */
  why: string | null
}

export interface CalcSection {
  title: string
  intro: string | null
  steps: CalcStep[]
}

export interface BbsRow {
  mark: string
  description: string
  shapeDims: string
  dia: number
  count: number
  cuttingLength: number
  totalLength: number
  weight: number
  note: string
}

export interface Bbs {
  rows: BbsRow[]
  totalWeight: number
  weightByDia: { dia: number; weight: number }[]
  assumptions: string[]
}

export interface ReportMeta {
  project?: string
  member?: string
  preparedBy?: string
}

export interface BeamResponse {
  meta: { engine: string; code: string }
  input: BeamInput
  result: BeamResult
  notes: { category: string; text: string }[]
  recommendations: Recommendation[]
  steps: CalcSection[]
  bbs: Bbs | null
  svg: string | null
}

export class ApiError extends Error {
  fields: { field: string | null; message: string }[]
  constructor(fields: { field: string | null; message: string }[]) {
    super(fields.map((f) => f.message).join('; '))
    this.fields = fields
  }
}

/** True when the page runs the engine itself (the in-browser build) instead of calling the API. */
export const IN_BROWSER = import.meta.env.VITE_ENGINE === 'browser'

async function inBrowser<T>(fn: 'rc_design', ...args: string[]): Promise<T> {
  const { callEngine } = await import('./engine')
  const reply = await callEngine<T>(fn, ...args)
  if (!reply.ok) throw new ApiError(reply.errors)
  return reply.data
}

export async function designBeam(input: BeamInput): Promise<BeamResponse> {
  if (IN_BROWSER) return inBrowser<BeamResponse>('rc_design', JSON.stringify(input))
  const res = await fetch('/api/beam/design', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(input),
  })
  if (res.ok) return res.json()
  throw await errorFrom(res)
}

async function errorFrom(res: Response): Promise<ApiError> {
  const body = await res.json().catch(() => null)
  const detail = body?.detail
  if (Array.isArray(detail)) {
    return new ApiError(
      detail.map((d: { field?: string | null; loc?: string[]; msg?: string; message?: string }) => ({
        field: d.field ?? (d.loc ? String(d.loc[d.loc.length - 1]) : null),
        message: d.message ?? d.msg ?? 'Invalid value',
      })),
    )
  }
  return new ApiError([{ field: null, message: `Server error (${res.status}). Is the API running?` }])
}

/** Ask the server for the PDF report or Excel BBS and save it in the browser. */
export async function downloadExport(kind: 'report.pdf' | 'bbs.xlsx', beam: BeamInput, meta: ReportMeta, shown?: BeamResponse) {
  if (IN_BROWSER) {
    // The in-browser build makes the files in the page, from the design on screen.
    const data = shown ?? (await designBeam(beam))
    const [{ buildReportPdf, buildBbsXlsx }, { saveFile }] = await Promise.all([import('./browserExports'), import('./engine')])
    const file = kind === 'report.pdf' ? await buildReportPdf(data, meta) : await buildBbsXlsx(data, meta)
    return saveFile(file.filename, file.bytes)
  }
  const res = await fetch(`/api/beam/${kind}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ beam, meta }),
  })
  if (!res.ok) throw await errorFrom(res)
  const blob = await res.blob()
  const match = /filename="([^"]+)"/.exec(res.headers.get('Content-Disposition') ?? '')
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = match?.[1] ?? kind
  document.body.appendChild(a)
  a.click()
  a.remove()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}
