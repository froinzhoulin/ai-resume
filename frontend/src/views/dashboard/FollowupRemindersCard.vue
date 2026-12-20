<script setup>
// 工作台总览 · 近期面试与跟进提醒卡片（支持一键导出 .ics 日历提醒与直达详情页）。
import { Bell, Calendar, Right } from '@element-plus/icons-vue'

import { toast } from '../../stores/tasks'
import { downloadFollowupIcs } from '../../utils/ics'

defineProps({
  items: { type: Array, default: () => [] },
})

const emit = defineEmits(['open'])

function dueBadge(row) {
  const d = row.days_until
  if (d === null || d === undefined) return { text: '待安排日期', type: 'info' }
  if (d < 0) return { text: `逾期 ${Math.abs(d)} 天`, type: 'danger' }
  if (d === 0) return { text: '今天到期', type: 'warning' }
  if (d === 1) return { text: '明天', type: 'warning' }
  if (d <= 7) return { text: `${d} 天后`, type: 'primary' }
  return { text: row.next_action_at.slice(0, 10), type: 'info' }
}

function onExportIcs(row) {
  if (!downloadFollowupIcs(row)) {
    toast('请先在投递详情中设置有效的「下一步时间」', 'warn')
    return
  }
  toast('已生成日历提醒 (.ics)，双击即可导入系统日历', 'ok')
}
</script>

<template>
  <el-card v-if="items.length" shadow="never" class="followup-card">
    <template #header>
      <div class="card-head">
        <span class="card-head-title tone-warn">
          <el-icon><Bell /></el-icon>
          待办跟进与面试提醒
        </span>
        <el-tag size="small" type="warning" effect="light" round>{{ items.length }} 项待跟进</el-tag>
      </div>
    </template>

    <div class="followup-list">
      <div
        v-for="item in items"
        :key="item.id"
        class="followup-item"
        :class="'is-' + (item.urgency || 'normal')"
        @click="emit('open', item.id)"
      >
        <div class="fi-main">
          <div class="fi-top">
            <strong class="fi-company">{{ item.company }}</strong>
            <span v-if="item.role" class="small muted">· {{ item.role }}</span>
            <el-tag size="small" effect="plain" type="info">{{ item.status_label }}</el-tag>
          </div>
          <div class="fi-action">{{ item.next_action }}</div>
        </div>
        <div class="fi-right" @click.stop>
          <el-tag size="small" :type="dueBadge(item).type" effect="light">
            {{ dueBadge(item).text }}
          </el-tag>
          <el-tooltip v-if="item.next_action_at" content="导出 .ics 日历提醒" placement="top">
            <el-button
              size="small"
              text
              :icon="Calendar"
              :aria-label="`导出 ${item.company} ${item.role} 的日历提醒`"
              @click="onExportIcs(item)"
            />
          </el-tooltip>
          <el-tooltip :content="item.next_action_at ? '查看投递详情' : '前往投递详情设置提醒日期'" placement="top">
            <el-button
              size="small"
              text
              type="primary"
              :icon="Right"
              :aria-label="`查看 ${item.company} ${item.role} 的投递详情`"
              @click="emit('open', item.id)"
            />
          </el-tooltip>
        </div>
      </div>
    </div>
  </el-card>
</template>

<style scoped>
.card-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.followup-list {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(300px, 1fr));
  gap: 10px;
}

.followup-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 11px 14px;
  border-radius: 10px;
  border: 1px solid var(--c-line-soft);
  background: var(--c-surface-2);
  cursor: pointer;
  transition: border-color 0.16s ease, background 0.16s ease, transform 0.14s ease;
}

.followup-item:hover {
  border-color: color-mix(in srgb, var(--accent) 35%, var(--border));
  background: color-mix(in srgb, var(--accent) 6%, var(--bg-panel));
  transform: translateY(-1px);
}

.followup-item.is-overdue {
  border-left: 3px solid var(--c-danger);
}

.followup-item.is-soon {
  border-left: 3px solid var(--c-warn);
}

.fi-main {
  min-width: 0;
  flex: 1;
}

.fi-top {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}

.fi-company {
  font-size: 13.5px;
  color: var(--c-ink);
}

.fi-action {
  margin-top: 4px;
  font-size: 12.5px;
  color: var(--c-ink-2);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.fi-right {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  flex: none;
}

@media (max-width: 560px) {
  .followup-list {
    grid-template-columns: 1fr;
  }
}
</style>
