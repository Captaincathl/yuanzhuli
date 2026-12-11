<script setup lang="ts">
import { computed, onBeforeUnmount, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { messageOf } from '@/api/errors'
import type { CodeSent } from '@/api/types'
import { useAuthStore } from '@/stores/auth'

const auth = useAuthStore()
const route = useRoute()
const router = useRouter()

const step = ref<'email' | 'code'>('email')
const email = ref('')
const code = ref('')
const busy = ref(false)
const error = ref('')
const notice = ref('')
const debugCode = ref('')
const cooldown = ref(0)

let cooldownTimer: number | null = null

const canSend = computed(() => email.value.trim().length > 3 && !busy.value)
const canVerify = computed(() => /^\d{6}$/.test(code.value) && !busy.value)

function stopCooldown(): void {
  if (cooldownTimer !== null) {
    window.clearInterval(cooldownTimer)
    cooldownTimer = null
  }
}

function startCooldown(seconds: number): void {
  stopCooldown()
  cooldown.value = seconds
  if (seconds <= 0) return
  cooldownTimer = window.setInterval(() => {
    cooldown.value -= 1
    if (cooldown.value <= 0) stopCooldown()
  }, 1000)
}

function acceptCode(sent: CodeSent): void {
  step.value = 'code'
  code.value = ''
  error.value = ''
  const minutes = Math.max(1, Math.round(sent.expires_in_seconds / 60))
  notice.value = `验证码已发至 ${email.value.trim()}，${minutes} 分钟内有效。`
  debugCode.value = sent.debug_code ?? ''
  startCooldown(sent.resend_after_seconds)
}

async function requestCode(): Promise<void> {
  if (!canSend.value) return
  busy.value = true
  error.value = ''
  try {
    acceptCode(await auth.sendCode(email.value.trim()))
  } catch (failure) {
    error.value = messageOf(failure)
  } finally {
    busy.value = false
  }
}

async function submitCode(): Promise<void> {
  if (!canVerify.value) return
  busy.value = true
  error.value = ''
  try {
    await auth.verify(email.value.trim(), code.value)
    const redirect = route.query.redirect
    const target = typeof redirect === 'string' && redirect.startsWith('/') ? redirect : '/'
    await router.replace(target)
  } catch (failure) {
    error.value = messageOf(failure)
  } finally {
    busy.value = false
  }
}

function onCodeInput(value: string): void {
  code.value = value.replace(/\D/g, '').slice(0, 6)
}

function useAnotherEmail(): void {
  stopCooldown()
  step.value = 'email'
  code.value = ''
  error.value = ''
  notice.value = ''
  debugCode.value = ''
  cooldown.value = 0
}

onBeforeUnmount(stopCooldown)
</script>

<template>
  <div class="page">
    <header class="site-nav">
      <span class="brand">
        <span class="brand-mark">猿助力</span>
        <span class="brand-sub">AI 求职教练</span>
      </span>
      <span class="nav-links" />
      <span class="nav-right">邮箱验证码 · 不需要密码</span>
    </header>

    <main class="auth-main">
      <section class="auth-copy">
        <p class="eyebrow">登录 / 注册是同一件事</p>
        <h1 class="display-title">先证明<em>你是你。</em></h1>
        <p class="lead">
          输入邮箱，收一串 6 位数字，就能进工作台。第一次来会顺手建好账号，不设密码，也就没有找回密码这回事。
        </p>
        <ul class="auth-points">
          <li><b>7 天</b><span>回到站点免登录，上班族被打断是常态</span></li>
          <li><b>一台设备</b><span>登出立刻失效，另一台照常使用</span></li>
          <li><b>6 位 / 5 分钟</b><span>验证码一次性使用，连错 5 次作废</span></li>
        </ul>
      </section>

      <section class="auth-card paper-card" aria-live="polite">
        <template v-if="step === 'email'">
          <p class="card-label"><span>第一步</span><span>01 / 02</span></p>
          <label class="field-label" for="login-email">邮箱</label>
          <el-input
            id="login-email"
            v-model="email"
            class="paper-input"
            size="large"
            type="email"
            autocomplete="email"
            placeholder="you@example.com"
            @keyup.enter="requestCode"
          />
          <p v-if="error" class="form-error auth-gap">{{ error }}</p>
          <button
            class="btn-primary auth-gap"
            type="button"
            :disabled="!canSend"
            @click="requestCode"
          >
            <span>{{ busy ? '正在发送…' : '发送验证码' }}</span><span>→</span>
          </button>
          <p class="fine auth-gap">
            我们只用这个邮箱做登录和必要的账号通知，不发营销邮件，也不会把它交给模型。
          </p>
        </template>

        <template v-else>
          <p class="card-label"><span>第二步</span><span>02 / 02</span></p>
          <p class="auth-notice">{{ notice }}</p>
          <label class="field-label" for="login-code">6 位验证码</label>
          <el-input
            id="login-code"
            v-model="code"
            class="paper-input code-input"
            size="large"
            inputmode="numeric"
            autocomplete="one-time-code"
            maxlength="6"
            placeholder="······"
            @input="onCodeInput"
            @keyup.enter="submitCode"
          />
          <p v-if="debugCode" class="dev-hint">
            开发模式验证码：<b>{{ debugCode }}</b
            >（真实环境由邮件送达）
          </p>
          <p v-if="error" class="form-error auth-gap">{{ error }}</p>
          <button
            class="btn-primary auth-gap"
            type="button"
            :disabled="!canVerify"
            @click="submitCode"
          >
            <span>{{ busy ? '正在验证…' : '进入工作台' }}</span><span>→</span>
          </button>
          <div class="auth-foot">
            <button class="text-button" type="button" @click="useAnotherEmail">换个邮箱</button>
            <button
              class="text-button"
              type="button"
              :disabled="cooldown > 0 || busy"
              @click="requestCode"
            >
              {{ cooldown > 0 ? `${cooldown} 秒后可重发` : '重新发送' }}
            </button>
          </div>
        </template>
      </section>
    </main>

    <footer class="auth-footer">
      <span>简历原文不外发 · 公司名默认替换为 [公司_1]</span>
      <span>猿助力 · MVP</span>
    </footer>
  </div>
</template>

<style scoped>
.auth-main {
  flex: 1;
  width: 100%;
  max-width: 1040px;
  margin: 0 auto;
  padding: 64px 32px 72px;
  display: grid;
  grid-template-columns: minmax(0, 1.15fr) minmax(320px, 0.85fr);
  gap: 64px;
  align-items: start;
}

.auth-points {
  margin: 34px 0 0;
  padding: 0;
  list-style: none;
  border-top: 1px solid var(--rule);
}

.auth-points li {
  display: grid;
  grid-template-columns: 132px minmax(0, 1fr);
  gap: 18px;
  padding: 14px 0;
  border-bottom: 1px solid var(--rule);
  font-size: 12.5px;
}

.auth-points b {
  font-family: var(--serif);
  font-size: 15px;
  font-weight: 600;
}

.auth-points span {
  color: var(--muted);
}

.auth-card {
  padding-top: 22px;
}

.auth-gap {
  margin-top: 16px;
}

.auth-notice {
  margin: 14px 0 20px;
  color: var(--muted);
  font-size: 12.5px;
}

.paper-input :deep(.el-input__wrapper) {
  padding: 10px 14px;
  border: 1px solid var(--rule);
  border-radius: 0;
  background: #fffefb;
  box-shadow: none;
}

.paper-input :deep(.el-input__wrapper:hover) {
  box-shadow: none;
  border-color: var(--faint);
}

.paper-input :deep(.el-input__wrapper.is-focus) {
  box-shadow: none;
  border-color: var(--ink);
}

.paper-input :deep(.el-input__inner) {
  height: 26px;
  color: var(--ink);
  font: inherit;
}

.code-input :deep(.el-input__inner) {
  font-family: var(--serif);
  font-size: 24px;
  letter-spacing: 0.42em;
  text-align: center;
}

.dev-hint {
  margin: 10px 0 0;
  padding: 8px 10px;
  border: 1px dashed var(--rule);
  color: var(--muted);
  font-size: 11.5px;
}

.auth-foot {
  display: flex;
  justify-content: space-between;
  margin-top: 18px;
}

.auth-footer {
  display: flex;
  justify-content: space-between;
  gap: 20px;
  padding: 16px 40px;
  border-top: 1px solid var(--rule);
  color: var(--faint);
  font-size: 11px;
}

@container (max-width: 860px) {
  .nav-right {
    display: none;
  }
  .auth-main {
    grid-template-columns: minmax(0, 1fr);
    gap: 32px;
    padding: 36px 20px 56px;
  }
  .auth-footer {
    padding: 14px 20px;
    flex-direction: column;
    gap: 4px;
  }
}
</style>
