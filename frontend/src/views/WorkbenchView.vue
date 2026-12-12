<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'

import { messageOf } from '@/api/errors'
import { fetchJobs } from '@/api/jobs'
import { fetchPlan } from '@/api/practice'
import { fetchResumes } from '@/api/resumes'
import {
  fetchOverview,
  sessionErrorOf,
  startSession,
  type InterviewSession,
  type QuotaSnapshot,
} from '@/api/sessions'
import type { Job, PlanSnapshot, Resume } from '@/api/types'
import SiteNav from '@/components/SiteNav.vue'
import { useAuthStore } from '@/stores/auth'

const auth = useAuthStore()
const router = useRouter()

const resumes = ref<Resume[]>([])
const jobs = ref<Job[]>([])
const loading = ref(true)
const loadFailed = ref(false)

const resumeId = ref('')
const jobId = ref('')
const starting = ref(false)
const startError = ref('')

const ongoing = ref<InterviewSession[]>([])
const recent = ref<InterviewSession[]>([])
const quota = ref<QuotaSnapshot | null>(null)

const practice = ref<PlanSnapshot | null>(null)
const practiceFailed = ref(false)
const practiceTarget = computed(() => practice.value?.progress.target ?? 3)
const todayTask = computed(() => practice.value?.today ?? null)
const todayDone = computed(() => practice.value?.progress.done ?? 0)

const now = new Date()
const browserWeekday = ['周日', '周一', '周二', '周三', '周四', '周五', '周六']
const browserDateLabel = `${now.getFullYear()} 年 ${now.getMonth() + 1} 月 ${now.getDate()} 日 · ${browserWeekday[now.getDay()]}`

/** 服务端按应用时区算出的日期优先：否则浏览器时区与后端不同时，页面会差一天。 */
function labelOfDate(iso: string): string | null {
  const parts = iso.split('-').map(Number)
  if (parts.length !== 3 || parts.some((part) => !Number.isInteger(part))) return null
  const [year, month, day] = parts
  const weekday = browserWeekday[new Date(Date.UTC(year, month - 1, day)).getUTCDay()]
  return `${year} 年 ${month} 月 ${day} 日 · ${weekday}`
}

const dateLabel = computed(
  () =>
    (practice.value ? labelOfDate(practice.value.progress.date) : null) ?? browserDateLabel,
)

const selectedResume = computed(
  () => resumes.value.find((item) => item.id === resumeId.value) ?? null,
)
const selectedJob = computed(() => jobs.value.find((item) => item.id === jobId.value) ?? null)
const canStart = computed(() => Boolean(resumeId.value && jobId.value) && !starting.value)

function formatDate(iso: string): string {
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return '—'
  return `${date.getFullYear()} 年 ${date.getMonth() + 1} 月 ${date.getDate()} 日`
}

const joinedAt = computed(() => (auth.user ? formatDate(auth.user.created_at) : '—'))

const quotaText = computed(() => {
  if (!quota.value) return '正在读取额度…'
  const reset = new Date(quota.value.resets_at)
  const resetHint = Number.isNaN(reset.getTime())
    ? ''
    : ` · 明天 ${String(reset.getHours()).padStart(2, '0')}:00 重置`
  return `今日还剩 ${quota.value.remaining} / ${quota.value.limit} 场${resetHint}`
})

const practiceWidth = computed(() => {
  const progress = practice.value?.progress
  if (!progress || progress.target <= 0) return '0%'
  const percent = Math.min(100, Math.round((progress.done / progress.target) * 100))
  return `${percent}%`
})

function remainingDays(expiresAt: string): number {
  const end = new Date(expiresAt).getTime()
  if (Number.isNaN(end)) return 7
  return Math.max(1, Math.ceil((end - Date.now()) / 86_400_000))
}

function jobLabel(job: Job): string {
  return [job.company, job.title].filter(Boolean).join(' · ')
}

function sessionJobLabel(session: InterviewSession): string {
  return [session.job.company, session.job.title].filter(Boolean).join(' · ')
}

async function start(): Promise<void> {
  if (!canStart.value) return
  starting.value = true
  startError.value = ''
  try {
    const session = await startSession({
      resume_id: resumeId.value,
      job_id: jobId.value,
      mode: 'resume_job',
      strength: 'standard',
    })
    await router.push({ name: 'interview', params: { id: session.id } })
  } catch (failure) {
    const error = sessionErrorOf(failure)
    if (error.code === 'quota_exhausted') {
      const reset = error.resetsAt ? new Date(error.resetsAt) : null
      const resetText =
        reset && !Number.isNaN(reset.getTime())
          ? `明天 ${String(reset.getHours()).padStart(2, '0')}:00 重置`
          : '明天 00:00 重置'
      startError.value = error.message.includes('重置')
        ? error.message
        : `${error.message}（${resetText}）`
    } else {
      startError.value = error.message || messageOf(failure)
    }
  } finally {
    starting.value = false
  }
}

async function signOut(): Promise<void> {
  await auth.logout()
  await router.replace({ name: 'login' })
}

onMounted(async () => {
  try {
    const [resumeListing, jobListing, overview] = await Promise.all([
      fetchResumes(),
      fetchJobs(),
      fetchOverview(),
    ])
    resumes.value = resumeListing.items
    jobs.value = jobListing.items
    ongoing.value = overview.ongoing
    recent.value = overview.recent
    quota.value = overview.quota
    const preferred = resumes.value.find((item) => item.is_default) ?? resumes.value[0]
    resumeId.value = preferred?.id ?? ''
    jobId.value = jobs.value[0]?.id ?? ''
  } catch {
    // 工作台是落点页，接口挂了也不该谎报「还没有档案」。
    loadFailed.value = true
  } finally {
    loading.value = false
  }

  try {
    practice.value = await fetchPlan()
  } catch {
    // 今日任务是辅助信息，读不到就不显示那一块，不要把整页变成错误态。
    practiceFailed.value = true
  }
})
</script>

<template>
  <div class="page">
    <SiteNav active="workbench" />

    <main class="workbench">
      <p class="eyebrow">{{ dateLabel }}</p>
      <h1 class="display-title">把下一场，<em>练成最后一场。</em></h1>
      <p class="lead">
        选一份简历档案和一个岗位档案，面试官只读这两份。中断了也没关系，7 天内回来接着答，额度不会重复扣。
      </p>

      <div class="workbench-grid">
        <section class="paper-card">
          <p class="card-label"><span>本场档案</span><span>会话开始时冻结为只读快照</span></p>

          <template v-if="loading">
            <div class="empty-state">
              <strong>正在读取档案…</strong>
              <span>稍等一下，马上就绪。</span>
            </div>
          </template>

          <template v-else-if="loadFailed">
            <div class="empty-state">
              <strong>暂时没读到你的档案</strong>
              <span>可能是网络抖了一下；刷新页面可以重试。</span>
            </div>
          </template>

          <template v-else-if="resumes.length === 0">
            <div class="empty-state">
              <strong>还没有简历档案</strong>
              <span>建立第一份简历档案后，这里会显示本场要用的简历与岗位。</span>
            </div>
            <RouterLink class="btn-primary" to="/resumes">
              <span>去建一份简历</span><span>→</span>
            </RouterLink>
            <p class="fine workbench-fine">
              简历档案与岗位档案是开始模拟面试的前提：面试官只读这两份，不问通用八股。
            </p>
          </template>

          <template v-else-if="jobs.length === 0">
            <div class="resume-doc">
              <div class="resume-index">01 — 简历</div>
              <div class="resume-name">{{ selectedResume?.name ?? '未选择简历' }}</div>
              <div class="resume-meta">还差一个岗位档案</div>
            </div>
            <div class="empty-state compact">
              <strong>还没有岗位档案</strong>
              <span>面试官需要读目标岗位的 JD 才能出针对性问题。</span>
            </div>
            <RouterLink class="btn-primary" to="/jobs">
              <span>去建一个岗位</span><span>→</span>
            </RouterLink>
          </template>

          <template v-else>
            <div class="pickers">
              <label class="picker">
                <span class="field-label">简历档案</span>
                <select v-model="resumeId">
                  <option v-for="item in resumes" :key="item.id" :value="item.id">
                    {{ item.name }}{{ item.is_default ? '（默认）' : '' }}
                  </option>
                </select>
              </label>
              <label class="picker">
                <span class="field-label">岗位档案</span>
                <select v-model="jobId">
                  <option v-for="item in jobs" :key="item.id" :value="item.id">
                    {{ jobLabel(item) }}
                  </option>
                </select>
              </label>
            </div>

            <div class="resume-doc">
              <div class="resume-index">01 — 本场组合</div>
              <div class="resume-name">{{ selectedResume?.name }}</div>
              <div class="resume-meta">
                {{ selectedJob ? jobLabel(selectedJob) : '未选择岗位' }} ·
                {{ selectedResume?.direction || '未标方向' }}
              </div>
              <p class="snapshot-note">
                开场后简历与岗位会冻结成快照；之后改档案不影响这一场。
              </p>
            </div>

            <button class="btn-primary" type="button" :disabled="!canStart" @click="start">
              <span>{{ starting ? '正在开场…' : '开始这一场' }}</span><span>→</span>
            </button>
            <p v-if="startError" class="form-error start-error">{{ startError }}</p>
            <p class="fine workbench-fine">{{ quotaText }}</p>
          </template>
        </section>

        <aside class="workbench-side">
          <section class="note-card">
            <p class="note-head">
              <span>未完成的场次</span><span>{{ ongoing.length }} 场</span>
            </p>
            <ul v-if="ongoing.length" class="ongoing-list">
              <li v-for="item in ongoing" :key="item.id">
                <RouterLink class="ongoing-link" :to="{ name: 'interview', params: { id: item.id } }">
                  <span class="ongoing-title">继续第 {{ item.rounds_used + 1 }} 轮</span>
                  <span class="ongoing-meta">
                    {{ sessionJobLabel(item) }} · 已答 {{ item.rounds_used }} / {{ item.round_budget }}
                  </span>
                  <span class="ongoing-meta">还剩 {{ remainingDays(item.expires_at) }} 天 · 不重复扣额度</span>
                </RouterLink>
              </li>
            </ul>
            <p v-else class="fine ongoing-empty">没有挂起的场次。中断面试后，这里会出现「继续第 N 轮」。</p>
          </section>

          <section class="note-card">
            <p class="note-head">
              <span>最近完成</span><span>{{ recent.length }} 场</span>
            </p>
            <ul v-if="recent.length" class="ongoing-list">
              <li v-for="item in recent.slice(0, 3)" :key="item.id">
                <RouterLink class="ongoing-link" :to="{ name: 'report', params: { id: item.id } }">
                  <span class="ongoing-title">看复盘 · {{ sessionJobLabel(item) }}</span>
                  <span class="ongoing-meta">
                    已答 {{ item.rounds_used }} 轮 · {{ formatDate(item.ended_at ?? item.started_at) }}
                  </span>
                  <span v-if="item.status === 'abandoned'" class="ongoing-meta">
                    未完成 · 已放弃，已答部分仍可回看
                  </span>
                  <span v-else-if="item.incomplete" class="ongoing-meta">
                    按未完成收尾，结论仍然可看
                  </span>
                </RouterLink>
              </li>
            </ul>
            <p v-else class="fine ongoing-empty">
              结束一场面试后，这里会出现可回看的复盘报告。
            </p>
          </section>

          <section class="note-card">
            <p class="note-head"><span>这一场怎么练</span><span>3 步</span></p>
            <ol class="steps">
              <li><b>选档案</b><span>一份简历 × 一个岗位，只看这两份</span></li>
              <li><b>答 12 轮</b><span>4 个考核点，每个最多追问 3 层</span></li>
              <li><b>拿复盘</b><span>三个维度 + 引用原话 + 3 条改进动作</span></li>
            </ol>
          </section>

          <section v-if="!practiceFailed" class="note-card">
            <p class="note-head">
              <span>今日任务</span>
              <span>{{ todayDone }} / {{ practiceTarget }}</span>
            </p>
            <ol v-if="todayTask && todayTask.questions.length" class="task-list">
              <li v-for="question in todayTask.questions" :key="question.id">
                {{ question.stem }}
              </li>
            </ol>
            <p v-else class="practice-copy">
              今天还没有任务。每天 8:00 会自动出三道题；也可以现在去计划页生成。
            </p>
            <div class="practice-bar" :class="{ 'is-full': practice?.progress.reached }">
              <span :style="{ width: practiceWidth }" />
            </div>
            <p class="practice-copy">
              <template v-if="practice && practice.progress.remaining > 0">
                还有 {{ practice.progress.remaining }} 题就够今天的目标。
              </template>
              <template v-else-if="practice">今天的目标已经够了，想多练也不拦着。</template>
              <template v-else>正在读取今天做了几题…</template>
            </p>
            <RouterLink class="text-link" to="/plan">看学习计划 →</RouterLink>
          </section>

          <section class="note-card">
            <p class="note-head">
              <span>账号</span><span>{{ auth.user?.plan === 'pro' ? 'Pro' : '免费版' }}</span>
            </p>
            <dl class="account">
              <div>
                <dt>邮箱</dt>
                <dd>{{ auth.user?.email }}</dd>
              </div>
              <div>
                <dt>注册于</dt>
                <dd>{{ joinedAt }}</dd>
              </div>
            </dl>
            <button class="btn-primary sign-out" type="button" @click="signOut">
              <span>在这台设备登出</span><span>↩</span>
            </button>
            <RouterLink class="text-link settings-link" to="/settings">设置与隐私 →</RouterLink>
            <p class="fine">登出只让这台设备立刻失效，其他设备上的会话仍然有效。</p>
          </section>
        </aside>
      </div>
    </main>

    <footer class="workbench-footer">
      <span>简历原文不外发 · 公司名默认替换为 [公司_1]</span>
      <span>{{ auth.user?.email }}</span>
    </footer>
  </div>
</template>

<style scoped>
.workbench {
  flex: 1;
  width: 100%;
  max-width: 1120px;
  margin: 0 auto;
  padding: 34px 32px 90px;
}

.workbench-grid {
  display: grid;
  grid-template-columns: minmax(0, 1.35fr) minmax(300px, 0.65fr);
  gap: 46px;
  margin-top: 30px;
}

.workbench-side {
  display: flex;
  flex-direction: column;
  gap: 20px;
}

.workbench-fine {
  margin-top: 12px;
}

.pickers {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 16px;
  padding: 20px 0 4px;
}

.picker {
  display: block;
}

.picker select {
  width: 100%;
  padding: 9px 12px;
  border: 1px solid var(--rule);
  border-radius: 0;
  background: #fffefb;
  color: var(--ink);
  font: inherit;
  font-size: 12.5px;
}

.picker select:focus {
  outline: none;
  border-color: var(--ink);
}

.resume-doc {
  padding: 22px 0 22px;
}

.resume-index {
  font-size: 10.5px;
  letter-spacing: 0.14em;
  color: var(--faint);
}

.resume-name {
  margin-top: 8px;
  font-family: var(--serif);
  font-size: 24px;
  font-weight: 500;
}

.resume-meta {
  margin-top: 4px;
  color: var(--muted);
  font-size: 12.5px;
}

.snapshot-note {
  margin: 12px 0 0;
  color: var(--faint);
  font-size: 11.5px;
}

.start-error {
  margin-top: 10px;
}

.empty-state.compact {
  padding: 18px 0 20px;
}

.ongoing-list {
  margin: 14px 0 0;
  padding: 0;
  list-style: none;
}

.ongoing-list li {
  border-bottom: 1px solid var(--rule);
}

.ongoing-list li:last-child {
  border-bottom: 0;
}

.ongoing-link {
  display: block;
  padding: 11px 0;
  text-decoration: none;
}

.ongoing-link:hover .ongoing-title {
  color: var(--accent);
}

.ongoing-title {
  display: block;
  font-family: var(--serif);
  font-size: 15px;
}

.ongoing-meta {
  display: block;
  margin-top: 2px;
  color: var(--muted);
  font-size: 11.5px;
}

.ongoing-empty {
  padding-top: 14px;
}

.steps {
  margin: 14px 0 0;
  padding: 0;
  list-style: none;
  counter-reset: step;
}

.steps li {
  display: grid;
  grid-template-columns: 74px minmax(0, 1fr);
  gap: 14px;
  padding: 10px 0;
  border-bottom: 1px solid var(--rule);
  font-size: 12.5px;
}

.steps li:last-child {
  border-bottom: 0;
  padding-bottom: 0;
}

.steps b {
  font-family: var(--serif);
  font-size: 14px;
  font-weight: 600;
}

.steps span {
  color: var(--muted);
}

.practice-bar {
  height: 4px;
  margin: 14px 0 10px;
  background: var(--rule);
}

.task-list {
  margin: 12px 0 0;
  padding-left: 18px;
  color: var(--muted);
  font-size: 12px;
  line-height: 1.7;
}

.task-list li {
  margin-bottom: 4px;
}

.practice-bar span {
  display: block;
  height: 100%;
  background: var(--ink);
  transition: width 240ms ease;
}

.practice-bar.is-full span {
  background: #4a7a4a;
}

.practice-copy {
  margin: 0;
  color: var(--muted);
  font-size: 12.5px;
  line-height: 1.7;
}

.account {
  margin: 14px 0 18px;
}

.account div {
  display: flex;
  justify-content: space-between;
  gap: 12px;
  padding: 7px 0;
  border-bottom: 1px dotted var(--rule);
}

.account dt {
  color: var(--faint);
  font-size: 11.5px;
}

.account dd {
  margin: 0;
  font-size: 12.5px;
  word-break: break-all;
  text-align: right;
}

.sign-out {
  background: transparent;
  color: var(--ink);
}

.settings-link {
  display: inline-block;
  margin: 12px 0 8px;
  color: var(--accent);
  font-size: 12.5px;
  text-decoration: none;
}

a.btn-primary {
  text-decoration: none;
}

.workbench-footer {
  display: flex;
  justify-content: space-between;
  gap: 20px;
  padding: 16px 40px;
  border-top: 1px solid var(--rule);
  color: var(--faint);
  font-size: 11px;
}

@container (max-width: 860px) {
  .workbench {
    padding: 28px 20px 64px;
  }

  .workbench-grid {
    grid-template-columns: minmax(0, 1fr);
    gap: 24px;
  }

  .pickers {
    grid-template-columns: minmax(0, 1fr);
  }

  .workbench-footer {
    padding: 14px 20px;
    flex-direction: column;
    gap: 4px;
  }
}
</style>
