import { fileURLToPath, URL } from 'node:url'
import vue from '@vitejs/plugin-vue'
import { defineConfig } from 'vite'

// 挂载路径约定：构建产物由 FastAPI 托管在 /app 下（见 app/routers/pages.py）。
// 开发模式：npm run dev 后访问 http://127.0.0.1:5173/app/，/api 与 /ws 代理到本地服务。
export default defineConfig({
  plugins: [vue()],
  base: '/app/',
  resolve: {
    alias: {
      '@': fileURLToPath(new URL('./src', import.meta.url)),
      // 复用服务端渲染版的全部设计令牌与组件样式，保证两版 UI 视觉一致
      '@css': fileURLToPath(new URL('../app/static/app.css', import.meta.url)),
    },
  },
  server: {
    port: 5173,
    fs: { allow: ['..'] },
    proxy: {
      '/api': 'http://127.0.0.1:8766',
      '/ws': { target: 'ws://127.0.0.1:8766', ws: true },
      '/static': 'http://127.0.0.1:8766',
    },
  },
  build: {
    outDir: 'dist',
    emptyOutDir: true,
  },
})
