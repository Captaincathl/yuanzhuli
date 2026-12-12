import axios from 'axios'

import { api, refreshAccessToken } from './client'
import { getAccessToken } from './tokens'

export type SessionStatus = 'ongoing' | 'finished' | 'abandoned'

export type TurnQuality = 'answered' | 'too_short' | 'unknown' | 'off_topic' | 'skipped'

export interface QuotaSnapshot {
  limit: number
  remaining: number
  resets_at: string
}

export interface SessionPoint {
  idx: number
  label: string
  dimension: 'project_depth' | 'technical' | 'communication'
  target_layers: number
  layers_used: number
  evidence_state: 'pending' | 'resolved'
}

export interface SessionTurn {
  idx: number
  question: string
  answer: string | null
  quality: TurnQuality | null
  dimension: string | null
  score: number | null
  structure_score: number | null
  evidence: string[]
  insufficient: boolean
  hint_used: boolean
  created_at: string
}

export interface SessionResumeRef {
  id: string | null
  name: string | null
  direction: string | null
}

export interface SessionJobRef {
  id: string | null
  company: string
  title: string
}

export interface InterviewSession {
  id: string
  mode: string
  strength: 'quick' | 'standard'
  status: SessionStatus
  rounds_used: number
  round_budget: number
  min_rounds: number
  scoring_version: string
  incomplete: boolean
  current_question: string | null
  current_point_idx: number | null
  current_hint: string | null
  hint_used: boolean
  started_at: string
  last_activity_at: string
  ended_at: string | null
  expires_at: string
  points: SessionPoint[]
  turns: SessionTurn[]
  resume: SessionResumeRef | null
  job: SessionJobRef
  quota: QuotaSnapshot
}

export interface SessionOverview {
  ongoing: InterviewSession[]
  recent: InterviewSession[]
  quota: QuotaSnapshot
}

export interface HintResult {
  session: InterviewSession
  hint: string
}

export interface StartSessionPayload {
  job_id: string
  resume_id?: string | null
  mode?: string
  strength?: 'quick' | 'standard'
}

export type SessionEvent =
  | { type: 'turn.accepted'; turn: SessionTurn; session: InterviewSession }
  | { type: 'score.pending'; turn_idx: number }
  | { type: 'question.delta'; text: string }
  | { type: 'question.done'; question: string | null; session: InterviewSession }
  | { type: 'session.finished'; session: InterviewSession }
  | {
      type: 'error'
      code: string
      message: string
      retryable?: boolean
      remaining_rounds?: number
    }

export class SessionError extends Error {
  readonly code: string
  readonly status: number
  readonly retryAfterSeconds: number | null
  readonly remainingRounds: number | null
  readonly resetsAt: string | null

  constructor(
    message: string,
    code: string,
    options: {
      status?: number
      retryAfterSeconds?: number | null
      remainingRounds?: number | null
      resetsAt?: string | null
    } = {},
  ) {
    super(message)
    this.name = 'SessionError'
    this.code = code
    this.status = options.status ?? 0
    this.retryAfterSeconds = options.retryAfterSeconds ?? null
    this.remainingRounds = options.remainingRounds ?? null
    this.resetsAt = options.resetsAt ?? null
  }
}

interface ErrorPayload {
  code?: string
  message?: string
  retry_after_seconds?: number
  remaining_rounds?: number
  resets_at?: string
}

export function sessionErrorOf(error: unknown): SessionError {
  if (error instanceof SessionError) return error
  if (axios.isAxiosError(error)) {
    const payload = error.response?.data as ErrorPayload | undefined
    return new SessionError(
      payload?.message ?? (error.response ? '这次请求没成功，请重试' : '服务暂时不可用，请稍后再试'),
      payload?.code ?? 'request_failed',
      {
        status: error.response?.status ?? 0,
        retryAfterSeconds: payload?.retry_after_seconds ?? null,
        remainingRounds: payload?.remaining_rounds ?? null,
        resetsAt: payload?.resets_at ?? null,
      },
    )
  }
  if (error instanceof Error && error.message) {
    return new SessionError(error.message, 'network_error')
  }
  return new SessionError('服务暂时不可用，请稍后再试', 'network_error')
}

export async function fetchOverview(): Promise<SessionOverview> {
  const { data } = await api.get<SessionOverview>('/sessions/overview')
  return data
}

export async function startSession(payload: StartSessionPayload): Promise<InterviewSession> {
  const { data } = await api.post<InterviewSession>('/sessions', payload, { timeout: 60000 })
  return data
}

export async function fetchSession(id: string): Promise<InterviewSession> {
  const { data } = await api.get<InterviewSession>(`/sessions/${id}`)
  return data
}

export async function requestHint(id: string): Promise<HintResult> {
  const { data } = await api.post<HintResult>(`/sessions/${id}/hint`, {}, { timeout: 60000 })
  return data
}

export async function endSession(id: string): Promise<InterviewSession> {
  const { data } = await api.post<InterviewSession>(`/sessions/${id}/end`)
  return data
}

export async function answerSession(
  id: string,
  answer: string,
  onEvent: (event: SessionEvent) => void,
  signal?: AbortSignal,
): Promise<void> {
  await streamEvents(`/sessions/${id}/answer`, { answer }, onEvent, signal)
}

export async function skipQuestion(
  id: string,
  onEvent: (event: SessionEvent) => void,
  signal?: AbortSignal,
): Promise<void> {
  await streamEvents(`/sessions/${id}/skip`, {}, onEvent, signal)
}

export async function regenerateQuestion(
  id: string,
  onEvent: (event: SessionEvent) => void,
  signal?: AbortSignal,
): Promise<void> {
  await streamEvents(`/sessions/${id}/question`, {}, onEvent, signal)
}

async function streamEvents(
  path: string,
  body: Record<string, unknown>,
  onEvent: (event: SessionEvent) => void,
  signal?: AbortSignal,
): Promise<void> {
  const send = (token: string | null): Promise<Response> => {
    const headers: Record<string, string> = { 'Content-Type': 'application/json' }
    if (token) headers.Authorization = `Bearer ${token}`
    return fetch(`/api${path}`, {
      method: 'POST',
      headers,
      body: JSON.stringify(body),
      signal,
    })
  }

  let response: Response
  try {
    response = await send(getAccessToken())
    // 流式请求绕过了 axios 拦截器：401 时自己换一次令牌，避免长会话中途失效。
    if (response.status === 401 && (await refreshAccessToken())) {
      response = await send(getAccessToken())
    }
  } catch (error) {
    if (error instanceof DOMException && error.name === 'AbortError') throw error
    throw new SessionError('连接中断了，已答内容不会丢，可以重试', 'network_error')
  }

  if (!response.ok) {
    const payload = (await response.json().catch(() => null)) as ErrorPayload | null
    throw new SessionError(
      payload?.message ?? '这次请求没成功，请重试',
      payload?.code ?? 'request_failed',
      {
        status: response.status,
        retryAfterSeconds: payload?.retry_after_seconds ?? null,
        remainingRounds: payload?.remaining_rounds ?? null,
        resetsAt: payload?.resets_at ?? null,
      },
    )
  }
  if (!response.body) {
    throw new SessionError('浏览器不支持流式响应，请换一个浏览器', 'stream_unsupported')
  }

  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  while (true) {
    const { done, value } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true }).replace(/\r\n/g, '\n')
    let boundary = buffer.indexOf('\n\n')
    while (boundary >= 0) {
      const block = buffer.slice(0, boundary)
      buffer = buffer.slice(boundary + 2)
      const event = parseBlock(block)
      if (event) onEvent(event)
      boundary = buffer.indexOf('\n\n')
    }
  }
  buffer += decoder.decode().replace(/\r\n/g, '\n')
  const tail = parseBlock(buffer)
  if (tail) onEvent(tail)
}

function parseBlock(block: string): SessionEvent | null {
  let name = ''
  const data: string[] = []
  for (const line of block.split('\n')) {
    if (line.startsWith('event:')) {
      name = line.slice('event:'.length).trim()
    } else if (line.startsWith('data:')) {
      data.push(line.slice('data:'.length).trimStart())
    }
  }
  if (!name) return null
  try {
    return { ...(JSON.parse(data.join('\n')) as Record<string, unknown>), type: name } as SessionEvent
  } catch {
    return null
  }
}
