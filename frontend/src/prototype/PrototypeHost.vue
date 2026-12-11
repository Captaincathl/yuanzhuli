<script setup lang="ts">
/**
 * 原型入口（throwaway）：同一路由下三个方向，?variant=A|B|C 切换。
 * 覆盖主干链路：工作台 → 面试间 → 复盘报告；数据全为本地假数据，不碰后端。
 * 选定方向后，把赢家折回真实页面，其余方向与底部切换条一起丢弃。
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
const showBar = import.meta.env.DEV

function step(delta: number): void {
  const index = META.findIndex((item) => item.key === variant.value)
  const next = META[(index + delta + META.length) % META.length]
  void router.replace({ query: { ...route.query, variant: next.key } })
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
  <div class="proto-host">
    <VariantA v-if="variant === 'A'" />
    <VariantB v-else-if="variant === 'B'" />
    <VariantC v-else />
    <PrototypeSwitcher
      v-if="showBar"
      :current="meta.key"
      :name="meta.name"
      :tagline="meta.tagline"
      @step="step"
    />
  </div>
</template>

<style scoped>
.proto-host {
  position: fixed;
  inset: 0;
  z-index: 40;
  overflow: hidden;
}
</style>
