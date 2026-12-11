// 两个令牌都落 localStorage：多标签页共享同一份状态，刷新令牌本来就必须跨刷新存活。
// 代价是 XSS 可读；但 XSS 拿到 refresh token 已经能换出新令牌，access token 多存一份
// 不增加实质风险，换来的是多标签页不会用旧令牌互相踢下线。
const ACCESS_TOKEN_KEY = 'yz.access-token'
const REFRESH_TOKEN_KEY = 'yz.refresh-token'

let accessToken: string | null = null
let sessionExpiredHandler: (() => void) | null = null

function read(key: string): string | null {
  try {
    return localStorage.getItem(key)
  } catch {
    return null
  }
}

function write(key: string, value: string): void {
  try {
    localStorage.setItem(key, value)
  } catch {
    // 隐私模式下 localStorage 可能不可写：本次会话仍可用，刷新后需重新登录。
  }
}

function remove(key: string): void {
  try {
    localStorage.removeItem(key)
  } catch {
    // 忽略：本来就没写进去
  }
}

export function getAccessToken(): string | null {
  return accessToken ?? read(ACCESS_TOKEN_KEY)
}

export function getRefreshToken(): string | null {
  return read(REFRESH_TOKEN_KEY)
}

export function setTokens(tokens: { accessToken: string; refreshToken: string }): void {
  accessToken = tokens.accessToken
  write(ACCESS_TOKEN_KEY, tokens.accessToken)
  write(REFRESH_TOKEN_KEY, tokens.refreshToken)
}

export function clearTokens(): void {
  accessToken = null
  remove(ACCESS_TOKEN_KEY)
  remove(REFRESH_TOKEN_KEY)
}

export function setSessionExpiredHandler(handler: (() => void) | null): void {
  sessionExpiredHandler = handler
}

export function notifySessionExpired(): void {
  sessionExpiredHandler?.()
}
