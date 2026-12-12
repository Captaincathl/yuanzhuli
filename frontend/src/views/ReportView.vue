<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import {
  addReportToPlan,
  fetchReport,
  type DebriefReport,
  type ReportTurn,
} from '@/api/reports'
import { sessionErrorOf } from '@/api/sessions'
import { labelOfDate } from '@/lib/display'

const route = useRoute()
const router = useRouter()
const sessionId = computed(() => String(route.params.id ?? ''))

const report = ref<DebriefReport | null>(null)
const loading = ref(true)
const error = ref('')
const adding = ref(false)
const planNotice = ref('')
const planFailed = ref(false)

const roomPath = computed(() => ({ name: 'interview', params: { id: sessionId.value } }))

const DIMENSION_LABELS = computed<Record<string, string>>(() =>
  Object.fromEntries((report.value?.dimensions ?? []).map((item) => [item.dimension, item.label])),
)

const QUALITY_LABELS: Record<string, string> = {
  skipped: '跳过',
  off_topic: '跑题',
  unknown: '无法判断',
  too_short: '回答过短',
  answered: '已作答',
  insufficient: '信息不足',
}

const dateLabel = computed(() => {
  if (!report.value) return ''
  const iso = report.value.session.ended_at ?? report.value.session.started_at
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return ''
  return `${date.getFullYear()} 年 ${date.getMonth() + 1} 月 ${date.getDate()} 日`
})

const strengthLabel = computed(() =>
  report.value?.session.strength === 'quick' ? '快速 6 轮' : '标准 12 轮',
)

const resumeName = computed(() => report.value?.session.resume?.name ?? '未使用简历')

const jobLabel = computed(() => {
  const job = report.value?.session.job
  if (!job) return ''
  return [job.company, job.title].filter(Boolean).join(' · ')
})

function scoreText(score: number | null): string {
  return score === null ? '信息不足' : score.toFixed(1)
}

function turnScoreLabel(turn: ReportTurn): string {
  if (turn.quality === 'skipped' || turn.quality === 'too_short' || turn.insufficient) {
    return turn.quality === 'too_short' ? '未计入' : '信息不足 · 不计分'
  }
  const parts: string[] = []
  if (turn.score !== null) {
    parts.push(`${DIMENSION_LABELS.value[turn.dimension ?? ''] ?? '维度'} ${turn.score} 分`)
  }
  if (turn.structure_score !== null) parts.push(`结构 ${turn.structure_score} 分`)
  return parts.length ? parts.join(' · ') : '已作答'
}

function reasonLabel(reason: string): string {
  return QUALITY_LABELS[reason] ?? reason
}

function scrollToTurn(round: number): void {
  const element = document.getElementById(`turn-${round}`) as HTMLDetailsElement | null
  if (!element) return
  element.open = true
  element.scrollIntoView({ behavior: 'smooth', block: 'center' })
}

async function load(): Promise<void> {
  loading.value = true
  error.value = ''
  try {
    report.value = await fetchReport(sessionId.value)
  } catch (failure) {
    error.value = sessionErrorOf(failure).message
  } finally {
    loading.value = false
  }
}

function backToWorkbench(): void {
  void router.push({ name: 'workbench' })
}

async function addToPlan(): Promise<void> {
  if (adding.value) return
  adding.value = true
  planNotice.value = ''
  planFailed.value = false
  try {
    const addition = await addReportToPlan(sessionId.value)
    if (addition.added > 0) {
      // 加进去的题在计划页的「今日任务」里；把数量带过去，那边不用再猜加了几道
      void router.push({ name: 'plan', query: { added: String(addition.added) } })
      return
    }
    planNotice.value = addition.date
      ? `这份复盘已经加过了（${labelOfDate(addition.date)}），不会再加第二批。`
      : '这份复盘已经加过了，不会再加第二批。'
  } catch (failure) {
    planFailed.value = true
    planNotice.value = sessionErrorOf(failure).message
  } finally {
    adding.value = false
  }
}

onMounted(load)
</script>

<template>
  <div class="page report">
    <header class="report-bar">
      <RouterLink class="bar-link" :to="roomPath">← 面试间</RouterLink>
      <span class="bar-mark">复盘报告</span>
      <RouterLink class="bar-link" to="/">工作台 →</RouterLink>
    </header>

    <main v-if="loading" class="report-state">
      <p class="eyebrow">正在生成复盘</p>
      <h1 class="display-title">把这一场的证据，<em>收成三条动作。</em></h1>
      <p class="lead">算分是即时的；第一次回看还会请模型把结论写成一句话，最多等 30 秒。</p>
    </main>

    <main v-else-if="error" class="report-state">
      <p class="eyebrow">没能打开复盘</p>
      <h1 class="display-title">{{ error }}</h1>
      <div class="state-actions">
        <button class="btn-primary compact-button" type="button" @click="load">重试</button>
        <RouterLink class="text-link" :to="roomPath">回到这一场</RouterLink>
        <button class="text-button" type="button" @click="backToWorkbench">回工作台</button>
      </div>
    </main>

    <main v-else-if="report" class="report-main">
      <section class="report-head">
        <p class="eyebrow">
          {{ dateLabel }} · {{ strengthLabel }} · 评分口径 {{ report.scoring_version }}
        </p>
        <h1 class="display-title">这一场，<em>值得改的三件事。</em></h1>
        <p class="head-meta">
          <span>{{ resumeName }} × {{ jobLabel }}</span>
          <span>已答 {{ report.session.rounds_used }} / {{ report.session.round_budget }} 轮</span>
          <span v-if="report.incomplete" class="stamp">未完成</span>
        </p>
        <p v-if="report.narrative_source === 'basic'" class="inline-note">
          模型暂时不可用，先给出基础结论；结论与引用原话都已就绪，刷新页面会再试一次模型。
        </p>
      </section>

      <div class="report-grid">
        <section class="paper-card" aria-label="三个维度">
          <p class="card-label"><span>总分</span><span>辅助参考</span></p>
          <div class="total-row">
            <span class="total-score">{{ scoreText(report.total.score) }}</span>
            <span v-if="report.total.score !== null" class="total-unit">/ 5</span>
          </div>
          <p class="total-note">{{ report.total.note }}</p>

          <ul class="dimensions">
            <li v-for="dimension in report.dimensions" :key="dimension.dimension" class="dimension">
              <div class="dimension-head">
                <span class="dimension-label">{{ dimension.label }}</span>
                <span class="dimension-score" :class="{ muted: dimension.score === null }">
                  {{ scoreText(dimension.score) }}
                </span>
              </div>
              <div class="bar-track" aria-hidden="true">
                <div
                  class="bar-fill"
                  :style="{ width: dimension.score === null ? '0%' : `${(dimension.score / 5) * 100}%` }"
                />
              </div>
              <p class="dimension-conclusion">{{ dimension.conclusion }}</p>
              <button
                v-for="evidence in dimension.evidence"
                :key="evidence.round"
                class="quote"
                type="button"
                @click="scrollToTurn(evidence.round)"
              >
                <span class="quote-round">第 {{ evidence.round }} 轮</span>
                <span class="quote-text">「{{ evidence.quote }}」</span>
              </button>
              <p v-if="!dimension.evidence.length" class="fine">这一维度没有可引用的原话。</p>
            </li>
          </ul>
        </section>

        <aside class="report-side">
          <section class="note-card">
            <p class="note-head"><span>考核点覆盖</span><span>{{ report.coverage.length }} 个</span></p>
            <table class="coverage">
              <thead>
                <tr>
                  <th scope="col">考核点</th>
                  <th scope="col">轮</th>
                  <th scope="col">取证</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="row in report.coverage" :key="row.idx">
                  <th scope="row">
                    <span class="coverage-label">{{ row.label }}</span>
                    <span class="coverage-dimension">{{ row.dimension_label }}</span>
                  </th>
                  <td>{{ row.rounds }}</td>
                  <td>
                    <span class="evidence" :class="row.resolved ? 'resolved' : 'pending'">
                      {{ row.resolved ? '已取证' : '待取证' }}
                    </span>
                  </td>
                </tr>
              </tbody>
            </table>
            <p class="fine">轮数只算真正计入的轮；回答过短的那次留在对话里，不算一轮。</p>
          </section>

          <section class="note-card actions-card">
            <p class="note-head"><span>下一场之前</span><span>只做这三件事</span></p>
            <ol class="actions">
              <li v-for="(action, index) in report.actions" :key="action">
                <span class="action-index">0{{ index + 1 }}</span>
                <p>{{ action }}</p>
              </li>
            </ol>
            <div class="plan-add">
              <button class="btn-primary" type="button" :disabled="adding" @click="addToPlan">
                <span>{{ adding ? '正在加入…' : '加入 7 天计划' }}</span><span>→</span>
              </button>
              <p class="fine plan-add-note">
                把这一场最弱的两个维度对应的题写进今天的任务：明天起照常每天三道，今天这几道现在就能练。
              </p>
              <p
                v-if="planNotice"
                class="plan-notice"
                :class="{ 'is-error': planFailed }"
                :role="planFailed ? 'alert' : 'status'"
              >
                {{ planNotice }}
              </p>
            </div>
          </section>
        </aside>
      </div>

      <section v-if="report.insufficient_turns.length" class="insufficient">
        <p class="section-label">信息不足 · {{ report.insufficient_turns.length }} 轮</p>
        <p class="section-note">这些轮没有得分，也没有扣分，不参与维度均分。</p>
        <ul class="insufficient-list">
          <li v-for="item in report.insufficient_turns" :key="item.round">
            <span class="insufficient-round">第 {{ item.round }} 轮</span>
            <span class="insufficient-question">{{ item.question }}</span>
            <span class="insufficient-reason">{{ reasonLabel(item.reason) }} · {{ item.note }}</span>
          </li>
        </ul>
      </section>

      <section class="turns-section">
        <p class="section-label">逐题点评</p>
        <details v-for="turn in report.turns" :id="`turn-${turn.round}`" :key="turn.round" class="turn-card">
          <summary>
            <span class="turn-round">
              第 {{ turn.round }} 轮<span v-if="!turn.counted" class="turn-uncounted">补答 · 未计入</span>
            </span>
            <span class="turn-question">{{ turn.question }}</span>
            <span class="turn-score">{{ turnScoreLabel(turn) }}</span>
          </summary>
          <div class="turn-body">
            <p class="block-label">我的回答</p>
            <p class="turn-answer">{{ turn.answer || '（这一轮跳过了）' }}</p>
            <p class="block-label">点评</p>
            <p class="turn-comment">{{ turn.comment }}</p>
            <div v-if="turn.evidence.length" class="turn-evidence">
              <p class="block-label">引用原话</p>
              <p v-for="quote in turn.evidence" :key="quote" class="turn-quote">「{{ quote }}」</p>
            </div>
          </div>
        </details>
        <p v-if="!report.turns.length" class="fine">本场没有可回看的轮次。</p>
      </section>

      <footer class="report-foot">
        <p>评分口径 {{ report.scoring_version }} · 三维等权，信息不足不参与均分。</p>
        <RouterLink class="text-link" :to="roomPath">回到这一场的对话</RouterLink>
      </footer>
    </main>
  </div>
</template>

<style scoped>
.report {
  padding-bottom: 60px;
}

.report-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 18px;
  padding: 18px 40px;
  border-bottom: 1px solid var(--rule);
}

.bar-link {
  color: var(--muted);
  font-size: 12.5px;
  text-decoration: none;
}

.bar-link:hover {
  color: var(--ink);
}

.bar-mark {
  font-family: var(--serif);
  font-size: 17px;
  letter-spacing: 0.02em;
}

.report-state {
  flex: 1;
  width: 100%;
  max-width: 720px;
  margin: 0 auto;
  padding: 80px 32px;
}

.state-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 18px;
  margin-top: 24px;
}

.report-main {
  width: 100%;
  max-width: 1120px;
  margin: 0 auto;
  padding: 34px 32px 60px;
}

.report-head {
  padding-bottom: 22px;
  border-bottom: 1px solid var(--rule);
}

.report-head .eyebrow {
  /* 评分口径是 v1 这种小写版本号，不要被全大写排版改掉。 */
  text-transform: none;
}

.head-meta {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 14px;
  margin: 0;
  color: var(--muted);
  font-size: 12.5px;
}

.stamp {
  padding: 1px 8px;
  border: 1px solid var(--accent);
  color: var(--accent);
  font-size: 10px;
  letter-spacing: 0.12em;
}

.inline-note {
  margin: 14px 0 0;
  color: var(--accent);
  font-size: 12.5px;
}

.report-grid {
  display: grid;
  grid-template-columns: minmax(0, 1.4fr) minmax(300px, 0.6fr);
  gap: 40px;
  margin-top: 28px;
}

.total-row {
  display: flex;
  align-items: baseline;
  gap: 8px;
  margin-top: 18px;
}

.total-score {
  font-family: var(--serif);
  font-size: 64px;
  line-height: 1;
  font-weight: 500;
}

.total-score:not(:only-child) {
  letter-spacing: -0.02em;
}

.total-unit {
  color: var(--faint);
  font-size: 15px;
}

.total-note {
  margin: 8px 0 0;
  color: var(--faint);
  font-size: 11.5px;
}

.dimensions {
  margin: 26px 0 0;
  padding: 0;
  list-style: none;
}

.dimension {
  padding: 18px 0;
  border-top: 1px solid var(--rule);
}

.dimension-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 12px;
}

.dimension-label {
  font-family: var(--serif);
  font-size: 19px;
}

.dimension-score {
  font-size: 13px;
  letter-spacing: 0.04em;
}

.dimension-score.muted {
  color: var(--faint);
  font-size: 11.5px;
}

.bar-track {
  height: 5px;
  margin-top: 8px;
  background: var(--rule);
}

.bar-fill {
  height: 100%;
  background: var(--accent);
  transition: width 300ms ease;
}

.dimension-conclusion {
  margin: 10px 0 0;
  font-size: 13.5px;
}

.quote {
  display: flex;
  align-items: baseline;
  gap: 10px;
  width: 100%;
  margin-top: 10px;
  padding: 8px 12px;
  border: 0;
  border-left: 2px solid var(--accent);
  background: #fbf3ee;
  color: var(--ink);
  text-align: left;
  font: inherit;
}

.quote-round {
  flex: none;
  color: var(--accent);
  font-size: 10.5px;
  letter-spacing: 0.1em;
}

.quote-text {
  font-family: var(--serif);
  font-size: 13.5px;
  line-height: 1.5;
}

.report-side {
  display: flex;
  flex-direction: column;
  gap: 18px;
}

.coverage {
  width: 100%;
  margin-top: 12px;
  border-collapse: collapse;
  font-size: 12px;
}

.coverage th,
.coverage td {
  padding: 9px 0;
  border-bottom: 1px solid var(--rule);
  text-align: left;
  vertical-align: top;
}

.coverage thead th {
  color: var(--faint);
  font-size: 10px;
  font-weight: 400;
  letter-spacing: 0.1em;
}

.coverage tbody th {
  font-weight: 400;
}

.coverage tbody tr:last-child th,
.coverage tbody tr:last-child td {
  border-bottom: 0;
}

.coverage td {
  width: 46px;
  text-align: right;
}

.coverage td:last-child {
  width: 74px;
  text-align: right;
}

.coverage-label {
  display: block;
  font-family: var(--serif);
  font-size: 13.5px;
}

.coverage-dimension {
  display: block;
  color: var(--faint);
  font-size: 10.5px;
}

.evidence {
  display: inline-block;
  padding: 1px 6px;
  border: 1px solid var(--rule);
  font-size: 10px;
  letter-spacing: 0.06em;
  white-space: nowrap;
}

.evidence.resolved {
  border-color: var(--ink);
  color: var(--ink);
}

.evidence.pending {
  color: var(--faint);
}

.actions {
  margin: 16px 0 0;
  padding: 0;
  list-style: none;
}

.actions li {
  display: grid;
  grid-template-columns: 30px minmax(0, 1fr);
  gap: 10px;
  padding: 12px 0;
  border-bottom: 1px dotted var(--rule);
}

.actions li:last-child {
  border-bottom: 0;
  padding-bottom: 0;
}

.action-index {
  font-family: var(--serif);
  font-size: 17px;
  color: var(--accent);
}

.actions p {
  margin: 0;
  font-size: 13px;
}

.plan-add {
  margin-top: 18px;
  padding-top: 16px;
  border-top: 1px dotted var(--rule);
}

.plan-add-note {
  margin-top: 10px;
  line-height: 1.7;
}

.plan-notice {
  margin: 10px 0 0;
  color: var(--muted);
  font-size: 12px;
  line-height: 1.6;
}

.plan-notice.is-error {
  color: var(--accent);
}

.insufficient {
  margin-top: 34px;
  padding: 20px 22px;
  border: 1px solid var(--rule);
  background: var(--card);
}

.section-label {
  margin: 0;
  font-size: 10.5px;
  letter-spacing: 0.16em;
  color: var(--faint);
}

.section-note {
  margin: 6px 0 0;
  color: var(--muted);
  font-size: 12px;
}

.insufficient-list {
  margin: 14px 0 0;
  padding: 0;
  list-style: none;
}

.insufficient-list li {
  display: grid;
  grid-template-columns: 74px minmax(0, 1fr);
  gap: 4px 12px;
  padding: 10px 0;
  border-top: 1px dotted var(--rule);
  font-size: 12.5px;
}

.insufficient-round {
  color: var(--faint);
  font-size: 11px;
  letter-spacing: 0.06em;
}

.insufficient-question {
  color: var(--muted);
}

.insufficient-reason {
  grid-column: 2;
  color: var(--faint);
  font-size: 11px;
}

.turns-section {
  margin-top: 34px;
  padding-top: 22px;
  border-top: 1px solid var(--rule);
}

.turn-card {
  margin-top: 12px;
  border: 1px solid var(--rule);
  background: var(--card);
}

.turn-card summary {
  display: grid;
  grid-template-columns: 66px minmax(0, 1fr) auto;
  gap: 12px;
  align-items: baseline;
  padding: 13px 16px;
  cursor: pointer;
  list-style: none;
}

.turn-card summary::-webkit-details-marker {
  display: none;
}

.turn-card summary::after {
  content: '+';
  color: var(--faint);
  font-size: 14px;
}

.turn-card[open] summary::after {
  content: '−';
}

.turn-card[open] summary {
  border-bottom: 1px solid var(--rule);
}

.turn-round {
  color: var(--faint);
  font-size: 10.5px;
  letter-spacing: 0.08em;
}

.turn-uncounted {
  display: block;
  color: var(--accent);
  font-size: 9.5px;
  letter-spacing: 0.04em;
}

.turn-question {
  font-family: var(--serif);
  font-size: 14px;
}

.turn-score {
  color: var(--muted);
  font-size: 11px;
  white-space: nowrap;
}

.turn-body {
  padding: 16px;
}

.block-label {
  margin: 0 0 4px;
  color: var(--faint);
  font-size: 10px;
  letter-spacing: 0.12em;
}

.turn-answer,
.turn-comment {
  margin: 0 0 14px;
  font-size: 13px;
  white-space: pre-wrap;
}

.turn-answer {
  color: var(--muted);
}

.turn-comment {
  margin-bottom: 0;
}

.turn-evidence {
  margin-top: 14px;
  padding-top: 12px;
  border-top: 1px dotted var(--rule);
}

.turn-quote {
  margin: 4px 0 0;
  font-family: var(--serif);
  font-size: 13px;
  color: var(--accent);
}

.report-foot {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  gap: 12px;
  margin-top: 34px;
  padding-top: 16px;
  border-top: 1px solid var(--rule);
  color: var(--faint);
  font-size: 11px;
}

.report-foot p {
  margin: 0;
}

.text-link {
  color: var(--muted);
  font-size: 12.5px;
  text-decoration: underline;
  text-underline-offset: 3px;
}

.compact-button {
  width: auto;
  min-width: 150px;
  gap: 24px;
}

@container (max-width: 860px) {
  .report-bar {
    padding: 14px 20px;
  }

  .report-state {
    padding: 48px 20px;
  }

  .report-main {
    padding: 24px 20px 48px;
  }

  .report-grid {
    grid-template-columns: minmax(0, 1fr);
    gap: 24px;
  }

  .total-score {
    font-size: 52px;
  }

  .turn-card summary {
    grid-template-columns: 58px minmax(0, 1fr);
  }

  .turn-score {
    grid-column: 2;
  }
}
</style>
