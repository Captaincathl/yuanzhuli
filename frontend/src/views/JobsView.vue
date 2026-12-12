<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'

import { messageOf } from '@/api/errors'
import {
  JOB_STATUSES,
  JOB_STATUS_LABELS,
  deleteJob,
  fetchJobs,
  patchJob,
} from '@/api/jobs'
import type { Job, JobList, JobStatus } from '@/api/types'
import JobEditorDialog from '@/components/JobEditorDialog.vue'
import SiteNav from '@/components/SiteNav.vue'

const listing = ref<JobList | null>(null)
const loading = ref(true)
const loadError = ref('')
const notice = ref('')
const busyId = ref<string | null>(null)
let noticeTimer: number | null = null

const items = computed(() => listing.value?.items ?? [])
const limit = computed(() => listing.value?.limit ?? 0)
const count = computed(() => listing.value?.count ?? items.value.length)
const atLimit = computed(() => limit.value > 0 && count.value >= limit.value)

const editorOpen = ref(false)
const editingJob = ref<Job | null>(null)

const deleting = ref<Job | null>(null)
const deleteOpen = ref(false)
const deleteBusy = ref(false)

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
    listing.value = await fetchJobs()
  } catch (failure) {
    loadError.value = messageOf(failure)
  } finally {
    loading.value = false
  }
}

function openCreate(): void {
  editingJob.value = null
  editorOpen.value = true
}

function openEdit(item: Job): void {
  editingJob.value = item
  editorOpen.value = true
}

async function onSaved(): Promise<void> {
  await load()
  flash('岗位档案已保存')
}

async function changeStatus(item: Job, event: Event): Promise<void> {
  const target = event.target as HTMLSelectElement
  const next = target.value as JobStatus
  if (next === item.status) return
  busyId.value = item.id
  try {
    await patchJob(item.id, { status: next })
    await load()
    flash(`「${item.title}」已改为${JOB_STATUS_LABELS[next]}`)
  } catch (failure) {
    target.value = item.status
    flash(messageOf(failure))
  } finally {
    busyId.value = null
  }
}

function askDelete(item: Job): void {
  deleting.value = item
  deleteOpen.value = true
}

async function confirmDelete(): Promise<void> {
  if (!deleting.value) return
  const target = deleting.value
  deleteBusy.value = true
  try {
    await deleteJob(target.id)
    deleteOpen.value = false
    deleting.value = null
    await load()
    flash(`「${target.title}」已删除，不再占名额`)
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
    <SiteNav active="jobs" />

    <main class="jobs">
      <div class="jobs-head">
        <div>
          <p class="eyebrow">岗位档案 / JOB ARCHIVES</p>
          <h1 class="display-title">目标岗位，<em>排队去面。</em></h1>
          <p class="lead">
            每个岗位存下公司、JD、关键词和投递状态；发起面试时，面试官只读这一份的要求。
          </p>
        </div>
        <div class="counter" aria-label="已建档岗位数">
          <span class="counter-value">{{ count }}</span>
          <span class="counter-limit">/ {{ limit || '—' }}</span>
        </div>
      </div>

      <p v-if="notice" class="notice" role="status">{{ notice }}</p>

      <p v-if="atLimit" class="limit-banner">
        已满 {{ limit }} 个岗位：先删除一个，才能再建。删除后名额立刻释放。
      </p>

      <div class="toolbar">
        <span class="eyebrow">按更新时间倒序</span>
        <button
          class="btn-primary new-button"
          type="button"
          :disabled="atLimit || loading"
          @click="openCreate"
        >
          <span>新建岗位档案</span><span>＋</span>
        </button>
      </div>

      <p v-if="loading" class="list-hint">正在读取岗位…</p>
      <p v-else-if="loadError" class="form-error">
        {{ loadError }}
        <button class="text-button" type="button" @click="load">重试</button>
      </p>

      <ol v-else-if="items.length" class="job-list">
        <li v-for="(item, index) in items" :key="item.id" class="job-row">
          <span class="job-index">{{ String(index + 1).padStart(2, '0') }}</span>
          <div class="job-main">
            <div class="job-title">
              {{ item.title }}
              <span class="job-company">{{ item.company }}</span>
            </div>
            <div class="job-meta">
              来源：{{ item.source === 'text' ? '粘贴文本' : 'JD 截图' }} · 更新于
              {{ formatMoment(item.updated_at) }}
            </div>
            <div v-if="item.keywords.length" class="job-tags">
              <span v-for="keyword in item.keywords" :key="keyword" class="tag">{{ keyword }}</span>
            </div>
          </div>
          <select
            class="status-select"
            :value="item.status"
            :disabled="busyId === item.id"
            @change="changeStatus(item, $event)"
          >
            <option v-for="status in JOB_STATUSES" :key="status" :value="status">
              {{ JOB_STATUS_LABELS[status] }}
            </option>
          </select>
          <div class="job-actions">
            <button class="text-button" type="button" @click="openEdit(item)">编辑</button>
            <button class="text-button danger" type="button" @click="askDelete(item)">删除</button>
          </div>
        </li>
      </ol>

      <div v-else class="paper-card empty-card">
        <strong>还没有岗位档案</strong>
        <span>把正在投的 JD 粘进来，系统会先脱敏再解析出公司、职责、要求和关键词。</span>
        <button class="btn-primary empty-cta" type="button" @click="openCreate">
          <span>建第一个岗位</span><span>→</span>
        </button>
      </div>

      <p class="fine page-fine">
        公司名与 JD 原文加密保存；解析时先把手机/邮箱/薪资/公司名替换成占位符，再发送脱敏后的文本。
      </p>
    </main>

    <footer class="jobs-footer">
      <span>岗位档案 · 至多 {{ limit || '—' }} 个</span>
      <span>猿助力 · MVP</span>
    </footer>

    <JobEditorDialog v-model="editorOpen" :job="editingJob" @saved="onSaved" />

    <el-dialog
      v-model="deleteOpen"
      class="resume-dialog"
      title="删除这个岗位档案？"
      width="420px"
      :close-on-click-modal="false"
    >
      <p class="dialog-copy">
        「{{ deleting?.title }} · {{ deleting?.company }}」删除后不再占名额，也不会出现在选择列表里。引用过它的旧会话仍能打开，因为会话存的是当时的快照。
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
  </div>
</template>

<style scoped>
.jobs {
  flex: 1;
  width: 100%;
  max-width: 1040px;
  margin: 0 auto;
  padding: 34px 32px 80px;
}

.jobs-head {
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

.job-list {
  margin: 0;
  padding: 0;
  list-style: none;
}

.job-row {
  display: grid;
  grid-template-columns: 44px minmax(0, 1fr) 116px auto;
  gap: 18px;
  align-items: center;
  padding: 18px 4px;
  border-bottom: 1px solid var(--rule);
}

.job-index {
  color: var(--faint);
  font-family: var(--serif);
  font-size: 13px;
}

.job-title {
  font-family: var(--serif);
  font-size: 19px;
  font-weight: 500;
}

.job-company {
  margin-left: 10px;
  color: var(--muted);
  font-family: -apple-system, 'Segoe UI', 'PingFang SC', 'Microsoft YaHei', sans-serif;
  font-size: 12.5px;
  font-weight: 400;
}

.job-meta {
  margin-top: 3px;
  color: var(--muted);
  font-size: 12px;
}

.job-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 8px;
}

.tag {
  padding: 1px 8px;
  border: 1px solid var(--rule);
  background: var(--card);
  color: var(--muted);
  font-size: 10.5px;
  letter-spacing: 0.04em;
}

.status-select {
  width: 100%;
  padding: 6px 10px;
  border: 1px solid var(--rule);
  border-radius: 0;
  background: var(--card);
  color: var(--ink);
  font: inherit;
  font-size: 12px;
  outline: none;
}

.status-select:focus {
  border-color: var(--ink);
}

.job-actions {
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

.jobs-footer {
  display: flex;
  justify-content: space-between;
  gap: 20px;
  padding: 16px 40px;
  border-top: 1px solid var(--rule);
  color: var(--faint);
  font-size: 11px;
}

@container (max-width: 860px) {
  .jobs {
    padding: 28px 20px 64px;
  }

  .jobs-head {
    flex-direction: column;
    align-items: flex-start;
    gap: 18px;
  }

  .counter {
    padding-bottom: 0;
  }

  .job-row {
    grid-template-columns: 32px minmax(0, 1fr);
  }

  .status-select,
  .job-actions {
    grid-column: 2;
  }

  .status-select {
    width: 140px;
  }

  .jobs-footer {
    padding: 14px 20px;
    flex-direction: column;
    gap: 4px;
  }
}
</style>
