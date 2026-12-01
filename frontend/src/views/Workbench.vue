<script setup lang="ts">
import { onMounted, ref } from 'vue'

const backendStatus = ref<'checking' | 'ok' | 'down'>('checking')

onMounted(async () => {
  try {
    const res = await fetch('/api/health')
    backendStatus.value = res.ok ? 'ok' : 'down'
  } catch {
    backendStatus.value = 'down'
  }
})
</script>

<template>
  <section class="workbench">
    <h1>工作台</h1>
    <p class="subtitle">把简历和岗位建成档案，随时开一场只考你的模拟面试。</p>

    <el-card class="placeholder">
      <p>骨架已就绪。接下来的路线：</p>
      <ol>
        <li>简历档案库（上限 3 份）</li>
        <li>岗位档案库（上限 10 个）</li>
        <li>面试间 + 复盘报告</li>
      </ol>
      <p class="status">
        后端连通性：
        <el-tag v-if="backendStatus === 'ok'" type="success">正常</el-tag>
        <el-tag v-else-if="backendStatus === 'down'" type="danger">未启动</el-tag>
        <el-tag v-else type="info">检测中</el-tag>
      </p>
    </el-card>
  </section>
</template>

<style scoped>
.workbench h1 {
  margin: 0 0 4px;
  font-size: 22px;
}
.subtitle {
  margin: 0 0 20px;
  color: var(--muted);
  font-size: 14px;
}
.placeholder {
  max-width: 560px;
}
.status {
  margin-top: 16px;
  font-size: 13px;
  color: var(--muted);
}
</style>
