import { createRouter, createWebHistory } from 'vue-router'

const routes = [
  { path: '/', name: 'workbench', component: () => import('@/views/Workbench.vue') },
]

export default createRouter({
  history: createWebHistory(),
  routes,
})
