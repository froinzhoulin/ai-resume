<script setup>
// 任务抽屉：右下角，实时显示任务进度（WebSocket 快照 + 增量更新）。
import { computed, ref } from 'vue'

import { runningCount, sortedTasks, taskState } from '../stores/tasks'

const open = ref(false)
const tasks = computed(() => sortedTasks())
const running = computed(() => runningCount())
const connected = computed(() => taskState.connected)

function statusLabel(t) {
  return { queued: '排队中', running: '进行中', done: '完成', failed: '失败' }[t.status] || t.status
}
</script>

<template>
  <div class="spa-task-drawer">
    <button class="btn spa-task-toggle" :class="{ 'spa-task-active': open }" @click="open = !open">
      任务<span v-if="running" class="badge ok spa-task-count">{{ running }}</span>
      <span class="spa-dot" :class="connected ? 'ok' : 'err'" :title="connected ? '已连接' : '重连中'"></span>
    </button>
    <div v-if="open" class="spa-task-panel">
      <div v-if="tasks.length === 0" class="small muted spa-task-empty">暂无任务</div>
      <div v-for="t in tasks" :key="t.id" class="spa-task-item">
        <div class="spa-task-head">
          <span class="spa-task-kind">{{ t.kind }}</span>
          <span class="badge" :class="{ ok: t.status === 'done', err: t.status === 'failed' }">{{ statusLabel(t) }}</span>
        </div>
        <div class="small muted">{{ t.message || ' ' }}</div>
        <div class="spa-task-bar">
          <div class="spa-task-bar-fill" :style="{ width: (t.progress || 0) + '%' }"></div>
        </div>
        <div v-if="t.error" class="small spa-task-error">{{ t.error }}</div>
      </div>
    </div>
  </div>
</template>
