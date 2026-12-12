<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import {
  answerSession,
  endSession,
  fetchSession,
  regenerateQuestion,
  requestHint,
  sessionErrorOf,
  skipQuestion,
  type InterviewSession,
  type SessionEvent,
  type SessionTurn,
} from '@/api/sessions'

const route = useRoute()
const router = useRouter()
const sessionId = computed(() => String(route.params.id ?? ''))

const session = ref<InterviewSession | null>(null)
const loading = ref(true)
const loadError = ref('')
const questionText = ref('')
const answer = ref('')
const busy = ref(false)
const streaming = ref(false)
const scoringIdx = ref<number | null>(null)
const notice = ref('')
const streamNotice = ref('')
const hintError = ref('')
const hintBusy = ref(false)
const hintVisible = ref(false)
const confirmSkip = ref(false)
const confirmEnd = ref(false)
const endNotice = ref('')
const endBusy = ref(false)
const pendingRetry = ref<{ kind: 'answer' | 'question'; answer?: string; message: string } | null>(
  null,
)

const composerEl = ref<HTMLTextAreaElement | null>(null)
const questionEl = ref<HTMLElement | null>(null)

let abort: AbortController | null = null
let acceptedThisCall = false

const DIMENSION_LABELS: Record<string, string> = {
  project_depth: '项目深度',
  technical: '技术深度',
  communication: '表达结构',
}

const isOngoing = computed(() => session.value?.status === 'ongoing')
const progressPct = computed(() => {
  if (!session.value) return 0
  return Math.min(100, Math.round((session.value.rounds_used / session.value.round_budget) * 100))
})
const nextRound = computed(() => {
  if (!session.value) return 1
  if (session.value.status !== 'ongoing') return Math.max(session.value.rounds_used, 1)
  return Math.min(session.value.rounds_used + 1, session.value.round_budget)
})
const resumeName = computed(() => session.value?.resume?.name ?? '未使用简历')
const jobLabel = computed(() => {
  if (!session.value) return ''
  return [session.value.job.company, session.value.job.title].filter(Boolean).join(' · ')
})
const canAnswer = computed(
  () => Boolean(isOngoing.value && questionText.value && !busy.value && !streaming.value),
)
const currentHint = computed(() => (hintVisible.value ? session.value?.current_hint : null))

function scoreLabel(turn: SessionTurn): string {
  if (turn.quality === 'skipped') return '信息不足 · 已跳过'
  if (turn.quality === 'too_short') return '回答过短 · 未计入'
  if (turn.insufficient || turn.score === null) return '信息不足 · 不计分'
  if (turn.score !== null) return `${turn.dimension ? DIMENSION_LABELS[turn.dimension] ?? '维度' : '维度'} ${turn.score} 分`
  return '已作答'
}

function applyEvent(event: SessionEvent): void {
  switch (event.type) {
    case 'turn.accepted':
      acceptedThisCall = true
      session.value = event.session
      questionText.value = ''
      hintVisible.value = false
      hintError.value = ''
      scoringIdx.value = event.turn.idx
      if (event.turn.quality === 'too_short') {
        answer.value = event.turn.answer ?? ''
        notice.value = '再多说两句：这一轮不计入，输入也没有清空。'
      } else {
        answer.value = ''
        notice.value = ''
      }
      streamNotice.value = ''
      void scrollToComposer()
      break
    case 'score.pending':
      scoringIdx.value = event.turn_idx
      break
    case 'question.delta':
      questionText.value += event.text
      streaming.value = true
      break
    case 'question.done':
      session.value = event.session
      questionText.value = event.question ?? ''
      streaming.value = false
      scoringIdx.value = null
      pendingRetry.value = null
      streamNotice.value = ''
      hintVisible.value = false
      void scrollToQuestion()
      break
    case 'session.finished':
      session.value = event.session
      questionText.value = ''
      streaming.value = false
      scoringIdx.value = null
      pendingRetry.value = null
      streamNotice.value = ''
      hintVisible.value = false
      break
    case 'error': {
      streaming.value = false
      scoringIdx.value = null
      const message = event.message || '模型服务暂时不可用，请重试'
      streamNotice.value = message
      pendingRetry.value = { kind: 'question', message }
      break
    }
  }
}

async function scrollToQuestion(): Promise<void> {
  await nextTick()
  questionEl.value?.scrollIntoView({ behavior: 'smooth', block: 'center' })
}

async function scrollToComposer(): Promise<void> {
  await nextTick()
  composerEl.value?.focus()
}

async function load(): Promise<void> {
  loading.value = true
  loadError.value = ''
  try {
    const loaded = await fetchSession(sessionId.value)
    session.value = loaded
    questionText.value = loaded.current_question ?? ''
    if (loaded.status === 'ongoing' && !loaded.current_question) {
      await retryQuestion()
    }
  } catch (failure) {
    loadError.value = sessionErrorOf(failure).message
  } finally {
    loading.value = false
  }
}

async function submit(): Promise<void> {
  if (!session.value || busy.value) return
  const text = answer.value.trim()
  if (!text) {
    notice.value = '先写下你的回答，再说提交。'
    return
  }
  if (text.length < 10) {
    notice.value = '再多说两句：至少写 10 个字。这一轮不会计入，输入还在下面。'
    return
  }
  await sendAnswer(text)
}

async function sendAnswer(text: string): Promise<void> {
  busy.value = true
  streaming.value = false
  notice.value = ''
  streamNotice.value = ''
  pendingRetry.value = null
  acceptedThisCall = false
  abort = new AbortController()
  try {
    await answerSession(sessionId.value, text, applyEvent, abort.signal)
  } catch (failure) {
    if (failure instanceof DOMException && failure.name === 'AbortError') return
    const error = sessionErrorOf(failure)
    streamNotice.value = error.message
    if (acceptedThisCall) {
      pendingRetry.value = { kind: 'question', message: error.message }
    } else {
      // 这一轮还没落库：把回答留在输入框，重试不会丢内容。
      answer.value = text
      pendingRetry.value = { kind: 'answer', answer: text, message: error.message }
    }
  } finally {
    busy.value = false
    streaming.value = false
    abort = null
  }
}

async function doSkip(): Promise<void> {
  confirmSkip.value = false
  if (!session.value || busy.value) return
  busy.value = true
  streaming.value = false
  notice.value = ''
  streamNotice.value = ''
  pendingRetry.value = null
  acceptedThisCall = false
  abort = new AbortController()
  try {
    await skipQuestion(sessionId.value, applyEvent, abort.signal)
  } catch (failure) {
    if (failure instanceof DOMException && failure.name === 'AbortError') return
    const error = sessionErrorOf(failure)
    streamNotice.value = error.message
    pendingRetry.value = { kind: 'question', message: error.message }
  } finally {
    busy.value = false
    streaming.value = false
    abort = null
  }
}

async function retryQuestion(): Promise<void> {
  if (!session.value || busy.value) return
  busy.value = true
  streaming.value = true
  pendingRetry.value = null
  streamNotice.value = ''
  abort = new AbortController()
  try {
    await regenerateQuestion(sessionId.value, applyEvent, abort.signal)
  } catch (failure) {
    if (failure instanceof DOMException && failure.name === 'AbortError') return
    const error = sessionErrorOf(failure)
    streamNotice.value = error.message
    pendingRetry.value = { kind: 'question', message: error.message }
  } finally {
    busy.value = false
    streaming.value = false
    abort = null
  }
}

async function retry(): Promise<void> {
  const pending = pendingRetry.value
  if (!pending) return
  if (pending.kind === 'answer') {
    answer.value = pending.answer ?? answer.value
    await sendAnswer(answer.value)
    return
  }
  await retryQuestion()
}

async function useHint(): Promise<void> {
  if (!session.value || hintBusy.value || !session.value.current_question) return
  hintBusy.value = true
  hintError.value = ''
  try {
    const result = await requestHint(sessionId.value)
    session.value = result.session
    hintVisible.value = true
  } catch (failure) {
    hintError.value = sessionErrorOf(failure).message
  } finally {
    hintBusy.value = false
  }
}

function askSkip(): void {
  confirmEnd.value = false
  endNotice.value = ''
  confirmSkip.value = true
}

function askEnd(): void {
  if (!session.value) return
  confirmSkip.value = false
  endNotice.value = ''
  if (session.value.rounds_used < session.value.min_rounds) {
    endNotice.value = `还差 ${session.value.min_rounds - session.value.rounds_used} 轮才能结束；答满 ${session.value.min_rounds} 轮后随时可以结束。`
    return
  }
  confirmEnd.value = true
}

async function finishNow(): Promise<void> {
  if (!session.value || endBusy.value) return
  endBusy.value = true
  endNotice.value = ''
  try {
    session.value = await endSession(sessionId.value)
    questionText.value = ''
    hintVisible.value = false
    streaming.value = false
    confirmEnd.value = false
  } catch (failure) {
    const error = sessionErrorOf(failure)
    endNotice.value =
      error.code === 'rounds_below_minimum' && error.remainingRounds !== null
        ? `还差 ${error.remainingRounds} 轮才能结束。`
        : error.message
    confirmEnd.value = false
  } finally {
    endBusy.value = false
  }
}

function backToWorkbench(): void {
  void router.push({ name: 'workbench' })
}

onMounted(load)
onBeforeUnmount(() => {
  abort?.abort()
})
</script>

<template>
  <div class="page room">
    <header class="room-bar">
      <RouterLink class="leave-link" to="/">← 离开</RouterLink>
      <div class="rounds">
        <template v-if="session">
          第 {{ nextRound }} 轮 <span>/ 共 {{ session.round_budget }} 轮</span>
        </template>
        <template v-else>正在载入…</template>
      </div>
      <button
        class="end-button"
        type="button"
        :disabled="!isOngoing || busy || endBusy"
        @click="askEnd"
      >
        结束
      </button>
    </header>

    <div class="progress-track" aria-hidden="true">
      <div class="progress-fill" :style="{ width: `${progressPct}%` }" />
    </div>

    <main v-if="loading" class="room-state">
      <p class="eyebrow">正在打开面试间</p>
      <p class="lead">把上一轮的进度从服务端取回来，马上就好。</p>
    </main>

    <main v-else-if="loadError" class="room-state">
      <p class="eyebrow">没能打开这一场</p>
      <h1 class="display-title">{{ loadError }}</h1>
      <button class="btn-primary compact-button" type="button" @click="load">重试</button>
      <RouterLink class="text-link" to="/">回工作台看看其他场次</RouterLink>
    </main>

    <main v-else-if="session" class="room-grid">
      <section class="room-main">
        <p class="eyebrow room-meta">
          {{ resumeName }} × {{ jobLabel }} · 评分口径 {{ session.scoring_version }}
        </p>

        <div ref="questionEl" class="question-block">
          <p class="question-label">面试官</p>
          <h1 v-if="questionText" class="question-text">
            {{ questionText }}<span v-if="streaming" class="caret" />
          </h1>
          <div v-else-if="streaming" class="question-skeleton">
            <span /><span /><span />
          </div>
          <div v-else-if="isOngoing" class="question-pending">
            <p>下一题还没出来。</p>
            <button class="text-button" type="button" @click="retryQuestion">让面试官再说一次</button>
          </div>
          <div v-else class="question-finished">
            <h2>这一场已经结束。</h2>
            <p v-if="session.incomplete">本场按未完成收尾：已答 {{ session.rounds_used }} 轮，复盘报告仍可看。</p>
            <p v-else>已答满 {{ session.rounds_used }} 轮，复盘报告已经可以看了。</p>
            <div class="finish-actions">
              <RouterLink
                class="btn-primary compact-button"
                :to="{ name: 'report', params: { id: sessionId } }"
              >
                <span>看复盘报告</span><span>→</span>
              </RouterLink>
              <button class="text-button" type="button" @click="backToWorkbench">
                回到工作台
              </button>
            </div>
          </div>
        </div>

        <p v-if="streamNotice" class="inline-notice retry-notice">
          {{ streamNotice }}
          <button v-if="pendingRetry" class="text-button" type="button" @click="retry">
            重试{{ pendingRetry.kind === 'answer' ? '这一轮' : '出题' }}
          </button>
        </p>

        <section v-if="session.turns.length" class="transcript">
          <p class="transcript-label">对话记录</p>
          <article v-for="turn in session.turns" :key="turn.idx" class="turn">
            <p class="turn-question">{{ turn.question }}</p>
            <p v-if="turn.quality === 'skipped'" class="turn-answer skipped">已跳过，记为信息不足，不扣分。</p>
            <p v-else-if="turn.quality === 'too_short'" class="turn-answer skipped">
              回答过短，未计入这一轮。
            </p>
            <p v-else class="turn-answer">{{ turn.answer }}</p>
            <p class="turn-score">
              <span>{{ scoreLabel(turn) }}</span>
              <span v-if="scoringIdx === turn.idx" class="scoring">评分中…</span>
            </p>
          </article>
        </section>

        <div v-if="currentHint" class="hint-card">
          <p class="hint-head">方向提示 · 不给答案</p>
          <p class="hint-text">{{ currentHint }}</p>
        </div>
        <p v-if="hintError" class="inline-notice">{{ hintError }}</p>

        <section v-if="isOngoing" class="composer">
          <label class="field-label" for="room-answer">我的回答</label>
          <textarea
            id="room-answer"
            ref="composerEl"
            v-model="answer"
            class="room-textarea"
            :disabled="busy || streaming"
            rows="5"
            placeholder="把做法、取舍和结果说清楚；至少 10 个字。"
            @keydown.ctrl.enter.prevent="submit"
            @keydown.meta.enter.prevent="submit"
          />
          <p v-if="notice" class="inline-notice">{{ notice }}</p>
          <div class="composer-actions">
            <button
              class="ghost-button"
              type="button"
              :disabled="busy || streaming || !session.current_question || hintBusy"
              @click="useHint"
            >
              {{ hintBusy ? '正在想提示…' : '给我一个提示' }}
            </button>
            <button
              class="ghost-button"
              type="button"
              :disabled="busy || streaming || !session.current_question"
              @click="askSkip"
            >
              跳过这题
            </button>
            <button class="btn-primary composer-submit" type="button" :disabled="!canAnswer" @click="submit">
              <span>{{ busy || streaming ? '正在记录…' : '提交回答' }}</span><span>→</span>
            </button>
          </div>
          <p class="fine">
            回答少于 10 个字不会被计入，也不会清空输入。Ctrl / ⌘ + Enter 也可以提交。
          </p>
        </section>

        <div v-if="confirmSkip" class="confirm-strip">
          <p>跳过会记为「信息不足」，不扣分；这一轮仍然计入轮次。</p>
          <div class="confirm-actions">
            <button class="text-button" type="button" @click="confirmSkip = false">先不跳过</button>
            <button class="ghost-button danger" type="button" @click="doSkip">确认跳过</button>
          </div>
        </div>

        <div v-if="confirmEnd" class="confirm-strip">
          <p>结束后本场不能再答；复盘报告会立刻生成，已答内容不会丢。</p>
          <div class="confirm-actions">
            <button class="text-button" type="button" @click="confirmEnd = false">继续答</button>
            <button class="ghost-button danger" type="button" :disabled="endBusy" @click="finishNow">
              {{ endBusy ? '正在结束…' : '确认结束' }}
            </button>
          </div>
        </div>

        <p v-if="endNotice && !confirmEnd" class="inline-notice">{{ endNotice }}</p>

        <p v-if="session.status === 'abandoned'" class="inline-notice">
          这一场已经过期放弃，不再计入练习记录。
        </p>
        <p v-else-if="session.status === 'finished'" class="fine finished-fine">
          本场共 {{ session.round_budget }} 轮，已答 {{ session.rounds_used }} 轮。
        </p>
      </section>

      <aside class="room-side">
        <section class="note-card points-card">
          <p class="note-head"><span>考核点</span><span>4 个</span></p>
          <ul class="points">
            <li v-for="point in session.points" :key="point.idx" class="point">
              <div class="point-head">
                <span class="point-label">{{ point.label }}</span>
                <span class="point-dimension">{{ DIMENSION_LABELS[point.dimension] ?? point.dimension }}</span>
              </div>
              <div class="layer-row">
                <span
                  v-for="layer in point.target_layers"
                  :key="layer"
                  class="layer-seg"
                  :class="{ filled: layer <= point.layers_used }"
                />
                <span class="layer-count">{{ point.layers_used }} / {{ point.target_layers }} 层</span>
              </div>
              <span
                class="evidence"
                :class="point.evidence_state === 'resolved' ? 'resolved' : 'pending'"
              >
                {{ point.evidence_state === 'resolved' ? '已取证' : '待取证' }}
              </span>
            </li>
          </ul>
        </section>

        <section class="note-card">
          <p class="note-head"><span>这一场的规则</span><span>7 天</span></p>
          <ul class="rules">
            <li>
              <b>续答不重复扣额度。</b>
              <span v-if="isOngoing">关掉页面 7 天内回来，从第 {{ nextRound }} 轮接着答。</span>
              <span v-else>这一场已经结束，复盘报告会留在账号里。</span>
            </li>
            <li><b>原文不外发。</b><span>只发简历摘要，公司名默认替换为 [公司_1] 后再发给模型。</span></li>
            <li>
              <b>答满 {{ session.min_rounds }} 轮可结束。</b>
              <span>不足 {{ session.min_rounds }} 轮会被拦下，避免拿到只有几题的复盘。</span>
            </li>
          </ul>
        </section>

        <section class="note-card">
          <p class="note-head"><span>本场档案</span><span>只读快照</span></p>
          <dl class="archive">
            <div>
              <dt>简历</dt>
              <dd>{{ resumeName }}</dd>
            </div>
            <div>
              <dt>岗位</dt>
              <dd>{{ jobLabel }}</dd>
            </div>
            <div>
              <dt>额度</dt>
              <dd>今日还剩 {{ session.quota.remaining }} / {{ session.quota.limit }} 场</dd>
            </div>
          </dl>
        </section>
      </aside>
    </main>
  </div>
</template>

<style scoped>
.room {
  padding-bottom: 40px;
}

.room-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 18px;
  padding: 18px 40px;
  border-bottom: 1px solid var(--rule);
}

.leave-link {
  color: var(--muted);
  font-size: 12.5px;
  text-decoration: none;
}

.leave-link:hover {
  color: var(--ink);
}

.rounds {
  font-family: var(--serif);
  font-size: 17px;
  letter-spacing: 0.02em;
}

.rounds span {
  color: var(--faint);
  font-family: -apple-system, 'Segoe UI', 'PingFang SC', 'Microsoft YaHei', sans-serif;
  font-size: 11.5px;
}

.end-button {
  padding: 6px 14px;
  border: 1px solid var(--ink);
  background: transparent;
  color: var(--ink);
  font-size: 12.5px;
}

.end-button:disabled {
  opacity: 0.4;
}

.progress-track {
  height: 3px;
  background: var(--rule);
}

.progress-fill {
  height: 100%;
  background: var(--accent);
  transition: width 240ms ease;
}

.room-state {
  flex: 1;
  width: 100%;
  max-width: 720px;
  margin: 0 auto;
  padding: 80px 32px;
}

.room-grid {
  display: grid;
  grid-template-columns: minmax(0, 1.5fr) minmax(290px, 0.5fr);
  gap: 48px;
  width: 100%;
  max-width: 1120px;
  margin: 0 auto;
  padding: 34px 32px 80px;
}

.room-main {
  min-width: 0;
}

.room-meta {
  margin-bottom: 26px;
}

.question-block {
  min-height: 150px;
  padding: 26px 28px;
  border: 1px solid var(--rule);
  background: var(--card);
}

.question-label {
  margin: 0 0 12px;
  font-size: 10.5px;
  letter-spacing: 0.16em;
  color: var(--faint);
}

.question-text {
  margin: 0;
  font-family: var(--serif);
  font-size: 27px;
  line-height: 1.45;
  font-weight: 500;
}

.caret {
  display: inline-block;
  width: 2px;
  height: 0.95em;
  margin-left: 3px;
  background: var(--accent);
  vertical-align: -0.08em;
  animation: blink 1s steps(2, start) infinite;
}

@keyframes blink {
  to {
    visibility: hidden;
  }
}

.question-skeleton {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.question-skeleton span {
  height: 18px;
  border-radius: 2px;
  background: linear-gradient(90deg, var(--rule), #ece6d8, var(--rule));
  background-size: 200% 100%;
  animation: shimmer 1.2s linear infinite;
}

.question-skeleton span:nth-child(1) {
  width: 92%;
}

.question-skeleton span:nth-child(2) {
  width: 74%;
}

.question-skeleton span:nth-child(3) {
  width: 46%;
}

@keyframes shimmer {
  to {
    background-position: -200% 0;
  }
}

.question-pending,
.question-finished {
  padding: 8px 0 4px;
}

.question-pending p,
.question-finished p {
  margin: 0 0 10px;
  color: var(--muted);
  font-size: 13px;
}

.question-finished h2 {
  margin: 0 0 10px;
  font-family: var(--serif);
  font-size: 22px;
  font-weight: 500;
}

.finish-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 18px;
  margin-top: 14px;
}

a.btn-primary {
  color: var(--paper);
  text-decoration: none;
}

.compact-button {
  width: auto;
  min-width: 190px;
  margin-top: 8px;
  gap: 28px;
}

.inline-notice {
  margin: 12px 0 0;
  color: var(--accent);
  font-size: 12.5px;
}

.retry-notice {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
}

.transcript {
  margin-top: 30px;
  padding-top: 22px;
  border-top: 1px solid var(--rule);
}

.transcript-label {
  margin: 0 0 14px;
  font-size: 10.5px;
  letter-spacing: 0.16em;
  color: var(--faint);
}

.turn {
  padding: 14px 0;
  border-bottom: 1px dotted var(--rule);
}

.turn:last-child {
  border-bottom: 0;
}

.turn-question {
  margin: 0;
  color: var(--muted);
  font-size: 12.5px;
}

.turn-answer {
  margin: 8px 0 0;
  font-size: 14px;
  white-space: pre-wrap;
}

.turn-answer.skipped {
  color: var(--faint);
  font-style: italic;
}

.turn-score {
  display: flex;
  gap: 12px;
  margin: 8px 0 0;
  color: var(--faint);
  font-size: 11px;
  letter-spacing: 0.06em;
}

.scoring {
  color: var(--accent);
}

.hint-card {
  margin-top: 18px;
  padding: 16px 18px;
  border: 1px dashed var(--accent);
  background: #fbf3ee;
}

.hint-head {
  margin: 0 0 6px;
  color: var(--accent);
  font-size: 10.5px;
  letter-spacing: 0.14em;
}

.hint-text {
  margin: 0;
  font-size: 13.5px;
}

.composer {
  margin-top: 24px;
  padding: 22px 24px;
  border: 1px solid var(--rule);
  background: var(--card);
}

.room-textarea {
  width: 100%;
  min-height: 128px;
  padding: 12px 14px;
  border: 1px solid var(--rule);
  border-radius: 0;
  background: #fffefb;
  color: var(--ink);
  font: inherit;
  line-height: 1.7;
  resize: vertical;
}

.room-textarea:focus {
  outline: none;
  border-color: var(--ink);
}

.room-textarea:disabled {
  background: #f7f3ea;
  color: var(--muted);
}

.composer-actions {
  display: flex;
  align-items: center;
  gap: 18px;
  margin-top: 14px;
}

.composer-submit {
  width: auto;
  min-width: 168px;
  margin-left: auto;
  gap: 26px;
}

.ghost-button {
  padding: 8px 12px;
  border: 1px solid var(--rule);
  background: transparent;
  color: var(--ink);
  font-size: 12.5px;
}

.ghost-button:hover:not(:disabled) {
  border-color: var(--ink);
}

.ghost-button:disabled {
  opacity: 0.4;
}

.ghost-button.danger {
  border-color: var(--accent);
  color: var(--accent);
}

.confirm-strip {
  margin-top: 16px;
  padding: 14px 18px;
  border: 1px solid var(--accent);
  background: #fbf3ee;
  font-size: 12.5px;
}

.confirm-strip p {
  margin: 0;
}

.confirm-actions {
  display: flex;
  align-items: center;
  gap: 16px;
  margin-top: 10px;
}

.finished-fine {
  margin-top: 14px;
}

.room-side {
  display: flex;
  flex-direction: column;
  gap: 18px;
}

.points {
  margin: 8px 0 0;
  padding: 0;
  list-style: none;
}

.point {
  padding: 12px 0;
  border-bottom: 1px solid var(--rule);
}

.point:last-child {
  border-bottom: 0;
  padding-bottom: 0;
}

.point-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 10px;
}

.point-label {
  font-family: var(--serif);
  font-size: 15px;
}

.point-dimension {
  color: var(--faint);
  font-size: 10.5px;
}

.layer-row {
  display: flex;
  align-items: center;
  gap: 5px;
  margin-top: 7px;
}

.layer-seg {
  flex: 1;
  height: 4px;
  background: var(--rule);
}

.layer-seg.filled {
  background: var(--accent);
}

.layer-count {
  margin-left: 4px;
  color: var(--faint);
  font-size: 10.5px;
  white-space: nowrap;
}

.evidence {
  display: inline-block;
  margin-top: 7px;
  padding: 1px 6px;
  border: 1px solid var(--rule);
  font-size: 10px;
  letter-spacing: 0.08em;
}

.evidence.resolved {
  border-color: var(--ink);
  color: var(--ink);
}

.evidence.pending {
  color: var(--faint);
}

.rules {
  margin: 12px 0 0;
  padding: 0;
  list-style: none;
}

.rules li {
  padding: 8px 0;
  border-bottom: 1px dotted var(--rule);
  font-size: 12px;
}

.rules li:last-child {
  border-bottom: 0;
  padding-bottom: 0;
}

.rules b {
  display: block;
  font-family: var(--serif);
  font-size: 13px;
  font-weight: 600;
}

.rules span {
  color: var(--muted);
}

.archive {
  margin: 12px 0 0;
}

.archive div {
  display: flex;
  justify-content: space-between;
  gap: 12px;
  padding: 7px 0;
  border-bottom: 1px dotted var(--rule);
}

.archive dt {
  color: var(--faint);
  font-size: 11px;
  white-space: nowrap;
}

.archive dd {
  margin: 0;
  font-size: 11.5px;
  text-align: right;
  word-break: break-all;
}

@container (max-width: 860px) {
  .room-bar {
    padding: 14px 20px;
  }

  .room-grid {
    grid-template-columns: minmax(0, 1fr);
    gap: 26px;
    padding: 24px 20px 40px;
  }

  .question-text {
    font-size: 23px;
  }

  .composer {
    position: sticky;
    bottom: 0;
    z-index: 2;
    margin: 20px -20px 0;
    padding: 16px 20px calc(16px + env(safe-area-inset-bottom));
    border: 0;
    border-top: 1px solid var(--rule);
    box-shadow: 0 -12px 30px rgb(27 26 23 / 8%);
  }

  .composer-actions {
    flex-wrap: wrap;
    gap: 10px;
  }

  .composer-submit {
    flex: 1 0 100%;
    margin-left: 0;
  }

  .room-state {
    padding: 48px 20px;
  }
}
</style>
