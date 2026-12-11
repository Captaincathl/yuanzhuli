import type { ParseDraft, ResumeParsed, ResumeProject } from './types'
import { api } from './client'

export function emptyParsed(): ResumeParsed {
  return {
    basics: { name: '', title: '', years: null, location: '', phone: '', email: '' },
    summary: '',
    skills: [],
    projects: [],
    experience: [],
    education: [],
  }
}

/** 后端对“未解析”的档案返回 {}；编辑表单需要完整形状，这里补齐。 */
export function normalizeParsed(raw: Partial<ResumeParsed> | null | undefined): ResumeParsed {
  const empty = emptyParsed()
  if (!raw) return empty
  return {
    basics: { ...empty.basics, ...(raw.basics ?? {}) },
    summary: raw.summary ?? '',
    skills: [...(raw.skills ?? [])],
    projects: (raw.projects ?? []).map(
      (item): ResumeProject => ({
        name: item.name ?? '',
        role: item.role ?? '',
        period: item.period ?? '',
        summary: item.summary ?? '',
        highlights: [...(item.highlights ?? [])],
      }),
    ),
    experience: (raw.experience ?? []).map((item) => ({
      company: item.company ?? '',
      title: item.title ?? '',
      period: item.period ?? '',
      summary: item.summary ?? '',
    })),
    education: (raw.education ?? []).map((item) => ({
      school: item.school ?? '',
      major: item.major ?? '',
      degree: item.degree ?? '',
      period: item.period ?? '',
    })),
  }
}

export function hasParsedContent(raw: Partial<ResumeParsed> | null | undefined): boolean {
  if (!raw) return false
  const basics = raw.basics
  if (basics && Object.values(basics).some((value) => value !== '' && value !== null)) return true
  if (raw.summary) return true
  return Boolean(
    raw.skills?.length || raw.projects?.length || raw.experience?.length || raw.education?.length,
  )
}

export function splitSkills(text: string): string[] {
  const seen = new Set<string>()
  const skills: string[] = []
  for (const part of text.split(/[,，、;；\n]+/)) {
    const skill = part.trim()
    if (skill && !seen.has(skill)) {
      seen.add(skill)
      skills.push(skill)
    }
  }
  return skills
}

export async function parseResume(id: string, text: string): Promise<ParseDraft> {
  const { data } = await api.post<ParseDraft>(
    '/resumes/parse',
    { resume_id: id, text },
    { timeout: 60000 },
  )
  return data
}
