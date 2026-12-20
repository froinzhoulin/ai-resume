<script setup>
/* 活动趋势卡片：按 7/30/90 天展示每日活跃度柱图，带即时悬浮提示。 */
import { computed } from 'vue'
import { TrendCharts } from '@element-plus/icons-vue'

const props = defineProps({
  trend: { type: Object, default: () => ({}) },
  days: { type: Number, default: 30 },
  loading: { type: Boolean, default: false },
})

const emit = defineEmits(['change-days'])

const bars = computed(() => {
  const series = props.trend.series || []
  const max = Math.max(1, ...series.map((x) => x.events || 0))
  return series.map((x) => ({
    ...x,
    height: x.events ? Math.max(8, Math.round((x.events / max) * 100)) : 0,
    label: String(x.date || '').slice(5),
  }))
})
</script>

<template>
  <el-card shadow="never">
    <template #header>
      <div class="card-head">
        <el-icon><TrendCharts /></el-icon>
        <span>活动趋势</span>
        <span class="small muted">
          近 {{ days }} 天共 {{ trend.total_events || 0 }} 次操作 · 活跃 {{ trend.active_days || 0 }} 天
        </span>
        <div class="head-spacer" />
        <el-segmented
          :model-value="days"
          :options="[
            { label: '7 天', value: 7 },
            { label: '30 天', value: 30 },
            { label: '90 天', value: 90 },
          ]"
          size="small"
          @change="emit('change-days', $event)"
        />
      </div>
    </template>

    <el-skeleton v-if="loading && !bars.length" :rows="3" animated />

    <template v-else>
      <div class="trend-chart">
        <el-tooltip
          v-for="bar in bars"
          :key="bar.date"
          :content="`${bar.date} · ${bar.events} 次操作`"
          placement="top"
          :show-after="80"
        >
          <div class="trend-col">
            <div class="trend-bar" :class="{ 'is-empty': !bar.events }" :style="{ height: (bar.height || 3) + '%' }" />
          </div>
        </el-tooltip>
      </div>
      <div class="trend-axis small muted">
        <span>{{ bars.length ? bars[0].label : '' }}</span>
        <span>悬停柱体查看当日操作数</span>
        <span>{{ bars.length ? bars[bars.length - 1].label : '' }}</span>
      </div>
    </template>
  </el-card>
</template>

<style scoped>
.trend-chart {
  height: 112px;
  display: flex;
  align-items: flex-end;
  gap: 4px;
  padding: 10px 4px 4px;
  border-bottom: 1px solid var(--c-line-soft);
}

.trend-col {
  flex: 1;
  min-width: 2px;
  height: 100%;
  display: flex;
  align-items: flex-end;
  justify-content: center;
  cursor: pointer;
}

.trend-bar {
  width: 100%;
  max-width: 20px;
  border-radius: 5px 5px 2px 2px;
  background: linear-gradient(180deg, var(--accent-2) 0%, var(--accent) 100%);
  transition: transform 0.16s ease, filter 0.16s ease;
}

.trend-bar.is-empty {
  background: var(--bg-subtle);
}

.trend-col:hover .trend-bar:not(.is-empty) {
  filter: brightness(1.1);
  transform: scaleY(1.04);
  transform-origin: bottom;
}

.trend-axis {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-top: 8px;
}
</style>
