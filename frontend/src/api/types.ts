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

export interface Resume {
  id: string
  name: string
  direction: string | null
  is_default: boolean
  parsed: Record<string, unknown>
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
  parsed?: Record<string, unknown>
}

export interface ResumePatch {
  name?: string
  direction?: string | null
  parsed?: Record<string, unknown>
  is_default?: boolean
}

