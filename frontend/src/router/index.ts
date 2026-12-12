import { createRouter, createWebHistory } from 'vue-router'

import { useAuthStore } from '@/stores/auth'

const routes = [
  {
    path: '/login',
    name: 'login',
    component: () => import('@/views/LoginView.vue'),
    meta: { public: true },
  },
  {
    path: '/',
    name: 'workbench',
    component: () => import('@/views/WorkbenchView.vue'),
  },
  {
    path: '/resumes',
    name: 'resumes',
    component: () => import('@/views/ResumesView.vue'),
  },
  {
    path: '/jobs',
    name: 'jobs',
    component: () => import('@/views/JobsView.vue'),
  },
  {
    path: '/practice',
    name: 'practice',
    component: () => import('@/views/PracticeView.vue'),
  },
  {
    path: '/plan',
    name: 'plan',
    component: () => import('@/views/PlanView.vue'),
  },
  {
    path: '/settings',
    name: 'settings',
    component: () => import('@/views/SettingsView.vue'),
  },
  {
    path: '/sessions/:id/report',
    name: 'report',
    component: () => import('@/views/ReportView.vue'),
  },
  {
    path: '/sessions/:id',
    name: 'interview',
    component: () => import('@/views/InterviewRoomView.vue'),
  },
  // 已选定方向 B（编辑台）时的原型入口，保留给设计对照
  {
    path: '/prototype',
    name: 'prototype',
    component: () => import('@/prototype/PrototypeHost.vue'),
    meta: { public: true },
  },
  { path: '/:pathMatch(.*)*', redirect: '/' },
]

const router = createRouter({
  history: createWebHistory(),
  routes,
})

router.beforeEach(async (to) => {
  const auth = useAuthStore()
  // 首次进入先尝试用 refresh token 换新令牌：成功就免登录直达工作台。
  await auth.init()

  if (to.meta.public) {
    if (to.name === 'login' && auth.isAuthenticated) return { name: 'workbench' }
    return true
  }

  if (!auth.isAuthenticated) {
    return { name: 'login', query: { redirect: to.fullPath } }
  }
  return true
})

export default router
