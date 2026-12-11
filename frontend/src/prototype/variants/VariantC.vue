<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'

import {
  ACTIVE_JOB,
  ACTIVE_RESUME,
  DIMENSION_LABEL,
  JOB_STATUS_LABEL,
  JOBS,
  PRACTICE_ITEMS,
  QUOTA,
  RESUMES,
  USER,
} from '../mock'
import { session as s } from '../session'

const bodyRef = ref<HTMLElement | null>(null)
const practiceDone = computed(() => PRACTICE_ITEMS.filter((item) => item.done).length)

watch(
  () => [s.screen, s.turns.length],
  async () => {
    await nextTick()
    const el = bodyRef.value
    if (el) el.scrollTop = el.scrollHeight
  },
)
</script>

<template>
  <div class="c">
    <div class="c-shell">
      <aside class="c-side">
        <div class="c-brand">猿助力<span>教练</span></div>
        <button class="c-new" type="button" @click="s.startFresh">＋ 新开一场</button>

        <div class="c-side-group">
          <div class="c-side-label">简历档案 <b>{{ RESUMES.length }} / 3</b></div>
          <button
            v-for="resume in RESUMES"
            :key="resume.id"
            class="c-side-item"
            :class="{ 'is-on': resume.isDefault }"
            type="button"
          >
            <span class="c-dot" />
            <span class="c-side-text">
              <span class="c-side-name">{{ resume.name }}</span>
              <span class="c-side-sub">{{ resume.direction }} · {{ resume.updated }}</span>
            </span>
          </button>
        </div>

        <div class="c-side-group">
          <div class="c-side-label">岗位档案 <b>{{ JOBS.length }} / 10</b></div>
          <button
            v-for="job in JOBS"
            :key="job.id"
            class="c-side-item"
            :class="{ 'is-on': job.status === 'interviewing' }"
            type="button"
            @click="s.startFresh"
          >
            <span class="c-dot" :class="`is-${job.status}`" />
            <span class="c-side-text">
              <span class="c-side-name">{{ job.company }}</span>
              <span class="c-side-sub">{{ job.title }} · {{ JOB_STATUS_LABEL[job.status] }}</span>
            </span>
          </button>
        </div>

        <div class="c-side-foot">
          <span>今日 {{ QUOTA.interviewsLeft }}/{{ QUOTA.interviewsTotal }} 场</span>
          <span>刷题 {{ practiceDone }}/{{ PRACTICE_ITEMS.length }}</span>
        </div>
      </aside>

      <main class="c-main">
        <header class="c-head">
          <button v-if="s.screen !== 'home'" class="c-back" type="button" @click="s.backHome">‹</button>
          <div class="c-coach">
            <div class="c-avatar">猿</div>
            <div>
              <div class="c-coach-name">猿教练</div>
              <div class="c-coach-status">
                <template v-if="s.screen === 'home'">已读取 {{ RESUMES.length }} 份简历 · {{ JOBS.length }} 个岗位</template>
                <template v-else-if="s.screen === 'interview'">正在面试 · 第 {{ s.roundNo }} / 12 轮</template>
                <template v-else>复盘报告 · 已保存</template>
              </div>
            </div>
          </div>
          <div class="c-head-right">
            <span class="c-shield" title="外发前已脱敏">◆ 已脱敏</span>
            <button v-if="s.screen === 'interview'" class="c-end" type="button" @click="s.finish">结束</button>
            <button v-else class="c-more" type="button">···</button>
          </div>
        </header>

        <div ref="bodyRef" class="c-body">
          <!-- ============ 对话式工作台 ============ -->
          <template v-if="s.screen === 'home'">
            <div class="c-day">周四 · 08:12</div>

            <div class="c-row is-me">
              <div class="c-bubble">今天只有一个小时，想重点练交易链路。</div>
            </div>

            <div class="c-row">
              <div class="c-bubble">
                收到。{{ ACTIVE_JOB.company }} 这场停在第 7 轮，正好是「消息积压的定位与恢复」，接上就行——额度只在开场扣过一次。
              </div>
            </div>

            <div class="c-card">
              <div class="c-card-top">
                <span class="c-card-eyebrow">未完成的面试</span>
                <span class="c-card-side">还剩 6 天</span>
              </div>
              <div class="c-card-title">{{ ACTIVE_JOB.company }} · {{ ACTIVE_JOB.title }}</div>
              <div class="c-card-sub">{{ ACTIVE_RESUME.name }} · 昨天 21:40 中断</div>
              <div class="c-segments">
                <i v-for="n in 12" :key="n" :class="{ 'is-done': n <= 6, 'is-next': n === 7 }" />
              </div>
              <div class="c-points">
                <span v-for="point in s.pointStats" :key="point.id" :class="{ 'is-ok': point.resolved }">
                  {{ point.resolved ? '✓' : '○' }} {{ point.label.slice(0, 6) }}
                </span>
              </div>
              <button class="c-primary" type="button" @click="s.resume">继续第 7 轮 · 消息积压 →</button>
            </div>

            <div class="c-row">
              <div class="c-bubble">或者换一个岗位，我按 JD 重新出题：</div>
            </div>

            <div class="c-jobs">
              <button v-for="job in JOBS" :key="job.id" class="c-job" type="button" @click="s.startFresh">
                <span class="c-job-dot" :class="`is-${job.status}`" />
                <span class="c-job-body">
                  <span class="c-job-company">{{ job.company }}</span>
                  <span class="c-job-title">{{ job.title }}</span>
                </span>
                <span class="c-job-status">{{ JOB_STATUS_LABEL[job.status] }}</span>
              </button>
            </div>

            <div class="c-card c-card--task">
              <div class="c-task-row">
                <div>
                  <div class="c-card-eyebrow">今日任务</div>
                  <div class="c-card-title c-card-title--sm">刷题 3 道 · 剩 {{ PRACTICE_ITEMS.length - practiceDone }} 道</div>
                  <div class="c-card-sub">薄弱项：Kafka 重试与幂等</div>
                </div>
                <div class="c-ring">
                  <span>{{ Math.round((practiceDone / PRACTICE_ITEMS.length) * 100) }}<small>%</small></span>
                </div>
              </div>
              <button class="c-ghost" type="button">去刷题</button>
            </div>

            <div class="c-note">
              今日还剩 {{ QUOTA.interviewsLeft }} 场 · 明日 0 点重置。简历原文不出本机，外发内容已脱敏。
            </div>
          </template>

          <!-- ============ 对话式面试间 ============ -->
          <template v-else-if="s.screen === 'interview'">
            <div class="c-progress-pill">第 {{ s.roundNo }} / 12 轮 · {{ s.coveredPoints }} / 4 考核点已取证</div>

            <template v-for="turn in s.turns" :key="turn.idx">
              <div class="c-row">
                <div class="c-bubble">
                  <span class="c-who">面试官 · 第 {{ turn.idx }} 轮</span>
                  {{ turn.question }}
                </div>
              </div>
              <div class="c-row is-me">
                <div class="c-bubble" :class="{ 'is-skip': turn.insufficient }">
                  {{ turn.answer }}
                </div>
              </div>
            </template>

            <div class="c-row">
              <div class="c-bubble">
                <span class="c-who">面试官 · 第 {{ s.roundNo }} 轮</span>
                {{ s.currentQuestion.question }}
              </div>
            </div>

            <div v-if="s.hintOpen" class="c-hint">{{ s.currentQuestion.hint }}</div>
            <div v-if="s.nudge" class="c-nudge">{{ s.nudge }}</div>
          </template>

          <!-- ============ 对话式复盘 ============ -->
          <template v-else>
            <div class="c-day">12-11 · 22:04</div>

            <div class="c-row">
              <div class="c-bubble">
                练完了。{{ s.turns.length }} 轮、4 个考核点都取到了证据——这次我不先给你总分，先说你说的原话。
              </div>
            </div>

            <div class="c-card c-card--dim" v-for="dim in s.report.dimensions" :key="dim.key">
              <div class="c-dim-head">
                <span>{{ DIMENSION_LABEL[dim.key] }}</span>
                <span class="c-dim-score">{{ dim.score }}<small>/5</small></span>
              </div>
              <div class="c-dim-bar"><i :style="{ width: `${(dim.score / 5) * 100}%` }" /></div>
              <p class="c-dim-verdict">{{ dim.verdict }}</p>
              <div class="c-dim-quote" v-for="evidence in dim.evidence" :key="evidence.turn">
                “{{ evidence.quote }}”<span>第 {{ evidence.turn }} 轮</span>
              </div>
            </div>

            <div class="c-row">
              <div class="c-bubble">
                总分 {{ s.report.overall }} / 5，只作辅助。真正该改的是这三件事：
              </div>
            </div>

            <div class="c-card">
              <ol class="c-acts">
                <li v-for="(item, index) in s.report.improvements" :key="item.title">
                  <span class="c-act-idx">{{ index + 1 }}</span>
                  <div>
                    <div class="c-act-title">{{ item.title }}</div>
                    <p>{{ item.detail }}</p>
                  </div>
                </li>
              </ol>
              <button class="c-primary" type="button">加入 7 天计划 · {{ s.report.nextPractice }}</button>
              <button class="c-ghost" type="button" @click="s.restart">再练一场</button>
            </div>

            <div class="c-note">报告已保存，随时可以回看。共引用 6 处原话；1 题信息不足，未参与均分。</div>
          </template>
        </div>

        <footer class="c-foot">
          <div v-if="s.screen !== 'report'" class="c-chips">
            <template v-if="s.screen === 'home'">
              <button class="c-chip" type="button" @click="s.resume">继续第 7 轮</button>
              <button class="c-chip" type="button" @click="s.startFresh">新开一场</button>
              <button class="c-chip" type="button">今日 3 题</button>
            </template>
            <template v-else>
              <button class="c-chip" type="button" @click="s.hint">给点提示</button>
              <button class="c-chip" type="button" @click="s.fillSample">填入示例</button>
              <button class="c-chip" type="button" @click="s.skip">跳过这题</button>
              <span class="c-chip-note">{{ s.canEnd ? '已满 8 轮' : '至少 8 轮出报告' }}</span>
            </template>
          </div>
          <div class="c-composer">
            <input
              v-model="s.draft"
              type="text"
              :placeholder="s.screen === 'home' ? '想练哪个岗位？直接告诉教练' : '先说结论，再说失败时怎么办…'"
              @keyup.enter="s.screen === 'home' ? s.startFresh() : s.send()"
            />
            <button class="c-send" type="button" @click="s.screen === 'home' ? s.startFresh() : s.send()">↑</button>
          </div>
        </footer>

        <nav class="c-tabs">
          <button class="is-on" type="button"><span>◍</span>对话</button>
          <button type="button"><span>▤</span>档案</button>
          <button type="button"><span>◇</span>刷题</button>
          <button type="button"><span>○</span>{{ USER.name.slice(0, 1) }}</button>
        </nav>
      </main>

      <aside class="c-ctx">
        <div class="c-ctx-title">本场会话 <span>只读快照</span></div>
        <div class="c-ctx-job">{{ ACTIVE_JOB.company }}</div>
        <div class="c-ctx-sub">{{ ACTIVE_JOB.title }}</div>
        <div class="c-ctx-meta">第 {{ s.roundNo }} / 12 轮 · {{ s.coveredPoints }} / 4 已取证</div>

        <div class="c-ctx-label">考核点</div>
        <div class="c-ctx-points">
          <div v-for="(point, index) in s.pointStats" :key="point.id" class="c-ctx-point">
            <span class="c-ctx-idx">{{ String(index + 1).padStart(2, '0') }}</span>
            <span class="c-ctx-name">{{ point.label }}</span>
            <span class="c-ctx-state" :class="point.resolved ? 'is-ok' : point.layers ? 'is-live' : ''">
              {{ point.resolved ? '已取证' : point.layers ? `${point.layers}/${point.targetLayers}` : '未触碰' }}
            </span>
          </div>
        </div>

        <div class="c-ctx-privacy">
          <div class="c-ctx-label">外发前已脱敏</div>
          <p>姓名 → [姓名_1]<br />公司 → [公司_1]<br />手机 → [手机]</p>
          <p class="c-ctx-quiet">简历原文不外发，只发结构化摘要。</p>
        </div>

        <div class="c-ctx-quiet">
          离开页面不会作废，7 天内可续答；续答不重复扣额度。
        </div>
      </aside>
    </div>
  </div>
</template>

<style scoped>
.c {
  --ink: #24213a;
  --muted: #7d7899;
  --faint: #a09bbd;
  --line: #e9e7f4;
  --acc: #5b5bd6;
  --soft: #f6f4ff;
  position: absolute;
  inset: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 18px;
  background:
    radial-gradient(900px 480px at 12% 0%, #2b2950 0%, transparent 60%),
    radial-gradient(900px 600px at 92% 100%, #3a2b4f 0%, transparent 55%),
    #16151f;
  font-family: -apple-system, 'Segoe UI', 'PingFang SC', 'Microsoft YaHei', sans-serif;
}
button {
  font: inherit;
  cursor: pointer;
}
input {
  font: inherit;
}

.c-shell {
  display: grid;
  grid-template-columns: 272px minmax(0, 1fr) 272px;
  width: 100%;
  height: 100%;
  max-width: 1360px;
  overflow: hidden;
  border-radius: 24px;
  background: #fbfaff;
  color: var(--ink);
  box-shadow: 0 40px 100px rgba(0, 0, 0, 0.45);
}

/* left */
.c-side {
  display: flex;
  flex-direction: column;
  padding: 18px 14px;
  border-right: 1px solid var(--line);
  background: #f8f6ff;
}
.c-brand {
  padding: 0 6px 14px;
  font-size: 17px;
  font-weight: 700;
  letter-spacing: 0.02em;
}
.c-brand span {
  margin-left: 6px;
  font-size: 9.5px;
  font-weight: 500;
  letter-spacing: 0.12em;
  color: var(--faint);
}
.c-new {
  margin: 0 4px 18px;
  padding: 9px;
  border: 1px dashed #cfc9ec;
  border-radius: 10px;
  background: transparent;
  color: var(--acc);
  font-size: 11.5px;
}
.c-side-group {
  margin-bottom: 18px;
}
.c-side-label {
  display: flex;
  justify-content: space-between;
  padding: 0 6px 6px;
  color: var(--faint);
  font-size: 9px;
  letter-spacing: 0.1em;
}
.c-side-label b {
  font-weight: 400;
}
.c-side-item {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  width: 100%;
  padding: 8px 7px;
  border: 0;
  border-radius: 9px;
  background: transparent;
  text-align: left;
}
.c-side-item:hover,
.c-side-item.is-on {
  background: #efedff;
}
.c-dot {
  width: 6px;
  height: 6px;
  margin-top: 5px;
  flex: none;
  border-radius: 50%;
  background: #c8c4dd;
}
.c-dot.is-interviewing {
  background: #f0a35e;
}
.c-dot.is-applied {
  background: #7f9bd6;
}
.c-side-text {
  flex: 1;
  min-width: 0;
}
.c-side-name {
  display: block;
  overflow: hidden;
  color: var(--ink);
  font-size: 11.5px;
  font-weight: 550;
  white-space: nowrap;
  text-overflow: ellipsis;
}
.c-side-sub {
  display: block;
  overflow: hidden;
  color: var(--faint);
  font-size: 9px;
  white-space: nowrap;
  text-overflow: ellipsis;
}
.c-side-foot {
  margin-top: auto;
  display: flex;
  justify-content: space-between;
  padding: 10px 6px 0;
  border-top: 1px solid var(--line);
  color: var(--faint);
  font-size: 9px;
}

/* center */
.c-main {
  display: flex;
  flex-direction: column;
  min-width: 0;
  min-height: 0;
  background: #fbfaff;
}
.c-head {
  flex: none;
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 13px 18px;
  border-bottom: 1px solid var(--line);
  background: rgba(251, 250, 255, 0.94);
}
.c-back {
  width: 26px;
  height: 26px;
  border: 0;
  border-radius: 50%;
  background: #f0eefb;
  color: var(--acc);
  font-size: 18px;
  line-height: 1;
}
.c-coach {
  display: flex;
  align-items: center;
  gap: 10px;
  flex: 1;
  min-width: 0;
}
.c-avatar {
  width: 38px;
  height: 38px;
  display: grid;
  place-items: center;
  border-radius: 50%;
  background: linear-gradient(135deg, #6d6bf0, #9a6bf0);
  color: #fff;
  font-size: 15px;
  font-weight: 700;
}
.c-coach-name {
  font-size: 14px;
  font-weight: 650;
}
.c-coach-status {
  font-size: 10.5px;
  color: #8b86a8;
}
.c-head-right {
  display: flex;
  align-items: center;
  gap: 8px;
}
.c-shield {
  padding: 3px 8px;
  border-radius: 999px;
  background: #f1f5e4;
  color: #6f7b52;
  font-size: 9.5px;
}
.c-end {
  padding: 5px 12px;
  border: 0;
  border-radius: 999px;
  background: #ffeaea;
  color: #c94b4b;
  font-size: 11.5px;
}
.c-more {
  border: 0;
  background: transparent;
  color: #8b86a8;
  font-size: 18px;
  letter-spacing: 1px;
}

.c-body {
  flex: 1;
  min-height: 0;
  overflow: auto;
  padding: 18px 20px 10px;
  scrollbar-width: thin;
  scrollbar-color: var(--line) transparent;
}
.c-day {
  width: fit-content;
  margin: 2px auto 16px;
  padding: 3px 10px;
  border-radius: 999px;
  background: #efedf8;
  color: #8b86a8;
  font-size: 10px;
}
.c-row {
  display: flex;
  margin-bottom: 10px;
}
.c-row.is-me {
  justify-content: flex-end;
}
.c-bubble {
  max-width: 80%;
  padding: 10px 13px;
  border: 1px solid var(--line);
  border-radius: 18px 18px 18px 6px;
  background: #fff;
  box-shadow: 0 1px 2px rgba(30, 25, 70, 0.04);
  font-size: 13px;
  line-height: 1.7;
}
.c-row.is-me .c-bubble {
  border-color: var(--acc);
  border-radius: 18px 18px 6px 18px;
  background: var(--acc);
  color: #fff;
}
.c-row.is-me .c-bubble.is-skip {
  border-color: #f3d5c3;
  background: #fff4ec;
  color: #9a6a4a;
}
.c-who {
  display: block;
  margin-bottom: 3px;
  font-size: 9.5px;
  letter-spacing: 0.04em;
  color: var(--faint);
}

/* cards */
.c-card {
  margin: 12px 0;
  padding: 14px;
  border: 1px solid var(--line);
  border-radius: 16px;
  background: #fff;
  box-shadow: 0 6px 18px rgba(48, 38, 110, 0.06);
}
.c-card-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
}
.c-card-eyebrow {
  font-size: 9.5px;
  letter-spacing: 0.1em;
  text-transform: uppercase;
  color: #9a95b8;
}
.c-card-side {
  padding: 2px 7px;
  border-radius: 999px;
  background: #fff4e8;
  color: #c07a3e;
  font-size: 10px;
}
.c-card-title {
  margin-top: 5px;
  font-size: 15px;
  font-weight: 650;
  line-height: 1.4;
}
.c-card-title--sm {
  font-size: 13.5px;
}
.c-card-sub {
  margin-top: 2px;
  color: #8b86a8;
  font-size: 11px;
}
.c-segments {
  display: grid;
  grid-template-columns: repeat(12, 1fr);
  gap: 3px;
  margin: 12px 0 10px;
}
.c-segments i {
  height: 4px;
  border-radius: 2px;
  background: var(--line);
}
.c-segments i.is-done {
  background: var(--acc);
}
.c-segments i.is-next {
  background: #f0a35e;
}
.c-points {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 10px;
  color: #9a95b8;
  font-size: 10px;
}
.c-points span.is-ok {
  color: #5b8a4a;
}
.c-primary {
  width: 100%;
  margin-top: 12px;
  padding: 10px 12px;
  border: 0;
  border-radius: 12px;
  background: var(--acc);
  color: #fff;
  font-size: 12.5px;
  font-weight: 600;
}
.c-primary:hover {
  background: #4c4cc4;
}
.c-ghost {
  width: 100%;
  margin-top: 8px;
  padding: 9px;
  border: 1px solid #e4e1f1;
  border-radius: 12px;
  background: #faf9ff;
  color: var(--acc);
  font-size: 12px;
}
.c-jobs {
  display: flex;
  flex-direction: column;
  gap: 7px;
  margin: 10px 0 4px;
}
.c-job {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 10px 12px;
  border: 1px solid var(--line);
  border-radius: 14px;
  background: #fff;
  text-align: left;
}
.c-job:hover {
  border-color: #c9c4ec;
}
.c-job-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: #c8c4dd;
}
.c-job-dot.is-interviewing {
  background: #f0a35e;
}
.c-job-dot.is-applied {
  background: #7f9bd6;
}
.c-job-body {
  flex: 1;
  min-width: 0;
}
.c-job-company {
  display: block;
  font-size: 12.5px;
  font-weight: 600;
}
.c-job-title {
  display: block;
  color: #8b86a8;
  font-size: 10.5px;
}
.c-job-status {
  color: #9a95b8;
  font-size: 10px;
}
.c-task-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}
.c-ring {
  width: 46px;
  height: 46px;
  display: grid;
  place-items: center;
  flex: none;
  border-radius: 50%;
  background: conic-gradient(#5b5bd6 0 33%, #ecebf5 33% 100%);
}
.c-ring span {
  width: 34px;
  height: 34px;
  display: grid;
  place-items: center;
  border-radius: 50%;
  background: #fff;
  font-size: 10.5px;
  font-weight: 650;
}
.c-ring small {
  font-size: 8px;
}
.c-note {
  margin: 14px 2px 4px;
  color: #9a95b8;
  font-size: 10px;
  line-height: 1.7;
  text-align: center;
}
.c-progress-pill {
  width: fit-content;
  margin: 0 auto 14px;
  padding: 4px 12px;
  border-radius: 999px;
  background: #efedff;
  color: #6a67b8;
  font-size: 10px;
}
.c-hint {
  margin: 2px 0 10px;
  padding: 9px 12px;
  border: 1px dashed #cfc9ec;
  border-radius: 12px;
  background: var(--soft);
  color: #6f6a96;
  font-size: 11px;
  line-height: 1.6;
}
.c-nudge {
  margin: 4px 6px 10px;
  color: #c94b4b;
  font-size: 11px;
}

/* report */
.c-dim-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  color: #8b86a8;
  font-size: 11px;
}
.c-dim-score {
  color: var(--ink);
  font-size: 19px;
  font-weight: 700;
}
.c-dim-score small {
  color: #9a95b8;
  font-size: 9px;
  font-weight: 400;
}
.c-dim-bar {
  height: 4px;
  margin: 6px 0 10px;
  border-radius: 2px;
  background: var(--line);
}
.c-dim-bar i {
  display: block;
  height: 100%;
  border-radius: 2px;
  background: linear-gradient(90deg, #6d6bf0, #9a6bf0);
}
.c-dim-verdict {
  margin: 0 0 8px;
  font-size: 12.5px;
  line-height: 1.65;
}
.c-dim-quote {
  margin-top: 6px;
  padding-left: 9px;
  border-left: 2px solid #d9d5f2;
  color: var(--muted);
  font-size: 11px;
  line-height: 1.6;
}
.c-dim-quote span {
  margin-left: 5px;
  color: #b0acc7;
  font-size: 9.5px;
}
.c-acts {
  margin: 0;
  padding: 0;
  list-style: none;
}
.c-acts li {
  display: flex;
  gap: 10px;
  padding: 9px 0;
  border-top: 1px solid #f0eef8;
}
.c-acts li:first-child {
  border-top: 0;
  padding-top: 0;
}
.c-act-idx {
  width: 18px;
  height: 18px;
  flex: none;
  display: grid;
  place-items: center;
  border-radius: 50%;
  background: #efedff;
  color: var(--acc);
  font-size: 10px;
  font-weight: 600;
}
.c-act-title {
  font-size: 12.5px;
  font-weight: 600;
}
.c-acts p {
  margin: 3px 0 0;
  color: #8b86a8;
  font-size: 11px;
  line-height: 1.6;
}

/* foot */
.c-foot {
  flex: none;
  padding: 8px 18px 12px;
  border-top: 1px solid var(--line);
  background: #fbfaff;
}
.c-chips {
  display: flex;
  gap: 6px;
  padding-bottom: 8px;
  overflow: auto;
}
.c-chip {
  flex: none;
  padding: 4px 10px;
  border: 1px solid #e2dff2;
  border-radius: 999px;
  background: #fff;
  color: #6a67b8;
  font-size: 10.5px;
}
.c-chip:hover {
  background: #f3f1ff;
}
.c-chip-note {
  margin-left: auto;
  align-self: center;
  color: #b0acc7;
  font-size: 9.5px;
  white-space: nowrap;
}
.c-composer {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 4px 4px 4px 14px;
  border: 1px solid #e4e1f1;
  border-radius: 999px;
  background: #f5f3fd;
}
.c-composer input {
  flex: 1;
  min-width: 0;
  border: 0;
  background: transparent;
  color: var(--ink);
  font-size: 12.5px;
  outline: none;
}
.c-composer input::placeholder {
  color: var(--faint);
}
.c-send {
  width: 30px;
  height: 30px;
  flex: none;
  border: 0;
  border-radius: 50%;
  background: var(--acc);
  color: #fff;
  font-size: 15px;
  line-height: 1;
}
.c-tabs {
  display: none;
}

/* right */
.c-ctx {
  padding: 18px 16px;
  border-left: 1px solid var(--line);
  background: #f8f6ff;
  overflow: auto;
}
.c-ctx-title {
  display: flex;
  justify-content: space-between;
  color: var(--faint);
  font-size: 9px;
  letter-spacing: 0.1em;
}
.c-ctx-title span {
  letter-spacing: 0;
}
.c-ctx-job {
  margin-top: 8px;
  font-size: 15px;
  font-weight: 650;
}
.c-ctx-sub {
  color: var(--muted);
  font-size: 10.5px;
}
.c-ctx-meta {
  margin-top: 4px;
  color: var(--faint);
  font-size: 9.5px;
}
.c-ctx-label {
  margin-top: 18px;
  color: var(--faint);
  font-size: 9px;
  letter-spacing: 0.1em;
}
.c-ctx-points {
  margin-top: 6px;
}
.c-ctx-point {
  display: flex;
  align-items: baseline;
  gap: 6px;
  padding: 7px 0;
  border-top: 1px solid var(--line);
}
.c-ctx-idx {
  color: #b0acc7;
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
  font-size: 9px;
}
.c-ctx-name {
  flex: 1;
  color: var(--ink);
  font-size: 10.5px;
  line-height: 1.4;
}
.c-ctx-state {
  color: var(--faint);
  font-size: 9px;
  white-space: nowrap;
}
.c-ctx-state.is-ok {
  color: #5b8a4a;
}
.c-ctx-state.is-live {
  color: #c07a3e;
}
.c-ctx-privacy {
  margin-top: 18px;
  padding: 10px;
  border: 1px dashed #d9d5ee;
  border-radius: 10px;
  background: #fff;
}
.c-ctx-privacy .c-ctx-label {
  margin-top: 0;
}
.c-ctx-privacy p {
  margin: 6px 0 0;
  color: var(--muted);
  font-size: 9.5px;
  line-height: 1.7;
}
.c-ctx-privacy .c-ctx-quiet {
  color: var(--faint);
}
.c-ctx-quiet {
  margin-top: 18px;
  color: var(--faint);
  font-size: 9px;
  line-height: 1.7;
}

@container (max-width: 760px) {
  .c {
    padding: 0;
  }
  .c-shell {
    grid-template-columns: 1fr;
    max-width: none;
    border-radius: 0;
  }
  .c-side,
  .c-ctx {
    display: none;
  }
  .c-head {
    padding: 10px 14px;
  }
  .c-body {
    padding: 14px 12px 8px;
  }
  .c-bubble {
    max-width: 86%;
  }
  .c-foot {
    padding: 8px 12px 10px;
  }
  .c-tabs {
    display: grid;
    grid-template-columns: repeat(4, 1fr);
    flex: none;
    padding: 6px 8px 10px;
    border-top: 1px solid var(--line);
    background: #fff;
  }
  .c-tabs button {
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 2px;
    border: 0;
    background: transparent;
    color: var(--faint);
    font-size: 9.5px;
  }
  .c-tabs button span {
    font-size: 15px;
    line-height: 1.2;
  }
  .c-tabs button.is-on {
    color: var(--acc);
  }
}
</style>
