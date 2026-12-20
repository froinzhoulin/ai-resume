<script setup>
/* Bento 玻璃 KPI 卡：等宽数字 + 语义图标徽章；hero 变体带双径向光晕。 */
import { ArrowRight } from '@element-plus/icons-vue'

defineProps({
  label: { type: String, required: true },
  value: { type: [String, Number], default: 0 },
  sub: { type: String, default: '' },
  icon: { type: [Object, Function], default: null },
  tone: { type: String, default: 'brand' }, // brand | ok | warn | violet
  clickable: { type: Boolean, default: false },
  hero: { type: Boolean, default: false },
})

const emit = defineEmits(['click'])
</script>

<template>
  <el-card
    :shadow="clickable ? 'hover' : 'never'"
    class="metric-card"
    :class="[{ 'is-clickable': clickable }, { 'hero-main': hero }]"
    :role="clickable ? 'button' : undefined"
    :tabindex="clickable ? 0 : undefined"
    @click="clickable && emit('click')"
    @keydown.enter.prevent="clickable && emit('click')"
  >
    <div class="mc-inner">
      <div v-if="icon" class="mc-icon" :class="'tone-' + tone" aria-hidden="true">
        <el-icon :size="18"><component :is="icon" /></el-icon>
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
  background: var(--bg-panel);
}

.metric-card.hero-main {
  background:
    radial-gradient(130% 110% at 0% 0%, var(--glow-1) 0%, transparent 66%),
    radial-gradient(90% 90% at 100% 100%, var(--glow-2) 0%, transparent 65%),
    var(--bg-panel);
  border-color: color-mix(in srgb, var(--accent) 36%, var(--border));
}

.metric-card :deep(.el-card__body) {
  padding: 15px 17px;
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
  gap: 12px;
  width: 100%;
}

.mc-icon {
  width: 38px;
  height: 38px;
  flex: 0 0 38px;
  border-radius: 10px;
  display: grid;
  place-items: center;
  border: 1px solid transparent;
}

.tone-brand {
  background: var(--accent-weak);
  color: var(--accent-fg);
  border-color: color-mix(in srgb, var(--accent) 22%, transparent);
}

.tone-ok {
  background: var(--ok-bg);
  color: var(--ok);
  border-color: color-mix(in srgb, var(--ok) 22%, transparent);
}

.tone-warn {
  background: var(--warn-bg);
  color: var(--warn);
  border-color: color-mix(in srgb, var(--warn) 22%, transparent);
}

.tone-violet {
  background: color-mix(in srgb, #9333ea 12%, transparent);
  color: #9333ea;
  border-color: color-mix(in srgb, #9333ea 22%, transparent);
}

:root[data-theme='dark'] .tone-violet {
  color: #c084fc;
}

.mc-body {
  min-width: 0;
  flex: 1;
}

.mc-stat :deep(.el-statistic__head) {
  margin-bottom: 1px;
  font-size: 12px;
  font-weight: 500;
  color: var(--fg-muted);
}

.mc-stat :deep(.el-statistic__content) {
  font-size: 28px;
  font-weight: 800;
  line-height: 1.15;
  font-family: var(--font-mono);
  font-variant-numeric: tabular-nums;
  letter-spacing: -0.025em;
  color: var(--fg);
}

.mc-sub {
  font-size: 12px;
  color: var(--fg-muted);
  margin-top: 3px;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.mc-arrow {
  color: var(--fg-muted);
  font-size: 14px;
  flex: none;
  transition: transform 0.16s ease, color 0.16s ease;
}

.metric-card.is-clickable:hover .mc-arrow {
  color: var(--accent-fg);
  transform: translateX(2px);
}
</style>
