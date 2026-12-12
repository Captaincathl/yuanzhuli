export interface AuthUser {
  id: string
  email: string
  plan: string
  created_at: string
}

export interface TokenPair {
  access_token: string
  refresh_token: string
  token_type: string
  expires_in: number
  user: AuthUser
}

export interface CodeSent {
  sent: boolean
  expires_in_seconds: number
  resend_after_seconds: number
  /** 只有后端 debug + log 发信时才出现 */
  debug_code?: string | null
}

export interface ApiErrorBody {
  code: string
  message: string
  retry_after_seconds?: number
}

export interface ResumeBasics {
  name: string
  title: string
  years: number | null
  location: string
  phone: string
  email: string
}

export interface ResumeProject {
  name: string
  role: string
  period: string
  summary: string
  highlights: string[]
}

export interface ResumeExperience {
  company: string
  title: string
  period: string
  summary: string
}

export interface ResumeEducation {
  school: string
  major: string
  degree: string
  period: string
}

export interface ResumeParsed {
  basics: ResumeBasics
  summary: string
  skills: string[]
  projects: ResumeProject[]
  experience: ResumeExperience[]
  education: ResumeEducation[]
}

export interface Resume {
  id: string
  name: string
  direction: string | null
  is_default: boolean
  parsed: Partial<ResumeParsed>
  created_at: string
  updated_at: string | null
}

export interface ResumeList {
  items: Resume[]
  limit: number
  count: number
  default_id: string | null
}

export interface ResumePayload {
  name: string
  direction?: string | null
}

export interface ResumePatch {
  name?: string
  direction?: string | null
  parsed?: ResumeParsed
  is_default?: boolean
}

export interface ParseDraft {
  parsed: ResumeParsed
  masked_text: string
  cached: boolean
  degraded: boolean
  error: string | null
}

export type JobStatus = 'todo' | 'applied' | 'interviewing'

export type JobSource = 'text' | 'image'

export interface JdParsed {
  responsibilities: string[]
  requirements: string[]
  keywords: string[]
}

export interface Job extends JdParsed {
  id: string
  company: string
  title: string
  source: JobSource
  status: JobStatus
  jd_text: string | null
  created_at: string
  updated_at: string | null
}

export interface JobList {
  items: Job[]
  limit: number
  count: number
}

export interface JobPayload {
  company: string
  title: string
  source?: JobSource
  status?: JobStatus
  jd_text?: string | null
  jd_parsed?: JdParsed
}

export interface JobPatch {
  company?: string
  title?: string
  status?: JobStatus
  jd_text?: string | null
  jd_parsed?: JdParsed
}

export interface JdDraft {
  company: string
  title: string
  responsibilities: string[]
  requirements: string[]
  keywords: string[]
  masked_text: string
  degraded: boolean
  error: string | null
}

export interface SettingsAccount {
  id: string
  email: string
  plan: string
  created_at: string
  email_verified_at: string | null
}

export interface SettingsQuota {
  limit: number
  remaining: number
  /** 带时区的 ISO 时间（上海本地次日 00:00） */
  resets_at: string
}

export interface SettingsPreferences {
  mask_company_names: boolean
}

export interface AppSettings {
  account: SettingsAccount
  quota: SettingsQuota
  preferences: SettingsPreferences
}

export interface PreviewMessage {
  role: string
  content: string
}

export interface OutboundPreview {
  purpose: string
  model: string
  messages: PreviewMessage[]
  placeholders: string[]
  note: string
}


export type QuestionDirection = 'backend' | 'frontend' | 'fullstack' | 'general'

export type QuestionKind = 'bagu' | 'scenario'

export type PracticeResult = 'known' | 'unknown'

/** 题目本身。刻意没有 reference_points——要点是另一次请求，先答后看。 */
export interface Question {
  id: string
  direction: QuestionDirection
  kind: QuestionKind
  difficulty: number
  stem: string
}

export interface QuestionList {
  items: Question[]
  count: number
  /** 上架题目总数：0 表示题库没铺满，不是筛不到 */
  total: number
}

export interface PracticeRecord {
  id: string
  question_id: string
  result: PracticeResult
  created_at: string
}

export interface RecordedItem extends PracticeRecord {
  stem: string
  direction: QuestionDirection
  kind: QuestionKind
}

export interface PracticeProgress {
  date: string
  done: number
  target: number
  remaining: number
  reached: boolean
}

/** 计划里的题：只有题面。要点仍然要单独去刷题页取。 */
export interface PlanQuestion {
  id: string
  direction: QuestionDirection
  kind: QuestionKind
  difficulty: number
  stem: string
}

/** 计划里的一天；今天的任务也是这样一行，只是它不在 7 天窗口里。 */
export interface PlanDay {
  date: string
  done: boolean
  answered: number
  questions: PlanQuestion[]
}

export interface StudyPlan {
  id: string
  status: 'active' | 'done'
  days: PlanDay[]
}

/** 计划页与工作台都只读这一份快照：没计划、没今日任务都是正常状态，不是错误。 */
export interface PlanSnapshot {
  plan: StudyPlan | null
  today: PlanDay | null
  progress: PracticeProgress
}