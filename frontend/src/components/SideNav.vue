<script setup>
// 侧边导航：Element Plus el-menu + 图标，深色渐变侧栏。
// 分组与旧版一致（总览/简历生成/优化分析/简历管理/岗位匹配/系统），
// 当前分组自动展开，折叠状态记忆在 localStorage；快捷键 [ 折叠/展开。
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'

import {
  Aim,
  DArrowLeft,
  DArrowRight,
  DataAnalysis,
  Document,
  Files,
  FolderOpened,
  HomeFilled,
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
      { to: '/resumes/new', label: '新建简历', icon: Document },
      { to: '/import', label: '导入 PDF', icon: Upload },
    ],
  },
  {
    key: 'optimize',
    label: '优化分析',
    icon: Aim,
    items: [{ to: '/analyze', label: '要点诊断', icon: DataAnalysis }],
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
const activeGroup = ref('overview')

const activeMenu = computed(() => route.path)

const openedGroups = computed(() => {
  const path = route.path
  const hit = GROUPS.find((g) => g.items.some((i) => i.to === path))
  return [hit ? hit.key : 'overview']
})

function toggleCollapse() {
  collapsed.value = !collapsed.value
  localStorage.setItem('spa-nav-collapsed', collapsed.value ? '1' : '')
}

function onKey(e) {
  if (e.key === '[') toggleCollapse()
}

// 折叠状态：优先 ?nav=collapsed|expanded（便于分享与调试），否则读 localStorage。
// 注意：初始导航完成前 route.query 还是空对象，所以用 watch + immediate 而不是只在 onMounted 里读。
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

onMounted(() => {
  window.addEventListener('keydown', onKey)
})

onUnmounted(() => window.removeEventListener('keydown', onKey))
</script>

<template>
  <aside class="side" :class="{ 'is-collapsed': collapsed }">
    <!-- 品牌区 -->
    <div class="side-brand">
      <div class="side-logo" aria-hidden="true">
        <el-icon :size="20"><DataAnalysis /></el-icon>
      </div>
      <div v-show="!collapsed" class="side-brand-text">
        <div class="side-title">AI 求职工作台</div>
        <div class="side-sub">本地优先 · 不上云</div>
      </div>
    </div>

    <!-- 导航菜单 -->
    <el-scrollbar class="side-scroll">
      <el-menu
        :default-active="activeMenu"
        :collapse="collapsed"
        :collapse-transition="false"
        class="side-menu"
        router
      >
        <el-menu-item index="/">
          <el-icon><HomeFilled /></el-icon>
          <template #title>工作台总览</template>
        </el-menu-item>

        <el-menu-item-group v-for="g in GROUPS.slice(1)" :key="g.key" :title="g.label">
          <el-menu-item v-for="item in g.items" :key="item.to" :index="item.to">
            <el-icon><component :is="item.icon" /></el-icon>
            <template #title>{{ item.label }}</template>
          </el-menu-item>
        </el-menu-item-group>
      </el-menu>
    </el-scrollbar>

    <!-- 底部：折叠按钮 + 快捷键提示 -->
    <div class="side-foot">
      <button class="side-collapse" type="button" :title="collapsed ? '展开导航 [ ]' : '收起导航 [ ]'" @click="toggleCollapse">
        <el-icon :size="16">
          <component :is="collapsed ? DArrowRight : DArrowLeft" />
        </el-icon>
        <span v-show="!collapsed" class="side-foot-text">收起导航</span>
        <kbd v-show="!collapsed" class="side-kbd">[</kbd>
      </button>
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
  padding: 16px 14px 14px;
  border-bottom: 1px solid rgba(255, 255, 255, 0.08);
  min-height: 62px;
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
  --el-menu-item-height: 40px;
  --el-menu-sub-item-height: 38px;
}

.side-menu :deep(.el-menu-item),
.side-menu :deep(.el-sub-menu__title) {
  font-size: 13px;
  margin: 2px 8px;
  border-radius: 8px;
}

.side-menu :deep(.el-menu-item.is-active) {
  background: rgba(255, 255, 255, 0.16);
  font-weight: 600;
  box-shadow: inset 2px 0 0 #7cc0ff;
}

.side-menu :deep(.el-menu-item-group__title) {
  font-size: 11px;
  letter-spacing: 0.04em;
  color: #8fabca;
  padding: 12px 16px 4px;
}

.side-menu :deep(.el-icon) {
  font-size: 16px;
}

/* 底部 */
.side-foot {
  padding: 8px;
  border-top: 1px solid rgba(255, 255, 255, 0.08);
}

.side-collapse {
  width: 100%;
  display: flex;
  align-items: center;
  gap: 8px;
  background: rgba(255, 255, 255, 0.08);
  border: none;
  color: #d7e3ee;
  border-radius: 8px;
  padding: 7px 10px;
  cursor: pointer;
  font-size: 12px;
  font-family: inherit;
  transition: background 0.18s;
}

.side-collapse:hover {
  background: rgba(255, 255, 255, 0.16);
}

.side-foot-text {
  flex: 1;
  text-align: left;
}

.side-kbd {
  background: rgba(0, 0, 0, 0.24);
  border-radius: 4px;
  padding: 1px 5px;
  font-family: var(--font-mono, Consolas, monospace);
  font-size: 11px;
  color: #a9c3dc;
}
</style>
