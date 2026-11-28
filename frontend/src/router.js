import { createRouter, createWebHistory } from 'vue-router'

// 挂载在 /app 下（vite base 与 FastAPI 托管路径一致）。
const routes = [
  { path: '/', name: 'dashboard', meta: { title: '工作台总览', group: '总览' }, component: () => import('./views/DashboardView.vue') },
  { path: '/resumes', name: 'resumes', meta: { title: '我的简历', group: '简历工坊' }, component: () => import('./views/ResumesView.vue') },
  { path: '/templates', name: 'templates', meta: { title: '简历模板', group: '简历工坊' }, component: () => import('./views/TemplatesView.vue') },
  { path: '/resumes/new', name: 'resume-new', meta: { title: '新建简历', group: '简历工坊' }, component: () => import('./views/EditorView.vue') },
  { path: '/resumes/:id', name: 'resume-edit', meta: { title: '简历编辑器', group: '简历工坊' }, component: () => import('./views/EditorView.vue') },
  { path: '/analyze', name: 'analyze', meta: { title: '要点诊断', group: 'AI 优化' }, component: () => import('./views/AnalyzeView.vue') },
  { path: '/ai-analyze', name: 'ai-analyze', meta: { title: 'AI 简历分析', group: 'AI 优化' }, component: () => import('./views/AiAnalyzeView.vue') },
  { path: '/agent', name: 'agent', meta: { title: 'AI 智能体对话', group: 'AI 优化' }, component: () => import('./views/AgentAnalyzeView.vue') },
  { path: '/interview', name: 'interview', meta: { title: 'AI 模拟面试官', group: 'AI 优化' }, component: () => import('./views/MockInterviewView.vue') },
  { path: '/board', name: 'board', meta: { title: '投递看板', group: '求职管理' }, component: () => import('./views/BoardView.vue') },
  { path: '/applications/:id', name: 'application', meta: { title: '投递详情', group: '求职管理' }, component: () => import('./views/ApplicationDetailView.vue') },
  { path: '/jobs', name: 'jobs', meta: { title: '岗位库', group: '岗位匹配' }, component: () => import('./views/JobsView.vue') },
  { path: '/import', name: 'import', meta: { title: '导入简历', group: '简历工坊' }, component: () => import('./views/ImportView.vue') },
  { path: '/search', name: 'search', meta: { title: '全文检索', group: '求职管理' }, component: () => import('./views/SearchView.vue') },
  { path: '/settings', name: 'settings', meta: { title: '系统设置', group: '系统' }, component: () => import('./views/SettingsView.vue') },
  { path: '/:pathMatch(.*)*', redirect: '/' },
]

const router = createRouter({
  history: createWebHistory('/app/'),
  routes,
  scrollBehavior(_to, _from, savedPosition) {
    if (savedPosition) return savedPosition
    return { top: 0 }
  },
})

router.afterEach((to) => {
  const title = to.meta && to.meta.title ? `${to.meta.title} · AI 求职工作台` : 'AI 求职工作台'
  if (typeof document !== 'undefined') document.title = title
})

export default router
