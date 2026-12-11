<script setup lang="ts">
import { computed } from 'vue'

import {
  ACTIVE_JOB,
  ACTIVE_RESUME,
  DIMENSION_LABEL,
  JOB_LIMIT,
  JOBS,
  PRACTICE_ITEMS,
  QUOTA,
  RECENT,
  RESUME_LIMIT,
  RESUMES,
  USER,
} from '../mock'
import { session as s } from '../session'

const practiceDone = computed(() => PRACTICE_ITEMS.filter((item) => item.done).length)
const lastReport = RECENT[0]
const dimLine = Object.entries(lastReport.dims)
  .map(([key, value]) => `${DIMENSION_LABEL[key as keyof typeof DIMENSION_LABEL]} ${value}`)
  .join(' · ')
</script>

<template>
  <div class="b">
    <header class="b-nav">
      <div class="b-brand">
        <span class="b-wordmark">猿助力</span>
        <span class="b-brand-sub">AI 求职教练</span>
      </div>
      <nav class="b-links">
        <button class="is-on" type="button">工作台</button>
        <button type="button">简历档案</button>
        <button type="button">岗位档案</button>
        <button type="button">复盘</button>
      </nav>
      <div class="b-nav-right">
        <span class="b-quota">今日还剩 {{ QUOTA.interviewsLeft }} 场</span>
        <span class="b-avatar">{{ USER.name.slice(0, 1) }}</span>
      </div>
    </header>

    <!-- ============ 工作台 ============ -->
    <main v-if="s.screen === 'home'" class="b-wrap">
      <div class="b-eyebrow">2026 年 12 月 11 日 · 周四 · 连续准备第 {{ USER.streak }} 天</div>
      <h1 class="b-title">把下一场，<em>练成最后一场。</em></h1>
      <p class="b-lead">
        选一份简历档案和一个岗位档案，面试官只读这两份。中断了也没关系，7 天内回来接着答。
      </p>

      <div class="b-grid">
        <section class="b-card">
          <div class="b-card-label">本场档案 <span>会话开始时冻结为只读快照</span></div>

          <div class="b-doc">
            <div class="b-doc-index">01 — 简历</div>
            <div class="b-doc-name">
              {{ ACTIVE_RESUME.name }}
              <span class="b-badge">默认</span>
            </div>
            <div class="b-doc-meta">{{ ACTIVE_RESUME.tags.join(' · ') }}</div>
            <div class="b-doc-foot">{{ ACTIVE_RESUME.direction }} · 昨天 22:10 更新</div>
          </div>

          <div class="b-times"><span>×</span></div>

          <div class="b-doc">
            <div class="b-doc-index">02 — 岗位</div>
            <div class="b-doc-name">{{ ACTIVE_JOB.company }} · {{ ACTIVE_JOB.title }}</div>
            <div class="b-doc-meta">{{ ACTIVE_JOB.keywords.join(' · ') }}</div>
            <div class="b-doc-foot">面试中 · 2 小时前更新</div>
          </div>

          <div class="b-card-meta">
            <span>简历 + 岗位</span>
            <span>标准 · 12 轮</span>
            <span>4 个考核点 × 最多 3 层</span>
          </div>

          <button class="b-cta" type="button" @click="s.startFresh">
            开始这一场 <span>→</span>
          </button>
          <p class="b-fine">今日还剩 {{ QUOTA.interviewsLeft }} 场；至少答满 8 轮才会生成复盘报告。</p>
        </section>

        <aside class="b-side">
          <section class="b-note">
            <div class="b-side-head">上次复盘 <span>{{ lastReport.date }}</span></div>
            <div class="b-score-row">
              <span class="b-score">{{ lastReport.overall }}</span>
              <span class="b-score-cap">/ 5<br />总分仅作辅助</span>
            </div>
            <div class="b-dims-line">{{ dimLine }}</div>
            <blockquote class="b-quote">
              “技术机制说对了，但失败路径要追问才说。”
              <cite>技术准确性 3.1 · 云杉支付 · 12 轮</cite>
            </blockquote>
            <button class="b-textlink" type="button">读完整报告 →</button>
          </section>

          <section class="b-note b-note--resume">
            <div class="b-side-head">还有一场没答完</div>
            <p class="b-note-copy">
              星野科技 · 第 7 / 12 轮，昨天 21:40 停在这里。2 个考核点已取证，额度不会重复扣。
            </p>
            <button class="b-textlink b-textlink--ink" type="button" @click="s.resume">
              继续第 7 轮 →
            </button>
          </section>
        </aside>
      </div>

      <section class="b-stats">
        <div>
          <span class="b-stat-label">简历档案</span>
          <span class="b-stat-value">{{ RESUMES.length }} <small>/ {{ RESUME_LIMIT }}</small></span>
          <span class="b-stat-note">后端版、全栈版各一份</span>
        </div>
        <div>
          <span class="b-stat-label">岗位档案</span>
          <span class="b-stat-value">{{ JOBS.length }} <small>/ {{ JOB_LIMIT }}</small></span>
          <span class="b-stat-note">2 个已投，1 个待投</span>
        </div>
        <div>
          <span class="b-stat-label">今日刷题</span>
          <span class="b-stat-value">{{ practiceDone }} <small>/ {{ PRACTICE_ITEMS.length }}</small></span>
          <span class="b-stat-note">薄弱项：Kafka 重试与幂等</span>
        </div>
      </section>
    </main>

    <!-- ============ 面试间 ============ -->
    <main v-else-if="s.screen === 'interview'" class="b-room">
      <div class="b-room-top">
        <button class="b-textlink" type="button" @click="s.backHome">← 离开面试间</button>
        <div class="b-room-progress">第 {{ s.roundNo }} 轮 / 共 12 轮</div>
        <button class="b-textlink" type="button" @click="s.finish">结束并生成报告</button>
      </div>
      <div class="b-room-bar"><i :style="{ width: s.progress + '%' }" /></div>

      <div class="b-room-grid">
        <section>
          <details v-if="s.turns.length" class="b-log">
            <summary>前 {{ s.turns.length }} 轮已答 · {{ s.coveredPoints }} / 4 个考核点已取证</summary>
            <ol>
              <li v-for="turn in s.turns" :key="turn.idx">
                <div class="b-log-q">{{ turn.idx }}. {{ turn.question }}</div>
                <div class="b-log-a">{{ turn.answer }}</div>
                <div class="b-log-score">
                  {{ turn.insufficient ? '信息不足 · 不参与均分' : `得分 ${turn.score} / 5` }}
                </div>
              </li>
            </ol>
          </details>

          <div class="b-q">
            <div class="b-q-label">面试官 · 第 {{ s.roundNo }} 轮 · {{ ACTIVE_JOB.company }}</div>
            <h2>{{ s.currentQuestion.question }}</h2>
            <p v-if="s.hintOpen" class="b-hint">{{ s.currentQuestion.hint }}</p>
            <textarea
              v-model="s.draft"
              rows="4"
              placeholder="先给结论，再说机制，最后说失败时怎么办。"
            />
            <div v-if="s.nudge" class="b-nudge">{{ s.nudge }}</div>
            <div class="b-composer-foot">
              <div class="b-composer-tools">
                <button class="b-textlink" type="button" @click="s.hint">给我一个提示</button>
                <span>·</span>
                <button class="b-textlink" type="button" @click="s.fillSample">填入示例</button>
                <span>·</span>
                <button class="b-textlink" type="button" @click="s.skip">跳过本题</button>
              </div>
              <button class="b-cta b-cta--sm" type="button" @click="s.send">提交回答</button>
            </div>
            <p class="b-fine">
              {{ s.canEnd ? '已满 8 轮，可以随时结束。' : '至少答满 8 轮；不足 8 轮结束不会生成报告。' }}
            </p>
          </div>

          <details class="b-points-fold">
            <summary>本场考核点 · {{ s.coveredPoints }} / 4 已取证</summary>
            <ol class="b-margin-list">
              <li v-for="(point, index) in s.pointStats" :key="point.id">
                <span class="b-roman">{{ ['I', 'II', 'III', 'IV'][index] }}</span>
                <div>
                  <div class="b-margin-label">{{ point.label }}</div>
                  <div class="b-margin-meta">
                    {{ DIMENSION_LABEL[point.dimension] }} · {{ point.layers }} / {{ point.targetLayers }} 层
                  </div>
                  <div class="b-margin-bar"><i :style="{ width: `${(point.layers / point.targetLayers) * 100}%` }" /></div>
                </div>
              </li>
            </ol>
          </details>
        </section>

        <aside class="b-margin">
          <div class="b-side-head">本场考核点</div>
          <ol class="b-margin-list">
            <li v-for="(point, index) in s.pointStats" :key="point.id">
              <span class="b-roman">{{ ['I', 'II', 'III', 'IV'][index] }}</span>
              <div>
                <div class="b-margin-label">{{ point.label }}</div>
                <div class="b-margin-meta">
                  {{ DIMENSION_LABEL[point.dimension] }} ·
                  {{ point.layers }} / {{ point.targetLayers }} 层
                </div>
                <div class="b-margin-bar">
                  <i :style="{ width: `${(point.layers / point.targetLayers) * 100}%` }" />
                </div>
              </div>
            </li>
          </ol>
          <p class="b-margin-note">
            离开页面不会作废。会话保留 7 天，回来后从第 {{ s.roundNo }} 轮继续，不重新扣额度。
          </p>
          <p class="b-margin-note b-margin-note--quiet">
            简历原文不外发；公司名以 [公司_1] 发送，返回后回填。
          </p>
        </aside>
      </div>
    </main>

    <!-- ============ 复盘报告 ============ -->
    <main v-else class="b-wrap b-report">
      <div class="b-eyebrow">复盘报告 · {{ s.report.generatedAt }} · 评分 v1</div>
      <h1 class="b-report-title">{{ s.report.title }}</h1>
      <p class="b-report-meta">
        {{ ACTIVE_JOB.company }} · {{ ACTIVE_JOB.title }} ｜ {{ s.turns.length }} 轮 ｜
        {{ s.coveredPoints }} / 4 个考核点已取证
      </p>

      <div class="b-dim-list">
        <article v-for="dim in s.report.dimensions" :key="dim.key" class="b-dim">
          <div class="b-dim-label">{{ DIMENSION_LABEL[dim.key] }}</div>
          <div class="b-dim-score">{{ dim.score }}</div>
          <div class="b-dim-body">
            <p>{{ dim.verdict }}</p>
            <blockquote v-for="evidence in dim.evidence" :key="evidence.turn">
              “{{ evidence.quote }}”
              <cite>第 {{ evidence.turn }} 轮</cite>
            </blockquote>
          </div>
        </article>
      </div>

      <div class="b-report-cols">
        <section>
          <div class="b-side-head">考核点覆盖</div>
          <ol class="b-cover">
            <li v-for="item in s.report.coverage" :key="item.label">
              <span>{{ item.label }}</span>
              <span class="b-cover-meta">{{ item.rounds }} · {{ item.state }}</span>
            </li>
          </ol>
        </section>
        <section>
          <div class="b-side-head">信息不足</div>
          <div v-for="item in s.report.insufficient" :key="item.turn" class="b-insufficient">
            <span class="b-insufficient-tag">第 {{ item.turn }} 轮</span>
            <p>{{ item.reason }}</p>
            <p class="b-fine">没有得分，也没有扣分，不参与维度均分。</p>
          </div>
        </section>
      </div>

      <section class="b-acts">
        <div class="b-side-head">改进动作 <span>下一场之前只做这三件事</span></div>
        <div class="b-act" v-for="(item, index) in s.report.improvements" :key="item.title">
          <span class="b-act-idx">{{ String(index + 1).padStart(2, '0') }}</span>
          <div>
            <h3>{{ item.title }}</h3>
            <p>{{ item.detail }}</p>
          </div>
        </div>
      </section>

      <details class="b-log b-log--report">
        <summary>逐题点评 · {{ s.turns.length }} 轮</summary>
        <ol>
          <li v-for="turn in s.turns" :key="turn.idx">
            <div class="b-log-q">{{ turn.idx }}. {{ turn.question }}</div>
            <div class="b-log-a">{{ turn.answer }}</div>
            <div class="b-log-score">
              {{ turn.insufficient ? '信息不足 · 不参与均分' : `得分 ${turn.score} / 5` }}
            </div>
          </li>
        </ol>
      </details>

      <div class="b-report-actions">
        <button class="b-cta" type="button">加入 7 天计划 · Kafka 重试与幂等</button>
        <button class="b-cta b-cta--ghost" type="button" @click="s.restart">再练一场</button>
        <button class="b-textlink" type="button" @click="s.backHome">回工作台</button>
      </div>
    </main>

    <div class="b-mobile-bar">
      <template v-if="s.screen === 'home'">
        <span class="b-mobile-meta">续答不扣额度 · 还剩 6 天</span>
        <button class="b-cta b-cta--sm" type="button" @click="s.resume">继续第 7 轮 →</button>
      </template>
      <template v-else-if="s.screen === 'interview'">
        <span class="b-mobile-meta">第 {{ s.roundNo }} / 12 轮 · {{ s.coveredPoints }}/4 已取证</span>
        <button class="b-cta b-cta--sm" type="button" @click="s.send">提交回答 →</button>
      </template>
      <template v-else>
        <span class="b-mobile-meta">4/4 已取证 · 1 题信息不足</span>
        <button class="b-cta b-cta--sm" type="button">加入 7 天计划 →</button>
      </template>
    </div>
  </div>
</template>

<style scoped>
.b {
  --paper: #f5f1e8;
  --card: #fffdf8;
  --ink: #1b1a17;
  --muted: #6f6a5f;
  --faint: #918b7d;
  --rule: #d9d2c2;
  --accent: #b4472a;
  --serif: 'Iowan Old Style', 'Palatino Linotype', Palatino, Georgia, 'Songti SC', 'Noto Serif SC', serif;
  position: absolute;
  inset: 0;
  display: flex;
  flex-direction: column;
  overflow: hidden;
  background: var(--paper);
  color: var(--ink);
  font-family: -apple-system, 'Segoe UI', 'PingFang SC', 'Microsoft YaHei', sans-serif;
  font-size: 14px;
  line-height: 1.6;
}
button {
  font: inherit;
  cursor: pointer;
}
button,
textarea {
  color: inherit;
}

.b-nav {
  display: flex;
  align-items: center;
  gap: 40px;
  padding: 20px 40px;
  border-bottom: 1px solid var(--rule);
}
.b-brand {
  display: flex;
  align-items: baseline;
  gap: 10px;
}
.b-wordmark {
  font-family: var(--serif);
  font-size: 21px;
  font-weight: 700;
  letter-spacing: 0.06em;
}
.b-brand-sub {
  font-size: 10px;
  letter-spacing: 0.16em;
  color: var(--faint);
}
.b-links {
  display: flex;
  gap: 26px;
  flex: 1;
}
.b-links button {
  padding: 0;
  border: 0;
  background: transparent;
  color: var(--muted);
  font-size: 13px;
}
.b-links button.is-on {
  color: var(--ink);
  border-bottom: 1px solid var(--ink);
  padding-bottom: 3px;
}
.b-nav-right {
  display: flex;
  align-items: center;
  gap: 16px;
}
.b-quota {
  font-size: 12px;
  color: var(--muted);
}
.b-avatar {
  width: 28px;
  height: 28px;
  display: grid;
  place-items: center;
  border: 1px solid var(--ink);
  border-radius: 50%;
  font-family: var(--serif);
  font-size: 13px;
}

.b-wrap {
  flex: 1;
  min-height: 0;
  overflow: auto;
  width: 100%;
  max-width: 1120px;
  margin: 0 auto;
  padding: 34px 32px 120px;
}
.b-eyebrow {
  font-size: 10.5px;
  letter-spacing: 0.18em;
  text-transform: uppercase;
  color: var(--faint);
}
.b-title {
  margin: 12px 0 10px;
  font-family: var(--serif);
  font-size: 43px;
  line-height: 1.22;
  font-weight: 500;
  letter-spacing: -0.01em;
}
.b-title em {
  font-style: italic;
  color: var(--accent);
}
.b-lead {
  max-width: 620px;
  margin: 0;
  color: var(--muted);
  font-size: 14.5px;
}
.b-grid {
  display: grid;
  grid-template-columns: minmax(0, 1.35fr) minmax(300px, 0.65fr);
  gap: 46px;
  margin-top: 30px;
}
.b-card {
  padding: 24px 28px 22px;
  border: 1px solid var(--rule);
  background: var(--card);
}
.b-card-label {
  display: flex;
  justify-content: space-between;
  gap: 12px;
  padding-bottom: 16px;
  border-bottom: 1px solid var(--rule);
  font-size: 10.5px;
  letter-spacing: 0.14em;
  text-transform: uppercase;
  color: var(--faint);
}
.b-card-label span {
  letter-spacing: 0;
  text-transform: none;
}
.b-doc {
  padding: 16px 0;
}
.b-doc-index {
  font-size: 10.5px;
  letter-spacing: 0.14em;
  color: var(--accent);
}
.b-doc-name {
  margin-top: 6px;
  font-family: var(--serif);
  font-size: 25px;
  line-height: 1.35;
}
.b-badge {
  margin-left: 8px;
  padding: 2px 6px;
  border: 1px solid var(--rule);
  vertical-align: middle;
  font-family: -apple-system, 'PingFang SC', sans-serif;
  font-size: 9.5px;
  letter-spacing: 0.06em;
  color: var(--muted);
}
.b-doc-meta {
  margin-top: 8px;
  color: var(--muted);
  font-size: 12.5px;
}
.b-doc-foot {
  margin-top: 4px;
  color: var(--faint);
  font-size: 11px;
}
.b-times {
  display: flex;
  align-items: center;
  gap: 12px;
  color: var(--faint);
  font-family: var(--serif);
  font-size: 15px;
}
.b-times::before,
.b-times::after {
  content: '';
  flex: 1;
  height: 1px;
  background: var(--rule);
}
.b-card-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 8px 18px;
  padding: 14px 0 18px;
  border-top: 1px solid var(--rule);
  color: var(--muted);
  font-size: 11.5px;
}
.b-card-meta span::before {
  content: '· ';
  color: var(--faint);
}
.b-cta {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 10px;
  width: 100%;
  padding: 15px 20px;
  border: 1px solid var(--ink);
  background: var(--ink);
  color: var(--paper);
  font-size: 14px;
  letter-spacing: 0.03em;
}
.b-cta:hover {
  background: #33312b;
}
.b-cta span {
  font-family: var(--serif);
  font-size: 17px;
}
.b-cta--sm {
  width: auto;
  padding: 9px 20px;
  font-size: 12.5px;
}
.b-cta--ghost {
  background: transparent;
  color: var(--ink);
}
.b-cta--ghost:hover {
  background: rgba(27, 26, 23, 0.06);
}
.b-fine {
  margin: 10px 0 0;
  color: var(--faint);
  font-size: 11px;
  line-height: 1.6;
}

.b-side {
  display: flex;
  flex-direction: column;
  gap: 30px;
}
.b-note {
  padding: 22px 0 0;
  border-top: 1px solid var(--ink);
}
.b-side-head {
  display: flex;
  justify-content: space-between;
  gap: 10px;
  font-size: 10.5px;
  letter-spacing: 0.14em;
  text-transform: uppercase;
  color: var(--faint);
}
.b-side-head span {
  letter-spacing: 0;
  text-transform: none;
}
.b-score-row {
  display: flex;
  align-items: baseline;
  gap: 10px;
  margin: 10px 0 4px;
}
.b-score {
  font-family: var(--serif);
  font-size: 52px;
  line-height: 1;
}
.b-score-cap {
  color: var(--faint);
  font-size: 10.5px;
  line-height: 1.4;
}
.b-dims-line {
  color: var(--muted);
  font-size: 11.5px;
}
.b-quote {
  margin: 16px 0 12px;
  padding-left: 14px;
  border-left: 2px solid var(--accent);
  font-family: var(--serif);
  font-size: 15.5px;
  line-height: 1.7;
}
.b-quote cite {
  display: block;
  margin-top: 6px;
  font-family: -apple-system, 'PingFang SC', sans-serif;
  font-style: normal;
  font-size: 10.5px;
  color: var(--faint);
}
.b-textlink {
  padding: 0;
  border: 0;
  background: transparent;
  color: var(--muted);
  font-size: 12px;
  text-align: left;
}
.b-textlink:hover {
  color: var(--accent);
}
.b-textlink--ink {
  color: var(--ink);
  border-bottom: 1px solid var(--ink);
  padding-bottom: 2px;
}
.b-note--resume {
  border-top-color: var(--rule);
}
.b-note-copy {
  margin: 10px 0 12px;
  color: var(--muted);
  font-size: 12.5px;
}
.b-stats {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 30px;
  margin-top: 52px;
  padding-top: 22px;
  border-top: 1px solid var(--rule);
}
.b-stat-label {
  display: block;
  font-size: 10.5px;
  letter-spacing: 0.14em;
  text-transform: uppercase;
  color: var(--faint);
}
.b-stat-value {
  display: block;
  margin: 2px 0;
  font-family: var(--serif);
  font-size: 30px;
}
.b-stat-value small {
  font-size: 14px;
  color: var(--faint);
}
.b-stat-note {
  color: var(--muted);
  font-size: 11.5px;
}

/* interview */
.b-room {
  flex: 1;
  min-height: 0;
  overflow: auto;
  width: 100%;
  max-width: 1100px;
  margin: 0 auto;
  padding: 26px 32px 90px;
}
.b-room-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 20px;
}
.b-room-progress {
  font-size: 11px;
  letter-spacing: 0.12em;
  color: var(--faint);
}
.b-room-bar {
  height: 2px;
  margin: 14px 0 46px;
  background: var(--rule);
}
.b-room-bar i {
  display: block;
  height: 100%;
  background: var(--accent);
  transition: width 0.3s;
}
.b-room-grid {
  display: grid;
  grid-template-columns: minmax(0, 720px) 240px;
  gap: 64px;
  justify-content: center;
}
.b-q-label {
  font-size: 10.5px;
  letter-spacing: 0.14em;
  text-transform: uppercase;
  color: var(--accent);
}
.b-q h2 {
  margin: 16px 0 26px;
  font-family: var(--serif);
  font-size: 29px;
  line-height: 1.55;
  font-weight: 500;
}
.b-q textarea {
  width: 100%;
  resize: vertical;
  padding: 14px 0;
  border: 0;
  border-top: 1px solid var(--ink);
  border-bottom: 1px solid var(--rule);
  background: transparent;
  font-size: 14.5px;
  line-height: 1.8;
  outline: none;
}
.b-q textarea::placeholder {
  color: var(--faint);
}
.b-q textarea:focus {
  border-bottom-color: var(--ink);
}
.b-hint {
  margin: 0 0 8px;
  padding: 10px 14px;
  border: 1px dashed var(--rule);
  color: var(--muted);
  font-size: 12.5px;
}
.b-nudge {
  margin-top: 8px;
  color: var(--accent);
  font-size: 12px;
}
.b-composer-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  margin-top: 16px;
}
.b-composer-tools {
  display: flex;
  align-items: center;
  gap: 8px;
  color: var(--faint);
  font-size: 12px;
}
.b-margin {
  padding-top: 6px;
}
.b-margin-list {
  margin: 14px 0 0;
  padding: 0;
  list-style: none;
}
.b-margin-list li {
  display: flex;
  gap: 10px;
  padding: 12px 0;
  border-top: 1px solid var(--rule);
}
.b-roman {
  font-family: var(--serif);
  font-size: 12px;
  color: var(--accent);
}
.b-margin-label {
  font-family: var(--serif);
  font-size: 14px;
  line-height: 1.45;
}
.b-margin-meta {
  margin-top: 2px;
  color: var(--faint);
  font-size: 10px;
}
.b-margin-bar {
  height: 2px;
  margin-top: 7px;
  background: var(--rule);
}
.b-margin-bar i {
  display: block;
  height: 100%;
  background: var(--ink);
}
.b-margin-note {
  margin: 22px 0 0;
  padding-top: 14px;
  border-top: 1px solid var(--rule);
  color: var(--muted);
  font-size: 11px;
  line-height: 1.7;
}
.b-margin-note--quiet {
  border-top: 0;
  padding-top: 0;
  color: var(--faint);
}
.b-log {
  margin-bottom: 34px;
  padding-bottom: 6px;
  border-bottom: 1px solid var(--rule);
}
.b-log summary {
  cursor: pointer;
  font-size: 11px;
  letter-spacing: 0.06em;
  color: var(--faint);
}
.b-log ol {
  margin: 16px 0 0;
  padding: 0;
  list-style: none;
}
.b-log li {
  padding: 12px 0;
  border-top: 1px solid var(--rule);
}
.b-log-q {
  font-family: var(--serif);
  font-size: 14px;
  color: var(--ink);
}
.b-log-a {
  margin-top: 4px;
  color: var(--muted);
  font-size: 12.5px;
}
.b-log-score {
  margin-top: 4px;
  color: var(--faint);
  font-size: 10.5px;
}
.b-points-fold {
  display: none;
}

/* report */
.b-report-title {
  margin: 14px 0 8px;
  font-family: var(--serif);
  font-size: 44px;
  font-weight: 500;
  line-height: 1.3;
}
.b-report-meta {
  margin: 0 0 40px;
  color: var(--faint);
  font-size: 11.5px;
  letter-spacing: 0.04em;
}
.b-dim-list {
  border-top: 1px solid var(--ink);
}
.b-dim {
  display: grid;
  grid-template-columns: 150px 96px 1fr;
  gap: 24px;
  padding: 26px 0;
  border-bottom: 1px solid var(--rule);
}
.b-dim-label {
  font-size: 11px;
  letter-spacing: 0.12em;
  color: var(--faint);
}
.b-dim-score {
  font-family: var(--serif);
  font-size: 42px;
  line-height: 1;
}
.b-dim-body p {
  margin: 0 0 8px;
  font-family: var(--serif);
  font-size: 17px;
  line-height: 1.6;
}
.b-dim-body blockquote {
  margin: 6px 0 0;
  color: var(--muted);
  font-size: 12.5px;
}
.b-dim-body cite {
  margin-left: 8px;
  font-style: normal;
  color: var(--faint);
  font-size: 10.5px;
}
.b-report-cols {
  display: grid;
  grid-template-columns: 1.2fr 0.8fr;
  gap: 60px;
  margin-top: 40px;
}
.b-cover {
  margin: 14px 0 0;
  padding: 0;
  list-style: none;
  counter-reset: cover;
}
.b-cover li {
  display: flex;
  justify-content: space-between;
  gap: 20px;
  padding: 10px 0;
  border-top: 1px solid var(--rule);
  font-size: 12.5px;
}
.b-cover li span:first-child::before {
  counter-increment: cover;
  content: counter(cover) '. ';
  color: var(--accent);
  font-family: var(--serif);
}
.b-cover-meta {
  color: var(--faint);
  font-size: 11px;
}
.b-insufficient {
  margin-top: 14px;
  padding: 14px 0;
  border-top: 1px solid var(--rule);
}
.b-insufficient-tag {
  font-size: 10.5px;
  color: var(--accent);
}
.b-insufficient p {
  margin: 6px 0 0;
  color: var(--muted);
  font-size: 12.5px;
}
.b-acts {
  margin-top: 48px;
  padding-top: 18px;
  border-top: 1px solid var(--ink);
}
.b-act {
  display: flex;
  gap: 22px;
  padding: 18px 0;
  border-bottom: 1px solid var(--rule);
}
.b-act-idx {
  font-family: var(--serif);
  font-size: 13px;
  color: var(--accent);
}
.b-act h3 {
  margin: 0;
  font-family: var(--serif);
  font-size: 19px;
  font-weight: 500;
}
.b-act p {
  margin: 5px 0 0;
  color: var(--muted);
  font-size: 12.5px;
}
.b-log--report {
  margin-top: 36px;
}
.b-report-actions {
  display: flex;
  align-items: center;
  gap: 16px;
  margin-top: 30px;
}
.b-report-actions .b-cta {
  width: auto;
  padding: 12px 24px;
}
.b-mobile-bar {
  display: none;
}

.b-wrap::-webkit-scrollbar,
.b-room::-webkit-scrollbar {
  width: 6px;
  height: 6px;
}
.b-wrap::-webkit-scrollbar-thumb,
.b-room::-webkit-scrollbar-thumb {
  border-radius: 3px;
  background: #cfc7b6;
}
.b-wrap::-webkit-scrollbar-track,
.b-room::-webkit-scrollbar-track {
  background: transparent;
}

@container (max-width: 760px) {
  .b-wrap,
  .b-room {
    scrollbar-width: none;
  }
  .b-wrap::-webkit-scrollbar,
  .b-room::-webkit-scrollbar {
    display: none;
  }
  .b-nav {
    gap: 16px;
    padding: 14px 16px;
  }
  .b-links {
    display: none;
  }
  .b-nav-right {
    margin-left: auto;
  }
  .b-brand-sub {
    display: none;
  }
  .b-wrap {
    padding: 26px 16px 96px;
  }
  .b-title {
    margin: 12px 0;
    font-size: 31px;
  }
  .b-title em {
    display: block;
  }
  .b-lead {
    font-size: 12.5px;
  }
  .b-grid {
    grid-template-columns: 1fr;
    gap: 28px;
    margin-top: 24px;
  }
  .b-card {
    padding: 18px;
  }
  .b-doc-name {
    font-size: 20px;
  }
  .b-side {
    gap: 22px;
  }
  .b-note {
    padding-top: 16px;
  }
  .b-score {
    font-size: 44px;
  }
  .b-stats {
    gap: 14px;
    margin-top: 26px;
  }
  .b-stat-value {
    font-size: 22px;
  }
  .b-stat-note {
    display: none;
  }
  .b-room {
    padding: 16px 16px 96px;
  }
  .b-room-bar {
    margin: 10px 0 20px;
  }
  .b-room-grid {
    grid-template-columns: 1fr;
    gap: 24px;
  }
  .b-room-top {
    gap: 10px;
  }
  .b-q h2 {
    margin: 10px 0 16px;
    font-size: 23px;
  }
  .b-composer-foot {
    margin-top: 10px;
  }
  .b-margin {
    display: none;
  }
  .b-points-fold {
    display: block;
    margin-top: 20px;
    padding-top: 12px;
    border-top: 1px solid var(--rule);
  }
  .b-points-fold summary {
    cursor: pointer;
    color: var(--muted);
    font-size: 10.5px;
  }
  .b-report-title {
    font-size: 31px;
  }
  .b-report-meta {
    margin-bottom: 22px;
  }
  .b-dim {
    grid-template-columns: 72px 42px 1fr;
    gap: 10px;
    padding: 16px 0;
  }
  .b-dim-score {
    font-size: 28px;
  }
  .b-dim-body p {
    font-size: 13.5px;
  }
  .b-dim-body blockquote {
    font-size: 10.5px;
  }
  .b-report-cols {
    grid-template-columns: 1fr;
    gap: 26px;
    margin-top: 24px;
  }
  .b-acts {
    margin-top: 30px;
  }
  .b-act h3 {
    font-size: 16px;
  }
  .b-act p {
    font-size: 11px;
  }
  .b-report-actions {
    flex-direction: column;
    align-items: stretch;
    gap: 10px;
  }
  .b-report-actions .b-cta {
    width: 100%;
  }
  .b-report-actions .b-textlink {
    text-align: center;
  }
  .b-mobile-bar {
    display: flex;
    flex: none;
    align-items: center;
    gap: 10px;
    padding: 9px 14px 13px;
    border-top: 1px solid var(--rule);
    background: var(--paper);
  }
  .b-mobile-meta {
    flex: 1;
    color: var(--faint);
    font-size: 9px;
    line-height: 1.4;
  }
}
</style>
