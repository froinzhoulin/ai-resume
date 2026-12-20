<script setup>
/* 投递转化漏斗卡片：Element Plus Card + Statistic + Progress 视觉对齐。 */
import { ArrowRight, TrendCharts } from '@element-plus/icons-vue'

defineProps({
  funnel: { type: Object, default: () => ({}) },
  loading: { type: Boolean, default: false },
})

const emit = defineEmits(['view-board'])

const BAR_COLORS = [
  '#6366f1',
  '#0ea5e9',
  '#10b981',
  '#f59e0b',
  '#a855f7',
  '#64748b',
]

function rateTone(v) {
  if (v >= 40) return 'is-ok'
  if (v >= 20) return 'is-mid'
  return ''
}
</script>

<template>
  <el-card class="dash-card" shadow="never">
    <template #header>
      <div class="card-head">
        <el-icon><TrendCharts /></el-icon>
        <span>投递阶段与历史转化</span>
        <div class="head-spacer" />
        <el-button link type="primary" size="small" @click="emit('view-board')">
          投递看板
          <el-icon class="el-icon--right"><ArrowRight /></el-icon>
        </el-button>
      </div>
    </template>

    <el-skeleton v-if="loading && !funnel.total" :rows="5" animated />

    <div v-else-if="funnel.total" class="funnel-body">
      <div class="funnel-list">
        <div
          v-for="(row, i) in funnel.funnel || []"
          :key="row.status"
          class="funnel-row"
          :class="{ 'is-zero': !row.count }"
        >
          <span class="funnel-label">{{ row.label }}</span>
          <el-progress
            :percentage="row.count > 0 ? Math.max(row.rate || 0, 6) : 0"
            :stroke-width="10"
            :show-text="false"
            :color="BAR_COLORS[i % BAR_COLORS.length]"
          />
          <span class="funnel-count num">{{ row.count }}</span>
        </div>
      </div>

      <el-divider class="my-2" />

      <div class="conv-grid">
        <el-card shadow="never" class="conv-card">
          <el-statistic title="已投出" :value="Number((funnel.conversion && funnel.conversion.submitted) || 0)" />
        </el-card>
        <el-card
          shadow="never"
          class="conv-card"
          :class="rateTone((funnel.conversion && funnel.conversion.interview_rate) || 0)"
        >
          <el-statistic
            title="历史进面率"
            :value="Number((funnel.conversion && funnel.conversion.interview_rate) || 0)"
            suffix="%"
          />
        </el-card>
        <el-card shadow="never" class="conv-card">
          <el-statistic
            title="历史 Offer 率"
            :value="Number((funnel.conversion && funnel.conversion.offer_rate) || 0)"
            suffix="%"
          />
        </el-card>
      </div>
    </div>

    <el-empty v-else description="还没有投递记录" :image-size="64" />
  </el-card>
</template>

<style scoped>
.dash-card {
  height: 100%;
}

.funnel-body {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.funnel-list {
  display: flex;
  flex-direction: column;
  gap: 11px;
  padding: 4px 0;
}

.funnel-row {
  display: grid;
  grid-template-columns: 52px minmax(0, 1fr) 32px;
  align-items: center;
  gap: 10px;
}

.funnel-row.is-zero {
  opacity: 0.55;
}

.funnel-label {
  font-size: 12.5px;
  font-weight: 500;
  color: var(--c-ink-2);
  text-align: right;
}

.funnel-count {
  font-size: 13px;
  font-weight: 600;
  color: var(--c-ink);
  text-align: right;
}

.conv-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 10px;
}

.conv-card {
  background: var(--c-surface-2);
  text-align: center;
}

.conv-card :deep(.el-card__body) {
  padding: 10px 6px;
}

.conv-card :deep(.el-statistic__content) {
  font-size: 19px;
}

.conv-card :deep(.el-statistic__suffix) {
  font-size: 12px;
  font-weight: 500;
}

.conv-card.is-ok :deep(.el-statistic__content) {
  color: var(--c-ok);
}

.conv-card.is-mid :deep(.el-statistic__content) {
  color: var(--c-warn);
}
</style>
