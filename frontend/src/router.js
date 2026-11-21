import { createRouter, createWebHistory } from 'vue-router'

// 挂载在 /app 下（vite base 与 FastAPI 托管路径一致）。
// 旧 Jinja 页面仍在原路由（/、/resumes/...）作为回退，见 app/routers/pages.py。
const routes = [
  { path: '/', name: 'dashboard', component: () => import('./views/DashboardView.vue') },
  { path: '/resumes', name: 'resumes', component: () => import('./views/ResumesView.vue') },
  { path: '/templates', name: 'templates', component: () => import('./views/TemplatesView.vue') },
  { path: '/resumes/new', name: 'resume-new', component: () => import('./views/EditorView.vue') },
  { path: '/resumes/:id', name: 'resume-edit', component: () => import('./views/EditorView.vue') },
  { path: '/analyze', name: 'analyze', component: () => import('./views/AnalyzeView.vue') },
  { path: '/ai-analyze', name: 'ai-analyze', component: () => import('./views/AiAnalyzeView.vue') },
  { path: '/agent', name: 'agent', component: () => import('./views/AgentAnalyzeView.vue') },
  { path: '/board', name: 'board', component: () => import('./views/BoardView.vue') },
  { path: '/applications/:id', name: 'application', component: () => import('./views/ApplicationDetailView.vue') },
  { path: '/jobs', name: 'jobs', component: () => import('./views/JobsView.vue') },
  { path: '/import', name: 'import', component: () => import('./views/ImportView.vue') },
  { path: '/search', name: 'search', component: () => import('./views/SearchView.vue') },
  { path: '/settings', name: 'settings', component: () => import('./views/SettingsView.vue') },
  { path: '/:pathMatch(.*)*', redirect: '/' },
]

export default createRouter({
  history: createWebHistory('/app/'),
  routes,
})
