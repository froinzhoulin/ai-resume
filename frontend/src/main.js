import { createApp } from 'vue'

import '@css/app.css'
import './styles/element-theme.css'
import './styles/spa.css'

import App from './App.vue'
import router from './router'

createApp(App).use(router).mount('#app')
