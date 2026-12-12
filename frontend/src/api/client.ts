import axios, { type AxiosError, type InternalAxiosRequestConfig } from 'axios'

import { getAccessToken, getRefreshToken, notifySessionExpired, setTokens } from './tokens'
import type { TokenPair } from './types'

export const api = axios.create({
  baseURL: '/api',
  timeout: 15000,
})

api.interceptors.request.use((config) => {
  const token = getAccessToken()
  if (token) {
    config.headers.set('Authorization', `Bearer ${token}`)
  }
  return config
})

type RetryConfig = InternalAxiosRequestConfig & { _retry?: boolean }

// 刷新是单飞的：同一个标签页里并发的 401 只触发一次 /auth/refresh。
let refreshInFlight: Promise<boolean> | null = null

// 跨标签页也必须串行：否则后到的标签页会拿已被轮换的旧令牌去刷新，
// 服务端会判定令牌重放并作废整条链，用户被无故踢下线。
const REFRESH_LOCK = 'yz-refresh-token'

async function refreshOnce(startedWith: string | null): Promise<boolean> {
  // 等锁期间另一个标签页可能已经刷新过：直接采用它的结果，不再轮换。
  const latest = getRefreshToken()
  if (!latest) return false
  if (latest !== startedWith) return true

  try {
    const { data } = await axios.post<TokenPair>('/api/auth/refresh', {
      refresh_token: latest,
    })
    setTokens({ accessToken: data.access_token, refreshToken: data.refresh_token })
    return true
  } catch {
    return false
  }
}

async function refreshSession(): Promise<boolean> {
  const startedWith = getRefreshToken()
  if (!startedWith) return false
  const run = () => refreshOnce(startedWith)
  if (typeof navigator !== 'undefined' && 'locks' in navigator) {
    return navigator.locks.request(REFRESH_LOCK, run)
  }
  return run()
}

/** 流式请求不能走 axios 拦截器；401 时由调用方显式换一次令牌再重试。 */
export async function refreshAccessToken(): Promise<boolean> {
  return refreshSession()
}

const AUTH_PATHS_WITHOUT_RETRY = ['/auth/code', '/auth/verify', '/auth/refresh', '/auth/logout']

api.interceptors.response.use(
  (response) => response,
  async (error: AxiosError) => {
    const original = error.config as RetryConfig | undefined
    const url = original?.url ?? ''
    const shouldRetry =
      original !== undefined &&
      error.response?.status === 401 &&
      !original._retry &&
      !AUTH_PATHS_WITHOUT_RETRY.some((path) => url.includes(path))

    if (!shouldRetry) return Promise.reject(error)

    original._retry = true
    refreshInFlight ??= refreshSession().finally(() => {
      refreshInFlight = null
    })
    const refreshed = await refreshInFlight
    if (!refreshed) {
      notifySessionExpired()
      return Promise.reject(error)
    }
    return api.request(original)
  },
)
