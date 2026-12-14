export type Status = 'SAFE' | 'UNSAFE' | 'DETAILING REQUIRED' | 'NOT EVALUATED'

export interface BeamInput {
  b: number
  D: number
  cover: number
  mainBarDia: number
  fck: number
  fy: number
  mu: number
  vu?: number
  stirrupDia?: number
  stirrupLegs?: number
  stirrupFy?: number
  dPrime?: number
  span?: number
  supportType?: 'simply_supported' | 'continuous' | 'cantilever'
  supportWidth?: number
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
  shear?: { notation: string; tauV: number; tauC: number; tauCMax: number; fyv: number } | null
  providedSection?: { dProvided: number; astProvided: number; ascProvided: number; xu: number; xuMax: number; muR: number }
}

export interface Recommendation {
  title: string
  status: Status
  detail?: string
  actions?: [string, string][]
}

export interface BeamResponse {
  meta: { engine: string; code: string }
  input: BeamInput
  result: BeamResult
  notes: { category: string; text: string }[]
  recommendations: Recommendation[]
  svg: string | null
}

export class ApiError extends Error {
  fields: { field: string | null; message: string }[]
  constructor(fields: { field: string | null; message: string }[]) {
    super(fields.map((f) => f.message).join('; '))
    this.fields = fields
  }
}

export async function designBeam(input: BeamInput): Promise<BeamResponse> {
  const res = await fetch('/api/beam/design', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(input),
  })
  if (res.ok) return res.json()
  const body = await res.json().catch(() => null)
  const detail = body?.detail
  if (Array.isArray(detail)) {
    throw new ApiError(
      detail.map((d: { field?: string | null; loc?: string[]; msg?: string; message?: string }) => ({
        field: d.field ?? (d.loc ? String(d.loc[d.loc.length - 1]) : null),
        message: d.message ?? d.msg ?? 'Invalid value',
      })),
    )
  }
  throw new ApiError([{ field: null, message: `Server error (${res.status}). Is the API running?` }])
}
