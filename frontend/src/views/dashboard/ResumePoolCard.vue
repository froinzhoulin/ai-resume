<script setup>
/* 简历池健康度卡片：Element Plus Card + Statistic + Progress + Avatar + 统一图标规范。 */
import { ArrowRight, Clock, DataAnalysis, Document, User } from '@element-plus/icons-vue'

defineProps({
  pool: { type: Object, default: () => ({}) },
  loading: { type: Boolean, default: false },
})

const emit = defineEmits(['open-resume', 'view-all'])

function toneClass(v) {
  if (v >= 80) return 'is-ok'
  if (v >= 60) return 'is-mid'
  return 'is-bad'
}

function barColor(v) {
  if (v >= 80) return '#15803d'
  if (v >= 60) return '#b45309'
  return '#be123c'
}
</script>

<template>
  <el-card class="dash-card" shadow="never">
    <template #header>
      <div class="card-head">
        <el-icon><DataAnalysis /></el-icon>
        <span>简历池健康度</span>
        <span class="small muted">完整度 · 量化率 · 时效性</span>
        <div class="head-spacer" />
        <el-button link type="primary" size="small" @click="emit('view-all')">
          全部简历
          <el-icon class="el-icon--right"><ArrowRight /></el-icon>
        </el-button>
      </div>
    </template>

    <el-skeleton v-if="loading && !(pool.items && pool.items.length)" :rows="5" animated />

    <template v-else>
      <div class="pool-metrics">
        <el-card shadow="never" class="pm-card">
          <el-statistic title="简历总数" :value="Number(pool.total || 0)" />
        </el-card>
        <el-card shadow="never" class="pm-card" :class="toneClass(pool.avg_completeness || 0)">
          <el-statistic title="平均完整度" :value="Number(pool.avg_completeness || 0)" suffix="%" />
        </el-card>
        <el-card shadow="never" class="pm-card" :class="toneClass(pool.avg_quant_rate || 0)">
          <el-statistic title="平均量化率" :value="Number(pool.avg_quant_rate || 0)" suffix="%" />
        </el-card>
        <el-card shadow="never" class="pm-card" :class="pool.stale_count ? 'is-mid' : 'is-ok'">
          <el-statistic title="超 30 天未更新" :value="Number(pool.stale_count || 0)" />
        </el-card>
      </div>

      <el-divider class="my-2" />

      <div v-if="pool.items && pool.items.length" class="pool-list">
        <el-card
          v-for="item in pool.items"
          :key="item.id"
          shadow="hover"
          class="pool-item is-clickable"
          role="button"
          tabindex="0"
          @click="emit('open-resume', item.id)"
          @keydown.enter.prevent="emit('open-resume', item.id)"
        >
          <div class="pool-top">
            <div class="pool-title-wrap">
              <el-avatar :size="26" :icon="User" class="pool-avatar" />
              <span class="pool-title">{{ item.title }}</span>
              <el-tag v-if="item.idle_days > 30" size="small" type="warning" effect="light">
                <el-icon><Clock /></el-icon>
                {{ item.idle_days }} 天未更新
              </el-tag>
            </div>
            <el-icon class="pool-arrow"><ArrowRight /></el-icon>
          </div>

          <div class="pool-bars">
            <div class="bar-line">
              <span class="bar-lbl">完整度</span>
              <el-progress :percentage="item.completeness" :stroke-width="6" :color="barColor(item.completeness)" />
            </div>
            <div class="bar-line">
              <span class="bar-lbl">量化率</span>
              <el-progress :percentage="item.quant_rate" :stroke-width="6" :color="barColor(item.quant_rate)" />
            </div>
          </div>

          <div class="pool-meta small muted">
            <span class="meta-item">
              <el-icon><Document /></el-icon>
              {{ item.bullet_count }} 条经历要点
            </span>
            <span>更新于 {{ (item.updated_at || '').slice(0, 10) }}</span>
          </div>
        </el-card>
      </div>
      <el-empty v-else description="还没有简历，新建或导入一份开始吧" :image-size="64" />
    </template>
  </el-card>
</template>

<style scoped>
.dash-card {
  height: 100%;
}

.pool-metrics {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 10px;
}

.pm-card {
  background: var(--c-surface-2);
  text-align: center;
}

.pm-card :deep(.el-card__body) {
  padding: 10px 8px;
}

.pm-card :deep(.el-statistic__content) {
  font-size: 20px;
}

.pm-card :deep(.el-statistic__suffix) {
  font-size: 12px;
  font-weight: 500;
}

.pm-card.is-ok :deep(.el-statistic__content) {
  color: var(--c-ok);
}

.pm-card.is-mid :deep(.el-statistic__content) {
  color: var(--c-warn);
}

.pm-card.is-bad :deep(.el-statistic__content) {
  color: var(--c-danger);
}

.pool-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.pool-item {
  cursor: pointer;
}

.pool-item :deep(.el-card__body) {
  padding: 12px 14px;
}

.pool-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 10px;
}

.pool-title-wrap {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}

.pool-avatar {
  background: var(--c-brand-soft);
  color: var(--c-brand);
  flex: none;
}

.pool-title {
  font-weight: 600;
  font-size: 13.5px;
  color: var(--c-ink);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.pool-arrow {
  color: var(--c-ink-faint);
  transition: transform 0.16s ease, color 0.16s ease;
}

.pool-item:hover .pool-arrow {
  color: var(--c-brand);
  transform: translateX(2px);
}

.pool-bars {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px 16px;
}

.bar-line {
  display: flex;
  align-items: center;
  gap: 8px;
}

.bar-lbl {
  font-size: 12px;
  color: var(--c-ink-soft);
  flex: none;
}

.bar-line :deep(.el-progress) {
  flex: 1;
}

.pool-meta {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
  margin-top: 8px;
}

.meta-item {
  display: inline-flex;
  align-items: center;
  gap: 4px;
}

@media (max-width: 640px) {
  .pool-metrics {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .pool-bars {
    grid-template-columns: 1fr;
  }
}
</style>
