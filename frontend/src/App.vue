<script setup>
// Raycast / Bento 玻璃拟态外壳：环境光晕 + 透明侧栏 + 内嵌圆角画布 + 玻璃顶栏 + 双轴主题切换。
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import zhCn from 'element-plus/es/locale/lang/zh-cn'
import {
  ArrowRight,
  CircleCheckFilled,
  Cpu,
  Expand,
  HomeFilled,
  Moon,
  Search,
  Sunny,
} from '@element-plus/icons-vue'

import { api } from './api'
import AuthLoginDialog from './components/AuthLoginDialog.vue'
import CommandPalette from './components/CommandPalette.vue'
import SideNav from './components/SideNav.vue'
import TaskDrawer from './components/TaskDrawer.vue'
import ToastHost from './components/ToastHost.vue'
import { ACCENT_OPTIONS, getAccent, getTheme, setAccent, setTheme } from './utils/theme'

const route = useRoute()
const router = useRouter()

const mobileNavOpen = ref(false)
const cmdOpen = ref(false)
const viewReloadKey = ref(0)
const llmConfigured = ref(null)
const llmModel = ref('')

const theme = ref(getTheme())
const accent = ref(getAccent())

const themeToggleLabel = computed(() =>
  theme.value === 'dark' ? '切换到浅色毛玻璃' : '切换到深色微光',
)

function toggleTheme() {
  theme.value = setTheme(theme.value === 'dark' ? 'light' : 'dark')
}

function chooseAccent(id) {
  accent.value = setAccent(id)
}

const GROUP_HOME = {
  总览: '/',
  简历工坊: '/resumes',
  'AI 优化': '/ai-analyze',
  求职管理: '/board',
  岗位匹配: '/jobs',
  系统: '/settings',
}

const crumbs = computed(() => {
  const group = route.meta && route.meta.group ? route.meta.group : ''
  const title = route.meta && route.meta.title ? route.meta.title : 'AI 求职工作台'
  if (!group || group === title) return [{ label: title, to: null }]
  return [
    { label: group, to: GROUP_HOME[group] || '/' },
    { label: title, to: null },
  ]
})

async function loadLlmBadge() {
  const res = await api('/api/llm/status')
  if (res.ok && res.data) {
    llmConfigured.value = !!res.data.configured
    llmModel.value = res.data.model || ''
  }
}

function onAuthenticated() {
  viewReloadKey.value += 1
  loadLlmBadge()
}

onMounted(loadLlmBadge)
</script>

<template>
  <el-config-provider :locale="zhCn">
    <div class="app-viewport">
      <div class="ambient-orb orb-1" aria-hidden="true" />
      <div class="ambient-orb orb-2" aria-hidden="true" />

      <el-container class="app-shell">
        <SideNav v-model:mobile-open="mobileNavOpen" />

        <el-container direction="vertical" class="main-area">
          <el-header height="52px" class="topbar">
            <div class="topbar-left">
              <el-button
                class="mobile-menu-btn"
                :icon="Expand"
                plain
                aria-label="打开导航菜单"
                @click="mobileNavOpen = true"
              />

              <el-breadcrumb :separator-icon="ArrowRight" aria-label="当前位置" class="app-breadcrumb">
                <el-breadcrumb-item :to="{ path: '/' }">
                  <span class="crumb-home">
                    <el-icon :size="14"><HomeFilled /></el-icon>
                  </span>
                </el-breadcrumb-item>
                <el-breadcrumb-item
                  v-for="(item, idx) in crumbs"
                  :key="idx"
                  :to="item.to ? { path: item.to } : undefined"
                >
                  {{ item.label }}
                </el-breadcrumb-item>
              </el-breadcrumb>
            </div>

            <div class="topbar-right">
              <el-button
                class="cmd-trigger"
                plain
                aria-label="打开快捷搜索与跳转"
                @click="cmdOpen = true"
              >
                <el-icon :size="14"><Search /></el-icon>
                <span class="cmd-placeholder">快速跳转或搜索简历…</span>
                <el-tag size="small" type="info" effect="plain" class="cmd-kbd-tag">Ctrl K</el-tag>
              </el-button>

              <el-divider direction="vertical" class="topbar-divider" />

              <div class="theme-cluster">
                <el-tooltip :content="themeToggleLabel" placement="bottom">
                  <button
                    type="button"
                    class="icon-toggle"
                    :aria-label="themeToggleLabel"
                    @click="toggleTheme"
                  >
                    <el-icon :size="15">
                      <component :is="theme === 'dark' ? Sunny : Moon" />
                    </el-icon>
                  </button>
                </el-tooltip>
                <div class="accent-switcher" role="group" aria-label="强调色主题">
                  <el-tooltip
                    v-for="a in ACCENT_OPTIONS"
                    :key="a.id"
                    :content="a.label"
                    placement="bottom"
                  >
                    <button
                      type="button"
                      class="accent-dot"
                      :class="{ 'is-active': accent === a.id }"
                      :style="{ '--dot-from': a.from, '--dot-to': a.to }"
                      :aria-label="`切换强调色：${a.label}`"
                      :aria-pressed="accent === a.id"
                      @click="chooseAccent(a.id)"
                    />
                  </el-tooltip>
                </div>
              </div>

              <el-divider direction="vertical" class="topbar-divider" />

              <el-tooltip
                :content="llmConfigured ? `AI 模型已连接：${llmModel || '已配置'}（点击进入设置）` : '未配置外部大模型，当前使用本地规则引擎（点击前往配置）'"
                placement="bottom"
              >
                <el-button
                  round
                  size="small"
                  :type="llmConfigured ? 'success' : 'info'"
                  plain
                  :icon="llmConfigured ? CircleCheckFilled : Cpu"
                  class="ai-status-btn"
                  :aria-label="llmConfigured ? 'AI 已接入' : '本地规则模式'"
                  @click="router.push('/settings')"
                >
                  <span class="ai-status-label">{{ llmConfigured ? 'AI 已接入' : '本地规则模式' }}</span>
                </el-button>
              </el-tooltip>

              <TaskDrawer />
            </div>
          </el-header>

          <el-main class="shell-content">
            <router-view :key="viewReloadKey" v-slot="{ Component }">
              <transition name="fade-slide" mode="out-in">
                <component :is="Component" />
              </transition>
            </router-view>
          </el-main>
        </el-container>

        <CommandPalette v-model="cmdOpen" />
        <AuthLoginDialog @authenticated="onAuthenticated" />
        <ToastHost />
      </el-container>
    </div>
  </el-config-provider>
</template>

<style scoped>
.app-viewport {
  position: relative;
  height: 100vh;
  overflow: hidden;
  background: var(--bg);
}

.ambient-orb {
  position: fixed;
  pointer-events: none;
  z-index: 0;
  filter: blur(var(--blur-orb));
  border-radius: 50%;
}

.orb-1 {
  width: 540px;
  height: 340px;
  top: -120px;
  left: 160px;
  background: radial-gradient(circle, var(--glow-1) 0%, transparent 70%);
}

.orb-2 {
  width: 460px;
  height: 320px;
  top: 20px;
  right: -80px;
  background: radial-gradient(circle, var(--glow-2) 0%, transparent 70%);
}

.app-shell {
  position: relative;
  z-index: 1;
  height: 100vh;
  overflow: hidden;
}

/* 内嵌圆角画布 */
.main-area {
  flex: 1;
  min-width: 0;
  min-height: 0;
  margin: 10px 10px 10px 0;
  background: var(--bg-canvas);
  border: 1px solid var(--border);
  border-radius: var(--radius-canvas);
  box-shadow: var(--inner-glow), 0 4px 24px rgba(0, 0, 0, 0.08);
  overflow: hidden;
}

.topbar {
  flex: none;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 0 20px;
  background: color-mix(in srgb, var(--bg-canvas) 82%, transparent);
  backdrop-filter: blur(var(--blur-panel)) saturate(150%);
  -webkit-backdrop-filter: blur(var(--blur-panel)) saturate(150%);
  border-bottom: 1px solid var(--border);
}

.topbar-left {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
}

.mobile-menu-btn {
  display: none;
  width: 34px;
  height: 34px;
  padding: 0;
}

.crumb-home {
  display: inline-flex;
  align-items: center;
  vertical-align: -2px;
}

.app-breadcrumb {
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.app-breadcrumb :deep(.el-breadcrumb__item) {
  float: none;
  display: inline-flex;
  align-items: center;
}

.topbar-right {
  display: flex;
  align-items: center;
  gap: 8px;
  flex: none;
}

.cmd-trigger {
  height: 34px;
  min-width: 236px;
  padding: 0 8px 0 12px;
  border-radius: var(--radius-nav);
  border-color: var(--border);
  background: var(--bg-panel);
  color: var(--fg-muted);
  font-size: 12.5px;
  font-weight: 400;
  box-shadow: var(--inner-glow);
}

.cmd-trigger :deep(> span) {
  width: 100%;
  display: inline-flex;
  align-items: center;
  gap: 8px;
}

.cmd-trigger:hover,
.cmd-trigger:focus {
  border-color: color-mix(in srgb, var(--accent) 35%, var(--border));
  background: var(--bg-panel-solid);
  color: var(--fg-secondary);
}

.cmd-placeholder {
  flex: 1;
  text-align: left;
  white-space: nowrap;
}

.cmd-kbd-tag {
  font-family: var(--font-mono);
  font-size: 10.5px;
  height: 20px;
  padding: 0 6px;
  border-color: var(--border);
  background: var(--bg-subtle);
  color: var(--fg-muted);
}

.topbar-divider {
  height: 18px;
  margin: 0 2px;
  border-color: var(--border);
}

/* 外观 / 强调色切换 */
.theme-cluster {
  display: flex;
  align-items: center;
  gap: 8px;
}

.icon-toggle {
  width: 30px;
  height: 30px;
  display: inline-grid;
  place-items: center;
  border-radius: var(--radius-control);
  border: 1px solid var(--border);
  background: var(--bg-panel);
  color: var(--fg-secondary);
  cursor: pointer;
  box-shadow: var(--inner-glow);
  transition: border-color var(--dur-fast) ease, color var(--dur-fast) ease, transform var(--dur-fast) ease;
}

.icon-toggle:hover {
  border-color: color-mix(in srgb, var(--accent) 40%, var(--border));
  color: var(--accent-fg);
  transform: translateY(-0.5px);
}

.accent-switcher {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 4px 6px;
  border-radius: 999px;
  background: var(--bg-subtle);
  border: 1px solid var(--border);
}

.accent-dot {
  width: 14px;
  height: 14px;
  padding: 0;
  border-radius: 50%;
  border: 1.5px solid transparent;
  background: linear-gradient(135deg, var(--dot-from), var(--dot-to));
  cursor: pointer;
  box-shadow: 0 1px 3px rgba(0, 0, 0, 0.18);
  transition: transform var(--dur-fast) ease, box-shadow var(--dur-fast) ease;
}

.accent-dot:hover {
  transform: scale(1.12);
}

.accent-dot.is-active {
  border-color: var(--bg-canvas);
  box-shadow: 0 0 0 2px color-mix(in srgb, var(--accent) 55%, transparent);
}

.ai-status-btn {
  height: 30px;
  font-size: 12px;
}

.shell-content {
  flex: 1;
  min-height: 0;
  min-width: 0;
  overflow-y: auto;
  overflow-x: hidden;
  padding: 20px 24px 44px;
}

/* 路由切换过渡 */
.fade-slide-enter-active,
.fade-slide-leave-active {
  transition: opacity 0.16s ease, transform 0.16s ease;
}

.fade-slide-enter-from {
  opacity: 0;
  transform: translateY(5px);
}

.fade-slide-leave-to {
  opacity: 0;
  transform: translateY(-4px);
}

@media (max-width: 1120px) {
  .cmd-trigger {
    min-width: auto;
    padding: 0 10px;
  }

  .cmd-placeholder,
  .cmd-kbd-tag {
    display: none;
  }
}

@media (max-width: 768px) {
  .mobile-menu-btn {
    display: inline-flex;
  }

  .main-area {
    margin: 0;
    border-radius: 0;
    border: none;
    box-shadow: none;
  }

  .topbar {
    padding: 0 12px;
  }

  .topbar-divider,
  .ai-status-label {
    display: none;
  }

  .app-breadcrumb :deep(.el-breadcrumb__item:nth-child(2):not(:last-child)) {
    display: none;
  }

  .ai-status-btn {
    padding: 0 9px;
  }

  .shell-content {
    padding: 14px 12px 36px;
  }
}

@media (max-width: 560px) {
  .accent-switcher {
    display: none;
  }
}
</style>
