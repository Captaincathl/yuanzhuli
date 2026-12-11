<script setup lang="ts">
defineProps<{
  current: string
  name: string
  tagline: string
  view: 'pc' | 'mobile'
}>()

const emit = defineEmits<{ step: [delta: number]; view: ['pc' | 'mobile'] }>()
</script>

<template>
  <div class="proto-bar" role="navigation" aria-label="原型方向切换">
    <button class="proto-arrow" type="button" aria-label="上一个方向" @click="emit('step', -1)">‹</button>
    <div class="proto-label">
      <span class="proto-key">{{ current }}</span>
      <span class="proto-name">{{ name }}</span>
      <span class="proto-tag">{{ tagline }}</span>
    </div>
    <button class="proto-arrow" type="button" aria-label="下一个方向" @click="emit('step', 1)">›</button>
    <div class="proto-view">
      <button type="button" :class="{ 'is-on': view === 'pc' }" @click="emit('view', 'pc')">PC</button>
      <button type="button" :class="{ 'is-on': view === 'mobile' }" @click="emit('view', 'mobile')">手机</button>
    </div>
    <span class="proto-hint">← → 切换方向</span>
  </div>
</template>

<style scoped>
.proto-bar {
  position: fixed;
  left: 50%;
  bottom: 8px;
  transform: translateX(-50%);
  z-index: 999;
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 8px 10px 8px 8px;
  border-radius: 999px;
  background: rgba(16, 18, 24, 0.92);
  border: 1px solid rgba(255, 255, 255, 0.16);
  box-shadow: 0 18px 40px rgba(0, 0, 0, 0.35);
  color: #f4f6fb;
  font-family: -apple-system, 'Segoe UI', 'PingFang SC', 'Microsoft YaHei', sans-serif;
  backdrop-filter: blur(10px);
}
.proto-arrow {
  width: 32px;
  height: 32px;
  border-radius: 50%;
  border: 1px solid rgba(255, 255, 255, 0.14);
  background: rgba(255, 255, 255, 0.06);
  color: inherit;
  font-size: 18px;
  line-height: 1;
  cursor: pointer;
}
.proto-arrow:hover {
  background: rgba(255, 255, 255, 0.16);
}
.proto-label {
  display: flex;
  align-items: baseline;
  gap: 8px;
  padding: 0 4px;
  white-space: nowrap;
}
.proto-key {
  font-weight: 700;
  font-size: 13px;
  letter-spacing: 0.08em;
  color: #b7f36b;
}
.proto-name {
  font-size: 13px;
  font-weight: 600;
}
.proto-tag {
  font-size: 12px;
  color: rgba(255, 255, 255, 0.55);
}
.proto-view {
  display: flex;
  border: 1px solid rgba(255, 255, 255, 0.14);
  border-radius: 999px;
  overflow: hidden;
}
.proto-view button {
  padding: 4px 9px;
  border: 0;
  background: transparent;
  color: rgba(255, 255, 255, 0.55);
  font-size: 10.5px;
  cursor: pointer;
}
.proto-view button.is-on {
  background: rgba(255, 255, 255, 0.14);
  color: #fff;
}
.proto-hint {
  font-size: 11px;
  color: rgba(255, 255, 255, 0.4);
  padding-right: 6px;
  border-left: 1px solid rgba(255, 255, 255, 0.12);
  padding-left: 12px;
}
@media (max-width: 720px) {
  .proto-tag,
  .proto-hint {
    display: none;
  }
}
</style>
