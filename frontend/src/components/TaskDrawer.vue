<script setup>
// 任务中心（顶栏集成版）：Element Plus Badge + Button + Drawer + Alert + Scrollbar + Card 进度卡。
import { computed, ref } from 'vue'
import {
  Bell,
  CircleCheck,
  CircleClose,
  Clock,
  Connection,
  Loading,
} from '@element-plus/icons-vue'

import { runningCount, sortedTasks, taskState } from '../stores/tasks'

const open = ref(false)
const tasks = computed(() => sortedTasks())
const running = computed(() => runningCount())
const connected = computed(() => taskState.connected)

const STATUS_META = {
  queued: { label: '排队中', type: 'info', icon: Clock },
  running: { label: '进行中', type: 'primary', icon: Loading },
  done: { label: '完成', type: 'success', icon: CircleCheck },
  failed: { label: '失败', type: 'danger', icon: CircleClose },
}

const KIND_LABELS = {
  import_pdf: '导入 PDF 简历',
  export_pdf: '导出 PDF',
  export_docx: '导出 Word',
  export_both: '导出 PDF & Word',
  batch_match: '批量岗位匹配排序',
}

function meta(t) {
  return STATUS_META[t.status] || { label: t.status, type: 'info', icon: Clock }
}

function kindLabel(kind) {
  return KIND_LABELS[kind] || kind || '后台任务'
}

function shortTime(ts) {
  if (!ts) return ''
  return String(ts).replace('T', ' ').slice(5, 16)
}
</script>

<template>
  <div class="task-trigger-wrap">
    <el-tooltip :content="connected ? '后台任务中心 · 实时推送已连接' : '后台任务中心 · 正在重连…'" placement="bottom">
      <el-badge :value="running" :hidden="running === 0" type="primary" class="task-badge">
        <el-button
          round
          size="small"
          :type="running > 0 ? 'primary' : 'default'"
          :plain="running > 0"
          class="task-pill-btn"
          aria-label="打开任务中心"
          @click="open = true"
        >
          <el-icon
            :size="13"
            class="conn-icon"
            :class="connected ? 'is-ok' : 'is-warn'"
          >
            <Connection />
          </el-icon>
          <el-icon v-if="running > 0" :size="14" class="is-loading"><Loading /></el-icon>
          <el-icon v-else :size="14"><Bell /></el-icon>
          <span class="pill-text">任务</span>
        </el-button>
      </el-badge>
    </el-tooltip>

    <el-drawer
      v-model="open"
      title="后台任务中心"
      size="min(390px, 92vw)"
      append-to-body
      :with-header="true"
    >
      <el-alert
        :title="connected ? '实时任务推送已连接' : '连接中断，正在自动重连…'"
        :type="connected ? 'success' : 'warning'"
        show-icon
        :closable="false"
        class="mb-3"
      />

      <el-empty v-if="tasks.length === 0" description="暂无后台任务记录" :image-size="72" />
      <el-scrollbar v-else class="task-scroll">
        <div class="task-list">
          <el-card v-for="t in tasks" :key="t.id" shadow="never" class="task-card">
            <div class="task-head">
              <div class="task-title-wrap">
                <span class="task-kind">{{ kindLabel(t.kind) }}</span>
                <span v-if="t.created_at" class="task-time">{{ shortTime(t.created_at) }}</span>
              </div>
              <el-tag :type="meta(t).type" size="small" effect="light">
                <el-icon :class="{ 'is-loading': t.status === 'running' }">
                  <component :is="meta(t).icon" />
                </el-icon>
                {{ meta(t).label }}
              </el-tag>
            </div>
            <div v-if="t.message" class="task-msg">{{ t.message }}</div>
            <el-progress
              :percentage="Math.min(100, t.progress || 0)"
              :stroke-width="5"
              :show-text="false"
              :status="t.status === 'failed' ? 'exception' : t.status === 'done' ? 'success' : undefined"
            />
            <el-alert
              v-if="t.error"
              :title="t.error"
              type="error"
              :closable="false"
              show-icon
              class="mt-2"
            />
          </el-card>
        </div>
      </el-scrollbar>
    </el-drawer>
  </div>
</template>

<style scoped>
.task-trigger-wrap {
  display: inline-flex;
  align-items: center;
}

.task-pill-btn {
  height: 32px;
  font-size: 12.5px;
}

.conn-icon.is-ok {
  color: var(--c-ok);
}

.conn-icon.is-warn {
  color: var(--c-warn);
}

.task-scroll {
  max-height: calc(100vh - 150px);
}

.task-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding-right: 4px;
}

.task-card {
  background: var(--c-surface-2);
}

.task-card :deep(.el-card__body) {
  padding: 12px 14px;
}

.task-head {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 8px;
  margin-bottom: 6px;
}

.task-title-wrap {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}

.task-kind {
  font-weight: 600;
  font-size: 13px;
  color: var(--c-ink);
}

.task-time {
  font-size: 11px;
  color: var(--c-ink-faint);
}

.task-msg {
  font-size: 12px;
  color: var(--c-ink-soft);
  margin-bottom: 8px;
  line-height: 1.5;
}

@media (max-width: 520px) {
  .pill-text {
    display: none;
  }
}
</style>
