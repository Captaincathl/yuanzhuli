<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'

import { messageOf } from '@/api/errors'
import {
  DIFFICULTY_LABELS,
  DIRECTION_LABELS,
  KIND_LABELS,
  RESULT_LABELS,
  fetchPoints,
  fetchProgress,
  fetchQuestions,
  fetchRecords,
  recordPractice,
} from '@/api/practice'
import type {
  PracticeProgress,
  PracticeResult,
  Question,
  QuestionDirection,
  QuestionKind,
  RecordedItem,
} from '@/api/types'
import SiteNav from '@/components/SiteNav.vue'

const items = ref<Question[]>([])
const total = ref(0)
const loading = ref(true)
const loadError = ref('')

const progress = ref<PracticeProgress | null>(null)
const records = ref<RecordedItem[]>([])
const notice = ref('')

const direction = ref<QuestionDirection | ''>('')
const kind = ref<QuestionKind | ''>('')
const difficulty = ref<number | ''>('')

const cursor = ref(0)
const answer = ref('')
const revealed = ref(false)
const points = ref<string[]>([])
const pointsLoading = ref(false)
const pointsError = ref('')
const marked = ref<PracticeResult | null>(null)
const marking = ref(false)

const current = computed<Question | null>(() => items.value[cursor.value] ?? null)
const target = computed(() => progress.value?.target ?? 3)

const canReveal = computed(() => answer.value.trim().length > 0)
const progressPercent = computed(() => {
  if (!progress.value || progress.value.target <= 0) return 0
  return Math.min(100, Math.round((progress.value.done / progress.value.target) * 100))
})

const DIRECTIONS: QuestionDirection[] = ['backend', 'frontend', 'fullstack', 'general']
const KINDS: QuestionKind[] = ['bagu', 'scenario']
const DIFFICULTIES = [1, 2, 3]

async function loadQuestions(): Promise<void> {
  loading.value = true
  loadError.value = ''
  notice.value = '' // 换筛选后旧题的「已记为…」不该留在新题上
  try {
    const listing = await fetchQuestions({
      direction: direction.value,
      kind: kind.value,
      difficulty: difficulty.value,
    })
    items.value = listing.items
    total.value = listing.total
    cursor.value = 0
    resetCard()
  } catch (failure) {
    loadError.value = messageOf(failure)
  } finally {
    loading.value = false
  }
}

async function loadSide(): Promise<void> {
  try {
    const [today, history] = await Promise.all([fetchProgress(), fetchRecords(8)])
    progress.value = today
    records.value = history
  } catch {
    // 侧栏是辅助信息，挂了不该把主卡片也变成错误页
  }
}

function resetCard(): void {
  answer.value = ''
  revealed.value = false
  points.value = []
  pointsError.value = ''
  marked.value = null
}

async function reveal(): Promise<void> {
  if (!current.value || revealed.value) return
  pointsLoading.value = true
  pointsError.value = ''
  try {
    points.value = await fetchPoints(current.value.id)
    revealed.value = true
  } catch (failure) {
    pointsError.value = messageOf(failure)
  } finally {
    pointsLoading.value = false
  }
}

async function mark(result: PracticeResult): Promise<void> {
  if (!current.value || marking.value) return
  marking.value = true
  try {
    await recordPractice(current.value.id, result)
    marked.value = result
    notice.value = `已记为「${RESULT_LABELS[result]}」`
    await loadSide()
  } catch (failure) {
    notice.value = messageOf(failure)
  } finally {
    marking.value = false
  }
}

function next(): void {
  if (cursor.value + 1 < items.value.length) {
    cursor.value += 1
    resetCard()
    return
  }
  notice.value = '这组已经刷完了，换个筛选条件再来一组。'
}

watch([direction, kind, difficulty], loadQuestions)
onMounted(async () => {
  await Promise.all([loadQuestions(), loadSide()])
})
</script>

<template>
  <div class="page">
    <SiteNav active="practice" />

    <main class="practice">
      <header class="practice-head">
        <div>
          <p class="eyebrow">刷题 / PRACTICE</p>
          <h1 class="display-title">一次只答一道，<em>答完再看。</em></h1>
          <p class="lead">
            要点是「该答到什么」的清单，不是标准答案。先用自己的话写两句，再展开对照——直接看答案，练的是记忆不是表达。
          </p>
        </div>
        <div class="today" aria-label="今日刷题进度">
          <span class="today-value">{{ progress?.done ?? 0 }}</span>
          <span class="today-limit">/ {{ target }}</span>
          <span class="today-label">今日已完成</span>
        </div>
      </header>

      <div class="practice-grid">
        <section class="paper-card quiz-card">
          <div class="filters">
            <div class="filter-row">
              <span class="filter-label">方向</span>
              <button
                class="chip"
                :class="{ 'is-on': direction === '' }"
                type="button"
                @click="direction = ''"
              >
                全部
              </button>
              <button
                v-for="value in DIRECTIONS"
                :key="value"
                class="chip"
                :class="{ 'is-on': direction === value }"
                type="button"
                @click="direction = value"
              >
                {{ DIRECTION_LABELS[value] }}
              </button>
            </div>
            <div class="filter-row">
              <span class="filter-label">题型</span>
              <button class="chip" :class="{ 'is-on': kind === '' }" type="button" @click="kind = ''">
                全部
              </button>
              <button
                v-for="value in KINDS"
                :key="value"
                class="chip"
                :class="{ 'is-on': kind === value }"
                type="button"
                @click="kind = value"
              >
                {{ KIND_LABELS[value] }}
              </button>
            </div>
            <div class="filter-row">
              <span class="filter-label">难度</span>
              <button
                class="chip"
                :class="{ 'is-on': difficulty === '' }"
                type="button"
                @click="difficulty = ''"
              >
                全部
              </button>
              <button
                v-for="value in DIFFICULTIES"
                :key="value"
                class="chip"
                :class="{ 'is-on': difficulty === value }"
                type="button"
                @click="difficulty = value"
              >
                {{ DIFFICULTY_LABELS[value] }}
              </button>
            </div>
          </div>

          <p v-if="notice" class="notice" role="status">{{ notice }}</p>

          <p v-if="loading" class="list-hint">正在取题…</p>

          <p v-else-if="loadError" class="form-error">
            {{ loadError }}
            <button class="text-button" type="button" @click="loadQuestions">重试</button>
          </p>

          <div v-else-if="total === 0" class="empty-state">
            <strong>题库还没铺满</strong>
            <span>内置题应该在首次启动时入库；如果这里是空的，说明服务端种子没跑到。</span>
          </div>

          <div v-else-if="!items.length" class="empty-state">
            <strong>这个组合下没有题</strong>
            <span>题库里共有 {{ total }} 道，但当前筛选筛不到。换一个方向或难度试试。</span>
            <button
              class="btn-primary empty-cta"
              type="button"
              @click="direction = ''; kind = ''; difficulty = ''"
            >
              <span>清空筛选</span><span>→</span>
            </button>
          </div>

          <template v-else-if="current">
            <div class="quiz-meta">
              <span class="quiz-index">第 {{ cursor + 1 }} / {{ items.length }} 题</span>
              <span class="quiz-tags">
                {{ DIRECTION_LABELS[current.direction] }} ·
                {{ KIND_LABELS[current.kind] }} ·
                {{ DIFFICULTY_LABELS[current.difficulty] }}
              </span>
            </div>

            <h2 class="stem">{{ current.stem }}</h2>

            <label class="answer-label" for="own-answer">先自己答</label>
            <textarea
              id="own-answer"
              v-model="answer"
              class="answer-box"
              rows="5"
              placeholder="用自己的话讲清结论、理由和你踩过的坑。写两句也行，写不出来也是一种信息。"
              :disabled="revealed"
            />

            <div class="quiz-actions">
              <button
                v-if="!revealed"
                class="btn-primary"
                type="button"
                :disabled="!canReveal || pointsLoading"
                @click="reveal"
              >
                <span>{{ pointsLoading ? '取要点…' : '展开参考要点' }}</span><span>↓</span>
              </button>
              <p v-else class="fine">要点已展开。对照一下：哪一条你答到了，哪一条根本没想到。</p>
            </div>

            <p v-if="!revealed && !canReveal" class="fine">先写两句，再看要点——这一条是产品规则，不是界面限制。</p>
            <p v-if="pointsError" class="form-error">{{ pointsError }}</p>

            <section v-if="revealed" class="points">
              <p class="points-head"><span>参考要点</span><span>不是标准答案</span></p>
              <ol class="points-list">
                <li v-for="point in points" :key="point">{{ point }}</li>
              </ol>

              <div class="mark-row">
                <span class="mark-label">这一题你</span>
                <button
                  class="chip mark-known"
                  :class="{ 'is-on': marked === 'known' }"
                  type="button"
                  :disabled="marking"
                  @click="mark('known')"
                >
                  会
                </button>
                <button
                  class="chip mark-unknown"
                  :class="{ 'is-on': marked === 'unknown' }"
                  type="button"
                  :disabled="marking"
                  @click="mark('unknown')"
                >
                  不会
                </button>
                <button v-if="marked" class="text-button next-button" type="button" @click="next">
                  下一题 →
                </button>
              </div>
              <p v-if="marked" class="fine">
                已记为「{{ RESULT_LABELS[marked] }}」。标过「会」的题不再进计划和每日三题；
                想补薄弱项，去复盘报告页点「加入 7 天计划」。
              </p>
            </section>
          </template>
        </section>

        <aside class="practice-side">
          <section class="note-card">
            <p class="note-head"><span>今日</span><span>{{ progressPercent }}%</span></p>
            <div class="bar" :class="{ 'is-full': progress?.reached }">
              <span :style="{ width: `${progressPercent}%` }" />
            </div>
            <p class="side-copy">
              {{ progress?.done ?? 0 }} / {{ target }} 题
              <template v-if="progress && !progress.reached">
                ，还剩 {{ progress.remaining }} 题。
              </template>
              <template v-else-if="progress">，今天的目标已经够了。</template>
            </p>
            <p class="fine">进度按自然日归零，切天用本地时区，不是服务器时间。</p>
          </section>

          <section class="note-card">
            <p class="note-head"><span>最近练过</span><span>最近 8 条</span></p>
            <ol v-if="records.length" class="record-list">
              <li v-for="item in records" :key="item.id" class="record-row">
                <span class="record-stem">{{ item.stem }}</span>
                <span class="record-result" :class="item.result === 'known' ? 'ok' : 'bad'">
                  {{ RESULT_LABELS[item.result] }}
                </span>
              </li>
            </ol>
            <p v-else class="side-copy muted">还没有练习记录。答完一题并标记后，这里会出现。</p>
          </section>
        </aside>
      </div>

      <p class="fine page-fine">
        题库由人工校对，要点给的是「该答到什么」。模拟面试的题不走题库——那部分按你的简历和岗位现场生成。
      </p>
    </main>

    <footer class="practice-footer">
      <span>题库 · {{ total }} 道，八股 : 场景 = 6 : 4</span>
      <span>猿助力 · MVP</span>
    </footer>
  </div>
</template>

<style scoped>
.practice {
  flex: 1;
  width: 100%;
  max-width: 1120px;
  margin: 0 auto;
  padding: 34px 32px 90px;
}

.practice-head {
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

.practice-grid {
  display: grid;
  grid-template-columns: minmax(0, 1.5fr) minmax(280px, 0.5fr);
  gap: 40px;
  margin-top: 28px;
}

.filters {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding-bottom: 18px;
  border-bottom: 1px solid var(--rule);
}

.filter-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
}

.filter-label {
  width: 34px;
  color: var(--faint);
  font-size: 11px;
  letter-spacing: 0.08em;
}

.chip {
  padding: 3px 10px;
  border: 1px solid var(--rule);
  border-radius: 999px;
  background: transparent;
  color: var(--muted);
  font-family: inherit;
  font-size: 12px;
  cursor: pointer;
}

.chip:hover {
  border-color: var(--muted);
  color: var(--ink);
}

.chip.is-on {
  border-color: var(--ink);
  background: var(--ink);
  color: var(--card);
}

.quiz-meta {
  display: flex;
  justify-content: space-between;
  gap: 12px;
  margin-top: 22px;
  color: var(--faint);
  font-size: 11px;
  letter-spacing: 0.08em;
}

.quiz-tags {
  letter-spacing: 0;
}

.stem {
  margin: 10px 0 22px;
  font-family: var(--serif);
  font-size: 23px;
  font-weight: 500;
  line-height: 1.5;
}

.answer-label {
  display: block;
  margin-bottom: 6px;
  color: var(--faint);
  font-size: 11px;
  letter-spacing: 0.08em;
}

.answer-box {
  width: 100%;
  padding: 12px 14px;
  border: 1px solid var(--rule);
  border-radius: 3px;
  background: var(--card);
  color: var(--ink);
  font-family: inherit;
  font-size: 13.5px;
  line-height: 1.7;
  resize: vertical;
}

.answer-box:focus {
  border-color: var(--muted);
  outline: none;
}

.answer-box:disabled {
  background: var(--paper);
  color: var(--muted);
}

.quiz-actions {
  display: flex;
  align-items: center;
  gap: 14px;
  margin-top: 14px;
}

.points {
  margin-top: 22px;
  padding-top: 18px;
  border-top: 1px solid var(--rule);
}

.points-head {
  display: flex;
  justify-content: space-between;
  margin: 0 0 10px;
  color: var(--faint);
  font-size: 10.5px;
  letter-spacing: 0.14em;
}

.points-list {
  margin: 0;
  padding-left: 18px;
  color: var(--ink);
  font-size: 13px;
  line-height: 1.75;
}

.points-list li {
  margin-bottom: 6px;
}

.mark-row {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: 18px;
}

.mark-label {
  color: var(--faint);
  font-size: 11.5px;
}

.mark-known.is-on {
  border-color: #4a7a4a;
  background: #4a7a4a;
}

.mark-unknown.is-on {
  border-color: var(--accent);
  background: var(--accent);
}

.next-button {
  margin-left: auto;
}

.practice-side {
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
  font-size: 12.5px;
  line-height: 1.7;
}

.side-copy.muted {
  color: var(--muted);
}

.record-list {
  margin: 12px 0 0;
  padding: 0;
  list-style: none;
}

.record-row {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 12px;
  padding: 7px 0;
  border-bottom: 1px dotted var(--rule);
  font-size: 12px;
}

.record-row:last-child {
  border-bottom: 0;
}

.record-stem {
  overflow: hidden;
  color: var(--muted);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.record-result {
  flex: none;
  font-size: 11px;
}

.record-result.ok {
  color: #4a7a4a;
}

.record-result.bad {
  color: var(--accent);
}

.empty-cta {
  margin-top: 16px;
}

.page-fine {
  margin-top: 26px;
}

.practice-footer {
  display: flex;
  justify-content: space-between;
  gap: 20px;
  padding: 16px 40px;
  border-top: 1px solid var(--rule);
  color: var(--faint);
  font-size: 11px;
}

@container (max-width: 900px) {
  .practice {
    padding: 28px 20px 64px;
  }

  .practice-head {
    flex-direction: column;
    gap: 18px;
  }

  .today {
    text-align: left;
  }

  .practice-grid {
    grid-template-columns: minmax(0, 1fr);
    gap: 24px;
  }

  .practice-footer {
    flex-direction: column;
    gap: 4px;
    padding: 14px 20px;
  }
}
</style>
