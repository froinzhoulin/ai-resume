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
    preserveSymlinks: true,
    alias: {
      '@': fileURLToPath(new URL('./src', import.meta.url)),
    },
  },
  server: {
    port: 5173,
    fs: { allow: ['..'] },
    proxy: {
      '/api': process.env.VITE_API_TARGET || 'http://127.0.0.1:8765',
      '/ws': {
        target: (process.env.VITE_API_TARGET || 'http://127.0.0.1:8765').replace(/^http/, 'ws'),
        ws: true,
      },
      '/files': process.env.VITE_API_TARGET || 'http://127.0.0.1:8765',
      '/backups': process.env.VITE_API_TARGET || 'http://127.0.0.1:8765',
    },
  },
  build: {
    outDir: 'dist',
    emptyOutDir: true,
    chunkSizeWarningLimit: 600,
    rollupOptions: {
      output: {
        manualChunks(id) {
          if (id.includes('node_modules/dayjs/')) {
            return 'dayjs-vendor'
          }
          if (
            id.includes('node_modules/@element-plus/icons-vue/') ||
            id.includes('node_modules/element-plus/es/hooks/') ||
            id.includes('node_modules/element-plus/es/utils/') ||
            id.includes('node_modules/element-plus/es/tokens/') ||
            id.includes('node_modules/@floating-ui/') ||
            id.includes('node_modules/lodash-es/') ||
            id.includes('node_modules/async-validator/') ||
            id.includes('node_modules/@ctrl/tinycolor/')
          ) {
            return 'ep-core'
          }
        },
      },
    },
  },
})
