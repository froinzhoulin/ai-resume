import { fileURLToPath, URL } from 'node:url'

import vue from '@vitejs/plugin-vue'
import AutoImport from 'unplugin-auto-import/vite'
import Components from 'unplugin-vue-components/vite'
import { ElementPlusResolver } from 'unplugin-vue-components/resolvers'
import { defineConfig } from 'vite'

// 挂载路径约定：构建产物由 FastAPI 托管在 /app 下（见 app/routers/pages.py）。
// 开发模式：npm run dev 后访问 http://127.0.0.1:5173/app/，/api 与 /ws 代理到本地服务。
export default defineConfig({
  plugins: [
    vue(),
    // Element Plus 按需自动引入：模板里的 <el-button> 与脚本里的 ElMessage 自动可用，
    // 只打包用到的组件与其样式，避免全量引入（CSS 从 380KB 降到几十 KB）。
    AutoImport({
      resolvers: [ElementPlusResolver({ importStyle: 'css' })],
      dts: false,
    }),
    Components({
      resolvers: [ElementPlusResolver({ importStyle: 'css' })],
      dts: false,
    }),
  ],
  base: '/app/',
  resolve: {
    alias: {
      '@': fileURLToPath(new URL('./src', import.meta.url)),
      // 复用服务端渲染版的全部设计令牌与组件样式，保证两版 UI 视觉一致
      '@css': fileURLToPath(new URL('../app/static', import.meta.url)),
    },
  },
  server: {
    port: 5173,
    fs: { allow: ['..'] },
    proxy: {
      '/api': 'http://127.0.0.1:8767',
      '/ws': { target: 'ws://127.0.0.1:8767', ws: true },
      '/static': 'http://127.0.0.1:8767',
    },
  },
  build: {
    outDir: 'dist',
    emptyOutDir: true,
    chunkSizeWarningLimit: 900,
  },
})
