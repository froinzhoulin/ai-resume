<script setup>
// 现代侧边导航栏（Element Plus Aside + Menu + Scrollbar + Drawer + 统一图标规范）：
// - 深蓝渐变质感、顶部快捷「新建简历」主按钮、常用业务分组默认展开
// - 桌面端支持 [ 快捷键折叠为图标条 + 深色浮层菜单；移动端自动切为滑出抽屉
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import {
  Aim,
  Briefcase,
  ChatDotRound,
  DArrowLeft,
  DArrowRight,
  DataAnalysis,
  Document,
  DocumentCopy,
  Files,
  FolderOpened,
  HomeFilled,
  MagicStick,
  Microphone,
  Plus,
  Search,
  Setting,
  Suitcase,
  Upload,
} from '@element-plus/icons-vue'

const props = defineProps({
  mobileOpen: { type: Boolean, default: false },
})
const emit = defineEmits(['update:mobileOpen'])

const route = useRoute()
const router = useRouter()

const MAIN_ENTRIES = [
  { type: 'item', to: '/', label: '工作台总览', icon: HomeFilled },
  {
    type: 'group',
    key: 'resume',
    label: '简历工坊',
    icon: Document,
    items: [
      { to: '/resumes', label: '我的简历', icon: Files },
      { to: '/templates', label: '简历模板', icon: DocumentCopy },
      { to: '/import', label: '导入简历', icon: Upload },
    ],
  },
  {
    type: 'group',
    key: 'optimize',
    label: 'AI 优化',
    icon: Aim,
    items: [
      { to: '/analyze', label: '要点诊断', icon: DataAnalysis },
      { to: '/ai-analyze', label: 'AI 简历分析', icon: MagicStick },
      { to: '/agent', label: 'AI 智能体对话', icon: ChatDotRound, badge: 'AI' },
      { to: '/interview', label: 'AI 模拟面试', icon: Microphone },
    ],
  },
  {
    type: 'group',
    key: 'manage',
    label: '求职管理',
    icon: FolderOpened,
    items: [
      { to: '/board', label: '投递看板', icon: Suitcase },
      { to: '/jobs', label: '岗位库', icon: Briefcase },
      { to: '/search', label: '全文检索', icon: Search },
    ],
  },
]

const DEFAULT_OPEN_GROUPS = ['resume', 'optimize', 'manage']

const collapsed = ref(false)
const isMobile = ref(false)
const userToggledCollapse = ref(false)
const desktopMenuRef = ref(null)

const activeMenu = computed(() => {
  const p = route.path
  if (p.startsWith('/resumes/') && p !== '/resumes/new') return '/resumes'
  if (p === '/resumes/new') return '/resumes'
  if (p.startsWith('/applications/')) return '/board'
  return p
})

function isGroupActive(entry) {
  if (!entry || !Array.isArray(entry.items)) return false
  return entry.items.some((it) => it.to === activeMenu.value)
}

function safeStorageGet(k) {
  try {
    return localStorage.getItem(k)
  } catch {
    return null
  }
}

function safeStorageSet(k, v) {
  try {
    localStorage.setItem(k, v)
  } catch {
    /* ignore */
  }
}

function toggleCollapse() {
  if (isMobile.value) return
  userToggledCollapse.value = true
  collapsed.value = !collapsed.value
  safeStorageSet('spa-nav-collapsed', collapsed.value ? '1' : '')
  if (!collapsed.value) {
    nextTick(() => {
      const m = desktopMenuRef.value
      if (m && typeof m.open === 'function') {
        for (const k of DEFAULT_OPEN_GROUPS) m.open(k)
      }
    })
  }
}

function goNewResume() {
  if (props.mobileOpen) emit('update:mobileOpen', false)
  router.push('/resumes/new')
}

function goSettings() {
  if (props.mobileOpen) emit('update:mobileOpen', false)
  router.push('/settings')
}

function onKey(e) {
  if (e.key !== '[' || e.ctrlKey || e.metaKey || e.altKey || isMobile.value) return
  const t = e.target
  if (t && (t.tagName === 'INPUT' || t.tagName === 'TEXTAREA' || t.tagName === 'SELECT' || t.isContentEditable)) {
    return
  }
  toggleCollapse()
}

function syncViewport() {
  const w = window.innerWidth
  isMobile.value = window.matchMedia('(max-width: 768px)').matches
  if (!isMobile.value && props.mobileOpen) emit('update:mobileOpen', false)
  // 中等窄窗口（769px–1040px）自动收起为图标栏，避免 240px 侧栏挤压主内容区
  const forced = String(route.query.nav || '')
  if (!isMobile.value && !forced && !userToggledCollapse.value) {
    if (w <= 1040) {
      collapsed.value = true
    } else {
      collapsed.value = safeStorageGet('spa-nav-collapsed') === '1'
    }
  }
}

watch(
  () => route.query.nav,
  () => {
    const forced = String(route.query.nav || '')
    if (forced === 'collapsed') collapsed.value = true
    else if (forced === 'expanded') collapsed.value = false
    else collapsed.value = safeStorageGet('spa-nav-collapsed') === '1'
  },
  { immediate: true },
)

watch(
  () => route.path,
  () => {
    if (props.mobileOpen) emit('update:mobileOpen', false)
  },
)

onMounted(() => {
  syncViewport()
  window.addEventListener('keydown', onKey)
  window.addEventListener('resize', syncViewport)
})

onUnmounted(() => {
  window.removeEventListener('keydown', onKey)
  window.removeEventListener('resize', syncViewport)
})
</script>

<template>
  <!-- 桌面端现代深蓝侧边栏 -->
  <el-aside
    v-if="!isMobile"
    :width="collapsed ? '68px' : '240px'"
    class="side"
    :class="{ 'is-collapsed': collapsed }"
  >
    <!-- 品牌区 -->
    <div class="side-brand">
      <el-button text class="brand-home" title="返回工作台总览" @click="router.push('/')">
        <span class="side-logo" aria-hidden="true">
          <el-icon :size="18"><MagicStick /></el-icon>
        </span>
        <span v-show="!collapsed" class="side-brand-text">
          <span class="side-title">AI 求职工作台</span>
          <span class="side-sub">Career Copilot</span>
        </span>
      </el-button>
    </div>

    <!-- 主行动快捷按钮 -->
    <div class="side-cta-wrap">
      <el-tooltip :disabled="!collapsed" content="新建简历" placement="right" :offset="14">
        <el-button
          v-if="collapsed"
          type="primary"
          :icon="Plus"
          class="side-cta"
          :class="{ 'is-active': route.path === '/resumes/new' }"
          aria-label="新建简历"
          @click="goNewResume"
        />
        <el-button
          v-else
          type="primary"
          :icon="Plus"
          class="side-cta"
          :class="{ 'is-active': route.path === '/resumes/new' }"
          @click="goNewResume"
        >
          新建简历
        </el-button>
      </el-tooltip>
    </div>

    <!-- 主菜单区 -->
    <el-scrollbar class="side-scroll">
      <el-menu
        ref="desktopMenuRef"
        :default-active="activeMenu"
        :default-openeds="DEFAULT_OPEN_GROUPS"
        :collapse="collapsed"
        :collapse-transition="false"
        :popper-offset="16"
        class="side-menu"
        router
      >
        <template v-for="entry in MAIN_ENTRIES" :key="entry.to || entry.key">
          <el-menu-item v-if="entry.type === 'item'" :index="entry.to">
            <el-icon><component :is="entry.icon" /></el-icon>
            <template #title>{{ entry.label }}</template>
          </el-menu-item>

          <el-sub-menu
            v-else
            :index="entry.key"
            :popper-offset="16"
            popper-class="side-menu-popup"
            :class="{ 'is-group-active': isGroupActive(entry) }"
          >
            <template #title>
              <el-icon><component :is="entry.icon" /></el-icon>
              <span>{{ entry.label }}</span>
            </template>
            <el-menu-item v-for="item in entry.items" :key="item.to" :index="item.to">
              <el-icon><component :is="item.icon" /></el-icon>
              <template #title>
                <span class="menu-item-label">{{ item.label }}</span>
                <el-tag
                  v-if="item.badge"
                  size="small"
                  effect="dark"
                  round
                  class="menu-badge"
                >
                  {{ item.badge }}
                </el-tag>
              </template>
            </el-menu-item>
          </el-sub-menu>
        </template>
      </el-menu>
    </el-scrollbar>

    <!-- 底部功能区：系统设置 + 折叠开关 -->
    <div class="side-foot">
      <el-tooltip :disabled="!collapsed" content="系统设置" placement="right" :offset="14">
        <el-button
          v-if="collapsed"
          text
          :icon="Setting"
          class="foot-nav-btn"
          :class="{ 'is-active': route.path === '/settings' }"
          aria-label="系统设置"
          @click="goSettings"
        />
        <el-button
          v-else
          text
          :icon="Setting"
          class="foot-nav-btn"
          :class="{ 'is-active': route.path === '/settings' }"
          @click="goSettings"
        >
          系统设置
        </el-button>
      </el-tooltip>

      <div class="foot-bottom">
        <span v-show="!collapsed" class="side-hint">按 <kbd>[</kbd> 折叠</span>
        <el-button
          text
          class="side-hamburger"
          :icon="collapsed ? DArrowRight : DArrowLeft"
          :aria-label="collapsed ? '展开侧边导航' : '收起侧边导航'"
          :aria-expanded="!collapsed"
          :title="collapsed ? '展开导航 ( [ )' : '收起导航 ( [ )'"
          @click="toggleCollapse"
        />
      </div>
    </div>
  </el-aside>

  <!-- 移动端滑出抽屉导航 -->
  <el-drawer
    v-else
    :model-value="mobileOpen"
    direction="ltr"
    size="264px"
    append-to-body
    :with-header="false"
    class="mobile-nav-drawer"
    @update:model-value="emit('update:mobileOpen', $event)"
  >
    <div class="side side-mobile">
      <div class="side-brand">
        <el-button text class="brand-home" @click="router.push('/')">
          <span class="side-logo" aria-hidden="true">
            <el-icon :size="18"><MagicStick /></el-icon>
          </span>
          <span class="side-brand-text">
            <span class="side-title">AI 求职工作台</span>
            <span class="side-sub">Career Copilot</span>
          </span>
        </el-button>
      </div>

      <div class="side-cta-wrap">
        <el-button type="primary" :icon="Plus" class="side-cta" @click="goNewResume">
          新建简历
        </el-button>
      </div>

      <el-scrollbar class="side-scroll">
        <el-menu
          :default-active="activeMenu"
          :default-openeds="DEFAULT_OPEN_GROUPS"
          class="side-menu"
          router
        >
          <template v-for="entry in MAIN_ENTRIES" :key="entry.to || entry.key">
            <el-menu-item v-if="entry.type === 'item'" :index="entry.to">
              <el-icon><component :is="entry.icon" /></el-icon>
              <template #title>{{ entry.label }}</template>
            </el-menu-item>

            <el-sub-menu v-else :index="entry.key" popper-class="side-menu-popup">
              <template #title>
                <el-icon><component :is="entry.icon" /></el-icon>
                <span>{{ entry.label }}</span>
              </template>
              <el-menu-item v-for="item in entry.items" :key="item.to" :index="item.to">
                <el-icon><component :is="item.icon" /></el-icon>
                <template #title>
                  <span class="menu-item-label">{{ item.label }}</span>
                  <el-tag
                    v-if="item.badge"
                    size="small"
                    effect="dark"
                    round
                    class="menu-badge"
                  >
                    {{ item.badge }}
                  </el-tag>
                </template>
              </el-menu-item>
            </el-sub-menu>
          </template>
        </el-menu>
      </el-scrollbar>

      <div class="side-foot">
        <el-button
          text
          :icon="Setting"
          class="foot-nav-btn"
          :class="{ 'is-active': route.path === '/settings' }"
          @click="goSettings"
        >
          系统设置
        </el-button>
      </div>
    </div>
  </el-drawer>
</template>

<style scoped>
.side {
  width: var(--sidebar-w, 240px);
  flex: 0 0 auto;
  display: flex;
  flex-direction: column;
  background: linear-gradient(180deg, #1e4a72 0%, #15324e 46%, #0f2338 100%);
  color: #dbe7f3;
  position: sticky;
  top: 0;
  height: 100vh;
  overflow: hidden;
  transition: width 0.2s cubic-bezier(0.22, 1, 0.36, 1);
  border-right: 1px solid rgba(255, 255, 255, 0.08);
  box-shadow: 4px 0 20px rgba(15, 23, 42, 0.1);
}

.side.is-collapsed {
  width: 68px;
}

.side-mobile {
  width: 100%;
  position: static;
  height: 100%;
  box-shadow: none;
  border-right: none;
}

/* 品牌区 */
.side-brand {
  padding: 14px 14px 10px;
}

.brand-home {
  width: 100%;
  height: auto;
  justify-content: flex-start;
  padding: 4px !important;
  border-radius: 11px;
  color: inherit !important;
  text-align: left;
}

.brand-home :deep(> span) {
  display: flex;
  align-items: center;
  gap: 10px;
  width: 100%;
}

.brand-home:hover {
  background: rgba(255, 255, 255, 0.06) !important;
}

.side-logo {
  width: 34px;
  height: 34px;
  flex: 0 0 34px;
  border-radius: 10px;
  display: grid;
  place-items: center;
  background: linear-gradient(135deg, #38bdf8 0%, #2563eb 100%);
  box-shadow: 0 4px 12px rgba(37, 99, 235, 0.36), inset 0 1px 0 rgba(255, 255, 255, 0.35);
  color: #ffffff;
}

.side-brand-text {
  min-width: 0;
  flex: 1;
  display: flex;
  flex-direction: column;
}

.side-title {
  font-size: 14.5px;
  font-weight: 700;
  color: #ffffff;
  white-space: nowrap;
  letter-spacing: 0.01em;
  line-height: 1.3;
}

.side-sub {
  font-size: 10.5px;
  font-weight: 500;
  letter-spacing: 0.06em;
  text-transform: uppercase;
  color: #8eb4d8;
  white-space: nowrap;
  margin-top: 1px;
  line-height: 1.2;
}

/* 顶部快捷新建按钮 */
.side-cta-wrap {
  padding: 4px 14px 10px;
  border-bottom: 1px solid rgba(255, 255, 255, 0.08);
}

.side-cta {
  width: 100%;
  height: 36px;
  border-radius: 10px;
  border: 1px solid rgba(147, 197, 253, 0.28) !important;
  background: linear-gradient(135deg, rgba(56, 189, 248, 0.24) 0%, rgba(37, 99, 235, 0.32) 100%) !important;
  color: #ffffff !important;
  font-size: 13px;
  font-weight: 600;
}

.side-cta:hover,
.side-cta.is-active {
  background: linear-gradient(135deg, #38bdf8 0%, #2563eb 100%) !important;
  border-color: rgba(255, 255, 255, 0.35) !important;
  box-shadow: 0 4px 14px rgba(37, 99, 235, 0.35) !important;
}

/* 菜单区 */
.side-scroll {
  flex: 1;
  min-height: 0;
  padding: 8px 0;
}

.side-menu {
  border-right: none;
  background: transparent;
  --el-menu-text-color: #d6e4f2;
  --el-menu-hover-bg-color: rgba(255, 255, 255, 0.08);
  --el-menu-active-color: #ffffff;
  --el-menu-item-height: 38px;
  --el-menu-sub-item-height: 36px;
}

.side-menu :deep(.el-sub-menu__title),
.side-menu :deep(.el-menu-item) {
  position: relative;
  font-size: 13px;
  margin: 2px 10px;
  border-radius: 10px;
  transition: background 0.16s ease, color 0.16s ease;
}

.side-menu :deep(.el-sub-menu__title) {
  color: #9dc0e0;
  font-size: 12px;
  font-weight: 600;
  letter-spacing: 0.04em;
  height: 34px;
  line-height: 34px;
  margin-top: 8px;
}

.side-menu :deep(.el-sub-menu__title:hover) {
  color: #ffffff;
}

.side-menu :deep(.el-sub-menu__icon-arrow) {
  color: #7ea3c7;
  font-size: 11px;
}

.side-menu :deep(.el-menu-item.is-active) {
  background: linear-gradient(90deg, rgba(56, 189, 248, 0.22) 0%, rgba(59, 130, 246, 0.12) 100%);
  border: 1px solid rgba(147, 197, 253, 0.22);
  font-weight: 600;
  color: #ffffff;
}

.side-menu :deep(.el-menu-item.is-active)::before {
  content: '';
  position: absolute;
  left: 4px;
  top: 50%;
  transform: translateY(-50%);
  width: 3px;
  height: 16px;
  border-radius: 999px;
  background: #60a5fa;
  box-shadow: 0 0 8px rgba(96, 165, 250, 0.75);
}

.side-menu :deep(.el-icon) {
  font-size: 16px;
}

.side-menu :deep(.el-sub-menu .el-menu-item) {
  font-size: 13px;
  color: #c8daec;
  padding-left: 38px !important;
}

.side-menu :deep(.el-sub-menu .el-menu-item.is-active) {
  color: #ffffff;
}

.menu-item-label {
  flex: 1;
}

.menu-badge {
  margin-left: auto;
  height: 18px;
  padding: 0 6px;
  font-size: 10px;
  font-weight: 700;
  border: none;
  background: linear-gradient(135deg, #38bdf8 0%, #6366f1 100%);
}

/* 底部功能区 */
.side-foot {
  padding: 10px 10px 12px;
  border-top: 1px solid rgba(255, 255, 255, 0.08);
  display: flex;
  flex-direction: column;
  gap: 8px;
  background: rgba(8, 19, 32, 0.22);
}

.foot-nav-btn {
  width: 100%;
  height: 36px;
  justify-content: flex-start;
  padding: 0 12px !important;
  border-radius: 10px;
  border: 1px solid transparent;
  color: #c8daec !important;
  font-size: 13px;
  font-weight: 500;
}

.foot-nav-btn:hover {
  background: rgba(255, 255, 255, 0.09) !important;
  color: #ffffff !important;
}

.foot-nav-btn.is-active {
  background: linear-gradient(90deg, rgba(56, 189, 248, 0.22) 0%, rgba(59, 130, 246, 0.12) 100%) !important;
  border-color: rgba(147, 197, 253, 0.22);
  color: #ffffff !important;
  font-weight: 600;
}

.foot-bottom {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 2px 6px 0;
}

.side-hint {
  font-size: 11px;
  color: #7ea3c7;
}

.side-hint kbd {
  background: rgba(0, 0, 0, 0.28);
  border: 1px solid rgba(255, 255, 255, 0.14);
  border-radius: 4px;
  padding: 0 5px;
  font-family: var(--font-mono);
  font-size: 10.5px;
  color: #dbe7f3;
}

.side-hamburger {
  width: 28px;
  height: 28px;
  padding: 0 !important;
  border-radius: 8px;
  border: 1px solid rgba(255, 255, 255, 0.1);
  background: rgba(255, 255, 255, 0.08) !important;
  color: #dbe7f3 !important;
}

.side-hamburger:hover {
  background: rgba(255, 255, 255, 0.18) !important;
  color: #ffffff !important;
}

/* 折叠态细节：所有按钮与菜单图标严格统一在 44px 居中轨道上 */
.side.is-collapsed .side-brand {
  padding: 14px 12px 10px;
}

.side.is-collapsed .brand-home {
  width: 44px;
  height: 40px;
  margin: 0 auto;
  padding: 0 !important;
  justify-content: center;
}

.side.is-collapsed .brand-home :deep(> span) {
  justify-content: center;
  gap: 0;
}

.side.is-collapsed .side-cta-wrap {
  padding: 4px 12px 10px;
  display: flex;
  justify-content: center;
}

.side.is-collapsed .side-cta {
  width: 44px;
  height: 40px;
  padding: 0 !important;
  justify-content: center;
}

.side.is-collapsed .side-cta :deep(.el-icon) {
  margin: 0 !important;
  font-size: 16px;
}

.side.is-collapsed .side-foot {
  padding: 10px 12px 12px;
  align-items: center;
}

.side.is-collapsed .foot-nav-btn {
  width: 44px;
  height: 38px;
  justify-content: center;
  padding: 0 !important;
}

.side.is-collapsed .foot-nav-btn :deep(.el-icon) {
  margin: 0 !important;
  font-size: 16px;
}

.side.is-collapsed .foot-bottom {
  width: 100%;
  justify-content: center;
  padding: 2px 0 0;
}

.side.is-collapsed .side-hamburger {
  width: 36px;
  height: 32px;
}

.side.is-collapsed .side-menu :deep(.el-menu-item),
.side.is-collapsed .side-menu :deep(.el-sub-menu__title) {
  width: 44px;
  height: 40px;
  line-height: 40px;
  margin: 4px auto !important;
  padding: 0 !important;
  display: flex !important;
  align-items: center;
  justify-content: center;
}

.side.is-collapsed .side-menu :deep(.el-menu-tooltip__trigger) {
  padding: 0 !important;
  width: 100%;
  height: 100%;
  display: flex !important;
  align-items: center;
  justify-content: center;
}

.side.is-collapsed .side-menu :deep(.el-sub-menu.is-active > .el-sub-menu__title),
.side.is-collapsed .side-menu :deep(.el-sub-menu.is-group-active > .el-sub-menu__title) {
  background: linear-gradient(90deg, rgba(56, 189, 248, 0.24) 0%, rgba(59, 130, 246, 0.14) 100%);
  border: 1px solid rgba(147, 197, 253, 0.25);
  color: #ffffff;
}

.side.is-collapsed .side-menu :deep(.el-menu-item.is-active)::before,
.side.is-collapsed .side-menu :deep(.el-sub-menu.is-active > .el-sub-menu__title)::before,
.side.is-collapsed .side-menu :deep(.el-sub-menu.is-group-active > .el-sub-menu__title)::before {
  content: '';
  display: block;
  position: absolute;
  left: -8px;
  top: 50%;
  transform: translateY(-50%);
  width: 3px;
  height: 18px;
  border-radius: 999px;
  background: #60a5fa;
  box-shadow: 0 0 8px rgba(96, 165, 250, 0.85);
}
</style>

<style>
.mobile-nav-drawer.el-drawer {
  left: 0 !important;
  max-width: 85vw;
}
.mobile-nav-drawer .el-drawer__body {
  padding: 0 !important;
}
</style>
