<script setup>
// 应用外壳：深色侧边导航 + 顶部状态条 + 内容区 + 任务抽屉 + 全局提示。
import { computed } from 'vue'
import { useRoute } from 'vue-router'

import SideNav from './components/SideNav.vue'
import TaskDrawer from './components/TaskDrawer.vue'
import ToastHost from './components/ToastHost.vue'
import { startTaskCenter, taskState } from './stores/tasks'

const route = useRoute()

const PAGE_TITLES = {
  '/': ['工作台总览', '模块 1 简历生成 · 模块 2 优化分析 · 模块 3 简历管理 · 模块 4 岗位匹配'],
  '/resumes': ['我的简历', '模块 1.1 结构化录入 · 模块 3.1 多版本管理'],
  '/templates': ['简历模板', '选择版式 · 真实预览 · PDF / Word 导出'],
  '/resumes/new': ['新建简历', '结构化录入：经历 / 项目 / 技能 / 教育 / 证书'],
  '/analyze': ['要点诊断', '模块 2.3 覆盖率 · 2.4 语义 · 2.5 量化 · 2.6 空泛词 · 2.8 ATS'],
  '/ai-analyze': ['AI 简历分析', '针对岗位的深度诊断：总评 / 优势 / 差距 / 优先行动 / 面试预判'],
  '/agent': ['AI 智能体分析', '上传简历交给 AI 点评，并可直接对话让智能体动手修改'],
  '/board': ['投递看板', '模块 3.3 状态看板 · 模块 3.4 时间线'],
  '/jobs': ['岗位库', '模块 4.2 去重归一化 · 模块 4.3 匹配打分排序'],
  '/import': ['导入 PDF', '模块 1.6 反向解析 · 模块 2.1 文本提取 · 2.2 OCR 兜底'],
  '/search': ['全文检索', '模块 3.5 SQLite FTS5 trigram'],
  '/settings': ['设置', '模块 5.3 LLM 接入 · 模块 5.4 数据备份'],
}

const title = computed(() => {
  if (PAGE_TITLES[route.path]) return PAGE_TITLES[route.path]
  if (route.path.startsWith('/resumes/')) return ['简历编辑器', '模块 1.1 结构化录入 · 1.3 JD 裁剪 · 1.2 多模板渲染']
  if (route.path.startsWith('/applications/')) return ['投递详情', '模块 3.4 时间线 · 3.2 版本关联']
  return ['AI 求职工作台', '']
})

startTaskCenter()
</script>

<template>
  <div class="shell">
    <SideNav />
    <div class="shell-main">
      <header class="topbar">
        <div class="topbar-text">
          <h1 class="topbar-title">{{ title[0] }}</h1>
          <div v-if="title[1]" class="topbar-sub">{{ title[1] }}</div>
        </div>
        <div class="topbar-right">
          <el-tooltip :content="taskState.connected ? '实时推送已连接' : '正在重连…'" placement="bottom">
            <span class="conn" :class="taskState.connected ? 'ok' : 'err'"></span>
          </el-tooltip>
          <el-tag size="small" effect="plain" type="info">本地保存 · AI 连接可选</el-tag>
        </div>
      </header>
      <main class="shell-content">
        <router-view v-slot="{ Component }">
          <transition name="fade-slide" mode="out-in">
            <component :is="Component" />
          </transition>
        </router-view>
      </main>
    </div>
    <TaskDrawer />
    <ToastHost />
  </div>
</template>

<style scoped>
.shell {
  display: flex;
  min-height: 100vh;
  background: var(--c-bg, #f4f6f9);
}

.shell-main {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
}

/* 顶部状态条 */
.topbar {
  position: sticky;
  top: 0;
  z-index: 30;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  padding: 12px 24px;
  background: rgba(255, 255, 255, 0.88);
  backdrop-filter: blur(8px);
  border-bottom: 1px solid var(--c-line, #dde3ea);
}

.topbar-title {
  font-size: 17px;
  font-weight: 650;
  margin: 0;
  color: var(--c-ink, #16202b);
}

.topbar-sub {
  font-size: 11.5px;
  color: var(--c-ink-faint, #8b96a3);
  margin-top: 2px;
}

.topbar-right {
  display: flex;
  align-items: center;
  gap: 10px;
}

.conn {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  display: inline-block;
}

.conn.ok {
  background: var(--c-ok, #1c7c54);
  box-shadow: 0 0 0 3px var(--c-ok-soft, #e6f4ee);
}

.conn.err {
  background: var(--c-warn, #a8620a);
  box-shadow: 0 0 0 3px var(--c-warn-soft, #fdf3e2);
}

.shell-content {
  flex: 1;
  padding: 20px 24px 48px;
  min-width: 0;
}

/* 路由切换过渡 */
.fade-slide-enter-active,
.fade-slide-leave-active {
  transition: opacity 0.18s ease, transform 0.18s ease;
}

.fade-slide-enter-from {
  opacity: 0;
  transform: translateY(6px);
}

.fade-slide-leave-to {
  opacity: 0;
  transform: translateY(-4px);
}

@media (max-width: 760px) {
  .topbar {
    gap: 8px;
    padding: 10px 14px;
  }

  .topbar-sub,
  .topbar-right .el-tag {
    display: none;
  }

  .shell-content {
    padding: 14px 14px 36px;
  }
}
</style>
