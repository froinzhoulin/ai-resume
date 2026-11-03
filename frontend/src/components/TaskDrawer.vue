<script setup>
// 任务抽屉：右下角悬浮按钮 + Element Plus 抽屉，展示任务进度
// （WebSocket 快照 + 增量更新）。
import { computed, ref } from 'vue'

import { CircleCheck, CircleClose, Clock } from '@element-plus/icons-vue'

import { runningCount, sortedTasks, taskState } from '../stores/tasks'

const open = ref(false)
const tasks = computed(() => sortedTasks())
const running = computed(() => runningCount())
const connected = computed(() => taskState.connected)

const STATUS_META = {
  queued: { label: '排队中', type: 'info', icon: Clock },
  running: { label: '进行中', type: 'primary', icon: Clock },
  done: { label: '完成', type: 'success', icon: CircleCheck },
  failed: { label: '失败', type: 'danger', icon: CircleClose },
}

function meta(t) {
  return STATUS_META[t.status] || { label: t.status, type: 'info', icon: Clock }
}
</script>

<template>
  <div class="task-launcher">
    <el-badge :value="running" :hidden="!running" type="danger" class="task-badge">
      <el-button circle size="large" class="task-btn" @click="open = true">
        <el-icon :size="18"><Clock /></el-icon>
      </el-button>
    </el-badge>
    <el-tooltip :content="connected ? '实时推送已连接' : '正在重连…'" placement="left">
      <span class="task-dot" :class="connected ? 'ok' : 'err'"></span>
    </el-tooltip>

    <el-drawer v-model="open" title="任务中心" size="360px" :with-header="true">
      <div v-if="tasks.length === 0" class="empty">暂无任务</div>
      <div v-for="t in tasks" :key="t.id" class="task-item">
        <div class="task-head">
          <span class="task-kind">{{ t.kind }}</span>
          <el-tag :type="meta(t).type" size="small" effect="light">
            <el-icon><component :is="meta(t).icon" /></el-icon>
            {{ meta(t).label }}
          </el-tag>
        </div>
        <div class="task-msg">{{ t.message || ' ' }}</div>
        <el-progress
          :percentage="Math.min(100, t.progress || 0)"
          :stroke-width="4"
          :show-text="false"
          :status="t.status === 'failed' ? 'exception' : t.status === 'done' ? 'success' : undefined"
        />
        <div v-if="t.error" class="task-error">{{ t.error }}</div>
      </div>
    </el-drawer>
  </div>
</template>

<style scoped>
.task-launcher {
  position: fixed;
  right: 20px;
  bottom: 20px;
  z-index: 60;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 8px;
}

.task-btn {
  box-shadow: 0 6px 18px rgba(16, 32, 48, 0.16);
}

.task-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  display: inline-block;
}

.task-dot.ok {
  background: var(--c-ok, #1c7c54);
}

.task-dot.err {
  background: var(--c-warn, #a8620a);
}

.task-item {
  padding: 10px 0;
  border-bottom: 1px solid var(--c-line-soft, #e8edf2);
}

.task-item:last-child {
  border-bottom: none;
}

.task-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
  margin-bottom: 4px;
}

.task-kind {
  font-weight: 600;
  font-size: 13px;
}

.task-msg {
  font-size: 12px;
  color: var(--c-ink-soft, #5b6875);
  margin-bottom: 6px;
}

.task-error {
  font-size: 12px;
  color: var(--c-danger, #b3261e);
  margin-top: 6px;
  word-break: break-all;
}
</style>
