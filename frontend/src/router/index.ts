import { createRouter, createWebHistory } from 'vue-router'

const routes = [
  { path: '/', name: 'workbench', component: () => import('@/views/Workbench.vue') },
  // 原型路由（throwaway）：三个设计方向，?variant=A|B|C，选定后删除
  { path: '/prototype', name: 'prototype', component: () => import('@/prototype/PrototypeHost.vue') },
]

export default createRouter({
  history: createWebHistory(),
  routes,
})
