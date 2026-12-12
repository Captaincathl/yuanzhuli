import { api } from './client'
import type {
  PlanDay,
  PlanSnapshot,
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

/** 计划与今天的任务。没计划、没今日任务都是正常空状态，不抛错。 */
export async function fetchPlan(): Promise<PlanSnapshot> {
  const { data } = await api.get<PlanSnapshot>('/practice/plan')
  return data
}

/** 生成（或复用）7 天计划，并把今天的三个题一并写出来。幂等，重复点不会换题。 */
export async function createPlan(): Promise<PlanSnapshot> {
  const { data } = await api.post<PlanSnapshot>('/practice/plan')
  return data
}

export async function setDayDone(date: string, done: boolean): Promise<PlanDay> {
  const { data } = await api.patch<PlanDay>(`/practice/plan/days/${date}`, { done })
  return data
}

export type { Question }
