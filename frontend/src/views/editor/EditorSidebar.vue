<script setup>
/* 编辑器右侧辅助栏：Element Plus Card + Statistic + Progress + Scrollbar + Timeline。 */
import { computed } from 'vue'
import {
  Clock,
  DataAnalysis,
  Document,
  Download,
  Histogram,
  MagicStick,
} from '@element-plus/icons-vue'

const props = defineProps({
  stats: { type: Object, default: null },
  templates: { type: Array, default: () => [] },
  expTemplate: { type: String, default: 'cn_pro' },
  expLang: { type: String, default: 'zh' },
  saveOnExport: { type: Boolean, default: false },
  exporting: { type: Boolean, default: false },
  exportResult: { type: Object, default: null },
  jdText: { type: String, default: '' },
  keepRatio: { type: Number, default: 0.7 },
  tailorApply: { type: Boolean, default: false },
  tailoring: { type: Boolean, default: false },
  tailorResult: { type: Object, default: null },
  events: { type: Array, default: () => [] },
})

const emit = defineEmits([
  'update:expTemplate',
  'update:expLang',
  'update:saveOnExport',
  'update:jdText',
  'update:keepRatio',
  'update:tailorApply',
  'export',
  'tailor',
  'analyze',
])

const compColor = computed(() => {
  const v = (props.stats && props.stats.completeness) || 0
  if (v >= 75) return '#15803d'
  if (v >= 45) return '#b45309'
  return '#be123c'
})

const quantColor = computed(() => {
  const v = (props.stats && props.stats.quantified_rate) || 0
  if (v >= 60) return '#15803d'
  if (v >= 30) return '#b45309'
  return '#be123c'
})
</script>

<template>
  <div class="rail-stack">
    <!-- 1. 结构体检 -->
    <el-card shadow="never">
      <template #header>
        <div class="card-head">
          <el-icon><Histogram /></el-icon>
          <span>结构体检</span>
        </div>
      </template>

      <div v-if="stats" class="health-body">
        <div class="health-bar">
          <div class="spread small">
            <span class="muted">信息完整度</span>
            <strong class="num">{{ stats.completeness ?? 0 }}%</strong>
          </div>
          <el-progress :percentage="Number(stats.completeness || 0)" :stroke-width="7" :show-text="false" :color="compColor" />
        </div>
        <div class="health-bar">
          <div class="spread small">
            <span class="muted">要点量化率</span>
            <strong class="num">{{ stats.quantified_rate ?? 0 }}%</strong>
          </div>
          <el-progress :percentage="Number(stats.quantified_rate || 0)" :stroke-width="7" :show-text="false" :color="quantColor" />
        </div>

        <div class="mini-grid mt-2">
          <el-card shadow="never" class="mini-stat-card">
            <el-statistic title="工作经历" :value="Number(stats.experience_count || 0)" />
          </el-card>
          <el-card shadow="never" class="mini-stat-card">
            <el-statistic title="项目" :value="Number(stats.project_count || 0)" />
          </el-card>
          <el-card shadow="never" class="mini-stat-card">
            <el-statistic title="要点" :value="Number(stats.bullet_count || 0)" />
          </el-card>
          <el-card shadow="never" class="mini-stat-card">
            <el-statistic title="总字数" :value="Number(stats.char_count || 0)" />
          </el-card>
        </div>
      </div>
      <el-empty v-else description="保存简历后自动计算结构体检" :image-size="54" />
    </el-card>

    <!-- 2. 导出 PDF / Word -->
    <el-card shadow="never">
      <template #header>
        <div class="card-head">
          <el-icon><Download /></el-icon>
          <span>导出简历文件</span>
        </div>
      </template>

      <el-form label-position="top">
        <el-row :gutter="10">
          <el-col :span="14">
            <el-form-item label="版式模板">
              <el-select
                :model-value="expTemplate"
                style="width: 100%"
                @update:model-value="emit('update:expTemplate', $event)"
              >
                <el-option v-for="t in templates" :key="t.id" :label="t.label || t.name || t.id" :value="t.id" />
              </el-select>
            </el-form-item>
          </el-col>
          <el-col :span="10">
            <el-form-item label="语言">
              <el-select
                :model-value="expLang"
                style="width: 100%"
                @update:model-value="emit('update:expLang', $event)"
              >
                <el-option label="中文" value="zh" />
                <el-option label="English" value="en" />
              </el-select>
            </el-form-item>
          </el-col>
        </el-row>
      </el-form>

      <div class="row">
        <el-button type="primary" :icon="Download" :loading="exporting" @click="emit('export', 'pdf')">
          导出 PDF
        </el-button>
        <el-button :icon="Document" :loading="exporting" @click="emit('export', 'docx')">
          导出 Word
        </el-button>
      </div>

      <div class="mt-2">
        <el-checkbox
          :model-value="saveOnExport"
          @update:model-value="emit('update:saveOnExport', $event)"
        >
          导出时同时保存命名版本快照
        </el-checkbox>
      </div>

      <el-alert v-if="exportResult" type="success" show-icon :closable="false" class="mt-3">
        <template #title>
          <div class="spread">
            <span>导出成功</span>
            <el-link
              :href="exportResult.url"
              type="primary"
              target="_blank"
              rel="noopener noreferrer"
              :icon="Download"
            >
              下载文件
            </el-link>
          </div>
        </template>
        <div class="small muted">
          {{ exportResult.filename }}
          <template v-if="exportResult.pages"> · {{ exportResult.pages }} 页</template>
        </div>
      </el-alert>
    </el-card>

    <!-- 3. JD 动态裁剪 -->
    <el-card shadow="never">
      <template #header>
        <div class="card-head">
          <el-icon><MagicStick /></el-icon>
          <span>按 JD 动态裁剪</span>
        </div>
      </template>

      <el-input
        :model-value="jdText"
        type="textarea"
        :rows="3"
        placeholder="粘贴目标岗位 JD，按相关性自动重排并精简经历要点…"
        @update:model-value="emit('update:jdText', $event)"
      />

      <div class="ratio-row mt-3">
        <div class="spread small">
          <span class="muted">要点保留比例</span>
          <strong class="num">{{ Math.round(keepRatio * 100) }}%</strong>
        </div>
        <el-slider
          :model-value="keepRatio"
          :min="0.3"
          :max="1"
          :step="0.05"
          :show-tooltip="false"
          @update:model-value="emit('update:keepRatio', $event)"
        />
      </div>

      <div class="mt-1">
        <el-checkbox
          :model-value="tailorApply"
          @update:model-value="emit('update:tailorApply', $event)"
        >
          裁剪后直接回填到编辑器
        </el-checkbox>
      </div>

      <div class="row mt-3">
        <el-button type="primary" plain :icon="MagicStick" :loading="tailoring" @click="emit('tailor')">
          生成裁剪方案
        </el-button>
        <el-button :icon="DataAnalysis" @click="emit('analyze')">完整诊断</el-button>
      </div>

      <el-alert v-if="tailorResult" type="info" show-icon :closable="false" class="mt-3">
        <template #title>
          匹配分 {{ tailorResult.match_before }} → <strong>{{ tailorResult.match_after }}</strong>
        </template>
        <div class="small">
          要点 {{ (tailorResult.before && tailorResult.before.bullet_count) ?? '-' }} →
          {{ (tailorResult.after && tailorResult.after.bullet_count) ?? '-' }} 条
        </div>
      </el-alert>
    </el-card>

    <!-- 4. 最近操作日志 -->
    <el-card v-if="events.length" shadow="never">
      <template #header>
        <div class="card-head">
          <el-icon><Clock /></el-icon>
          <span>操作记录（{{ events.length }}）</span>
        </div>
      </template>
      <el-scrollbar max-height="180px">
        <el-timeline class="events-timeline">
          <el-timeline-item
            v-for="ev in events.slice(0, 12)"
            :key="ev.id"
            :timestamp="String(ev.created_at || '').replace('T', ' ').slice(0, 16)"
            placement="top"
          >
            <span class="small">{{ ev.message }}</span>
          </el-timeline-item>
        </el-timeline>
      </el-scrollbar>
    </el-card>
  </div>
</template>

<style scoped>
.rail-stack {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.health-body {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.health-bar {
  display: flex;
  flex-direction: column;
  gap: 5px;
}

.mini-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 6px;
}

.mini-stat-card {
  background: var(--c-surface-2);
  text-align: center;
}

.mini-stat-card :deep(.el-card__body) {
  padding: 8px 4px;
}

.mini-stat-card :deep(.el-statistic__head) {
  font-size: 11px;
  margin-bottom: 2px;
}

.mini-stat-card :deep(.el-statistic__content) {
  font-size: 16px;
}

.events-timeline {
  padding-left: 2px;
  padding-right: 4px;
}
</style>
