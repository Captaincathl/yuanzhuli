<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'

import { messageOf } from '@/api/errors'
import {
  deleteAccount,
  fetchExport,
  fetchOutboundPreview,
  fetchSettings,
  patchSettings,
} from '@/api/settings'
import type { AppSettings, OutboundPreview } from '@/api/types'
import SiteNav from '@/components/SiteNav.vue'
import { useAuthStore } from '@/stores/auth'

const auth = useAuthStore()
const router = useRouter()

const settings = ref<AppSettings | null>(null)
const loading = ref(true)
const loadError = ref('')

const notice = ref('')
let noticeTimer: number | null = null

const toggling = ref(false)

const preview = ref<OutboundPreview | null>(null)
const previewLoading = ref(false)
const previewError = ref('')

const exporting = ref(false)
const exportError = ref('')

const deleteOpen = ref(false)
const confirmEmail = ref('')
const deleting = ref(false)
const deleteError = ref('')

const canDelete = computed(
  () =>
    settings.value !== null &&
    confirmEmail.value.trim().toLowerCase() === settings.value.account.email.toLowerCase(),
)

const resetLabel = computed(() => {
  if (!settings.value) return '—'
  const reset = new Date(settings.value.quota.resets_at)
  if (Number.isNaN(reset.getTime())) return '明天 00:00'
  const left = reset.getTime() - Date.now()
  if (left <= 0) return '即将重置'
  const hours = Math.floor(left / 3_600_000)
  const minutes = Math.floor((left % 3_600_000) / 60_000)
  return hours >= 1 ? `${hours} 小时 ${minutes} 分后重置` : `${minutes} 分后重置`
})

const resetClock = computed(() => {
  if (!settings.value) return ''
  // resets_at 是后端按上海时间算出的本地墙钟；直接取字符串里的时分，
  // 不经过 Date 的时区换算，浏览器在别的时区也不会把 00:00 显示成 08:00。
  const matched = /T(\d{2}):(\d{2})/.exec(settings.value.quota.resets_at)
  return matched ? `${matched[1]}:${matched[2]}` : ''
})

const joinedAt = computed(() => {
  if (!settings.value) return '—'
  return formatMoment(settings.value.account.created_at)
})

function formatMoment(iso: string): string {
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return '—'
  return `${date.getFullYear()} 年 ${date.getMonth() + 1} 月 ${date.getDate()} 日`
}

function flash(message: string): void {
  notice.value = message
  if (noticeTimer !== null) window.clearTimeout(noticeTimer)
  noticeTimer = window.setTimeout(() => {
    notice.value = ''
    noticeTimer = null
  }, 4200)
}

async function load(): Promise<void> {
  loading.value = true
  loadError.value = ''
  try {
    settings.value = await fetchSettings()
  } catch (failure) {
    loadError.value = messageOf(failure)
  } finally {
    loading.value = false
  }
}

async function toggleMasking(value: boolean | string | number): Promise<void> {
  if (!settings.value) return
  const enabled = Boolean(value)
  const previous = settings.value.preferences.mask_company_names
  toggling.value = true
  // 先乐观更新：开关点下去要立刻跟手，失败再回滚。
  settings.value.preferences.mask_company_names = enabled
  try {
    settings.value = await patchSettings({ mask_company_names: enabled })
    flash(
      enabled
        ? '公司名已隐藏：出站内容里只会出现 [公司_1] 这类占位符'
        : '公司名将按原文发送；姓名、手机、邮箱仍然脱敏',
    )
    if (preview.value) await loadPreview()
  } catch (failure) {
    settings.value.preferences.mask_company_names = previous
    flash(messageOf(failure))
  } finally {
    toggling.value = false
  }
}

async function loadPreview(): Promise<void> {
  previewLoading.value = true
  previewError.value = ''
  try {
    preview.value = await fetchOutboundPreview()
  } catch (failure) {
    preview.value = null
    previewError.value = messageOf(failure)
  } finally {
    previewLoading.value = false
  }
}

async function runExport(): Promise<void> {
  exporting.value = true
  exportError.value = ''
  try {
    const { blob, filename } = await fetchExport()
    const url = URL.createObjectURL(blob)
    const anchor = document.createElement('a')
    anchor.href = url
    anchor.download = filename
    anchor.rel = 'noopener'
    document.body.appendChild(anchor)
    anchor.click()
    anchor.remove()
    window.setTimeout(() => URL.revokeObjectURL(url), 1000)
    flash(`已开始下载 ${filename}`)
  } catch (failure) {
    exportError.value = messageOf(failure)
  } finally {
    exporting.value = false
  }
}

function openDelete(): void {
  confirmEmail.value = ''
  deleteError.value = ''
  deleteOpen.value = true
}

async function confirmDelete(): Promise<void> {
  if (!canDelete.value || settings.value === null) return
  deleting.value = true
  deleteError.value = ''
  try {
    await deleteAccount(confirmEmail.value.trim())
    deleteOpen.value = false
    auth.forget()
    await router.replace({ name: 'login', query: { deleted: '1' } })
  } catch (failure) {
    deleteError.value = messageOf(failure)
  } finally {
    deleting.value = false
  }
}

function roleLabel(role: string): string {
  if (role === 'system') return 'system — 代码资产，不含你的数据'
  if (role === 'assistant') return 'assistant'
  return 'user — 你的内容（已脱敏）'
}

onMounted(load)
</script>

<template>
  <div class="page">
    <SiteNav active="settings" />

    <main class="settings">
      <p class="eyebrow">设置与隐私</p>
      <h1 class="display-title">你的数据，<em>你说了算。</em></h1>
      <p class="lead">
        在这里核对今天还剩几场、模型到底看到了什么，也可以把所有数据带走，或者彻底删掉。
        开关与导出都对当前账号立即生效。
      </p>

      <p v-if="notice" class="settings-notice">{{ notice }}</p>

      <div v-if="loading" class="empty-state">
        <strong>正在读取设置…</strong>
        <span>额度、偏好和账号信息马上就来。</span>
      </div>

      <div v-else-if="loadError" class="empty-state">
        <strong>暂时没读到设置</strong>
        <span>{{ loadError }}</span>
        <button class="text-button retry" type="button" @click="load">重新读取</button>
      </div>

      <div v-else-if="settings" class="settings-grid">
        <div class="settings-main">
          <section class="paper-card">
            <p class="card-label"><span>账号与额度</span><span>按上海时间计算</span></p>
            <dl class="facts">
              <div>
                <dt>邮箱</dt>
                <dd>{{ settings.account.email }}</dd>
              </div>
              <div>
                <dt>注册于</dt>
                <dd>{{ joinedAt }}</dd>
              </div>
              <div>
                <dt>方案</dt>
                <dd>{{ settings.account.plan === 'pro' ? 'Pro' : '免费版' }}</dd>
              </div>
            </dl>

            <div class="quota">
              <div class="quota-count">
                <span>今日剩余面试</span>
                <strong>{{ settings.quota.remaining }}<i>/{{ settings.quota.limit }} 场</i></strong>
              </div>
              <p class="fine">
                {{ resetLabel }}<template v-if="resetClock">（{{ resetClock }} 起重新计算）</template>。
                续答同一场不会重复扣额度。
              </p>
            </div>
          </section>

          <section class="paper-card">
            <p class="card-label"><span>隐私与脱敏</span><span>出站前替换，返回后回填</span></p>

            <div class="switch-row">
              <div class="switch-copy">
                <strong>隐藏公司名</strong>
                <p class="fine">
                  默认打开：公司名在发给模型前替换成 [公司_1]。关掉后会按原文发送，姓名、手机、邮箱仍然脱敏。
                </p>
              </div>
              <el-switch
                :model-value="settings.preferences.mask_company_names"
                :loading="toggling"
                @change="toggleMasking"
              />
            </div>

            <div class="preview-actions">
              <button class="text-button" type="button" :disabled="previewLoading" @click="loadPreview">
                {{ previewLoading ? '正在拼请求…' : preview ? '刷新预览' : '查看我将发送给模型的内容' }}
              </button>
              <span class="fine">只拼出站消息，不会真的调用模型。</span>
            </div>

            <p v-if="previewError" class="form-error">{{ previewError }}</p>

            <div v-if="preview" class="preview">
              <p class="fine preview-note">{{ preview.note }}</p>
              <div v-if="preview.placeholders.length" class="chips">
                <span class="chip-label">本次占位符</span>
                <span v-for="item in preview.placeholders" :key="item" class="chip">{{ item }}</span>
              </div>
              <div
                v-for="(message, index) in preview.messages"
                :key="`${message.role}-${index}`"
                class="preview-message"
              >
                <p class="preview-role">{{ roleLabel(message.role) }}</p>
                <pre class="preview-body">{{ message.content }}</pre>
              </div>
              <p class="fine">
                system prompt 是代码资产，不含你的数据；里面出现的 [公司_1] 只是给模型的格式示例。
              </p>
            </div>
          </section>

          <section class="paper-card">
            <p class="card-label"><span>数据导出</span><span>一个 JSON 文件</span></p>
            <p class="section-copy">
              导出包含账号、简历与岗位档案、全部面试会话与逐题记录、复盘报告、额度使用情况。
              导出的是你自己的明文数据，下载后请自行保管。
            </p>
            <button class="btn-primary export-button" type="button" :disabled="exporting" @click="runExport">
              <span>{{ exporting ? '正在打包…' : '导出全部数据（JSON）' }}</span>
              <span>↓</span>
            </button>
            <p v-if="exportError" class="form-error">{{ exportError }}</p>
            <p class="fine">刷题记录上线后，会以同样的字段出现在同一份文件里。</p>
          </section>

          <section class="paper-card danger-card">
            <p class="card-label"><span>危险区</span><span>不可撤销</span></p>
            <p class="section-copy">
              删除账号会立刻清空档案、会话、报告、评分证据、上传件和全部刷新令牌。
              没有「注销中」的缓冲期，也没有标记删除。
            </p>
            <button class="btn-danger" type="button" @click="openDelete">删除我的账号</button>
          </section>
        </div>

        <aside class="settings-side">
          <section class="note-card">
            <p class="note-head"><span>脱敏规则速查</span><span>出站</span></p>
            <ul class="rules">
              <li><b>姓名 / 手机 / 邮箱</b><span>始终替换成 [姓名_1] / [手机_1]</span></li>
              <li><b>公司 / 学校</b><span>默认 [公司_1]；公司名可关</span></li>
              <li><b>项目名 / 技术栈</b><span>保留，保证题目质量</span></li>
              <li><b>简历原文</b><span>从不外发，只发结构化摘要</span></li>
              <li><b>薪资 / 身份证</b><span>绝不外发</span></li>
            </ul>
          </section>

          <section class="note-card">
            <p class="note-head"><span>数据去向</span><span>本机优先</span></p>
            <p class="fine side-copy">
              敏感字段 AES-256-GCM 加密落库，映射表只活在单次请求里。
              离开这台机器的请求，形状就是你在上面预览到的那一份。
            </p>
            <RouterLink class="text-link" to="/">← 回到工作台</RouterLink>
          </section>
        </aside>
      </div>
    </main>

    <footer class="settings-footer">
      <span>简历原文不外发 · 公司名默认替换为 [公司_1]</span>
      <span>{{ settings?.account.email }}</span>
    </footer>

    <el-dialog v-model="deleteOpen" title="删除账号" width="520px" class="resume-dialog">
      <div v-if="settings" class="delete-body">
        <p>删除后，以下数据会立即、永久消失，无法恢复：</p>
        <ul class="delete-list">
          <li>简历档案与岗位档案（含加密原文）</li>
          <li>全部面试会话、考核点、逐题回答与评分证据</li>
          <li>额度记录、刷新令牌与上传件</li>
        </ul>
        <p>这个邮箱之后无法再登录，也无法重新注册。</p>
        <label class="field-label" for="delete-confirm">输入邮箱 {{ settings.account.email }} 以确认</label>
        <el-input
          id="delete-confirm"
          v-model="confirmEmail"
          class="paper-input"
          :placeholder="settings.account.email"
          autocomplete="off"
        />
        <p v-if="deleteError" class="form-error">{{ deleteError }}</p>
      </div>
      <template #footer>
        <button class="text-button" type="button" @click="deleteOpen = false">取消</button>
        <button
          class="btn-danger delete-confirm"
          type="button"
          :disabled="!canDelete || deleting"
          @click="confirmDelete"
        >
          {{ deleting ? '正在删除…' : '永久删除账号' }}
        </button>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped>
.settings {
  flex: 1;
  width: 100%;
  max-width: 1120px;
  margin: 0 auto;
  padding: 34px 32px 90px;
}

.settings-notice {
  margin: 18px 0 0;
  padding: 10px 14px;
  border-left: 2px solid var(--accent);
  background: var(--card);
  color: var(--muted);
  font-size: 12.5px;
}

.settings-grid {
  display: grid;
  grid-template-columns: minmax(0, 1.35fr) minmax(280px, 0.65fr);
  gap: 42px;
  margin-top: 28px;
}

.settings-main {
  display: flex;
  flex-direction: column;
  gap: 20px;
}

.settings-side {
  display: flex;
  flex-direction: column;
  gap: 20px;
}

.facts {
  margin: 18px 0 0;
}

.facts div {
  display: flex;
  justify-content: space-between;
  gap: 16px;
  padding: 8px 0;
  border-bottom: 1px dotted var(--rule);
}

.facts dt {
  color: var(--faint);
  font-size: 11.5px;
}

.facts dd {
  margin: 0;
  font-size: 13px;
  text-align: right;
  word-break: break-all;
}

.quota {
  margin-top: 18px;
  padding: 16px 18px;
  border: 1px solid var(--rule);
  background: #fffefb;
}

.quota-count {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 12px;
  font-size: 12px;
  color: var(--faint);
}

.quota-count strong {
  font-family: var(--serif);
  font-size: 30px;
  font-weight: 500;
  color: var(--ink);
}

.quota-count i {
  margin-left: 4px;
  font-family: -apple-system, 'Segoe UI', 'PingFang SC', 'Microsoft YaHei', sans-serif;
  font-size: 12px;
  font-style: normal;
  color: var(--muted);
}

.switch-row {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 22px;
  padding: 20px 0 16px;
}

.switch-copy strong {
  font-family: var(--serif);
  font-size: 17px;
  font-weight: 600;
}

.switch-copy .fine {
  margin-top: 4px;
  max-width: 460px;
}

.preview-actions {
  display: flex;
  align-items: baseline;
  flex-wrap: wrap;
  gap: 12px;
  padding-top: 14px;
  border-top: 1px solid var(--rule);
}

.preview {
  margin-top: 16px;
}

.preview-note {
  margin-bottom: 10px;
}

.chips {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin-bottom: 14px;
}

.chip-label {
  color: var(--faint);
  font-size: 10.5px;
  letter-spacing: 0.12em;
}

.chip {
  padding: 1px 8px;
  border: 1px solid var(--rule);
  background: var(--paper);
  font-family: ui-monospace, 'Cascadia Mono', Consolas, monospace;
  font-size: 11.5px;
}

.preview-message {
  margin-bottom: 12px;
  border: 1px solid var(--rule);
}

.preview-role {
  margin: 0;
  padding: 6px 12px;
  border-bottom: 1px solid var(--rule);
  background: var(--paper);
  color: var(--faint);
  font-size: 10.5px;
  letter-spacing: 0.08em;
}

.preview-body {
  margin: 0;
  padding: 12px 14px;
  max-height: 260px;
  overflow: auto;
  font-family: ui-monospace, 'Cascadia Mono', Consolas, monospace;
  font-size: 11.5px;
  line-height: 1.7;
  white-space: pre-wrap;
  word-break: break-word;
}

.section-copy {
  margin: 16px 0;
  color: var(--muted);
  font-size: 13px;
}

.export-button {
  margin-bottom: 12px;
}

.danger-card {
  border-color: #c9b8ad;
}

.btn-danger {
  padding: 10px 18px;
  border: 1px solid var(--accent);
  background: transparent;
  color: var(--accent);
  font-size: 13px;
}

.btn-danger:disabled {
  opacity: 0.4;
}

.delete-confirm {
  background: var(--accent);
  color: var(--paper);
}

.delete-body p {
  margin: 0 0 10px;
  font-size: 13px;
}

.delete-list {
  margin: 0 0 14px;
  padding-left: 18px;
  color: var(--muted);
  font-size: 12.5px;
}

.delete-list li {
  margin-bottom: 4px;
}

.rules {
  margin: 14px 0 0;
  padding: 0;
  list-style: none;
}

.rules li {
  display: grid;
  grid-template-columns: 104px minmax(0, 1fr);
  gap: 10px;
  padding: 8px 0;
  border-bottom: 1px dotted var(--rule);
  font-size: 12px;
}

.rules li:last-child {
  border-bottom: 0;
}

.rules b {
  font-family: var(--serif);
  font-weight: 600;
}

.rules span {
  color: var(--muted);
}

.side-copy {
  margin: 12px 0 14px;
  line-height: 1.7;
}

.text-link {
  color: var(--accent);
  font-size: 12.5px;
  text-decoration: none;
}

.retry {
  margin-top: 12px;
}

.settings-footer {
  display: flex;
  justify-content: space-between;
  gap: 20px;
  padding: 16px 40px;
  border-top: 1px solid var(--rule);
  color: var(--faint);
  font-size: 11px;
}

@container (max-width: 860px) {
  .settings {
    padding: 28px 20px 64px;
  }

  .settings-grid {
    grid-template-columns: minmax(0, 1fr);
    gap: 24px;
  }

  .switch-row {
    flex-direction: column;
  }

  .settings-footer {
    padding: 14px 20px;
    flex-direction: column;
    gap: 4px;
  }
}
</style>
