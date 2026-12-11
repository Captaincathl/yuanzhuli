import { api } from './client'
import type { JdDraft, Job, JobList, JobPatch, JobPayload, JobStatus } from './types'

export const JOB_STATUS_LABELS: Record<JobStatus, string> = {
  todo: '待投',
  applied: '已投',
  interviewing: '面试中',
}

export const JOB_STATUSES: JobStatus[] = ['todo', 'applied', 'interviewing']

export async function fetchJobs(): Promise<JobList> {
  const { data } = await api.get<JobList>('/jobs')
  return data
}

export async function createJob(payload: JobPayload): Promise<Job> {
  const { data } = await api.post<Job>('/jobs', payload)
  return data
}

export async function patchJob(id: string, payload: JobPatch): Promise<Job> {
  const { data } = await api.patch<Job>(`/jobs/${id}`, payload)
  return data
}

export async function deleteJob(id: string): Promise<void> {
  await api.delete(`/jobs/${id}`)
}

export async function parseJd(text: string): Promise<JdDraft> {
  const { data } = await api.post<JdDraft>('/jobs/parse', { text }, { timeout: 60000 })
  return data
}
