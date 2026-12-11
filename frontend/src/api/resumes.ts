import { api } from './client'
import type { Resume, ResumeList, ResumePatch, ResumePayload } from './types'

export async function fetchResumes(): Promise<ResumeList> {
  const { data } = await api.get<ResumeList>('/resumes')
  return data
}

export async function createResume(payload: ResumePayload): Promise<Resume> {
  const { data } = await api.post<Resume>('/resumes', payload)
  return data
}

export async function patchResume(id: string, payload: ResumePatch): Promise<Resume> {
  const { data } = await api.patch<Resume>(`/resumes/${id}`, payload)
  return data
}

export async function copyResume(id: string): Promise<Resume> {
  const { data } = await api.post<Resume>(`/resumes/${id}/copy`)
  return data
}

export async function deleteResume(id: string): Promise<void> {
  await api.delete(`/resumes/${id}`)
}
