import { computed, reactive, ref } from 'vue'

import { POINTS, PRELOADED_TURNS, REPORT, SCRIPT, type Dimension, type Screen } from './mock'

export interface Turn {
  idx: number
  pointId: string
  question: string
  answer: string
  score: number | null
  insufficient: boolean
  hintUsed: boolean
  skipped: boolean
}

export interface PointStat {
  id: string
  label: string
  dimension: Dimension
  targetLayers: number
  layers: number
  resolved: boolean
  note: string
}

function makeTurn(index: number, answer: string, score: number | null, insufficient: boolean): Turn {
  const script = SCRIPT[Math.min(index, SCRIPT.length - 1)]
  return {
    idx: index + 1,
    pointId: script.pointId,
    question: script.question,
    answer,
    score,
    insufficient,
    hintUsed: false,
    skipped: insufficient && score === null,
  }
}

function seedTurns(): Turn[] {
  return PRELOADED_TURNS.map((item) =>
    makeTurn(item.q, SCRIPT[item.q].sample, item.score, item.insufficient),
  )
}

const screen = ref<Screen>('home')
const turns = ref<Turn[]>(seedTurns())
const draft = ref('')
const hintOpen = ref(false)
const nudge = ref('')

const currentQuestion = computed(() => SCRIPT[Math.min(turns.value.length, SCRIPT.length - 1)])
const roundNo = computed(() => Math.min(turns.value.length + 1, SCRIPT.length))
const canEnd = computed(() => turns.value.length >= 8)
const progress = computed(() => Math.round((turns.value.length / SCRIPT.length) * 100))

const pointStats = computed<PointStat[]>(() =>
  POINTS.map((point) => {
    const layers = turns.value.filter((turn) => turn.pointId === point.id && !turn.insufficient).length
    return {
      ...point,
      layers: Math.min(layers, point.targetLayers),
      resolved: layers >= point.targetLayers,
    }
  }),
)

const coveredPoints = computed(() => pointStats.value.filter((point) => point.resolved).length)

const weakPoint = computed(() => pointStats.value.find((point) => !point.resolved) ?? pointStats.value[0])

function reset(): void {
  nudge.value = ''
  hintOpen.value = false
  draft.value = ''
}

function startFresh(): void {
  turns.value = []
  reset()
  screen.value = 'interview'
}

function resume(): void {
  if (turns.value.length === 0) turns.value = seedTurns()
  reset()
  screen.value = 'interview'
}

function pushTurn(answer: string, score: number | null, insufficient: boolean): void {
  const script = currentQuestion.value
  turns.value = [
    ...turns.value,
    {
      idx: turns.value.length + 1,
      pointId: script.pointId,
      question: script.question,
      answer,
      score,
      insufficient,
      hintUsed: hintOpen.value,
      skipped: insufficient && score === null,
    },
  ]
  draft.value = ''
  hintOpen.value = false
  nudge.value = ''
}

function send(): void {
  const text = draft.value.trim()
  if (text.length < 10) {
    nudge.value = '再多说两句（至少 10 个字）——这一轮不计入，别浪费额度。'
    return
  }
  pushTurn(text, 3, false)
  if (turns.value.length >= SCRIPT.length) screen.value = 'report'
}

function skip(): void {
  pushTurn('（这题跳过）', null, true)
  if (turns.value.length >= SCRIPT.length) screen.value = 'report'
}

function hint(): void {
  hintOpen.value = true
}

function fillSample(): void {
  draft.value = currentQuestion.value.sample
}

function finish(): void {
  if (!canEnd.value) {
    nudge.value = '标准场至少 8 轮才能出复盘报告；现在结束只会留下一条「未完成」记录。'
    return
  }
  screen.value = 'report'
}

function backHome(): void {
  reset()
  screen.value = 'home'
}

function restart(): void {
  turns.value = []
  reset()
  screen.value = 'interview'
}

export const session = reactive({
  screen,
  turns,
  draft,
  hintOpen,
  nudge,
  currentQuestion,
  roundNo,
  canEnd,
  progress,
  pointStats,
  coveredPoints,
  weakPoint,
  report: REPORT,
  scriptLength: SCRIPT.length,
  startFresh,
  resume,
  send,
  skip,
  hint,
  fillSample,
  finish,
  backHome,
  restart,
})

export type PrototypeSession = typeof session
