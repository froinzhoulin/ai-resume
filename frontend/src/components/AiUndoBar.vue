<script setup>
// AI 编辑安全网：一轮对话里智能体真正改了简历时，提供「查看改动 / 撤销本轮修改」。
import { ref } from 'vue'
import { ElMessageBox } from 'element-plus/es/components/message-box/index'
import { RefreshLeft, View, WarningFilled } from '@element-plus/icons-vue'

import { api } from '../api'
import { toast } from '../stores/tasks'

const props = defineProps({
  resumeId: { type: [Number, String], required: true },
  versionId: { type: [Number, String], required: true },
})
const emit = defineEmits(['undone'])

const undoing = ref(false)
const diffVisible = ref(false)
const diffLoading = ref(false)
const diffLines = ref([])
const diffChanged = ref(true)
const diffTruncated = ref(false)
const diffError = ref('')

async function showDiff() {
  diffVisible.value = true
  diffLoading.value = true
  diffError.value = ''
  diffLines.value = []
  diffChanged.value = true
  const res = await api(`/api/resumes/${props.resumeId}/ai-edit-diff?version_id=${props.versionId}`)
  diffLoading.value = false
  if (!res.ok) {
    diffError.value = res.error || '加载改动失败'
    return
  }
  diffChanged.value = !!res.data.changed
  diffTruncated.value = !!res.data.truncated
  diffLines.value = res.data.changed ? res.data.diff || [] : ['（快照与当前内容一致，无需撤销）']
}

async function undo() {
  try {
    await ElMessageBox.confirm(
      '简历将恢复到本轮 AI 修改之前的快照内容，本轮改动会被覆盖（快照版本仍保留在版本列表）。确定撤销吗？',
      '撤销本轮 AI 修改',
      { confirmButtonText: '撤销修改', cancelButtonText: '再想想', type: 'warning' },
    )
  } catch {
    return
  }
  undoing.value = true
  const res = await api(`/api/resumes/${props.resumeId}/undo-ai-edit`, {
    method: 'POST',
    body: { version_id: Number(props.versionId) },
  })
  undoing.value = false
  if (!res.ok) {
    toast(res.error || '撤销失败', 'err')
    return
  }
  toast('已恢复到 AI 修改前的内容', 'ok')
  diffVisible.value = false
  emit('undone')
}

function lineClass(line) {
  if (line.startsWith('+++') || line.startsWith('---')) return 'meta'
  if (line.startsWith('+')) return 'add'
  if (line.startsWith('-')) return 'del'
  if (line.startsWith('@@')) return 'hunk'
  return ''
}
</script>

<template>
  <div class="ai-undo-bar">
    <div class="undo-lead">
      <el-icon :size="18" class="undo-icon"><WarningFilled /></el-icon>
      <div class="undo-text">
        <strong>AI 已更新这份简历</strong>
        <span class="small">修改前已自动保存快照，支持随时整轮撤销</span>
      </div>
    </div>
    <div class="undo-actions">
      <el-button size="small" :icon="View" @click="showDiff">查看改动</el-button>
      <el-button size="small" type="warning" plain :icon="RefreshLeft" :loading="undoing" @click="undo">
        撤销修改
      </el-button>
    </div>

    <el-dialog v-model="diffVisible" title="本轮 AI 改动（快照 → 当前）" width="min(640px, 94vw)" append-to-body>
      <el-alert v-if="diffError" :title="diffError" type="error" show-icon :closable="false" class="mb-2" />
      <el-skeleton v-if="diffLoading" :rows="6" animated />
      <template v-else-if="!diffError">
        <el-scrollbar max-height="380px">
          <pre class="diff-view"><span
            v-for="(line, i) in diffLines"
            :key="i"
            class="diff-line"
            :class="lineClass(line)"
          >{{ line }}</span></pre>
        </el-scrollbar>
        <div v-if="diffTruncated" class="small muted mt-1">改动较多，仅显示前 240 行。</div>
      </template>
      <template #footer>
        <el-button @click="diffVisible = false">关闭</el-button>
        <el-button
          type="warning"
          plain
          :icon="RefreshLeft"
          :loading="undoing"
          :disabled="diffLoading || !!diffError || !diffChanged"
          @click="undo"
        >
          撤销本轮修改
        </el-button>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped>
.ai-undo-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
  padding: 9px 12px;
  border-radius: 10px;
  background: var(--c-warn-soft);
  border: 1px solid var(--c-warn-line);
}

.undo-lead {
  display: flex;
  align-items: center;
  gap: 8px;
}

.undo-icon {
  color: var(--c-warn);
  flex: none;
}

.undo-text {
  display: flex;
  flex-direction: column;
  gap: 2px;
  font-size: 12.5px;
  color: var(--c-ink);
}

.undo-text .small {
  color: var(--c-ink-soft);
}

.undo-actions {
  display: flex;
  gap: 6px;
  flex: none;
}

.diff-view {
  max-height: 380px;
  overflow: auto;
  margin: 0;
  padding: 10px 12px;
  border-radius: 10px;
  background: var(--c-surface-2);
  border: 1px solid var(--c-line);
  font-family: var(--font-mono);
  font-size: 12px;
  line-height: 1.7;
  white-space: pre-wrap;
  word-break: break-word;
}

.diff-line {
  display: block;
}

.diff-line.add {
  color: var(--c-ok);
  background: var(--c-ok-soft);
}

.diff-line.del {
  color: var(--c-danger);
  background: var(--c-danger-soft);
  text-decoration: line-through;
}

.diff-line.hunk {
  color: var(--c-brand);
  font-weight: 600;
}

.diff-line.meta {
  color: var(--c-ink-faint);
}
</style>
