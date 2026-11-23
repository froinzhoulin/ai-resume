<script setup>
// 侧边导航：伸缩 + 点击展开式。
// 设计：分组用 el-sub-menu 手风琴（点标题展开子项，同时只开一个），
// 整体可折叠成图标条（顶部汉堡按钮或快捷键 [）；当前路由所在分组自动展开。
// 用 el-sub-menu 而非 el-menu-item-group：前者在 collapse 模式下由 Element Plus
// 原生支持浮层菜单，后者不会自动隐藏标题（曾把 64px 侧栏撑破）。
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'

import {
  Aim,
  ChatDotRound,
  DataAnalysis,
  Document,
  DocumentCopy,
  Files,
  Fold,
  Expand,
  FolderOpened,
  HomeFilled,
  MagicStick,
  Setting,
  Suitcase,
  Upload,
} from '@element-plus/icons-vue'

const route = useRoute()

const GROUPS = [
  {
    key: 'overview',
    label: '总览',
    icon: HomeFilled,
    items: [{ to: '/', label: '工作台总览', icon: HomeFilled }],
  },
  {
    key: 'resume',
    label: '简历生成',
    icon: Document,
    items: [
      { to: '/resumes', label: '我的简历', icon: Files },
      { to: '/templates', label: '简历模板', icon: DocumentCopy },
      { to: '/resumes/new', label: '新建简历', icon: Document },
      { to: '/import', label: '导入 PDF', icon: Upload },
    ],
  },
  {
    key: 'optimize',
    label: '优化分析',
    icon: Aim,
    items: [
      { to: '/analyze', label: '要点诊断', icon: DataAnalysis },
      { to: '/ai-analyze', label: 'AI 简历分析', icon: MagicStick },
      { to: '/agent', label: 'AI 智能体分析', icon: ChatDotRound },
    ],
  },
  {
    key: 'manage',
    label: '简历管理',
    icon: FolderOpened,
    items: [
      { to: '/board', label: '投递看板', icon: Suitcase },
      { to: '/search', label: '全文检索', icon: DataAnalysis },
    ],
  },
  {
    key: 'match',
    label: '岗位匹配',
    icon: Suitcase,
    items: [{ to: '/jobs', label: '岗位库', icon: Suitcase }],
  },
  {
    key: 'system',
    label: '系统',
    icon: Setting,
    items: [{ to: '/settings', label: '设置', icon: Setting }],
  },
]

const collapsed = ref(false)
const narrow = ref(false)
const navCollapsed = computed(() => collapsed.value || narrow.value)

const activeMenu = computed(() => route.path)

// 当前路由所在分组（用于自动展开该分组）
const activeGroupKey = computed(() => {
  const hit = GROUPS.find((g) => g.items.some((i) => i.to === route.path))
  if (hit) return hit.key
  if (route.path.startsWith('/resumes')) return 'resume'
  if (route.path.startsWith('/applications')) return 'manage'
  return 'overview'
})

// 手风琴：同一时间只展开一个分组（unique-opened）。
// el-menu 没有受控 openeds 的 v-model，用 default-openeds 初始展开当前分组；
// 路由切换后由 Element Plus 自动把 active 项所在分组展开。
const defaultOpeneds = computed(() => [activeGroupKey.value])

function toggleCollapse() {
  collapsed.value = !collapsed.value
  localStorage.setItem('spa-nav-collapsed', collapsed.value ? '1' : '')
}

function onKey(e) {
  if (e.key !== '[') return
  // 在输入框/文本域里打方括号不应折叠侧栏（否则写 JD 时侧栏乱跳）
  const t = e.target
  if (t && (t.tagName === 'INPUT' || t.tagName === 'TEXTAREA' || t.isContentEditable)) return
  toggleCollapse()
}

// 折叠状态：?nav=collapsed|expanded 优先（便于分享/调试），否则读 localStorage。
// 用 watch + immediate 而不是只在 onMounted 读：初始导航完成前 route.query 是空对象。
function applyNavQuery() {
  const forced = String(route.query.nav || '')
  if (forced === 'collapsed') collapsed.value = true
  else if (forced === 'expanded') collapsed.value = false
  return forced !== ''
}

watch(
  () => route.query.nav,
  () => {
    if (applyNavQuery()) return
    collapsed.value = localStorage.getItem('spa-nav-collapsed') === '1'
  },
  { immediate: true },
)

function syncNarrow() {
  narrow.value = window.matchMedia('(max-width: 760px)').matches
}

onMounted(() => {
  syncNarrow()
  window.addEventListener('keydown', onKey)
  window.addEventListener('resize', syncNarrow)
})
onUnmounted(() => {
  window.removeEventListener('keydown', onKey)
  window.removeEventListener('resize', syncNarrow)
})
</script>

<template>
  <aside class="side" :class="{ 'is-collapsed': navCollapsed }">
    <!-- 品牌区 + 汉堡按钮 -->
    <div class="side-brand">
      <div class="side-logo" aria-hidden="true">
        <el-icon :size="19"><DataAnalysis /></el-icon>
      </div>
      <div v-show="!navCollapsed" class="side-brand-text">
        <div class="side-title">AI 求职工作台</div>
        <div class="side-sub">本地优先 · AI 可选</div>
      </div>
      <button
        class="side-hamburger"
        type="button"
        :title="narrow ? '窄屏使用图标导航' : collapsed ? '展开导航 [ ]' : '收起导航 [ ]'"
        :disabled="narrow"
        @click="toggleCollapse"
      >
        <el-icon :size="15">
          <component :is="navCollapsed ? Expand : Fold" />
        </el-icon>
      </button>
    </div>

    <!-- 导航菜单（手风琴） -->
    <el-scrollbar class="side-scroll">
      <el-menu
        :default-active="activeMenu"
        :default-openeds="defaultOpeneds"
        :collapse="navCollapsed"
        :collapse-transition="false"
        :unique-opened="true"
        class="side-menu"
        router
      >
        <el-sub-menu v-for="g in GROUPS" :key="g.key" :index="g.key">
          <template #title>
            <el-icon><component :is="g.icon" /></el-icon>
            <span>{{ g.label }}</span>
          </template>
          <el-menu-item v-for="item in g.items" :key="item.to" :index="item.to">
            <el-icon><component :is="item.icon" /></el-icon>
            <template #title>{{ item.label }}</template>
          </el-menu-item>
        </el-sub-menu>
      </el-menu>
    </el-scrollbar>

    <!-- 底部提示 -->
    <div class="side-foot">
      <span v-show="!navCollapsed" class="side-hint">按 <kbd>[</kbd> 可折叠</span>
    </div>
  </aside>
</template>

<style scoped>
.side {
  width: 232px;
  flex: 0 0 auto;
  display: flex;
  flex-direction: column;
  background: linear-gradient(180deg, #1e4a72 0%, #16334f 100%);
  color: #d7e3ee;
  position: sticky;
  top: 0;
  height: 100vh;
  overflow: hidden;
  transition: width 0.22s ease;
}

.side.is-collapsed {
  width: 64px;
}

/* 品牌区 */
.side-brand {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 14px 12px;
  border-bottom: 1px solid rgba(255, 255, 255, 0.08);
  min-height: 58px;
}

.side-logo {
  width: 32px;
  height: 32px;
  flex: 0 0 32px;
  border-radius: 9px;
  display: grid;
  place-items: center;
  background: rgba(255, 255, 255, 0.14);
  color: #fff;
}

.side-brand-text {
  min-width: 0;
  flex: 1;
}

.side-title {
  font-size: 14px;
  font-weight: 650;
  color: #fff;
  white-space: nowrap;
}

.side-sub {
  font-size: 11px;
  color: #8fabca;
  white-space: nowrap;
  margin-top: 1px;
}

/* 汉堡按钮：点击伸缩 */
.side-hamburger {
  flex: 0 0 auto;
  width: 26px;
  height: 26px;
  border-radius: 7px;
  border: none;
  background: rgba(255, 255, 255, 0.1);
  color: #d7e3ee;
  display: grid;
  place-items: center;
  cursor: pointer;
  transition: background 0.18s;
}

.side-hamburger:hover {
  background: rgba(255, 255, 255, 0.22);
  color: #fff;
}

.side.is-collapsed .side-hamburger {
  margin-left: auto;
}

/* 菜单 */
.side-scroll {
  flex: 1;
  min-height: 0;
}

.side-menu {
  border-right: none;
  background: transparent;
  --el-menu-text-color: #d7e3ee;
  --el-menu-hover-bg-color: rgba(255, 255, 255, 0.08);
  --el-menu-active-color: #ffffff;
  --el-menu-item-height: 38px;
  --el-menu-sub-item-height: 36px;
}

.side-menu :deep(.el-sub-menu__title),
.side-menu :deep(.el-menu-item) {
  font-size: 13px;
  margin: 1px 8px;
  border-radius: 8px;
}

/* 分组标题：左侧图标 + 文字 + 右侧箭头 */
.side-menu :deep(.el-sub-menu__title) {
  color: #d7e3ee;
  font-weight: 550;
}

.side-menu :deep(.el-sub-menu__icon-arrow) {
  color: #8fabca;
  font-size: 12px;
}

.side-menu :deep(.el-sub-menu.is-opened > .el-sub-menu__title) {
  color: #fff;
  background: rgba(255, 255, 255, 0.07);
}

.side-menu :deep(.el-menu-item.is-active) {
  background: rgba(255, 255, 255, 0.16);
  font-weight: 600;
  box-shadow: inset 2px 0 0 #7cc0ff;
  color: #fff;
}

.side-menu :deep(.el-icon) {
  font-size: 16px;
}

/* 子菜单缩进层次 */
.side-menu :deep(.el-sub-menu .el-menu-item) {
  font-size: 12.5px;
  color: #b9cde0;
}

.side-menu :deep(.el-sub-menu .el-menu-item.is-active) {
  color: #fff;
}

/* 底部 */
.side-foot {
  padding: 10px 14px;
  border-top: 1px solid rgba(255, 255, 255, 0.08);
  min-height: 42px;
  display: flex;
  align-items: center;
}

.side-hint {
  font-size: 11px;
  color: #8fabca;
}

.side-hint kbd {
  background: rgba(0, 0, 0, 0.24);
  border-radius: 4px;
  padding: 0 5px;
  font-family: var(--font-mono, Consolas, monospace);
  font-size: 10.5px;
  color: #a9c3dc;
}

.side.is-collapsed .side-foot {
  justify-content: center;
  padding: 10px 0;
  min-height: 34px;
}

/* 折叠态品牌区：64px 放不下 32px logo + 26px 按钮 + 内边距，
 * 紧凑排列，避免互相挤压/裁切 */
.side.is-collapsed .side-brand {
  padding: 14px 2px;
  gap: 3px;
  justify-content: center;
}

.side.is-collapsed .side-logo {
  width: 26px;
  height: 26px;
  flex: 0 0 26px;
  border-radius: 7px;
}

.side.is-collapsed .side-hamburger {
  width: 22px;
  height: 22px;
  border-radius: 6px;
  margin-left: 0;
}
</style>
