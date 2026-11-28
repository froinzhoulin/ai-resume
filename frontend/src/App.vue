<script setup>
// 现代应用外壳：Element Plus ConfigProvider + Container 布局 + Breadcrumb 面包屑 + Ctrl+K 命令栏 + LLM 状态与任务中心。
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import zhCn from 'element-plus/es/locale/lang/zh-cn'
import {
  ArrowRight,
  CircleCheckFilled,
  Cpu,
  Expand,
  HomeFilled,
  Search,
} from '@element-plus/icons-vue'

import { api } from './api'
import AuthLoginDialog from './components/AuthLoginDialog.vue'
import CommandPalette from './components/CommandPalette.vue'
import SideNav from './components/SideNav.vue'
import TaskDrawer from './components/TaskDrawer.vue'
import ToastHost from './components/ToastHost.vue'

const route = useRoute()
const router = useRouter()

const mobileNavOpen = ref(false)
const cmdOpen = ref(false)
const viewReloadKey = ref(0)
const llmConfigured = ref(null)
const llmModel = ref('')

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
    <el-container class="shell">
      <SideNav v-model:mobile-open="mobileNavOpen" />

      <el-container direction="vertical" class="shell-main">
        <el-header height="56px" class="topbar">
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
  </el-config-provider>
</template>

<style scoped>
.shell {
  min-height: 100vh;
  background: var(--c-bg);
}

.shell-main {
  flex: 1;
  min-width: 0;
}

.topbar {
  position: sticky;
  top: 0;
  z-index: 30;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 0 24px;
  background: rgba(255, 255, 255, 0.86);
  backdrop-filter: blur(14px);
  border-bottom: 1px solid var(--c-line-soft);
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
  padding: 0 10px 0 12px;
  border-radius: 10px;
  border-color: var(--c-line);
  background: var(--c-surface-2);
  color: var(--c-ink-faint);
  font-size: 12.5px;
  font-weight: 400;
}

.cmd-trigger :deep(> span) {
  width: 100%;
  display: inline-flex;
  align-items: center;
  gap: 8px;
}

.cmd-trigger:hover {
  border-color: var(--c-brand-line);
  background: var(--c-surface);
  color: var(--c-ink-2);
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
  border-color: var(--c-line);
  background: var(--c-surface);
}

.topbar-divider {
  height: 18px;
  margin: 0 2px;
}

.ai-status-btn {
  height: 32px;
  font-size: 12px;
}

.shell-content {
  padding: 22px 26px 52px;
  min-width: 0;
  overflow-x: hidden;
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

  .topbar {
    padding: 0 14px;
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
    padding: 16px 14px 40px;
  }
}
</style>
