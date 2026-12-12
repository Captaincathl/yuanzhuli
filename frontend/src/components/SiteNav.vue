<script setup lang="ts">
import { computed } from 'vue'
import { RouterLink } from 'vue-router'

import { useAuthStore } from '@/stores/auth'

defineProps<{ active: 'workbench' | 'resumes' | 'jobs' | 'practice' | 'plan' | 'settings' }>()

const auth = useAuthStore()
const initial = computed(() => (auth.user?.email[0] ?? '?').toUpperCase())
</script>

<template>
  <header class="site-nav">
    <RouterLink class="brand" to="/">
      <span class="brand-mark">猿助力</span>
      <span class="brand-sub">AI 求职教练</span>
    </RouterLink>
    <nav class="nav-links">
      <RouterLink class="nav-link" :class="{ 'is-on': active === 'workbench' }" to="/">
        工作台
      </RouterLink>
      <RouterLink class="nav-link" :class="{ 'is-on': active === 'resumes' }" to="/resumes">
        简历档案
      </RouterLink>
      <RouterLink class="nav-link" :class="{ 'is-on': active === 'jobs' }" to="/jobs">
        岗位档案
      </RouterLink>
      <RouterLink class="nav-link" :class="{ 'is-on': active === 'practice' }" to="/practice">
        刷题
      </RouterLink>
      <RouterLink class="nav-link" :class="{ 'is-on': active === 'plan' }" to="/plan">
        计划
      </RouterLink>
      <RouterLink class="nav-link" :class="{ 'is-on': active === 'settings' }" to="/settings">
        设置
      </RouterLink>
      <button type="button" disabled>复盘</button>
    </nav>
    <div class="nav-right">
      <span class="nav-email">{{ auth.user?.email }}</span>
      <span class="avatar">{{ initial }}</span>
    </div>
  </header>
</template>

<style scoped>
.nav-link {
  color: var(--muted);
  font-size: 13px;
  text-decoration: none;
}

.nav-link.is-on {
  color: var(--ink);
  border-bottom: 1px solid var(--ink);
  padding-bottom: 3px;
}

.nav-link:hover {
  color: var(--ink);
}

@container (max-width: 860px) {
  .nav-links {
    display: none;
  }

  .nav-email {
    display: none;
  }
}
</style>
