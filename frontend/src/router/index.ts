import { createRouter, createWebHistory } from 'vue-router'

const routes = [
  // 已选定方向 B（编辑台）：原型入口，选定后改为真实工作台路由
  { path: '/', redirect: '/prototype' },
  { path: '/prototype', name: 'prototype', component: () => import('@/prototype/PrototypeHost.vue') },
]

export default createRouter({
  history: createWebHistory(),
  routes,
})
