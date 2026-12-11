<script setup lang="ts">
import { computed } from 'vue'
import { useRouter } from 'vue-router'

import { useAuthStore } from '@/stores/auth'

const auth = useAuthStore()
const router = useRouter()

const now = new Date()
const weekday = ['周日', '周一', '周二', '周三', '周四', '周五', '周六'][now.getDay()]
const dateLabel = `${now.getFullYear()} 年 ${now.getMonth() + 1} 月 ${now.getDate()} 日 · ${weekday}`

const initial = computed(() => (auth.user?.email[0] ?? '?').toUpperCase())

function formatDate(iso: string): string {
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return '—'
  return `${date.getFullYear()} 年 ${date.getMonth() + 1} 月 ${date.getDate()} 日`
}

const joinedAt = computed(() => (auth.user ? formatDate(auth.user.created_at) : '—'))

async function signOut(): Promise<void> {
  await auth.logout()
  await router.replace({ name: 'login' })
}
</script>

<template>
  <div class="page">
    <header class="site-nav">
      <span class="brand">
        <span class="brand-mark">猿助力</span>
        <span class="brand-sub">AI 求职教练</span>
      </span>
      <nav class="nav-links">
        <button class="is-on" type="button">工作台</button>
        <button type="button" disabled>简历档案</button>
        <button type="button" disabled>岗位档案</button>
        <button type="button" disabled>复盘</button>
      </nav>
      <div class="nav-right">
        <span>{{ auth.user?.email }}</span>
        <span class="avatar">{{ initial }}</span>
      </div>
    </header>

    <main class="workbench">
      <p class="eyebrow">{{ dateLabel }}</p>
      <h1 class="display-title">把下一场，<em>练成最后一场。</em></h1>
      <p class="lead">
        选一份简历档案和一个岗位档案，面试官只读这两份。中断了也没关系，7 天内回来接着答，额度不会重复扣。
      </p>

      <div class="workbench-grid">
        <section class="paper-card">
          <p class="card-label"><span>本场档案</span><span>会话开始时冻结为只读快照</span></p>
          <div class="empty-state">
            <strong>还没有简历档案</strong>
            <span>建立第一份简历档案后，这里会显示本场要用的简历与岗位。</span>
          </div>
          <button class="btn-primary" type="button" disabled>
            <span>开始这一场</span><span>→</span>
          </button>
          <p class="fine workbench-fine">
            简历档案与岗位档案是开始模拟面试的前提：面试官只读这两份，不问通用八股。
          </p>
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

          <section class="note-card">
            <p class="note-head"><span>账号</span><span>{{ auth.user?.plan === 'pro' ? 'Pro' : '免费版' }}</span></p>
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
            <p class="fine">
              登出只让这台设备立刻失效，其他设备上的会话仍然有效。
            </p>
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
  .nav-links {
    display: none;
  }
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
