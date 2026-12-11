import axios from 'axios'

import type { ApiErrorBody } from './types'

const FALLBACK = '出了点问题，请稍后再试'

/** 把所有失败翻译成一句人话：服务不可用时不能只给一个转圈。 */
export function messageOf(error: unknown): string {
  if (axios.isAxiosError(error)) {
    const data = error.response?.data as ApiErrorBody | undefined
    if (data?.message) return data.message
    if (!error.response) return '服务暂时不可用，请稍后再试'
  }
  return FALLBACK
}
