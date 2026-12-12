/** 日期与进度的展示格式。计划页与工作台共用一份，免得两处文案和格式慢慢走散。 */

const WEEKDAYS = ['周日', '周一', '周二', '周三', '周四', '周五', '周六']

/** 服务端给的 YYYY-MM-DD → 「12 月 13 日 · 周日」。解析不了就原样返回，别显示 Invalid Date。 */
export function labelOfDate(iso: string, options: { withYear?: boolean } = {}): string {
  const parts = iso.split('-').map(Number)
  if (parts.length !== 3 || parts.some((part) => !Number.isInteger(part))) return iso
  const [year, month, day] = parts
  const weekday = WEEKDAYS[new Date(Date.UTC(year, month - 1, day)).getUTCDay()]
  const head = options.withYear ? `${year} 年 ${month} 月 ${day} 日` : `${month} 月 ${day} 日`
  return `${head} · ${weekday}`
}

/** 服务端还没答复时的兜底日期：用浏览器本地时间。 */
export function browserDateLabel(now: Date = new Date()): string {
  return `${now.getFullYear()} 年 ${now.getMonth() + 1} 月 ${now.getDate()} 日 · ${WEEKDAYS[now.getDay()]}`
}

/** 进度百分比，夹在 0–100；目标为 0（没有目标）时返回 0。 */
export function percentOf(done: number, target: number): number {
  if (target <= 0) return 0
  return Math.min(100, Math.max(0, Math.round((done / target) * 100)))
}
