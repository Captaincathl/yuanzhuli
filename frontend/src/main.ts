import { createPinia } from 'pinia'
import { createApp } from 'vue'

import App from './App.vue'
import { setSessionExpiredHandler } from './api/tokens'
import router from './router'
import { useAuthStore } from './stores/auth'
import './styles.css'

const pinia = createPinia()
const app = createApp(App).use(pinia).use(router)

// 刷新令牌也过期时，任何请求的 401 都会走到这里：清掉会话，带回跳地址去登录页。
setSessionExpiredHandler(() => {
  const auth = useAuthStore(pinia)
  auth.forget()
  const current = router.currentRoute.value
  if (current.name !== 'login') {
    void router.replace({ name: 'login', query: { redirect: current.fullPath } })
  }
})

app.mount('#app')
