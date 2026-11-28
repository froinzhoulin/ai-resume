<script setup>
/* 统一现代页头组件：Element Plus Tag + Space + 图标徽章。 */
defineProps({
  title: { type: String, required: true },
  subtitle: { type: String, default: '' },
  icon: { type: [Object, Function], default: null },
  badge: { type: String, default: '' },
  badgeType: { type: String, default: 'info' },
})
</script>

<template>
  <header class="page-header">
    <div class="ph-left">
      <div v-if="icon" class="ph-icon" aria-hidden="true">
        <el-icon :size="19"><component :is="icon" /></el-icon>
      </div>
      <div class="ph-copy">
        <div class="ph-title-row">
          <h1 class="ph-title">{{ title }}</h1>
          <el-tag v-if="badge" size="small" :type="badgeType" effect="light" round>
            {{ badge }}
          </el-tag>
          <slot name="meta" />
        </div>
        <p v-if="subtitle" class="ph-sub">{{ subtitle }}</p>
      </div>
    </div>
    <el-space v-if="$slots.actions" :size="8" wrap class="ph-actions">
      <slot name="actions" />
    </el-space>
  </header>
</template>

<style scoped>
.page-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  flex-wrap: wrap;
  margin-bottom: 18px;
}

.ph-left {
  display: flex;
  align-items: center;
  gap: 12px;
  min-width: 0;
}

.ph-icon {
  width: 42px;
  height: 42px;
  flex: 0 0 42px;
  border-radius: 12px;
  display: grid;
  place-items: center;
  background: linear-gradient(135deg, var(--c-brand-soft) 0%, #dceaf8 100%);
  color: var(--c-brand);
  border: 1px solid var(--c-brand-line);
  box-shadow: 0 2px 6px rgba(31, 78, 121, 0.08);
}

.ph-copy {
  min-width: 0;
}

.ph-title-row {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.ph-title {
  margin: 0;
  font-size: 20px;
  font-weight: 700;
  letter-spacing: -0.02em;
  color: var(--c-ink);
  line-height: 1.3;
}

.ph-sub {
  margin: 3px 0 0;
  font-size: 13px;
  color: var(--c-ink-soft);
  line-height: 1.5;
}

@media (max-width: 640px) {
  .ph-icon {
    width: 36px;
    height: 36px;
    flex-basis: 36px;
    border-radius: 10px;
  }

  .ph-title {
    font-size: 18px;
  }
}
</style>
