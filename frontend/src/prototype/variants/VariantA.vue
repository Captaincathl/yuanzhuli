<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'

import {
  ACTIVE_JOB,
  ACTIVE_RESUME,
  DIMENSION_LABEL,
  JOB_LIMIT,
  JOBS,
  ONGOING,
  PRACTICE_ITEMS,
  QUOTA,
  RECENT,
  RESUME_LIMIT,
  RESUMES,
  USER,
} from '../mock'
import { session as s } from '../session'

const chatRef = ref<HTMLElement | null>(null)
const practiceDone = computed(() => PRACTICE_ITEMS.filter((item) => item.done).length)
const scoreWidth = (score: number) => `${(score / 5) * 100}%`
const pageName = computed(() => {
  if (s.screen === 'interview') return '面试间'
  if (s.screen === 'report') return '复盘报告'
  return '工作台'
})

watch(
  () => [s.screen, s.turns.length],
  async () => {
    await nextTick()
    const el = chatRef.value
    if (el) el.scrollTop = el.scrollHeight
  },
)
</script>

<template>
  <div class="a" :class="{ 'is-focus': s.screen !== 'home' }">
    <nav class="a-rail">
      <div class="a-logo">猿</div>
      <button class="a-rail-btn is-on" type="button" title="工作台">◱</button>
      <button class="a-rail-btn" type="button" title="简历档案">▤</button>
      <button class="a-rail-btn" type="button" title="岗位档案">◈</button>
      <button class="a-rail-btn" type="button" title="历史复盘">↺</button>
      <div class="a-rail-gap" />
      <button class="a-rail-btn" type="button" title="设置与隐私">⚙</button>
    </nav>

    <main class="a-main">
      <header class="a-bar">
        <div class="a-crumb">
          <span class="a-brand">猿助力</span>
          <span class="a-slash">/</span>
          <span>{{ pageName }}</span>
        </div>
        <div class="a-bar-right">
          <span class="a-chip">今日 {{ QUOTA.interviewsLeft }}/{{ QUOTA.interviewsTotal }} 场</span>
          <span class="a-chip a-chip-hide">刷题 {{ QUOTA.questionsLeft }}/{{ QUOTA.questionsTotal }}</span>
          <span class="a-chip a-chip-ok">● 外发已脱敏</span>
          <span class="a-avatar">{{ USER.name.slice(0, 1) }}</span>
        </div>
      </header>

      <!-- ============ 工作台 ============ -->
      <div v-if="s.screen === 'home'" class="a-scroll">
        <section class="a-strip">
          <div class="a-stat">
            <span class="a-stat-label">今日剩余</span>
            <span class="a-stat-value">{{ QUOTA.interviewsLeft }}<small> / {{ QUOTA.interviewsTotal }} 场</small></span>
          </div>
          <div class="a-stat">
            <span class="a-stat-label">今日刷题</span>
            <span class="a-stat-value">{{ practiceDone }}<small> / {{ PRACTICE_ITEMS.length }} 题</small></span>
          </div>
          <div class="a-stat">
            <span class="a-stat-label">连续准备</span>
            <span class="a-stat-value">{{ USER.streak }}<small> 天</small></span>
          </div>
          <div class="a-stat">
            <span class="a-stat-label">上一场总评</span>
            <span class="a-stat-value">3.4<small> / 5</small></span>
          </div>
        </section>

        <section class="a-hero">
          <div>
            <div class="a-kicker">THU · 12/11 · 距上一场 18 小时</div>
            <h1>把第 7 轮答完，<em>别让这场凉了。</em></h1>
            <p class="a-lede">
              {{ ACTIVE_JOB.company }} · {{ ACTIVE_JOB.title }}｜已用 6 / 12 轮，2 / 4 个考核点已取证。
              昨天 21:40 中断，{{ ONGOING.expiresIn }}后过期。
            </p>
            <div class="a-actions">
              <button class="a-btn a-btn-primary" type="button" @click="s.resume">继续第 7 轮 →</button>
              <button class="a-btn" type="button" @click="s.startFresh">重新开一场</button>
              <button class="a-link" type="button">查看上一场复盘 →</button>
            </div>
          </div>
          <aside class="a-archive">
            <div class="a-panel-title">本场档案 <span>只读快照</span></div>
            <div class="a-archive-row">
              <span class="a-archive-key">简历</span>
              <span class="a-archive-val">{{ ACTIVE_RESUME.name }} <b>默认</b></span>
            </div>
            <div class="a-archive-row">
              <span class="a-archive-key">岗位</span>
              <span class="a-archive-val">{{ ACTIVE_JOB.company }} · {{ ACTIVE_JOB.title }}</span>
            </div>
            <div class="a-archive-meta">
              <span>简历+岗位</span><span>标准 12 轮</span><span>4 个考核点</span>
            </div>
          </aside>
        </section>

        <section class="a-grid">
          <div class="a-panel">
            <div class="a-panel-head">
              <div class="a-panel-title">本场进度 <span>中断可续，额度不重复扣</span></div>
              <div class="a-round">第 6 / 12 轮</div>
            </div>
            <div class="a-segments">
              <i v-for="n in 12" :key="n" :class="{ 'is-done': n <= 6, 'is-next': n === 7 }" />
            </div>
            <ul class="a-points">
              <li v-for="(point, index) in s.pointStats" :key="point.id">
                <span class="a-point-idx">{{ String(index + 1).padStart(2, '0') }}</span>
                <div class="a-point-body">
                  <div class="a-point-label">{{ point.label }}</div>
                  <div class="a-point-note">{{ point.note }}</div>
                </div>
                <span class="a-dim">{{ DIMENSION_LABEL[point.dimension] }}</span>
                <span class="a-layers">
                  <i v-for="n in point.targetLayers" :key="n" :class="{ 'is-fill': n <= point.layers }" />
                </span>
                <span class="a-state" :class="point.resolved ? 'is-ok' : point.layers ? 'is-live' : ''">
                  {{ point.resolved ? '已取证' : point.layers ? '进行中' : '未触碰' }}
                </span>
              </li>
            </ul>
            <button class="a-btn a-btn-primary a-btn-block" type="button" @click="s.resume">
              继续第 7 轮 · 消息积压的定位与恢复
            </button>
          </div>

          <div class="a-panel">
            <div class="a-panel-title">新开一场 <span>扣 1 次今日额度</span></div>
            <label class="a-field">
              <span>简历档案 <b>{{ RESUMES.length }}/{{ RESUME_LIMIT }}</b></span>
              <select>
                <option v-for="resume in RESUMES" :key="resume.id">{{ resume.name }}</option>
              </select>
            </label>
            <label class="a-field">
              <span>岗位档案 <b>{{ JOBS.length }}/{{ JOB_LIMIT }}</b></span>
              <select>
                <option v-for="job in JOBS" :key="job.id">{{ job.company }} · {{ job.title }}</option>
              </select>
            </label>
            <div class="a-field">
              <span>强度</span>
              <div class="a-seg">
                <button class="is-on" type="button">标准 · 12 轮</button>
                <button type="button">快速 · 6 轮</button>
              </div>
            </div>
            <button class="a-btn a-btn-block" type="button" @click="s.startFresh">开始（今日还剩 1 场）</button>
            <p class="a-fine">明日 0 点重置。至少答满 8 轮才会生成复盘报告。</p>
          </div>
        </section>

        <section class="a-panel">
          <div class="a-panel-head">
            <div class="a-panel-title">最近面试 <span>总分只作辅助</span></div>
            <button class="a-link" type="button">全部记录 →</button>
          </div>
          <div class="a-table-wrap">
            <table class="a-table">
              <thead>
                <tr>
                  <th>时间</th>
                  <th>岗位 / 简历</th>
                  <th>轮次</th>
                  <th class="th-dim">项目深度</th>
                  <th class="th-dim">技术准确性</th>
                  <th class="th-dim">表达结构</th>
                  <th>状态</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="item in RECENT" :key="item.id">
                  <td class="a-dim-text">{{ item.date }}</td>
                  <td>
                    <div class="a-strong">{{ item.job }}</div>
                    <div class="a-dim-text">{{ item.resume }}</div>
                  </td>
                  <td>{{ item.rounds }} / 12</td>
                  <td class="a-col-dim"><span class="a-mini"><i :style="{ width: scoreWidth(item.dims.project) }" /></span>{{ item.dims.project }}</td>
                  <td class="a-col-dim"><span class="a-mini"><i :style="{ width: scoreWidth(item.dims.technical) }" /></span>{{ item.dims.technical }}</td>
                  <td class="a-col-dim"><span class="a-mini"><i :style="{ width: scoreWidth(item.dims.communication) }" /></span>{{ item.dims.communication }}</td>
                  <td>
                    <span v-if="item.unfinished" class="a-tag a-tag-warn">未完成</span>
                    <span v-else class="a-tag">已出报告</span>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </section>

        <section class="a-panel">
          <div class="a-panel-head">
            <div class="a-panel-title">今日刷题 <span>来自上一场薄弱项</span></div>
            <span class="a-dim-text">{{ practiceDone }} / {{ PRACTICE_ITEMS.length }} 已完成</span>
          </div>
          <ul class="a-practice">
            <li v-for="item in PRACTICE_ITEMS" :key="item.id" :class="{ 'is-done': item.done }">
              <span class="a-check">{{ item.done ? '✓' : '' }}</span>
              <span class="a-tag">{{ item.kind }}</span>
              <span class="a-stem">{{ item.stem }}</span>
              <button class="a-link" type="button">{{ item.done ? '重看' : '去刷' }}</button>
            </li>
          </ul>
        </section>
      </div>

      <!-- ============ 面试间 ============ -->
      <div v-else-if="s.screen === 'interview'" class="a-room">
        <section class="a-chat-col">
          <header class="a-room-head">
            <button class="a-back" type="button" @click="s.backHome">‹ <span class="a-back-text">工作台</span></button>
            <div class="a-room-meta">
              <div class="a-room-title">{{ ACTIVE_JOB.company }} · {{ ACTIVE_JOB.title }}</div>
              <div class="a-dim-text">{{ ACTIVE_RESUME.name }} · 标准 12 轮 · 4 个考核点（只读快照）</div>
            </div>
            <div class="a-room-progress">
              <span class="a-round">第 {{ s.roundNo }} / 12 轮</span>
              <div class="a-room-bar"><i :style="{ width: s.progress + '%' }" /></div>
            </div>
            <button class="a-btn a-btn-danger" type="button" @click="s.finish">结束面试</button>
          </header>

          <div class="a-point-chips">
            <span
              v-for="(point, index) in s.pointStats"
              :key="point.id"
              :class="{ 'is-ok': point.resolved, 'is-live': !point.resolved && point.layers > 0 }"
            >
              {{ String(index + 1).padStart(2, '0') }} {{ point.label.slice(0, 6) }}
            </span>
          </div>

          <div ref="chatRef" class="a-chat">
            <div class="a-chat-day">本场开始于昨天 21:40 · 续答不重复扣额度</div>
            <template v-for="turn in s.turns" :key="turn.idx">
              <div class="a-msg">
                <div class="a-msg-label">面试官 · 第 {{ turn.idx }} 轮</div>
                <div class="a-bubble a-bubble-q">{{ turn.question }}</div>
              </div>
              <div class="a-msg a-msg-me">
                <div class="a-msg-label">我 · {{ turn.score === null ? '跳过' : `${turn.score} 分` }}</div>
                <div class="a-bubble a-bubble-a" :class="{ 'is-skip': turn.insufficient }">{{ turn.answer }}</div>
              </div>
            </template>

            <div class="a-msg">
              <div class="a-msg-label">面试官 · 第 {{ s.roundNo }} 轮</div>
              <div class="a-bubble a-bubble-q">{{ s.currentQuestion.question }}</div>
              <div v-if="s.hintOpen" class="a-hint">{{ s.currentQuestion.hint }}</div>
            </div>
          </div>

          <div class="a-composer">
            <div v-if="s.nudge" class="a-nudge">{{ s.nudge }}</div>
            <textarea v-model="s.draft" rows="3" placeholder="先给结论，再给机制，最后给兜底。Ctrl/⌘ + Enter 发送" />
            <div class="a-composer-foot">
              <div class="a-composer-tools">
                <button class="a-link" type="button" @click="s.hint">提示（只给方向）</button>
                <button class="a-link" type="button" @click="s.fillSample">填入示例</button>
                <button class="a-link" type="button" @click="s.skip">跳过本题</button>
              </div>
              <div class="a-composer-right">
                <span class="a-dim-text">{{ s.canEnd ? '已满 8 轮，可结束' : '至少答满 8 轮' }}</span>
                <button class="a-btn a-btn-primary" type="button" @click="s.send">发送</button>
              </div>
            </div>
          </div>
        </section>

        <aside class="a-intel">
          <div class="a-panel-title">本场考核点 <span>{{ s.coveredPoints }} / 4 已取证</span></div>
          <div v-for="(point, index) in s.pointStats" :key="point.id" class="a-intel-point" :class="{ 'is-resolved': point.resolved }">
            <div class="a-intel-top">
              <span class="a-point-idx">{{ String(index + 1).padStart(2, '0') }}</span>
              <span class="a-intel-label">{{ point.label }}</span>
              <span class="a-state" :class="point.resolved ? 'is-ok' : point.layers ? 'is-live' : ''">
                {{ point.resolved ? '已取证' : point.layers ? '追问中' : '待问' }}
              </span>
            </div>
            <div class="a-intel-meta">
              <span>{{ DIMENSION_LABEL[point.dimension] }}</span>
              <span class="a-layers">
                <i v-for="n in point.targetLayers" :key="n" :class="{ 'is-fill': n <= point.layers }" />
              </span>
              <span>{{ point.layers }} / {{ point.targetLayers }} 层</span>
            </div>
          </div>

          <div class="a-privacy">
            <div class="a-privacy-title">外发前已脱敏</div>
            <ul>
              <li><span>姓名</span><code>林深 → [姓名_1]</code></li>
              <li><span>公司</span><code>星野科技 → [公司_1]</code></li>
              <li><span>手机</span><code>→ [手机]</code></li>
            </ul>
            <p>简历原文不外发，只发结构化摘要。映射表随请求丢弃。</p>
          </div>
        </aside>
      </div>

      <!-- ============ 复盘报告 ============ -->
      <div v-else class="a-scroll">
        <section class="a-report-head">
          <div>
            <div class="a-kicker">DEBRIEF · 12-11 22:04 · 评分 v1</div>
            <h1>这场最大的问题：<em>失败路径要追问才说。</em></h1>
            <p class="a-lede">
              {{ s.turns.length }} 轮 · {{ s.coveredPoints }} / 4 个考核点已取证 · 共引用 6 处原话作为证据。
            </p>
          </div>
          <div class="a-overall">
            <div class="a-overall-num">3.4<small>/5</small></div>
            <div class="a-dim-text">总分仅作辅助 · 三维等权</div>
          </div>
          <div class="a-report-actions">
            <button class="a-btn a-btn-primary" type="button" @click="s.restart">再练一场</button>
            <button class="a-btn" type="button" @click="s.backHome">回工作台</button>
          </div>
        </section>

        <section class="a-dims">
          <article v-for="dim in s.report.dimensions" :key="dim.key" class="a-panel">
            <div class="a-dim-head">
              <span>{{ DIMENSION_LABEL[dim.key] }}</span>
              <b>{{ dim.score }}</b>
            </div>
            <div class="a-dim-bar"><i :style="{ width: scoreWidth(dim.score) }" /></div>
            <p class="a-verdict">{{ dim.verdict }}</p>
            <blockquote v-for="evidence in dim.evidence" :key="evidence.turn">
              “{{ evidence.quote }}”
              <cite>第 {{ evidence.turn }} 轮</cite>
            </blockquote>
          </article>
        </section>

        <section class="a-grid">
          <div class="a-panel">
            <div class="a-panel-title">考核点覆盖 <span>先看覆盖面，再看分数</span></div>
            <ul class="a-coverage">
              <li v-for="item in s.report.coverage" :key="item.label">
                <span class="a-state is-ok">已取证</span>
                <span class="a-strong">{{ item.label }}</span>
                <span class="a-dim-text">{{ item.rounds }}</span>
              </li>
            </ul>
          </div>
          <div class="a-panel">
            <div class="a-panel-title">信息不足 <span>不参与均分，不当作扣分</span></div>
            <ul class="a-insufficient">
              <li v-for="item in s.report.insufficient" :key="item.turn">
                <span class="a-tag a-tag-warn">第 {{ item.turn }} 轮</span>
                <p>{{ item.reason }}</p>
              </li>
            </ul>
            <p class="a-fine">这题没有得分，也没有扣分。报告里显式列出来，避免误读。</p>
          </div>
        </section>

        <section class="a-panel">
          <div class="a-panel-head">
            <div class="a-panel-title">逐题点评 <span>每条分都挂在原话上</span></div>
            <span class="a-dim-text">{{ s.turns.length }} 轮</span>
          </div>
          <div class="a-table-wrap">
            <table class="a-table">
              <thead>
                <tr>
                  <th>#</th>
                  <th>问题</th>
                  <th>得分</th>
                  <th class="th-evidence">证据 / 判定</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="turn in s.turns" :key="turn.idx">
                  <td class="a-dim-text">{{ String(turn.idx).padStart(2, '0') }}</td>
                  <td class="a-strong">{{ turn.question }}</td>
                  <td>
                    <span v-if="turn.insufficient" class="a-tag a-tag-warn">信息不足</span>
                    <span v-else class="a-score">{{ turn.score }}<small>/5</small></span>
                  </td>
                  <td class="a-col-evidence">
                    <span v-if="turn.insufficient" class="a-dim-text">没有可引用的具体表述</span>
                    <span v-else class="a-quote">“{{ turn.answer.slice(0, 34) }}{{ turn.answer.length > 34 ? '…' : '' }}”</span>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </section>

        <section class="a-actions-list">
          <div class="a-panel-title">改进动作 <span>下一场之前只做这三件事</span></div>
          <ol>
            <li v-for="(item, index) in s.report.improvements" :key="item.title">
              <span class="a-action-idx">{{ String(index + 1).padStart(2, '0') }}</span>
              <div>
                <div class="a-strong">{{ item.title }}</div>
                <p>{{ item.detail }}</p>
              </div>
            </li>
          </ol>
          <div class="a-actions">
            <button class="a-btn a-btn-primary" type="button">加入刷题计划 · {{ s.report.nextPractice }}</button>
            <button class="a-btn" type="button">导出报告</button>
          </div>
        </section>
      </div>
    </main>

    <nav v-if="s.screen === 'home'" class="a-tabs">
      <button class="is-on" type="button"><span>◱</span>工作台</button>
      <button type="button"><span>▤</span>档案</button>
      <button type="button"><span>◇</span>刷题</button>
      <button type="button"><span>{{ USER.name.slice(0, 1) }}</span>我的</button>
    </nav>
  </div>
</template>

<style scoped>
.a {
  --bg: #0a0c10;
  --panel: #11141a;
  --line: #232a34;
  --tx: #e8ecf1;
  --dim: #8d97a7;
  --acc: #c9f46a;
  --acc-ink: #101408;
  --warn: #ffb454;
  position: absolute;
  inset: 0;
  display: grid;
  grid-template-columns: 60px minmax(0, 1fr);
  grid-template-rows: minmax(0, 1fr);
  background: var(--bg);
  color: var(--tx);
  font-family: -apple-system, 'Segoe UI', 'PingFang SC', 'Microsoft YaHei', sans-serif;
  font-size: 13px;
  line-height: 1.5;
}
button,
select,
textarea {
  font: inherit;
  color: inherit;
}
button {
  cursor: pointer;
}

/* rail */
.a-rail {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 6px;
  padding: 14px 0;
  border-right: 1px solid var(--line);
  background: #080a0d;
}
.a-logo {
  width: 32px;
  height: 32px;
  margin-bottom: 14px;
  display: grid;
  place-items: center;
  border-radius: 8px;
  background: var(--acc);
  color: var(--acc-ink);
  font-weight: 800;
}
.a-rail-btn {
  width: 36px;
  height: 36px;
  border: 0;
  border-radius: 8px;
  background: transparent;
  color: #6c7686;
  font-size: 16px;
}
.a-rail-btn:hover,
.a-rail-btn.is-on {
  background: #1a2028;
  color: var(--acc);
}
.a-rail-gap {
  flex: 1;
}

/* frame */
.a-main {
  display: flex;
  flex-direction: column;
  min-width: 0;
  height: 100%;
}
.a-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  height: 52px;
  padding: 0 22px;
  border-bottom: 1px solid var(--line);
  flex: none;
}
.a-crumb {
  display: flex;
  align-items: center;
  gap: 10px;
  color: var(--dim);
}
.a-brand {
  color: var(--tx);
  font-weight: 650;
}
.a-slash {
  color: #3a424e;
}
.a-bar-right {
  display: flex;
  align-items: center;
  gap: 10px;
}
.a-chip {
  padding: 3px 9px;
  border: 1px solid var(--line);
  border-radius: 999px;
  color: var(--dim);
  font-size: 11.5px;
  white-space: nowrap;
}
.a-chip-ok {
  color: var(--acc);
  border-color: #33401f;
  background: #141a0d;
}
.a-avatar {
  width: 26px;
  height: 26px;
  display: grid;
  place-items: center;
  border-radius: 50%;
  background: #26303c;
  font-size: 12px;
}
.a-scroll {
  flex: 1;
  overflow: auto;
  padding: 22px 26px 40px;
  scrollbar-width: thin;
  scrollbar-color: #2a323d transparent;
}
.a-scroll > * + * {
  margin-top: 18px;
}

/* shared */
.a-panel {
  border: 1px solid var(--line);
  border-radius: 10px;
  background: var(--panel);
  padding: 16px 18px;
}
.a-panel-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 12px;
}
.a-panel-title {
  font-size: 12px;
  font-weight: 650;
  letter-spacing: 0.04em;
  color: #b9c2cf;
  text-transform: uppercase;
}
.a-panel-title span {
  margin-left: 8px;
  font-weight: 400;
  letter-spacing: 0;
  text-transform: none;
  color: var(--dim);
}
.a-dim-text {
  color: var(--dim);
  font-size: 12px;
}
.a-strong {
  color: var(--tx);
  font-weight: 550;
}
.a-btn {
  padding: 8px 14px;
  border: 1px solid #2c3440;
  border-radius: 7px;
  background: #171c24;
  color: var(--tx);
  font-size: 12.5px;
}
.a-btn:hover {
  border-color: #3a4553;
  background: #1b212b;
}
.a-btn-primary {
  border-color: var(--acc);
  background: var(--acc);
  color: var(--acc-ink);
  font-weight: 700;
}
.a-btn-primary:hover {
  background: #d7ff85;
  border-color: #d7ff85;
}
.a-btn-danger {
  border-color: #4a2a2a;
  color: #ff9a9a;
  background: transparent;
}
.a-btn-block {
  width: 100%;
  margin-top: 12px;
}
.a-link {
  padding: 0;
  border: 0;
  background: transparent;
  color: var(--dim);
  font-size: 12px;
}
.a-link:hover {
  color: var(--acc);
}

/* home */
.a-strip {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  border: 1px solid var(--line);
  border-radius: 10px;
  background: #0d1015;
}
.a-stat {
  padding: 12px 18px;
}
.a-stat + .a-stat {
  border-left: 1px solid var(--line);
}
.a-stat-label {
  display: block;
  font-size: 11px;
  color: var(--dim);
  letter-spacing: 0.06em;
}
.a-stat-value {
  font-family: ui-monospace, 'SF Mono', Consolas, monospace;
  font-size: 21px;
  line-height: 1.5;
}
.a-stat-value small {
  font-size: 12px;
  color: var(--dim);
}
.a-hero {
  display: grid;
  grid-template-columns: minmax(0, 1.55fr) minmax(260px, 0.75fr);
  gap: 22px;
  padding: 26px;
  border: 1px solid var(--line);
  border-radius: 12px;
  background:
    radial-gradient(900px 260px at 12% -20%, rgba(201, 244, 106, 0.09), transparent 70%),
    var(--panel);
}
.a-kicker {
  font-family: ui-monospace, 'SF Mono', Consolas, monospace;
  font-size: 11px;
  letter-spacing: 0.1em;
  color: var(--acc);
}
.a-hero h1 {
  margin: 10px 0;
  font-size: 30px;
  line-height: 1.25;
  font-weight: 650;
}
.a-hero h1 em {
  font-style: normal;
  color: var(--acc);
}
.a-lede {
  margin: 0;
  max-width: 620px;
  color: var(--dim);
  font-size: 13px;
}
.a-actions {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-top: 20px;
}
.a-archive {
  padding: 14px 16px;
  border: 1px dashed #303a47;
  border-radius: 9px;
  background: rgba(8, 10, 13, 0.5);
}
.a-archive-row {
  display: flex;
  gap: 10px;
  padding: 7px 0;
  border-bottom: 1px solid #1a2029;
  font-size: 12.5px;
}
.a-archive-key {
  flex: none;
  width: 34px;
  color: var(--dim);
}
.a-archive-val b {
  margin-left: 6px;
  padding: 1px 5px;
  border-radius: 3px;
  background: #26301a;
  color: var(--acc);
  font-size: 10px;
  font-weight: 500;
}
.a-archive-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 10px;
}
.a-archive-meta span {
  padding: 2px 7px;
  border-radius: 4px;
  background: #1a2029;
  color: var(--dim);
  font-size: 11px;
}
.a-grid {
  display: grid;
  grid-template-columns: minmax(0, 1.35fr) minmax(280px, 0.65fr);
  gap: 18px;
}
.a-round {
  font-family: ui-monospace, 'SF Mono', Consolas, monospace;
  font-size: 12px;
  color: var(--acc);
}
.a-segments {
  display: grid;
  grid-template-columns: repeat(12, 1fr);
  gap: 4px;
  margin-bottom: 14px;
}
.a-segments i {
  height: 5px;
  border-radius: 2px;
  background: #242b35;
}
.a-segments i.is-done {
  background: var(--acc);
}
.a-segments i.is-next {
  background: var(--warn);
}
.a-points {
  margin: 0;
  padding: 0;
  list-style: none;
}
.a-points li {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 8px 0;
  border-top: 1px solid #1a2029;
}
.a-point-idx {
  font-family: ui-monospace, 'SF Mono', Consolas, monospace;
  font-size: 11px;
  color: #5d6877;
}
.a-point-body {
  flex: 1;
  min-width: 0;
}
.a-point-label {
  font-size: 12.5px;
}
.a-point-note {
  font-size: 11px;
  color: var(--dim);
}
.a-dim {
  padding: 1px 6px;
  border: 1px solid #2b3340;
  border-radius: 4px;
  font-size: 10.5px;
  color: var(--dim);
  white-space: nowrap;
}
.a-layers {
  display: inline-flex;
  gap: 3px;
}
.a-layers i {
  width: 7px;
  height: 7px;
  border: 1px solid #3a4553;
  border-radius: 50%;
}
.a-layers i.is-fill {
  border-color: var(--acc);
  background: var(--acc);
}
.a-state {
  min-width: 46px;
  text-align: right;
  font-size: 10.5px;
  color: #5d6877;
  white-space: nowrap;
}
.a-state.is-ok {
  color: var(--acc);
}
.a-state.is-live {
  color: var(--warn);
}
.a-field {
  display: block;
  margin-bottom: 12px;
}
.a-field > span {
  display: flex;
  justify-content: space-between;
  margin-bottom: 5px;
  font-size: 11px;
  color: var(--dim);
}
.a-field b {
  font-weight: 500;
}
.a-field select {
  width: 100%;
  padding: 8px 10px;
  border: 1px solid #2a323d;
  border-radius: 6px;
  background: #0d1116;
  font-size: 12px;
  text-align: left;
  appearance: none;
}
.a-seg {
  display: flex;
  border: 1px solid #2a323d;
  border-radius: 6px;
  overflow: hidden;
}
.a-seg button {
  flex: 1;
  padding: 7px;
  border: 0;
  background: #0d1116;
  color: var(--dim);
  font-size: 11.5px;
}
.a-seg button.is-on {
  background: #222a35;
  color: var(--acc);
}
.a-fine {
  margin: 8px 0 0;
  font-size: 10.5px;
  line-height: 1.6;
  color: #6c7686;
}
.a-table-wrap {
  overflow-x: auto;
}
.a-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 12px;
}
.a-table th {
  padding: 7px 10px;
  text-align: left;
  font-weight: 500;
  font-size: 10.5px;
  letter-spacing: 0.04em;
  color: var(--dim);
  border-bottom: 1px solid var(--line);
  white-space: nowrap;
}
.a-table td {
  padding: 9px 10px;
  border-bottom: 1px solid #1a2029;
}
.a-table tr:last-child td {
  border-bottom: 0;
}
.a-table tbody tr:hover {
  background: #151a21;
}
.a-mini {
  display: inline-block;
  width: 40px;
  height: 4px;
  margin-right: 6px;
  border-radius: 2px;
  background: #242b35;
  vertical-align: middle;
}
.a-mini i {
  display: block;
  height: 100%;
  border-radius: 2px;
  background: #6f8a3d;
}
.a-tag {
  display: inline-block;
  padding: 1px 6px;
  border: 1px solid #2b3340;
  border-radius: 4px;
  font-size: 10.5px;
  color: var(--dim);
  white-space: nowrap;
}
.a-tag-warn {
  border-color: #4a3a22;
  background: #1d1710;
  color: var(--warn);
}
.a-practice {
  margin: 0;
  padding: 0;
  list-style: none;
}
.a-practice li {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 8px 0;
  border-top: 1px solid #1a2029;
}
.a-practice li.is-done .a-stem {
  color: #6c7686;
  text-decoration: line-through;
}
.a-check {
  width: 16px;
  height: 16px;
  flex: none;
  display: grid;
  place-items: center;
  border: 1px solid #3a4553;
  border-radius: 4px;
  font-size: 10px;
  color: var(--acc);
}
.a-stem {
  flex: 1;
  font-size: 12.5px;
}
.a-practice .a-link {
  flex: none;
}

/* interview */
.a-room {
  flex: 1;
  display: grid;
  grid-template-columns: minmax(0, 1fr) 300px;
  min-height: 0;
}
.a-chat-col {
  display: flex;
  flex-direction: column;
  min-height: 0;
  min-width: 0;
}
.a-room-head {
  display: flex;
  align-items: center;
  gap: 18px;
  padding: 12px 20px;
  border-bottom: 1px solid var(--line);
  flex: none;
}
.a-back {
  border: 0;
  background: transparent;
  color: var(--dim);
  font-size: 12px;
}
.a-room-title {
  font-size: 13.5px;
  font-weight: 600;
}
.a-room-meta {
  flex: 1;
  min-width: 0;
}
.a-room-progress {
  width: 180px;
  flex: none;
}
.a-room-bar {
  height: 4px;
  margin-top: 4px;
  border-radius: 2px;
  background: #242b35;
  overflow: hidden;
}
.a-room-bar i {
  display: block;
  height: 100%;
  background: var(--acc);
  transition: width 0.3s;
}
.a-point-chips {
  display: none;
}
.a-chat {
  flex: 1;
  overflow: auto;
  padding: 20px 24px 8px;
  scrollbar-width: thin;
  scrollbar-color: #2a323d transparent;
}
.a-chat-day {
  margin-bottom: 20px;
  font-size: 10.5px;
  letter-spacing: 0.04em;
  color: #5d6877;
  text-align: center;
}
.a-msg {
  max-width: 660px;
  margin-bottom: 16px;
}
.a-msg-me {
  margin-left: auto;
}
.a-msg-label {
  margin-bottom: 5px;
  font-size: 10.5px;
  color: #6c7686;
}
.a-msg-me .a-msg-label {
  text-align: right;
}
.a-bubble {
  padding: 11px 14px;
  border-radius: 9px;
  font-size: 13px;
  line-height: 1.7;
}
.a-bubble-q {
  border: 1px solid #28313c;
  border-left: 2px solid var(--acc);
  background: #12161d;
}
.a-bubble-a {
  border: 1px solid #253445;
  background: #16202b;
  color: #cfe0f2;
}
.a-bubble-a.is-skip {
  border-color: #3a3226;
  background: #1a1712;
  color: #c9b389;
}
.a-hint {
  margin-top: 6px;
  padding: 8px 12px;
  border: 1px dashed #3d4a2a;
  border-radius: 7px;
  background: #141a0e;
  color: #b9d38a;
  font-size: 11.5px;
}
.a-composer {
  flex: none;
  padding: 10px 20px 16px;
  border-top: 1px solid var(--line);
  background: #0b0e13;
}
.a-nudge {
  margin-bottom: 7px;
  color: var(--warn);
  font-size: 11.5px;
}
.a-composer textarea {
  width: 100%;
  resize: none;
  padding: 10px 12px;
  border: 1px solid #2a323d;
  border-radius: 8px;
  background: #0e1218;
  font-size: 13px;
  line-height: 1.6;
  outline: none;
}
.a-composer textarea:focus {
  border-color: #4d5d2f;
}
.a-composer-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  margin-top: 8px;
}
.a-composer-tools {
  display: flex;
  gap: 14px;
}
.a-composer-right {
  display: flex;
  align-items: center;
  gap: 12px;
}
.a-intel {
  border-left: 1px solid var(--line);
  padding: 18px 16px;
  overflow: auto;
  background: #0c0f14;
}
.a-intel-point {
  margin-top: 8px;
  padding: 10px;
  border: 1px solid #1f252e;
  border-radius: 8px;
  background: #101419;
}
.a-intel-point.is-resolved {
  border-color: #2b3720;
}
.a-intel-top {
  display: flex;
  align-items: center;
  gap: 7px;
}
.a-intel-label {
  flex: 1;
  font-size: 12px;
  line-height: 1.4;
}
.a-intel-meta {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: 7px;
  color: var(--dim);
  font-size: 10.5px;
}
.a-intel-meta .a-layers {
  margin-left: auto;
}
.a-privacy {
  margin-top: 20px;
  padding: 12px;
  border: 1px solid #232c1c;
  border-radius: 8px;
  background: #101408;
}
.a-privacy-title {
  font-size: 10.5px;
  letter-spacing: 0.08em;
  color: var(--acc);
}
.a-privacy ul {
  margin: 8px 0;
  padding: 0;
  list-style: none;
  font-size: 11px;
}
.a-privacy li {
  display: flex;
  justify-content: space-between;
  gap: 8px;
  padding: 3px 0;
  color: var(--dim);
}
.a-privacy code {
  font-family: ui-monospace, 'SF Mono', Consolas, monospace;
  font-size: 10px;
  color: #a9c47c;
}
.a-privacy p {
  margin: 0;
  font-size: 10.5px;
  line-height: 1.6;
  color: #7f8a72;
}

/* report */
.a-report-head {
  display: flex;
  align-items: flex-end;
  gap: 26px;
  padding: 26px;
  border: 1px solid var(--line);
  border-radius: 12px;
  background:
    radial-gradient(700px 240px at 8% -30%, rgba(201, 244, 106, 0.08), transparent 70%),
    var(--panel);
}
.a-report-head > div:first-child {
  flex: 1;
}
.a-report-head h1 {
  margin: 10px 0;
  font-size: 26px;
  line-height: 1.35;
  font-weight: 650;
}
.a-report-head h1 em {
  font-style: normal;
  color: var(--acc);
}
.a-overall {
  flex: none;
  text-align: right;
}
.a-overall-num {
  font-family: ui-monospace, 'SF Mono', Consolas, monospace;
  font-size: 54px;
  line-height: 1;
}
.a-overall-num small {
  font-size: 16px;
  color: var(--dim);
}
.a-report-actions {
  display: flex;
  flex-direction: column;
  gap: 8px;
  flex: none;
}
.a-dims {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 16px;
}
.a-dim-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  font-size: 12px;
  color: var(--dim);
}
.a-dim-head b {
  font-family: ui-monospace, 'SF Mono', Consolas, monospace;
  font-size: 20px;
  color: var(--tx);
}
.a-dim-bar {
  height: 4px;
  margin: 8px 0 12px;
  border-radius: 2px;
  background: #242b35;
}
.a-dim-bar i {
  display: block;
  height: 100%;
  border-radius: 2px;
  background: var(--acc);
}
.a-verdict {
  margin: 0 0 10px;
  font-size: 12.5px;
  line-height: 1.65;
}
.a-dims blockquote {
  margin: 8px 0 0;
  padding-left: 10px;
  border-left: 2px solid #3a4553;
  color: var(--dim);
  font-size: 11.5px;
  line-height: 1.6;
}
.a-dims cite {
  display: block;
  margin-top: 3px;
  font-style: normal;
  font-size: 10px;
  color: #5d6877;
}
.a-coverage {
  margin: 0;
  padding: 0;
  list-style: none;
}
.a-coverage li {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 8px 0;
  border-top: 1px solid #1a2029;
}
.a-coverage li .a-state {
  min-width: 46px;
  text-align: left;
}
.a-coverage li .a-strong {
  flex: 1;
}
.a-insufficient {
  margin: 0;
  padding: 0;
  list-style: none;
}
.a-insufficient li {
  padding: 8px 0;
  border-top: 1px solid #1a2029;
}
.a-insufficient p {
  margin: 6px 0 0;
  font-size: 12px;
  color: #c9b389;
}
.a-score {
  font-family: ui-monospace, 'SF Mono', Consolas, monospace;
  font-size: 15px;
}
.a-score small {
  font-size: 10px;
  color: var(--dim);
}
.a-quote {
  color: var(--dim);
  font-size: 11.5px;
}
.a-actions-list {
  padding: 20px 22px;
  border: 1px solid var(--line);
  border-radius: 10px;
  background: var(--panel);
}
.a-actions-list ol {
  margin: 12px 0 0;
  padding: 0;
  list-style: none;
}
.a-actions-list li {
  display: flex;
  gap: 14px;
  padding: 12px 0;
  border-top: 1px solid #1a2029;
}
.a-action-idx {
  font-family: ui-monospace, 'SF Mono', Consolas, monospace;
  font-size: 11px;
  color: var(--acc);
}
.a-actions-list p {
  margin: 4px 0 0;
  color: var(--dim);
  font-size: 12px;
  line-height: 1.65;
}
.a-actions-list .a-actions {
  margin-top: 14px;
}
.a-tabs {
  display: none;
}

.a-scroll::-webkit-scrollbar,
.a-chat::-webkit-scrollbar {
  width: 8px;
  height: 8px;
}
.a-scroll::-webkit-scrollbar-thumb,
.a-chat::-webkit-scrollbar-thumb {
  border-radius: 4px;
  background: #2a323d;
}
.a-scroll::-webkit-scrollbar-track,
.a-chat::-webkit-scrollbar-track {
  background: transparent;
}

@container (max-width: 760px) {
  .a {
    grid-template-columns: minmax(0, 1fr);
  }
  .a.is-focus .a-bar {
    display: none;
  }
  .a-back {
    padding: 0 2px;
    font-size: 20px;
    line-height: 1;
  }
  .a-back-text {
    display: none;
  }
  .a-room-head {
    display: grid;
    grid-template-columns: auto minmax(0, 1fr) auto;
    gap: 8px;
    padding: 12px 14px 10px;
  }
  .a-back {
    grid-column: 1;
    grid-row: 1;
  }
  .a-room-meta {
    grid-column: 2;
    grid-row: 1;
  }
  .a-room-meta .a-dim-text {
    display: none;
  }
  .a-room-title {
    overflow: hidden;
    font-size: 12.5px;
    white-space: nowrap;
    text-overflow: ellipsis;
  }
  .a-room-head > .a-btn-danger {
    grid-column: 3;
    grid-row: 1;
    padding: 5px 10px;
    font-size: 11px;
  }
  .a-room-progress {
    grid-column: 1 / -1;
    grid-row: 2;
    width: auto;
  }
  .a-rail {
    display: none;
  }
  .a-bar {
    height: 50px;
    padding: 0 16px;
  }
  .a-chip-hide {
    display: none;
  }
  .a-avatar {
    display: none;
  }
  .a-scroll {
    padding: 16px 14px 84px;
  }
  .a-strip {
    grid-template-columns: repeat(2, 1fr);
  }
  .a-stat {
    padding: 10px 14px;
  }
  .a-stat:nth-child(3) {
    border-left: 0;
    border-top: 1px solid var(--line);
  }
  .a-stat:nth-child(4) {
    border-top: 1px solid var(--line);
  }
  .a-hero {
    grid-template-columns: 1fr;
    padding: 18px;
  }
  .a-hero h1 {
    font-size: 24px;
  }
  .a-actions {
    flex-wrap: wrap;
    gap: 8px;
  }
  .a-archive {
    padding: 12px;
  }
  .a-grid,
  .a-dims {
    grid-template-columns: 1fr;
  }
  .a-col-dim,
  .th-dim,
  .a-col-evidence,
  .th-evidence {
    display: none;
  }
  .a-report-head {
    flex-direction: column;
    align-items: flex-start;
    gap: 14px;
    padding: 18px;
  }
  .a-report-head h1 {
    font-size: 21px;
  }
  .a-overall {
    text-align: left;
  }
  .a-overall-num {
    font-size: 40px;
  }
  .a-report-actions {
    flex-direction: row;
    width: 100%;
  }
  .a-report-actions .a-btn {
    flex: 1;
  }
  .a-room {
    grid-template-columns: 1fr;
  }
  .a-intel {
    display: none;
  }
  .a-point-chips {
    display: flex;
    gap: 5px;
    padding: 8px 14px;
    overflow-x: auto;
    border-bottom: 1px solid var(--line);
    scrollbar-width: none;
  }
  .a-point-chips span {
    flex: none;
    padding: 4px 8px;
    border: 1px solid #2b3340;
    border-radius: 999px;
    color: var(--dim);
    font-size: 9px;
    white-space: nowrap;
  }
  .a-point-chips span.is-ok {
    border-color: #33401f;
    background: #141a0d;
    color: var(--acc);
  }
  .a-point-chips span.is-live {
    border-color: #4a3a22;
    color: var(--warn);
  }
  .a-chat {
    padding: 14px 14px 8px;
  }
  .a-msg {
    max-width: 92%;
  }
  .a-composer {
    padding: 8px 14px 12px;
  }
  .a-composer-right .a-dim-text {
    display: none;
  }
  .a-tabs {
    display: grid;
    grid-template-columns: repeat(4, 1fr);
    position: absolute;
    left: 0;
    right: 0;
    bottom: 0;
    padding: 6px 6px 9px;
    border-top: 1px solid var(--line);
    background: #080a0d;
    z-index: 5;
  }
  .a-tabs button {
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 1px;
    border: 0;
    background: transparent;
    color: #6c7686;
    font-size: 9px;
  }
  .a-tabs button span {
    font-size: 15px;
    line-height: 1.2;
  }
  .a-tabs button.is-on {
    color: var(--acc);
  }
}
</style>
