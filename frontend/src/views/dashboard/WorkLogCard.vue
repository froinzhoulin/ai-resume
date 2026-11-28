<script setup>
/* 工作日志与工作构成卡片：Element Plus Scrollbar + Timeline + Card + Progress。 */
import { computed } from 'vue'
import {
  Aim,
  ArrowRight,
  ChatLineSquare,
  DataAnalysis,
  Document,
  Suitcase,
} from '@element-plus/icons-vue'

const props = defineProps({
  workLog: { type: Array, default: () => [] },
  actions: { type: Array, default: () => [] },
  kindSummary: { type: Array, default: () => [] },
  loading: { type: Boolean, default: false },
})

const emit = defineEmits(['navigate'])

const IMPACT_TYPE = { high: 'danger', medium: 'warning', low: 'info' }
const IMPACT_LABEL = { high: '优先', medium: '建议', low: '可选' }

const KIND_COLOR = {
  export: '#15803d',
  ai_edit: '#7c3aed',
  status: '#b45309',
}

const kindTotal = computed(() =>
  Math.max(
    1,
    props.kindSummary.reduce((sum, k) => sum + (Number(k.count) || 0), 0),
  ),
)

function logColor(kind) {
  return KIND_COLOR[kind] || '#1f4e79'
}
</script>

<template>
  <el-row :gutter="16" class="stack-row">
    <el-col :xs="24" :lg="15">
      <el-card shadow="never" class="full-h">
        <template #header>
          <div class="card-head">
            <el-icon><ChatLineSquare /></el-icon>
            <span>工作日志</span>
            <span class="small muted">最近 {{ workLog.length }} 条操作记录</span>
          </div>
        </template>

        <el-skeleton v-if="loading && !workLog.length" :rows="6" animated />
        <el-scrollbar v-else-if="workLog.length" max-height="410px">
          <el-timeline class="work-timeline">
            <el-timeline-item
              v-for="log in workLog"
              :key="log.id"
              :color="logColor(log.kind)"
              :timestamp="(log.created_at || '').replace('T', ' ').slice(0, 16)"
              placement="bottom"
            >
              <div class="log-line">
                <el-tag size="small" :type="log.type || 'info'" effect="light">{{ log.label }}</el-tag>
                <span class="log-msg">{{ log.message }}</span>
              </div>
              <div v-if="log.resume_title || log.company" class="log-meta small muted">
                <span v-if="log.resume_title" class="meta-chip">
                  <el-icon><Document /></el-icon>
                  {{ log.resume_title }}
                </span>
                <span v-if="log.company" class="meta-chip">
                  <el-icon><Suitcase /></el-icon>
                  {{ log.company }} · {{ log.role }}
                </span>
              </div>
            </el-timeline-item>
          </el-timeline>
        </el-scrollbar>
        <el-empty v-else description="还没有工作记录" :image-size="60" />
      </el-card>
    </el-col>

    <el-col :xs="24" :lg="9">
      <div class="side-stack">
        <el-card shadow="never">
          <template #header>
            <div class="card-head">
              <el-icon><Aim /></el-icon>
              <span>下一步建议</span>
            </div>
          </template>
          <el-skeleton v-if="loading && !actions.length" :rows="3" animated />
          <div v-else-if="actions.length" class="action-list">
            <el-card
              v-for="(a, i) in actions"
              :key="i"
              shadow="hover"
              class="action-card is-clickable"
              role="button"
              tabindex="0"
              @click="emit('navigate', a.to)"
              @keydown.enter.prevent="emit('navigate', a.to)"
            >
              <div class="action-top">
                <el-tag size="small" :type="IMPACT_TYPE[a.impact] || 'info'" effect="light">
                  {{ IMPACT_LABEL[a.impact] || a.impact }}
                </el-tag>
                <span class="action-title">{{ a.action }}</span>
                <el-icon class="action-arrow"><ArrowRight /></el-icon>
              </div>
              <div class="action-why small muted">{{ a.why }}</div>
            </el-card>
          </div>
          <el-empty v-else description="当前状态良好，暂无待办建议" :image-size="56" />
        </el-card>

        <el-card shadow="never">
          <template #header>
            <div class="card-head">
              <el-icon><DataAnalysis /></el-icon>
              <span>工作构成</span>
            </div>
          </template>
          <div v-if="kindSummary.length" class="kind-list">
            <div v-for="k in kindSummary" :key="k.kind" class="kind-row">
              <span class="kind-label">{{ k.label }}</span>
              <el-progress
                :percentage="Math.round((k.count / kindTotal) * 100)"
                :stroke-width="8"
                :show-text="false"
              />
              <span class="kind-count num">{{ k.count }}</span>
            </div>
          </div>
          <el-empty v-else description="暂无数据" :image-size="56" />
        </el-card>
      </div>
    </el-col>
  </el-row>
</template>

<style scoped>
.full-h {
  height: 100%;
}

.side-stack {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.work-timeline {
  padding-left: 2px;
  padding-right: 6px;
}

.work-timeline :deep(.el-timeline-item) {
  padding-bottom: 14px;
}

.log-line {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.log-msg {
  font-size: 13px;
  color: var(--c-ink);
  word-break: break-word;
}

.log-meta {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
  margin-top: 4px;
}

.meta-chip {
  display: inline-flex;
  align-items: center;
  gap: 4px;
}

.action-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.action-card {
  background: var(--c-surface-2);
  cursor: pointer;
}

.action-card :deep(.el-card__body) {
  padding: 11px 13px;
}

.action-top {
  display: flex;
  align-items: center;
  gap: 8px;
}

.action-title {
  flex: 1;
  font-size: 13px;
  font-weight: 600;
  color: var(--c-ink);
}

.action-arrow {
  color: var(--c-ink-faint);
  transition: transform 0.16s ease, color 0.16s ease;
}

.action-card:hover .action-arrow {
  color: var(--c-brand);
  transform: translateX(2px);
}

.action-why {
  margin-top: 5px;
}

.kind-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.kind-row {
  display: grid;
  grid-template-columns: 76px minmax(0, 1fr) 36px;
  align-items: center;
  gap: 10px;
}

.kind-label {
  font-size: 12.5px;
  color: var(--c-ink-2);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.kind-count {
  font-size: 12.5px;
  font-weight: 600;
  color: var(--c-ink);
  text-align: right;
}
</style>
