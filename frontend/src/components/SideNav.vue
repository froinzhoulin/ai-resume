<script setup>
// 侧边导航：分组与旧版导航一致（总览/简历生成/优化分析/简历管理/岗位匹配/系统），
// 当前分组自动展开，折叠状态记忆在 localStorage。快捷键 [ 折叠/展开。
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { useRoute } from 'vue-router'

const GROUPS = [
  { key: 'overview', label: '总览', items: [{ to: '/', label: '工作台总览' }] },
  {
    key: 'resume',
    label: '简历生成',
    items: [
      { to: '/resumes', label: '我的简历' },
      { to: '/resumes/new', label: '新建简历' },
      { to: '/import', label: '导入 PDF' },
    ],
  },
  {
    key: 'optimize',
    label: '优化分析',
    items: [{ to: '/analyze', label: '要点诊断' }],
  },
  {
    key: 'manage',
    label: '简历管理',
    items: [
      { to: '/board', label: '投递看板' },
      { to: '/search', label: '全文检索' },
    ],
  },
  {
    key: 'match',
    label: '岗位匹配',
    items: [{ to: '/jobs', label: '岗位库' }],
  },
  {
    key: 'system',
    label: '系统',
    items: [{ to: '/settings', label: '设置' }],
  },
]

const route = useRoute()
const collapsed = ref(false)

const activeGroup = computed(() => {
  const path = route.path
  for (const g of GROUPS) {
    if (g.items.some((i) => i.to === path)) return g.key
  }
  if (path.startsWith('/resumes')) return 'resume'
  if (path.startsWith('/applications')) return 'manage'
  return 'overview'
})

function onKey(e) {
  if (e.key === '[') {
    collapsed.value = !collapsed.value
    localStorage.setItem('spa-nav-collapsed', collapsed.value ? '1' : '')
  }
}

onMounted(() => {
  collapsed.value = localStorage.getItem('spa-nav-collapsed') === '1'
  window.addEventListener('keydown', onKey)
})
onUnmounted(() => window.removeEventListener('keydown', onKey))
</script>

<template>
  <aside class="spa-sidebar" :class="{ collapsed }">
    <div class="spa-brand">
      <span class="spa-brand-mark">🐟</span>
      <span v-if="!collapsed" class="spa-brand-text">AI 求职工作台</span>
    </div>
    <nav class="spa-nav">
      <div v-for="g in GROUPS" :key="g.key" class="spa-group" :class="{ active: activeGroup === g.key }">
        <div class="spa-group-label">
          <span>{{ g.label[0] }}</span>
          <span v-if="!collapsed">{{ g.label }}</span>
        </div>
        <template v-if="!collapsed">
          <router-link
            v-for="item in g.items"
            :key="item.to"
            :to="item.to"
            class="spa-nav-item"
            :class="{ current: route.path === item.to }"
          >
            {{ item.label }}
          </router-link>
        </template>
      </div>
    </nav>
    <button class="spa-collapse" :title="collapsed ? '展开 [ ]' : '收起 [ ]'" @click="collapsed = !collapsed; localStorage.setItem('spa-nav-collapsed', collapsed ? '1' : '')">
      {{ collapsed ? '»' : '«' }}
    </button>
  </aside>
</template>
