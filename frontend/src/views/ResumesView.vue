<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref } from 'vue'

import { messageOf } from '@/api/errors'
import { hasParsedContent } from '@/api/resumeContent'
import {
  copyResume,
  createResume,
  deleteResume,
  fetchResumes,
  patchResume,
} from '@/api/resumes'
import type { Resume, ResumeList } from '@/api/types'
import ResumeContentDialog from '@/components/ResumeContentDialog.vue'
import SiteNav from '@/components/SiteNav.vue'

const listing = ref<ResumeList | null>(null)
const loading = ref(true)
const loadError = ref('')
const notice = ref('')
const busyId = ref<string | null>(null)

let noticeTimer: number | null = null

const items = computed(() => listing.value?.items ?? [])
const limit = computed(() => listing.value?.limit ?? 0)
const count = computed(() => listing.value?.count ?? items.value.length)
const atLimit = computed(() => limit.value > 0 && count.value >= limit.value)

const dialogOpen = ref(false)
const editing = ref<Resume | null>(null)
const form = reactive({ name: '', direction: '' })
const formError = ref('')
const saving = ref(false)

const deleting = ref<Resume | null>(null)
const deleteOpen = ref(false)
const deleteBusy = ref(false)

const contentOpen = ref(false)
const contentResume = ref<Resume | null>(null)

function openContent(item: Resume): void {
  contentResume.value = item
  contentOpen.value = true
}

function contentHint(item: Resume): string {
  return hasParsedContent(item.parsed) ? '已解析' : '未解析'
}

async function onContentSaved(): Promise<void> {
  await load()
  flash('结构化内容已保存到档案')
}

function flash(message: string): void {
  notice.value = message
  if (noticeTimer !== null) window.clearTimeout(noticeTimer)
  noticeTimer = window.setTimeout(() => {
    notice.value = ''
    noticeTimer = null
  }, 4000)
}

function formatMoment(iso: string | null): string {
  if (!iso) return '—'
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return '—'
  const pad = (value: number): string => String(value).padStart(2, '0')
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(
    date.getHours(),
  )}:${pad(date.getMinutes())}`
}

async function load(): Promise<void> {
  loading.value = true
  loadError.value = ''
  try {
    listing.value = await fetchResumes()
  } catch (failure) {
    loadError.value = messageOf(failure)
  } finally {
    loading.value = false
  }
}

function openCreate(): void {
  editing.value = null
  form.name = ''
  form.direction = ''
  formError.value = ''
  dialogOpen.value = true
}

function openEdit(item: Resume): void {
  editing.value = item
  form.name = item.name
  form.direction = item.direction ?? ''
  formError.value = ''
  dialogOpen.value = true
}

async function save(): Promise<void> {
  const name = form.name.trim()
  if (!name) {
    formError.value = '给这份档案起个名字'
    return
  }
  saving.value = true
  formError.value = ''
  try {
    const payload = { name, direction: form.direction.trim() || null }
    if (editing.value) {
      await patchResume(editing.value.id, payload)
      flash(`「${name}」已保存`)
      dialogOpen.value = false
      await load()
    } else {
      const created = await createResume(payload)
      flash(`「${name}」已建档，接着粘贴原文或手动填写内容`)
      dialogOpen.value = false
      await load()
      openContent(created)
    }
  } catch (failure) {
    formError.value = messageOf(failure)
  } finally {
    saving.value = false
  }
}

async function makeDefault(item: Resume): Promise<void> {
  if (item.is_default) return
  busyId.value = item.id
  try {
    await patchResume(item.id, { is_default: true })
    await load()
    flash(`「${item.name}」已设为默认`)
  } catch (failure) {
    flash(messageOf(failure))
  } finally {
    busyId.value = null
  }
}

async function duplicate(item: Resume): Promise<void> {
  busyId.value = item.id
  try {
    const copied = await copyResume(item.id)
    await load()
    flash(`已复制为「${copied.name}」`)
  } catch (failure) {
    flash(messageOf(failure))
  } finally {
    busyId.value = null
  }
}

function askDelete(item: Resume): void {
  deleting.value = item
  deleteOpen.value = true
}

async function confirmDelete(): Promise<void> {
  if (!deleting.value) return
  const target = deleting.value
  deleteBusy.value = true
  try {
    await deleteResume(target.id)
    deleteOpen.value = false
    deleting.value = null
    await load()
    flash(`「${target.name}」已删除，不再占名额`)
  } catch (failure) {
    flash(messageOf(failure))
  } finally {
    deleteBusy.value = false
  }
}

onMounted(load)
onBeforeUnmount(() => {
  if (noticeTimer !== null) window.clearTimeout(noticeTimer)
})
</script>

<template>
  <div class="page">
    <SiteNav active="resumes" />

    <main class="resumes">
      <div class="resumes-head">
        <div>
          <p class="eyebrow">简历档案 / RESUME ARCHIVES</p>
          <h1 class="display-title">几份简历，<em>几种投法。</em></h1>
          <p class="lead">
            每份档案有自己的名字和目标方向；发起面试时选一份，面试官只读这一份的摘要。
          </p>
        </div>
        <div class="counter" aria-label="已用档案数">
          <span class="counter-value">{{ count }}</span>
          <span class="counter-limit">/ {{ limit || '—' }}</span>
        </div>
      </div>

      <p v-if="notice" class="notice" role="status">{{ notice }}</p>

      <p v-if="atLimit" class="limit-banner">
        已满 {{ limit }} 份：先删除或替换一份，才能再建。删除后名额立刻释放。
      </p>

      <div class="toolbar">
        <span class="eyebrow">按更新时间倒序</span>
        <button
          class="btn-primary new-button"
          type="button"
          :disabled="atLimit || loading"
          @click="openCreate"
        >
          <span>新建简历档案</span><span>＋</span>
        </button>
      </div>

      <p v-if="loading" class="list-hint">正在读取档案…</p>
      <p v-else-if="loadError" class="form-error">
        {{ loadError }}
        <button class="text-button" type="button" @click="load">重试</button>
      </p>

      <ol v-else-if="items.length" class="resume-list">
        <li v-for="(item, index) in items" :key="item.id" class="resume-row">
          <span class="resume-index">{{ String(index + 1).padStart(2, '0') }}</span>
          <div class="resume-main">
            <div class="resume-name">
              {{ item.name }}
              <span v-if="item.is_default" class="badge">默认</span>
            </div>
            <div class="resume-meta">
              {{ item.direction || '未标方向' }} · {{ contentHint(item) }} · 更新于
              {{ formatMoment(item.updated_at) }}
            </div>
          </div>
          <div class="resume-actions">
            <button
              v-if="!item.is_default"
              class="text-button"
              type="button"
              :disabled="busyId === item.id"
              @click="makeDefault(item)"
            >
              设为默认
            </button>
            <button
              class="text-button"
              type="button"
              :disabled="busyId === item.id || atLimit"
              :title="atLimit ? `已满 ${limit} 份，先删除或替换一份` : ''"
              @click="duplicate(item)"
            >
              复制
            </button>
            <button class="text-button" type="button" @click="openContent(item)">
              解析内容
            </button>
            <button class="text-button" type="button" @click="openEdit(item)">编辑</button>
            <button class="text-button danger" type="button" @click="askDelete(item)">
              删除
            </button>
          </div>
        </li>
      </ol>

      <div v-else class="paper-card empty-card">
        <strong>还没有简历档案</strong>
        <span>先建一份你最常投的版本；以后可以复制它改出「大厂版」「全栈版」。</span>
        <button class="btn-primary empty-cta" type="button" @click="openCreate">
          <span>建第一份简历</span><span>→</span>
        </button>
      </div>

      <p class="fine page-fine">
        简历原文只在需要解析时使用，永不整段外发；删除是软删除，旧会话的报告仍可打开。
      </p>
    </main>

    <footer class="resumes-footer">
      <span>简历档案 · 至多 {{ limit || '—' }} 份</span>
      <span>猿助力 · MVP</span>
    </footer>

    <el-dialog
      v-model="dialogOpen"
      class="resume-dialog"
      :title="editing ? '编辑简历档案' : '新建简历档案'"
      width="420px"
      :close-on-click-modal="false"
    >
      <label class="field-label" for="resume-name">名称</label>
      <el-input
        id="resume-name"
        v-model="form.name"
        class="paper-input"
        maxlength="40"
        show-word-limit
        placeholder="后端版 / 全栈版 / 大厂版"
        @keyup.enter="save"
      />
      <label class="field-label dialog-gap" for="resume-direction">目标方向（可选）</label>
      <el-input
        id="resume-direction"
        v-model="form.direction"
        class="paper-input"
        maxlength="40"
        placeholder="后端 / 前端 / 全栈 / 通用"
      />
      <p v-if="formError" class="form-error dialog-gap">{{ formError }}</p>
      <template #footer>
        <button class="text-button" type="button" @click="dialogOpen = false">取消</button>
        <button
          class="btn-primary dialog-save"
          type="button"
          :disabled="saving"
          @click="save"
        >
          <span>{{ saving ? '保存中…' : '保存' }}</span>
        </button>
      </template>
    </el-dialog>

    <el-dialog
      v-model="deleteOpen"
      class="resume-dialog"
      title="删除这份简历档案？"
      width="420px"
      :close-on-click-modal="false"
    >
      <p class="dialog-copy">
        「{{ deleting?.name }}」删除后不再占名额，也不会出现在选择列表里。引用过它的旧会话仍能打开，因为会话存的是当时的快照。
      </p>
      <template #footer>
        <button class="text-button" type="button" @click="deleteOpen = false">取消</button>
        <button
          class="btn-primary dialog-save danger-button"
          type="button"
          :disabled="deleteBusy"
          @click="confirmDelete"
        >
          <span>{{ deleteBusy ? '删除中…' : '确认删除' }}</span>
        </button>
      </template>
    </el-dialog>

    <ResumeContentDialog
      v-model="contentOpen"
      :resume="contentResume"
      @saved="onContentSaved"
    />
  </div>
</template>

<style scoped>
.resumes {
  flex: 1;
  width: 100%;
  max-width: 1000px;
  margin: 0 auto;
  padding: 34px 32px 80px;
}

.resumes-head {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: 32px;
}

.counter {
  display: flex;
  align-items: baseline;
  gap: 4px;
  padding-bottom: 6px;
  font-family: var(--serif);
  white-space: nowrap;
}

.counter-value {
  font-size: 46px;
  line-height: 1;
}

.counter-limit {
  color: var(--faint);
  font-size: 18px;
}

.notice {
  margin: 22px 0 0;
  padding: 10px 14px;
  border: 1px solid var(--rule);
  background: var(--card);
  color: var(--muted);
  font-size: 12.5px;
}

.limit-banner {
  margin: 22px 0 0;
  padding: 12px 16px;
  border: 1px dashed var(--accent);
  color: var(--accent);
  font-size: 12.5px;
}

.toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 20px;
  margin-top: 30px;
  padding-bottom: 12px;
  border-bottom: 1px solid var(--rule);
}

.new-button {
  width: auto;
  gap: 22px;
  padding: 10px 16px;
  font-size: 13px;
}

.list-hint {
  margin: 28px 0;
  color: var(--faint);
  font-size: 12.5px;
}

.resume-list {
  margin: 0;
  padding: 0;
  list-style: none;
}

.resume-row {
  display: grid;
  grid-template-columns: 48px minmax(0, 1fr) auto;
  gap: 18px;
  align-items: center;
  padding: 18px 4px;
  border-bottom: 1px solid var(--rule);
}

.resume-index {
  font-family: var(--serif);
  color: var(--faint);
  font-size: 13px;
}

.resume-name {
  font-family: var(--serif);
  font-size: 19px;
  font-weight: 500;
}

.resume-meta {
  margin-top: 3px;
  color: var(--muted);
  font-size: 12px;
}

.resume-actions {
  display: flex;
  align-items: center;
  gap: 14px;
}

.danger {
  color: var(--accent);
}

.empty-card {
  margin-top: 26px;
  text-align: center;
}

.empty-card strong {
  display: block;
  font-family: var(--serif);
  font-size: 20px;
  font-weight: 500;
}

.empty-card span {
  display: block;
  margin-top: 8px;
  color: var(--muted);
  font-size: 12.5px;
}

.empty-cta {
  max-width: 260px;
  margin: 20px auto 0;
}

.page-fine {
  margin-top: 26px;
}

.dialog-gap {
  margin-top: 16px;
}

.dialog-copy {
  margin: 4px 0 0;
  color: var(--muted);
  font-size: 13px;
  line-height: 1.7;
}

.dialog-save {
  width: auto;
  min-width: 116px;
  padding: 10px 18px;
}

.danger-button {
  background: var(--accent);
  border-color: var(--accent);
}

.resumes-footer {
  display: flex;
  justify-content: space-between;
  gap: 20px;
  padding: 16px 40px;
  border-top: 1px solid var(--rule);
  color: var(--faint);
  font-size: 11px;
}

@container (max-width: 860px) {
  .resumes {
    padding: 28px 20px 64px;
  }

  .resumes-head {
    flex-direction: column;
    align-items: flex-start;
    gap: 18px;
  }

  .counter {
    padding-bottom: 0;
  }

  .resume-row {
    grid-template-columns: 34px minmax(0, 1fr);
  }

  .resume-actions {
    grid-column: 2;
    flex-wrap: wrap;
    gap: 12px;
  }

  .resumes-footer {
    padding: 14px 20px;
    flex-direction: column;
    gap: 4px;
  }
}
</style>
