/**
 * 原型专用假数据（throwaway）。口径对齐 docs/DOMAIN-MODEL.md：
 * 4 个考核点 × 最多 3 层追问、标准场 12 轮 / 下限 8 轮、三维等权、有分必有证据。
 * 不要被任何真实接口或持久化逻辑引用。
 */

export type Dimension = 'project' | 'technical' | 'communication'
export type Screen = 'home' | 'interview' | 'report'

export const DIMENSION_LABEL: Record<Dimension, string> = {
  project: '项目深度',
  technical: '技术准确性',
  communication: '表达结构',
}

export const USER = {
  name: '林深',
  maskedName: '林*',
  email: 'l***@foxmail.com',
  streak: 4,
}

export interface ResumeProfile {
  id: string
  name: string
  direction: string
  isDefault: boolean
  updated: string
  tags: string[]
}

export const RESUME_LIMIT = 3

export const RESUMES: ResumeProfile[] = [
  {
    id: 'r1',
    name: '后端版 · 基础架构',
    direction: '后端 / 基础架构',
    isDefault: true,
    updated: '昨天 22:10',
    tags: ['Go / Java', '交易系统', 'MySQL · Redis · Kafka'],
  },
  {
    id: 'r2',
    name: '全栈版 · 小团队',
    direction: '全栈 / 业务',
    isDefault: false,
    updated: '3 天前',
    tags: ['Vue 3', 'FastAPI', '独立交付'],
  },
]

export type JobStatus = 'todo' | 'applied' | 'interviewing'

export interface JobProfile {
  id: string
  company: string
  title: string
  status: JobStatus
  keywords: string[]
  updated: string
}

export const JOB_LIMIT = 10

export const JOB_STATUS_LABEL: Record<JobStatus, string> = {
  todo: '待投',
  applied: '已投',
  interviewing: '面试中',
}

export const JOBS: JobProfile[] = [
  {
    id: 'j1',
    company: '星野科技',
    title: '后端开发工程师（交易）',
    status: 'interviewing',
    keywords: ['分布式事务', '库存', 'Go'],
    updated: '2 小时前',
  },
  {
    id: 'j2',
    company: '云杉支付',
    title: 'Go 后端（清结算）',
    status: 'applied',
    keywords: ['对账', '幂等', '账务'],
    updated: '昨天',
  },
  {
    id: 'j3',
    company: '北辰云',
    title: '平台后端',
    status: 'todo',
    keywords: ['K8s', '可观测性'],
    updated: '12-09',
  },
]

export const QUOTA = {
  interviewsLeft: 1,
  interviewsTotal: 2,
  questionsLeft: 17,
  questionsTotal: 20,
}

export const ACTIVE_JOB = JOBS[0]
export const ACTIVE_RESUME = RESUMES[0]

/** 已有会话：停在第 7 轮，7 天内可续答，额度只在开场扣过一次 */
export const ONGOING = {
  round: 7,
  budget: 12,
  minRounds: 8,
  updated: '昨天 21:40',
  expiresIn: '6 天',
}

export interface RecentSession {
  id: string
  job: string
  resume: string
  date: string
  rounds: number
  overall: number
  dims: Record<Dimension, number>
  unfinished: boolean
}

export const RECENT: RecentSession[] = [
  {
    id: 's1',
    job: '云杉支付 · Go 后端',
    resume: '后端版',
    date: '12-09',
    rounds: 12,
    overall: 3.4,
    dims: { project: 3.6, technical: 3.1, communication: 3.5 },
    unfinished: false,
  },
  {
    id: 's2',
    job: '北辰云 · 平台后端',
    resume: '全栈版',
    date: '12-06',
    rounds: 8,
    overall: 3.1,
    dims: { project: 3.2, technical: 2.9, communication: 3.2 },
    unfinished: true,
  },
  {
    id: 's3',
    job: '星野科技 · 后端',
    resume: '后端版',
    date: '12-03',
    rounds: 6,
    overall: 2.8,
    dims: { project: 3.0, technical: 2.6, communication: 2.8 },
    unfinished: false,
  },
]

export interface PracticeItem {
  id: string
  stem: string
  kind: '八股' | '场景'
  done: boolean
}

export const PRACTICE_ITEMS: PracticeItem[] = [
  { id: 'q1', stem: 'Kafka 消费失败后无限重试，退避与死信队列怎么设计？', kind: '场景', done: true },
  { id: 'q2', stem: '联合索引 (a,b,c)，where b=1 and c=2 还能走索引吗？', kind: '八股', done: false },
  { id: 'q3', stem: '如何用 Redis 实现一把「可靠」的分布式锁？', kind: '八股', done: false },
]

export interface Point {
  id: string
  label: string
  dimension: Dimension
  targetLayers: number
  note: string
}

export const POINTS: Point[] = [
  { id: 'p1', label: '交易链路的幂等与一致性', dimension: 'project', targetLayers: 3, note: '还差失败路径' },
  { id: 'p2', label: '库存扣减的并发控制', dimension: 'technical', targetLayers: 3, note: '对账口径含糊' },
  { id: 'p3', label: '消息积压的定位与恢复', dimension: 'technical', targetLayers: 2, note: '还没触碰' },
  { id: 'p4', label: '线上故障复盘与协作', dimension: 'communication', targetLayers: 2, note: '还没触碰' },
]

export interface ScriptQuestion {
  pointId: string
  question: string
  hint: string
  sample: string
}

export const SCRIPT: ScriptQuestion[] = [
  {
    pointId: 'p1',
    question:
      '先从简历里那套交易系统开始：下单链路上，「扣库存」和「创建订单」你怎么保证不会一个成功一个失败？',
    hint: '提示只给方向：先想「本地事务」的边界，再想「消息投递」的边界。',
    sample:
      '下单时在同一个本地事务里写订单、扣减库存并写一条本地消息，提交后异步发 Kafka；下游消费失败由定时任务扫表补偿，日终对账兜底。',
  },
  {
    pointId: 'p1',
    question: '本地消息表加定时补偿，如果消息重复投递，下游靠什么保证幂等？',
    hint: '从「重复消费」和「业务唯一键」两个词入手，别背八股。',
    sample:
      '每条消息带业务唯一键，消费端用「唯一键 + 状态机」做幂等，重复消息直接丢弃，同时保留消费日志方便排查。',
  },
  {
    pointId: 'p1',
    question: '这套方案和直接上 Seata 比，你当时为什么选前者？',
    hint: '讲取舍：团队规模、排障成本、可观测性，任选两个。',
    sample:
      '当时团队只有两个人，Seata 的部署和排障成本太高；本地消息表虽然要自己写补偿，但链路上每一段都能查到。',
  },
  {
    pointId: 'p2',
    question: '秒杀场景下库存会超卖吗？你的并发控制具体是怎么做的？',
    hint: '先给结论（会不会），再给机制，最后给兜底。',
    sample:
      'Redis 里放库存计数，用 Lua 脚本做原子预扣减，扣成功才允许下单，MySQL 只做最终落库，超卖基本能挡住。',
  },
  {
    pointId: 'p2',
    question: 'Redis 预扣减和 MySQL 落库之间有一致性窗口，这个窗口里用户看到的是什么？',
    hint: '想「状态」而不是「数据」：用户此刻该看到什么状态？',
    sample:
      '窗口期内用户看到的是「已锁定」，订单状态是待确认；前端不做成功提示，等落库回调后才变成已创建。',
  },
  {
    pointId: 'p2',
    question: '如果 Redis 扣减成功、MySQL 写失败，你的补偿会不会把已经卖掉的库存又放出来？',
    hint: '补偿也要幂等；先判断订单状态，再决定放不放。',
    sample:
      '补偿前先查订单状态，只有「未支付且未发货」才回滚库存，并且回滚也走同一套幂等键，避免重复释放。',
  },
  {
    pointId: 'p3',
    question: '假设 Kafka 消费组积压到一百万条，你打开监控先看哪三个指标？',
    hint: '三个指标要能区分「热点分区」「消费变慢」「下游变慢」。',
    sample:
      '先看消费延迟、分区堆积分布和消费速率，判断是单分区热点还是整组变慢，再看下游 RT 和错误率。',
  },
  {
    pointId: 'p3',
    question: '定位到是某个下游接口变慢，你会先扩容还是先降级？依据是什么？',
    hint: '依据是「瓶颈在哪」，不是「哪个操作更熟」。',
    sample:
      '先降级非核心链路，比如暂停积分和推荐；扩容要看瓶颈在消费端还是下游，盲目扩容可能把下游打挂。',
  },
  {
    pointId: 'p4',
    question: '讲一次你印象最深的线上故障：你当时是什么角色，做了什么决定？',
    hint: '90 秒内讲完：一个决策点、一个数字、一个后果。',
    sample:
      '大促当天支付回调堆积，我是值班 owner，先切了降级开关保住主链路，再回滚了那次索引变更。',
  },
  {
    pointId: 'p4',
    question: '复盘之后，你们真正落地了哪些改动？有没有没落地的，为什么？',
    hint: '别只说做了什么，说「为什么没做完」更能体现判断。',
    sample:
      '落地了三件事：回调幂等表、积压告警和一次全链路压测；没落地的是自动扩容，因为预算没批下来。',
  },
  {
    pointId: 'p4',
    question: '最后一个问题：如果让你从 0 搭一套交易链路，前三个月你怎么安排？',
    hint: '先可观测性、再边界、再压测，顺序比清单重要。',
    sample:
      '第一个月补监控和对账，第二个月拆交易与履约边界，第三个月做压测和故障演练，先把可观测性做起来。',
  },
  {
    pointId: 'p4',
    question: '反问环节：关于这个岗位，你想问我什么？',
    hint: '问 SLO、问值班、问团队现在最痛的一件事。',
    sample: '团队现在怎么衡量交易链路的稳定性？有没有明确的 SLO 和故障复盘机制？',
  },
]

/** 续答场景：前 6 轮已答（p1 三层、p2 三层），第 7 轮从「消息积压」开始 */
export const PRELOADED_TURNS = [
  { q: 0, score: 4, insufficient: false },
  { q: 1, score: 3, insufficient: false },
  { q: 2, score: 3, insufficient: false },
  { q: 3, score: 4, insufficient: false },
  { q: 4, score: 3, insufficient: false },
  { q: 5, score: 2, insufficient: false },
]

export const REPORT = {
  overall: 3.4,
  title: '一场关于交易的对话',
  generatedAt: '12-11 22:04',
  dimensions: [
    {
      key: 'project' as Dimension,
      score: 3.6,
      verdict: '能讲清链路，但失败路径要追问才说。',
      evidence: [
        { turn: 1, quote: '本地消息表 + 定时补偿，日终对账兜底' },
        { turn: 3, quote: '团队只有两个人，Seata 的排障成本太高' },
      ],
    },
    {
      key: 'technical' as Dimension,
      score: 3.0,
      verdict: '关键机制说对了，对账口径和幂等键设计含糊。',
      evidence: [
        { turn: 2, quote: '唯一键 + 状态机做幂等，重复消息直接丢弃' },
        { turn: 6, quote: '只有未支付且未发货才回滚库存' },
      ],
    },
    {
      key: 'communication' as Dimension,
      score: 3.6,
      verdict: '有「结论 → 做法 → 结果」的骨架，后半程开始发散。',
      evidence: [{ turn: 9, quote: '我是值班 owner，先切降级开关保住主链路' }],
    },
  ],
  coverage: [
    { label: '交易链路的幂等与一致性', rounds: '3 轮', state: '已取证' },
    { label: '库存扣减的并发控制', rounds: '3 轮', state: '已取证' },
    { label: '消息积压的定位与恢复', rounds: '2 轮', state: '已取证' },
    { label: '线上故障复盘与协作', rounds: '2 轮', state: '已取证' },
  ],
  insufficient: [{ turn: 7, reason: '只答了「看监控」，没有给指标与判断顺序' }],
  improvements: [
    {
      title: '每个方案补一句「失败长什么样」',
      detail: '这次 4 次追问都停在失败路径上；回答时主动说出「如果这一步挂了，我会…」。',
    },
    {
      title: '把幂等键设计练成肌肉记忆',
      detail: '刷 3 道「重复消费 / 重复支付」场景题，固定用「唯一键 + 状态机 + 补偿」三段式。',
    },
    {
      title: '复盘故事压到 90 秒',
      detail: '第 9 题讲了 3 分钟才到重点；用 STAR 只留一个决策点和一个数字。',
    },
  ],
  nextPractice: 'Kafka 重试与幂等 · 3 题',
}
