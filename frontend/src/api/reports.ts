import { api } from './client'

export interface ReportEvidence {
  round: number
  quote: string
  question: string
}

export interface ReportDimension {
  dimension: 'project_depth' | 'technical' | 'communication'
  label: string
  score: number | null
  turn_count: number
  insufficient: boolean
  conclusion: string
  evidence: ReportEvidence[]
}

export interface ReportTotal {
  score: number | null
  dimension_count: number
  note: string
}

export interface ReportCoverage {
  idx: number
  label: string
  dimension: string
  dimension_label: string
  rounds: number
  layers_used: number
  target_layers: number
  resolved: boolean
}

export interface ReportInsufficientTurn {
  round: number
  question: string
  reason: string
  note: string
}

export interface ReportTurn {
  round: number
  question: string
  answer: string
  quality: string
  dimension: string | null
  score: number | null
  structure_score: number | null
  evidence: string[]
  insufficient: boolean
  comment: string
}

export interface ReportSession {
  id: string
  mode: string
  strength: 'quick' | 'standard'
  status: string
  rounds_used: number
  round_budget: number
  min_rounds: number
  scoring_version: string
  incomplete: boolean
  started_at: string
  ended_at: string | null
  resume: { id: string | null; name: string | null; direction: string | null } | null
  job: { id: string | null; company: string; title: string }
}

export interface DebriefReport {
  session: ReportSession
  scoring_version: string
  session_status: string
  incomplete: boolean
  narrative_source: 'model' | 'basic'
  generated_at: string
  total: ReportTotal
  dimensions: ReportDimension[]
  coverage: ReportCoverage[]
  insufficient_turns: ReportInsufficientTurn[]
  turns: ReportTurn[]
  actions: string[]
  weak_dimensions: string[]
}

export async function fetchReport(sessionId: string): Promise<DebriefReport> {
  // 第一次回看要现算报告并等一次模型叙述，给到 60 秒；模型超时会先出基础结论。
  const { data } = await api.get<DebriefReport>(`/sessions/${sessionId}/report`, {
    timeout: 60000,
  })
  return data
}
