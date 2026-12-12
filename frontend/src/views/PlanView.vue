<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import { messageOf } from '@/api/errors'
import {
  DIFFICULTY_LABELS,
  KIND_LABELS,
  createPlan,
  fetchPlan,
  setDayDone,
} from '@/api/practice'
import type { PlanDay, PlanSnapshot } from '@/api/types'
import SiteNav from '@/components/SiteNav.vue'

const snapshot = ref<PlanSnapshot | null>(null)
const loading = ref(true)
const loadError = ref('')
const notice = ref('')
const creating = ref(false)
const ticking = ref('')

const weekday = ['周日', '周一', '周二', '周三', '周四', '周五', '周六']

const today = computed<PlanDay | null>(() => snapshot.value?.today ?? null)
const days = computed<PlanDay[]>(() => snapshot.value?.plan?.days ?? [])
const progress = computed(() => snapshot.value?.progress ?? null)
const target = computed(() => progress.value?.target ?? 3)
const progressPercent = computed(() => {
  if (!progress.value || progress.value.target <= 0) return 0
  return Math.min(100, Math.round((progress.value.done / progress.value.target) * 100))
})

/** 服务端按应用时区给的日期优先：浏览器时区不同时，页面不该差一天。 */
function labelOfDate(iso: string): string {
  const parts = iso.split('-').map(Number)
  if (parts.length !== 3 || parts.some((part) => !Number.isInteger(part))) return iso
  const [year, month, day] = parts
  const index = new Date(Date.UTC(year, month - 1, day)).getUTCDay()
  return `${month} 月 ${day} 日 · ${weekday[index]}`
}

async function load(): Promise<void> {
  loading.value = true
  loadError.value = ''
  try {
    snapshot.value = await fetchPlan()
  } catch (failure) {
    loadError.value = messageOf(failure)
  } finally {
    loading.value = false
  }
}

async function generate(): Promise<void> {
  if (creating.value) return
  creating.value = true
  notice.value = ''
  try {
    snapshot.value = await createPlan()
    notice.value = '计划已排好：今天三道，接下来七天每天三道。'
  } catch (failure) {
    notice.value = messageOf(failure)
  } finally {
    creating.value = false
  }
}

async function toggle(day: PlanDay): Promise<void> {
  if (ticking.value) return
  ticking.value = day.date
  try {
    const updated = await setDayDone(day.date, !day.done)
    if (snapshot.value?.plan) {
      const match = snapshot.value.plan.days.find((item) => item.date === updated.date)
      if (match) match.done = updated.done
    }
  } catch (failure) {
    notice.value = messageOf(failure)
  } finally {
    ticking.value = ''
  }
}

onMounted(load)
</script>

<template>
  <div class="page">
    <SiteNav active="plan" />

    <main class="plan">
      <header class="plan-head">
        <div>
          <p class="eyebrow">学习计划 / STUDY PLAN</p>
          <h1 class="display-title">七天一页，<em>每天三道。</em></h1>
          <p class="lead">
            计划按最近一份复盘的薄弱项排出来：技术弱先补八股，项目和表达弱先练场景题。每天 8:00 自动出当天的三道题，标记过「会」的题不再占名额。
          </p>
        </div>
        <div class="today" aria-label="今日任务进度">
          <span class="today-value">{{ progress?.done ?? 0 }}</span>
          <span class="today-limit">/ {{ target }}</span>
          <span class="today-label">今日已完成</span>
        </div>
      </header>

      <p v-if="notice" class="notice" role="status">{{ notice }}</p>

      <p v-if="loading" class="list-hint">正在读取计划…</p>

      <p v-else-if="loadError" class="form-error">
        {{ loadError }}
        <button class="text-button" type="button" @click="load">重试</button>
      </p>

      <div v-else class="plan-grid">
        <div class="plan-main">
          <section class="paper-card">
            <p class="card-label">
              <span>今日任务</span>
              <span>{{ today ? labelOfDate(today.date) : '还没有生成' }}</span>
            </p>

            <template v-if="today && today.questions.length">
              <ol class="task-list">
                <li v-for="(question, index) in today.questions" :key="question.id">
                  <span class="task-index">{{ String(index + 1).padStart(2, '0') }}</span>
                  <span class="task-body">
                    <span class="task-stem">{{ question.stem }}</span>
                    <span class="task-tags">
                      {{ KIND_LABELS[question.kind] }} · {{ DIFFICULTY_LABELS[question.difficulty] }}
                    </span>
                  </span>
                </li>
              </ol>
              <p class="task-copy">
                今天已经练了 {{ today.answered }} / {{ today.questions.length }} 道。
                在刷题页答完并标记「会 / 不会」，进度会自动累计，第二天归零。
              </p>
              <RouterLink class="btn-primary" to="/practice">
                <span>去刷今天的题</span><span>→</span>
              </RouterLink>
            </template>

            <div v-else class="empty-state">
              <strong>今日暂无任务</strong>
              <span>
                每天 8:00 会自动出三道题。如果服务刚启动、或者定时任务没跑成，这里就是空的——不会报错，点一下可以现在生成。
              </span>
              <button class="btn-primary empty-cta" type="button" :disabled="creating" @click="generate">
                <span>{{ creating ? '正在生成…' : '现在生成今日三题' }}</span><span>→</span>
              </button>
            </div>
          </section>

          <section class="paper-card days-card">
            <p class="card-label">
              <span>接下来七天</span>
              <span>从明天开始</span>
            </p>

            <template v-if="days.length">
              <ol class="day-list">
                <li v-for="(day, index) in days" :key="day.date" class="day-row" :class="{ 'is-done': day.done }">
                  <div class="day-head">
                    <span class="day-index">第 {{ index + 1 }} 天</span>
                    <span class="day-date">{{ labelOfDate(day.date) }}</span>
                    <button
                      class="chip done-chip"
                      :class="{ 'is-on': day.done }"
                      type="button"
                      :disabled="ticking === day.date"
                      @click="toggle(day)"
                    >
                      {{ day.done ? '已完成' : '勾掉完成' }}
                    </button>
                  </div>
                  <ul class="day-questions">
                    <li v-for="question in day.questions" :key="question.id">
                      <span class="question-stem">{{ question.stem }}</span>
                      <span class="question-tag">{{ KIND_LABELS[question.kind] }}</span>
                    </li>
                  </ul>
                  <p class="day-copy">当天已练 {{ day.answered }} / {{ day.questions.length }} 道</p>
                </li>
              </ol>
            </template>

            <div v-else class="empty-state">
              <strong>还没有计划</strong>
              <span>计划会给接下来七天各排三道题，题来自题库，并尽量避开你已经标「会」的。</span>
              <button class="btn-primary empty-cta" type="button" :disabled="creating" @click="generate">
                <span>{{ creating ? '正在排…' : '生成七天计划' }}</span><span>→</span>
              </button>
            </div>
          </section>
        </div>

        <aside class="plan-side">
          <section class="note-card">
            <p class="note-head"><span>今日</span><span>{{ progressPercent }}%</span></p>
            <div class="bar" :class="{ 'is-full': progress?.reached }">
              <span :style="{ width: `${progressPercent}%` }" />
            </div>
            <p class="side-copy">
              {{ progress?.done ?? 0 }} / {{ target }} 题
              <template v-if="progress && !progress.reached">，还剩 {{ progress.remaining }} 题。</template>
              <template v-else-if="progress">，今天的目标已经够了。</template>
            </p>
            <p class="fine">进度按自然日归零，切天用应用时区，不是服务器时间。</p>
          </section>

          <section class="note-card">
            <p class="note-head"><span>这份计划怎么排的</span><span>3 条规则</span></p>
            <ol class="rules">
              <li><b>从薄弱项开始</b><span>最近一份复盘里最弱的两个维度决定先补哪种题</span></li>
              <li><b>避开「会」的</b><span>标过会的题不再进计划；不够用了才拿回来补位</span></li>
              <li><b>每天三道</b><span>题多不等于练得多；做不完的计划只会越积越厚</span></li>
            </ol>
          </section>

          <section class="note-card">
            <p class="note-head"><span>为什么要单独一行「今日任务」</span><span>说明</span></p>
            <p class="side-copy">
              七天计划从明天开始，今天的三个题是单独一行：这样刚建完计划也能马上开始练，不会空等一天。
            </p>
          </section>
        </aside>
      </div>

      <p class="fine page-fine">
        计划里的题来自题库，和模拟面试现场生成的问题不是一套。面试练表达，题库补知识点。
      </p>
    </main>

    <footer class="plan-footer">
      <span>每天 8:00 出题 · 单进程定时任务</span>
      <span>猿助力 · MVP</span>
    </footer>
  </div>
</template>

<style scoped>
.plan {
  flex: 1;
  width: 100%;
  max-width: 1120px;
  margin: 0 auto;
  padding: 34px 32px 90px;
}

.plan-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 40px;
}

.today {
  display: grid;
  grid-template-columns: auto auto;
  align-items: baseline;
  gap: 2px 4px;
  text-align: right;
  white-space: nowrap;
}

.today-value {
  font-family: var(--serif);
  font-size: 40px;
  line-height: 1;
}

.today-limit {
  color: var(--faint);
  font-family: var(--serif);
  font-size: 18px;
}

.today-label {
  grid-column: 1 / -1;
  color: var(--faint);
  font-size: 10.5px;
  letter-spacing: 0.14em;
}

.plan-grid {
  display: grid;
  grid-template-columns: minmax(0, 1.5fr) minmax(280px, 0.5fr);
  gap: 40px;
  margin-top: 28px;
}

.plan-main {
  display: flex;
  flex-direction: column;
  gap: 24px;
}

.task-list {
  margin: 18px 0 0;
  padding: 0;
  list-style: none;
}

.task-list li {
  display: grid;
  grid-template-columns: 34px minmax(0, 1fr);
  gap: 10px;
  padding: 14px 0;
  border-bottom: 1px solid var(--rule);
}

.task-list li:last-child {
  border-bottom: 0;
}

.task-index {
  color: var(--faint);
  font-family: var(--serif);
  font-size: 14px;
}

.task-stem {
  display: block;
  font-family: var(--serif);
  font-size: 16px;
  line-height: 1.6;
}

.task-tags {
  display: block;
  margin-top: 4px;
  color: var(--faint);
  font-size: 11px;
}

.task-copy {
  margin: 16px 0 14px;
  color: var(--muted);
  font-size: 12.5px;
  line-height: 1.7;
}

.days-card {
  margin-top: 0;
}

.day-list {
  margin: 14px 0 0;
  padding: 0;
  list-style: none;
}

.day-row {
  padding: 14px 0;
  border-bottom: 1px solid var(--rule);
}

.day-row:last-child {
  border-bottom: 0;
}

.day-head {
  display: flex;
  align-items: baseline;
  gap: 12px;
}

.day-index {
  font-family: var(--serif);
  font-size: 14px;
}

.day-date {
  color: var(--muted);
  font-size: 12px;
}

.done-chip {
  margin-left: auto;
}

.done-chip.is-on {
  border-color: #4a7a4a;
  background: #4a7a4a;
  color: #fff;
}

.day-questions {
  margin: 8px 0 0;
  padding: 0;
  list-style: none;
}

.day-questions li {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 14px;
  padding: 3px 0;
  font-size: 12.5px;
}

.question-stem {
  overflow: hidden;
  color: var(--muted);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.question-tag {
  flex: none;
  color: var(--faint);
  font-size: 10.5px;
}

.day-copy {
  margin: 6px 0 0;
  color: var(--faint);
  font-size: 11px;
}

.plan-side {
  display: flex;
  flex-direction: column;
  gap: 20px;
}

.bar {
  height: 4px;
  margin: 14px 0 10px;
  background: var(--rule);
}

.bar span {
  display: block;
  height: 100%;
  background: var(--ink);
  transition: width 240ms ease;
}

.bar.is-full span {
  background: #4a7a4a;
}

.side-copy {
  margin: 0;
  color: var(--muted);
  font-size: 12.5px;
  line-height: 1.7;
}

.rules {
  margin: 14px 0 0;
  padding: 0;
  list-style: none;
  counter-reset: rule;
}

.rules li {
  display: grid;
  grid-template-columns: 88px minmax(0, 1fr);
  gap: 12px;
  padding: 10px 0;
  border-bottom: 1px solid var(--rule);
  font-size: 12.5px;
}

.rules li:last-child {
  border-bottom: 0;
  padding-bottom: 0;
}

.rules b {
  font-family: var(--serif);
  font-size: 13.5px;
  font-weight: 600;
}

.rules span {
  color: var(--muted);
}

.empty-cta {
  margin-top: 16px;
}

.notice {
  margin: 18px 0 0;
  color: var(--accent);
  font-size: 12.5px;
}

.page-fine {
  margin-top: 26px;
}

.plan-footer {
  display: flex;
  justify-content: space-between;
  gap: 20px;
  padding: 16px 40px;
  border-top: 1px solid var(--rule);
  color: var(--faint);
  font-size: 11px;
}

@container (max-width: 900px) {
  .plan {
    padding: 28px 20px 64px;
  }

  .plan-head {
    flex-direction: column;
    gap: 18px;
  }

  .today {
    text-align: left;
  }

  .plan-grid {
    grid-template-columns: minmax(0, 1fr);
    gap: 24px;
  }

  .plan-footer {
    flex-direction: column;
    gap: 4px;
    padding: 14px 20px;
  }
}
</style>
