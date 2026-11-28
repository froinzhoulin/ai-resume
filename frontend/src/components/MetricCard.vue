<script setup>
/* 通用指标统计卡：基于 Element Plus Card + Statistic + 语义图标徽章构建。 */
import { ArrowRight } from '@element-plus/icons-vue'

defineProps({
  label: { type: String, required: true },
  value: { type: [String, Number], default: 0 },
  sub: { type: String, default: '' },
  icon: { type: [Object, Function], default: null },
  tone: { type: String, default: 'brand' }, // brand | ok | warn | violet
  clickable: { type: Boolean, default: false },
})

const emit = defineEmits(['click'])
</script>

<template>
  <el-card
    :shadow="clickable ? 'hover' : 'never'"
    class="metric-card"
    :class="{ 'is-clickable': clickable }"
    :role="clickable ? 'button' : undefined"
    :tabindex="clickable ? 0 : undefined"
    @click="clickable && emit('click')"
    @keydown.enter.prevent="clickable && emit('click')"
  >
    <div class="mc-inner">
      <div v-if="icon" class="mc-icon" :class="'tone-' + tone" aria-hidden="true">
        <el-icon :size="20"><component :is="icon" /></el-icon>
      </div>
      <div class="mc-body">
        <el-statistic
          :title="label"
          :value="typeof value === 'number' ? value : 0"
          :formatter="typeof value === 'number' ? undefined : () => String(value)"
          class="mc-stat"
        />
        <div v-if="sub" class="mc-sub">{{ sub }}</div>
      </div>
      <slot name="extra">
        <el-icon v-if="clickable" class="mc-arrow"><ArrowRight /></el-icon>
      </slot>
    </div>
  </el-card>
</template>

<style scoped>
.metric-card {
  height: 100%;
}

.metric-card :deep(.el-card__body) {
  padding: 16px 18px;
  height: 100%;
  display: flex;
  align-items: center;
}

.metric-card.is-clickable {
  cursor: pointer;
}

.mc-inner {
  display: flex;
  align-items: center;
  gap: 14px;
  width: 100%;
}

.mc-icon {
  width: 46px;
  height: 46px;
  flex: 0 0 46px;
  border-radius: 13px;
  display: grid;
  place-items: center;
}

.tone-brand {
  background: var(--c-brand-soft);
  color: var(--c-brand);
}

.tone-ok {
  background: var(--c-ok-soft);
  color: var(--c-ok);
}

.tone-warn {
  background: var(--c-warn-soft);
  color: var(--c-warn);
}

.tone-violet {
  background: #f3f0ff;
  color: #6d28d9;
}

.mc-body {
  min-width: 0;
  flex: 1;
}

.mc-stat :deep(.el-statistic__head) {
  margin-bottom: 2px;
  font-size: 12.5px;
  font-weight: 500;
}

.mc-stat :deep(.el-statistic__content) {
  font-size: 26px;
  line-height: 1.2;
}

.mc-sub {
  font-size: 12px;
  color: var(--c-ink-faint);
  margin-top: 3px;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.mc-arrow {
  color: var(--c-ink-faint);
  font-size: 15px;
  flex: none;
  transition: transform 0.16s ease, color 0.16s ease;
}

.metric-card.is-clickable:hover .mc-arrow {
  color: var(--c-brand);
  transform: translateX(2px);
}
</style>
