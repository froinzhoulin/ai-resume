import { createApp } from 'vue'

import 'element-plus/es/components/message/style/css'
import 'element-plus/es/components/message-box/style/css'
import './styles/tokens.css'
import './styles/spa.css'
import './styles/element-theme.css'

import App from './App.vue'
import router from './router'
import { initTheme } from './utils/theme'

initTheme()

const app = createApp(App).use(router)
app.mount('#app')
window.__VUE_SPA_MOUNTED__ = true
