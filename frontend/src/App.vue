<script setup lang="ts">
import { RouterView } from 'vue-router'
</script>

<template>
  <div class="app-shell">
    <header class="app-header">
      <span class="brand">猿助力</span>
      <nav class="nav">
        <RouterLink to="/">工作台</RouterLink>
      </nav>
    </header>
    <main class="app-main">
      <RouterView />
    </main>
  </div>
</template>

<style scoped>
.app-shell {
  min-height: 100vh;
  display: flex;
  flex-direction: column;
}
.app-header {
  display: flex;
  align-items: center;
  gap: 24px;
  padding: 14px 24px;
  border-bottom: 1px solid var(--border);
}
.brand {
  font-weight: 600;
  letter-spacing: 0.5px;
}
.nav {
  display: flex;
  gap: 16px;
  font-size: 14px;
}
.app-main {
  flex: 1;
  padding: 24px;
}
</style>
