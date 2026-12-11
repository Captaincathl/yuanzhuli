<script setup lang="ts">
defineProps<{ view: 'pc' | 'mobile' }>()
const emit = defineEmits<{ view: ['pc' | 'mobile'] }>()
</script>

<template>
  <div class="proto-bar">
    <span class="proto-key">B</span>
    <span class="proto-name">编辑台</span>
    <span class="proto-tag">已选定 · PC 优先 / 手机降级</span>
    <div class="proto-view">
      <button type="button" :class="{ 'is-on': view === 'pc' }" @click="emit('view', 'pc')">PC</button>
      <button type="button" :class="{ 'is-on': view === 'mobile' }" @click="emit('view', 'mobile')">手机</button>
    </div>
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
  padding: 8px 12px;
  border-radius: 999px;
  background: rgba(16, 18, 24, 0.92);
  border: 1px solid rgba(255, 255, 255, 0.16);
  box-shadow: 0 18px 40px rgba(0, 0, 0, 0.35);
  color: #f4f6fb;
  font-family: -apple-system, 'Segoe UI', 'PingFang SC', 'Microsoft YaHei', sans-serif;
  backdrop-filter: blur(10px);
}
.proto-key {
  font-size: 13px;
  font-weight: 700;
  letter-spacing: 0.08em;
  color: #b7f36b;
}
.proto-name {
  font-size: 13px;
  font-weight: 600;
}
.proto-tag {
  font-size: 11.5px;
  color: rgba(255, 255, 255, 0.5);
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
@media (max-width: 560px) {
  .proto-tag {
    display: none;
  }
}
</style>
