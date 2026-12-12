import { api } from './client'
import type {
  PracticeProgress,
  PracticeResult,
  Question,
  QuestionDirection,
  QuestionKind,
  QuestionList,
  RecordedItem,
} from './types'

export const DIRECTION_LABELS: Record<QuestionDirection, string> = {
  backend: '后端',
  frontend: '前端',
  fullstack: '全栈',
  general: '通用',
}

export const KIND_LABELS: Record<QuestionKind, string> = {
  bagu: '八股',
  scenario: '场景',
}

export const DIFFICULTY_LABELS: Record<number, string> = {
  1: '基础',
  2: '进阶',
  3: '深入',
}

export const RESULT_LABELS: Record<PracticeResult, string> = {
  known: '会',
  unknown: '不会',
}

export interface QuestionFilter {
  direction?: QuestionDirection | ''
  kind?: QuestionKind | ''
  difficulty?: number | ''
}

export async function fetchQuestions(filter: QuestionFilter = {}): Promise<QuestionList> {
  const params: Record<string, string | number> = {}
  if (filter.direction) params.direction = filter.direction
  if (filter.kind) params.kind = filter.kind
  if (filter.difficulty) params.difficulty = filter.difficulty
  const { data } = await api.get<QuestionList>('/practice/questions', { params })
  return data
}

/** 要点单独取：这一步才把答案交给客户端，列表接口始终不带。 */
export async function fetchPoints(questionId: string): Promise<string[]> {
  const { data } = await api.get<{ id: string; points: string[] }>(
    `/practice/questions/${questionId}/points`,
  )
  return data.points
}

export async function recordPractice(
  questionId: string,
  result: PracticeResult,
): Promise<void> {
  await api.post('/practice/records', { question_id: questionId, result })
}

export async function fetchRecords(limit = 20): Promise<RecordedItem[]> {
  const { data } = await api.get<{ items: RecordedItem[] }>('/practice/records', {
    params: { limit },
  })
  return data.items
}

export async function fetchProgress(): Promise<PracticeProgress> {
  const { data } = await api.get<PracticeProgress>('/practice/progress')
  return data
}

export type { Question }
