<script setup lang="ts">
/**
 * 已选方向：B · 编辑台（PC 优先，容器查询降级手机）。
 * 这是 throwaway 原型入口；数据为本地假数据，不接后端。
 * 底部只保留预览宽度切换，不再提供方向切换。
 */
import { computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import PrototypeBar from './PrototypeBar.vue'
import VariantB from './variants/VariantB.vue'

const route = useRoute()
const router = useRouter()

const view = computed(() => (String(route.query.view ?? 'pc') === 'mobile' ? 'mobile' : 'pc'))

function setView(next: 'pc' | 'mobile'): void {
  void router.replace({ query: { ...route.query, view: next } })
}
</script>

<template>
  <div class="proto-host" :class="{ 'is-mobile': view === 'mobile' }">
    <div class="proto-stage">
      <VariantB />
    </div>
    <span class="proto-strip-note">PROTOTYPE · B 编辑台 · 本地假数据</span>
    <PrototypeBar :view="view" @view="setView" />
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
