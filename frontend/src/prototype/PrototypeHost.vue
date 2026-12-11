<script setup lang="ts">
/**
 * 原型入口（throwaway）：PC 优先，同一套组件用容器查询降级到手机。
 * ?variant=A|B|C 切换方向，?view=pc|mobile 切换预览宽度。
 * 数据全为本地假数据，不接后端；选定方向后把赢家折回真实页面。
 */
import { computed, onBeforeUnmount, onMounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import PrototypeSwitcher from './PrototypeSwitcher.vue'
import VariantA from './variants/VariantA.vue'
import VariantB from './variants/VariantB.vue'
import VariantC from './variants/VariantC.vue'

const META = [
  { key: 'A', name: '作战室', tagline: '高密度控制台 · 掌控感' },
  { key: 'B', name: '编辑台', tagline: '纸感档案 · 从容准备' },
  { key: 'C', name: '陪练对话', tagline: 'Chat-first · 低门槛' },
]

const route = useRoute()
const router = useRouter()

const variant = computed(() => {
  const raw = String(route.query.variant ?? 'A').toUpperCase()
  return META.some((item) => item.key === raw) ? raw : 'A'
})
const meta = computed(() => META.find((item) => item.key === variant.value) ?? META[0])
const view = computed(() => (String(route.query.view ?? 'pc') === 'mobile' ? 'mobile' : 'pc'))
const showBar = import.meta.env.DEV

function step(delta: number): void {
  const index = META.findIndex((item) => item.key === variant.value)
  const next = META[(index + delta + META.length) % META.length]
  void router.replace({ query: { ...route.query, variant: next.key } })
}

function setView(next: 'pc' | 'mobile'): void {
  void router.replace({ query: { ...route.query, view: next } })
}

function onKey(event: KeyboardEvent): void {
  if (event.altKey || event.metaKey || event.ctrlKey) return
  const target = event.target as HTMLElement | null
  if (target && (target.tagName === 'INPUT' || target.tagName === 'TEXTAREA' || target.isContentEditable)) return
  if (event.key === 'ArrowLeft') {
    event.preventDefault()
    step(-1)
  }
  if (event.key === 'ArrowRight') {
    event.preventDefault()
    step(1)
  }
}

onMounted(() => window.addEventListener('keydown', onKey))
onBeforeUnmount(() => window.removeEventListener('keydown', onKey))
</script>

<template>
  <div class="proto-host" :class="{ 'is-mobile': view === 'mobile' }">
    <div class="proto-stage">
      <VariantA v-if="variant === 'A'" />
      <VariantB v-else-if="variant === 'B'" />
      <VariantC v-else />
    </div>
    <span class="proto-strip-note">PROTOTYPE · 本地假数据 · 不接后端</span>
    <PrototypeSwitcher
      v-if="showBar"
      :current="meta.key"
      :name="meta.name"
      :tagline="meta.tagline"
      :view="view"
      @step="step"
      @view="setView"
    />
  </div>
</template>

<style scoped>
.proto-host {
  position: fixed;
  inset: 0;
  z-index: 40;
  padding-bottom: 64px;
  overflow: hidden;
  background: #0b0c10;
}
.proto-stage {
  position: relative;
  width: 100%;
  height: 100%;
  overflow: hidden;
  container-type: inline-size;
  background: #0b0c10;
}
.proto-host.is-mobile {
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 12px 0 76px;
}
.proto-host.is-mobile .proto-stage {
  width: 390px;
  height: 100%;
  flex: none;
  border: 1px solid #2f3540;
  border-radius: 28px;
  box-shadow: 0 30px 80px rgba(0, 0, 0, 0.55);
}
.proto-strip-note {
  position: fixed;
  left: 20px;
  bottom: 24px;
  z-index: 998;
  color: rgba(255, 255, 255, 0.32);
  font-family: ui-monospace, 'SF Mono', Consolas, monospace;
  font-size: 10px;
  letter-spacing: 0.12em;
}
</style>
