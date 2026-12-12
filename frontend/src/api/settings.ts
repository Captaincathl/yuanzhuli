import { api } from './client'
import type { AppSettings, OutboundPreview } from './types'

export async function fetchSettings(): Promise<AppSettings> {
  const { data } = await api.get<AppSettings>('/settings')
  return data
}

export async function patchSettings(payload: {
  mask_company_names: boolean
}): Promise<AppSettings> {
  const { data } = await api.patch<AppSettings>('/settings', payload)
  return data
}

export async function fetchOutboundPreview(): Promise<OutboundPreview> {
  const { data } = await api.get<OutboundPreview>('/settings/outbound-preview')
  return data
}

/** 导出是一个附件：拿到 blob 与后端给的文件名，由页面触发下载。 */
export async function fetchExport(): Promise<{ blob: Blob; filename: string }> {
  const response = await api.get<Blob>('/settings/export', { responseType: 'blob' })
  const disposition = String(response.headers['content-disposition'] ?? '')
  const matched = /filename="([^"]+)"/.exec(disposition)
  return {
    blob: response.data,
    filename: matched?.[1] ?? 'yuanzhuli-export.json',
  }
}

export async function deleteAccount(email: string): Promise<void> {
  await api.delete('/settings/account', { data: { email } })
}
