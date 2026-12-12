<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'

import { fetchProgress } from '@/api/practice'
import { fetchResumes } from '@/api/resumes'
import type { PracticeProgress, Resume } from '@/api/types'
import SiteNav from '@/components/SiteNav.vue'
import { useAuthStore } from '@/stores/auth'

const auth = useAuthStore()
const router = useRouter()

const resumes = ref<Resume[]>([])
const resumeLimit = ref<number | null>(null)
const resumeLoading = ref(true)
const resumeFailed = ref(false)

const practice = ref<PracticeProgress | null>(null)
const practiceFailed = ref(false)
const practiceTarget = computed(() => practice.value?.target ?? 3)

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
  () => (practice.value ? labelOfDate(practice.value.date) : null) ?? browserDateLabel,
)

const defaultResume = computed(
  () => resumes.value.find((item) => item.is_default) ?? resumes.value[0] ?? null,
)

function formatDate(iso: string): string {
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return '—'
  return `${date.getFullYear()} 年 ${date.getMonth() + 1} 月 ${date.getDate()} 日`
}

const joinedAt = computed(() => (auth.user ? formatDate(auth.user.created_at) : '—'))

const practiceWidth = computed(() => {
  if (!practice.value || practice.value.target <= 0) return '0%'
  const percent = Math.min(100, Math.round((practice.value.done / practice.value.target) * 100))
  return `${percent}%`
})

async function signOut(): Promise<void> {
  await auth.logout()
  await router.replace({ name: 'login' })
}

onMounted(async () => {
  try {
    const listing = await fetchResumes()
    resumes.value = listing.items
    resumeLimit.value = listing.limit
  } catch {
    // 工作台是落点页，档案接口挂了也不该谎报「还没有档案」。
    resumeFailed.value = true
  } finally {
    resumeLoading.value = false
  }

  try {
    practice.value = await fetchProgress()
  } catch {
    // 刷题进度是辅助信息，读不到就不显示那一行，不要把整页变成错误态。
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

          <template v-if="defaultResume">
            <div class="resume-doc">
              <div class="resume-index">01 — 简历</div>
              <div class="resume-name">
                {{ defaultResume.name }}
                <span v-if="defaultResume.is_default" class="badge">默认</span>
              </div>
              <div class="resume-meta">
                {{ defaultResume.direction || '未标方向' }} ·
                {{ resumes.length }} / {{ resumeLimit ?? '—' }} 份档案
              </div>
              <RouterLink class="text-link" to="/resumes">管理简历档案 →</RouterLink>
            </div>
            <button class="btn-primary" type="button" disabled>
              <span>开始这一场</span><span>→</span>
            </button>
            <p class="fine workbench-fine">
              开始面试还需要一个岗位档案，面试官会同时读简历摘要与岗位要求。
            </p>
          </template>

          <template v-else-if="resumeLoading">
            <div class="empty-state">
              <strong>正在读取档案…</strong>
              <span>稍等一下，马上就绪。</span>
            </div>
          </template>

          <template v-else-if="resumeFailed">
            <div class="empty-state">
              <strong>暂时没读到你的档案</strong>
              <span>可能是网络抖了一下；去档案页可以重试。</span>
            </div>
            <RouterLink class="btn-primary" to="/resumes">
              <span>打开简历档案</span><span>→</span>
            </RouterLink>
          </template>

          <template v-else>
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
        </section>

        <aside class="workbench-side">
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
              <span>今日刷题</span>
              <span>{{ practice?.done ?? 0 }} / {{ practiceTarget }}</span>
            </p>
            <div class="practice-bar" :class="{ 'is-full': practice?.reached }">
              <span :style="{ width: practiceWidth }" />
            </div>
            <p class="practice-copy">
              <template v-if="practice && practice.remaining > 0">
                还有 {{ practice.remaining }} 题就够今天的目标。
              </template>
              <template v-else-if="practice">今天的目标已经够了，想多练也不拦着。</template>
              <template v-else>正在读取今天做了几题…</template>
            </p>
            <RouterLink class="text-link" to="/practice">去刷题 →</RouterLink>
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

.resume-doc {
  padding: 26px 0 22px;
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

.text-link {
  display: inline-block;
  margin-top: 14px;
  color: var(--accent);
  font-size: 12.5px;
  text-decoration: none;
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

  .workbench-footer {
    padding: 14px 20px;
    flex-direction: column;
    gap: 4px;
  }
}
</style>
