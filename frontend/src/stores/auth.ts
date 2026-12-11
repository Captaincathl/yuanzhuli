import { defineStore } from 'pinia'
import { computed, ref } from 'vue'

import { api } from '@/api/client'
import { clearTokens, getRefreshToken, setTokens } from '@/api/tokens'
import type { AuthUser, CodeSent, TokenPair } from '@/api/types'

export const useAuthStore = defineStore('auth', () => {
  const user = ref<AuthUser | null>(null)
  const ready = ref(false)
  const isAuthenticated = computed(() => user.value !== null)

  function applySession(pair: TokenPair): void {
    setTokens({ accessToken: pair.access_token, refreshToken: pair.refresh_token })
    user.value = pair.user
  }

  async function sendCode(email: string): Promise<CodeSent> {
    const { data } = await api.post<CodeSent>('/auth/code', { email })
    return data
  }

  async function verify(email: string, code: string): Promise<void> {
    const { data } = await api.post<TokenPair>('/auth/verify', {
      email,
      code,
      device_label: navigator.userAgent.slice(0, 80),
    })
    applySession(data)
  }

  /**
   * 回到站点时用 refresh token 换一张新的 access token：
   * 7 天内免登录靠的就是这一步，失败就当没登录。
   */
  async function init(): Promise<void> {
    if (ready.value) return
    try {
      if (getRefreshToken()) {
        const { data } = await api.get<AuthUser>('/auth/me')
        user.value = data
      }
    } catch {
      clearTokens()
      user.value = null
    } finally {
      ready.value = true
    }
  }

  async function logout(): Promise<void> {
    const refreshToken = getRefreshToken()
    try {
      if (refreshToken) {
        await api.post('/auth/logout', { refresh_token: refreshToken })
      }
    } catch {
      // 网络失败也要清本地：用户点的是「在这台设备登出」。
    } finally {
      clearTokens()
      user.value = null
    }
  }

  function forget(): void {
    clearTokens()
    user.value = null
  }

  return { user, ready, isAuthenticated, sendCode, verify, init, logout, forget }
})
