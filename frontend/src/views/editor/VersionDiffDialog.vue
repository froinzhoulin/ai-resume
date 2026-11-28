<script setup>
/* 多版本结构化可视化对比弹窗：支持任意两版本或与编辑器当前草稿对比，并可按模块局部合并回编辑器。 */
import { computed, ref, watch } from 'vue'
import { Check, DocumentCopy, Refresh, Switch } from '@element-plus/icons-vue'

import { api } from '../../api'
import { toast } from '../../stores/tasks'

const props = defineProps({
  modelValue: { type: Boolean, default: false },
  resumeId: { type: [Number, String], default: null },
  versions: { type: Array, default: () => [] },
  draftProfile: { type: Object, default: null },
  initialLeft: { type: [String, Number], default: '' },
})

const emit = defineEmits(['update:modelValue', 'merge-section'])

const leftSpec = ref('default')
const rightSpec = ref('draft')
const onlyChanged = ref(true)
const loading = ref(false)
const diffData = ref(null)

const sideOptions = computed(() => {
  const opts = []
  if (props.draftProfile) {
    opts.push({ label: '编辑器当前草稿（实时）', value: 'draft' })
  }
  opts.push({ label: '已保存主简历', value: 'current' })
  for (const v of props.versions || []) {
    opts.push({
      label: `版本：${v.name}${v.is_default ? '（默认）' : ''}`,
      value: String(v.id),
    })
  }
  return opts
})

const visibleSections = computed(() => {
  if (!diffData.value || !Array.isArray(diffData.value.sections)) return []
  if (!onlyChanged.value) return diffData.value.sections
  return diffData.value.sections.filter((s) => s.status !== 'unchanged')
})

const STATUS_META = {
  added: { label: '右侧新增', type: 'success' },
  removed: { label: '右侧移除', type: 'danger' },
  modified: { label: '内容变更', type: 'warning' },
  unchanged: { label: '无变化', type: 'info' },
}

function statusMeta(st) {
  return STATUS_META[st] || STATUS_META.unchanged
}

function swapSides() {
  const tmp = leftSpec.value
  leftSpec.value = rightSpec.value
  rightSpec.value = tmp
}

async function runDiff() {
  if (!props.resumeId) return
  loading.value = true
  const body = {
    left: leftSpec.value === 'draft' ? 'current' : leftSpec.value,
    right: rightSpec.value === 'draft' ? 'current' : rightSpec.value,
  }
  if (leftSpec.value === 'draft' && props.draftProfile) {
    body.left_profile = props.draftProfile
    body.left_label = '编辑器当前草稿'
  }
  if (rightSpec.value === 'draft' && props.draftProfile) {
    body.right_profile = props.draftProfile
    body.right_label = '编辑器当前草稿'
  }
  const res = await api(`/api/resumes/${props.resumeId}/versions/diff`, {
    method: 'POST',
    body,
  })
  loading.value = false
  if (!res.ok) {
    toast(res.error || '对比加载失败', 'err')
    return
  }
  diffData.value = res.data
}

function mergeRightSection(sec) {
  emit('merge-section', {
    key: sec.key,
    label: sec.label,
    value: sec.right_value,
    sourceLabel: (diffData.value && diffData.value.right_label) || '右侧版本',
  })
}

watch(
  () => props.modelValue,
  (open) => {
    if (!open) return
    if (props.initialLeft) {
      leftSpec.value = String(props.initialLeft)
      rightSpec.value = props.draftProfile ? 'draft' : 'current'
    } else if ((props.versions || []).length >= 1) {
      leftSpec.value = String(props.versions[0].id)
      rightSpec.value = props.draftProfile ? 'draft' : 'current'
    }
    runDiff()
  },
)

watch([leftSpec, rightSpec], () => {
  if (props.modelValue) runDiff()
})
</script>

<template>
  <el-dialog
    :model-value="modelValue"
    width="min(920px, 95vw)"
    align-center
    append-to-body
    @update:model-value="emit('update:modelValue', $event)"
  >
    <template #header>
      <div class="row">
        <el-icon style="color: var(--c-brand)"><DocumentCopy /></el-icon>
        <strong>简历多版本结构化对比与局部合并</strong>
        <el-tag v-if="diffData" size="small" :type="diffData.changed ? 'warning' : 'success'" effect="light">
          {{ diffData.changed ? `${diffData.changed_sections_count} 个模块有差异` : '两份内容完全一致' }}
        </el-tag>
      </div>
    </template>

    <div class="diff-bar">
      <el-select v-model="leftSpec" style="flex: 1; min-width: 210px">
        <el-option v-for="o in sideOptions" :key="'l-' + o.value" :label="'基准：' + o.label" :value="o.value" />
      </el-select>
      <el-button :icon="Switch" circle title="交换左右侧" @click="swapSides" />
      <el-select v-model="rightSpec" style="flex: 1; min-width: 210px">
        <el-option v-for="o in sideOptions" :key="'r-' + o.value" :label="'对比：' + o.label" :value="o.value" />
      </el-select>
      <el-switch v-model="onlyChanged" active-text="仅看差异" inactive-text="全部模块" />
      <el-button :icon="Refresh" :loading="loading" @click="runDiff">刷新</el-button>
    </div>

    <el-skeleton v-if="loading" :rows="7" animated class="mt-3" />

    <div v-else-if="diffData" class="mt-3">
      <div class="stats-strip small muted mb-3">
        <span>
          基准要点 <strong>{{ diffData.left_stats?.bullet_count ?? diffData.left_stats?.bullets ?? 0 }}</strong> 条（量化
          {{ diffData.left_stats?.quantified_bullets ?? 0 }}）
        </span>
        <span>→</span>
        <span>
          对比要点 <strong>{{ diffData.right_stats?.bullet_count ?? diffData.right_stats?.bullets ?? 0 }}</strong> 条（量化
          {{ diffData.right_stats?.quantified_bullets ?? 0 }}）
        </span>
      </div>

      <el-empty
        v-if="!visibleSections.length"
        :description="onlyChanged ? '两个版本内容完全一致，没有差异模块' : '暂无模块数据'"
        :image-size="60"
      />

      <el-scrollbar v-else max-height="60vh">
        <div class="sec-stack">
          <el-card v-for="sec in visibleSections" :key="sec.key" shadow="never" class="sec-card">
            <template #header>
              <div class="sec-head">
                <div class="row">
                  <strong>{{ sec.label }}</strong>
                  <el-tag size="small" :type="statusMeta(sec.status).type" effect="light">
                    {{ statusMeta(sec.status).label }}
                  </el-tag>
                </div>
                <el-button
                  v-if="sec.status !== 'unchanged' && rightSpec !== 'draft'"
                  size="small"
                  type="primary"
                  plain
                  :icon="Check"
                  @click="mergeRightSection(sec)"
                >
                  采用右侧「{{ sec.label }}」到编辑器
                </el-button>
              </div>
            </template>

            <div class="side-grid">
              <div class="side-col left-col">
                <div class="col-caption">{{ diffData.left_label }}</div>
                <pre v-if="(sec.left_lines || []).length" class="side-pre">{{ sec.left_lines.join('\n') }}</pre>
                <div v-else class="small muted">（空）</div>
              </div>
              <div class="side-col right-col">
                <div class="col-caption">{{ diffData.right_label }}</div>
                <pre v-if="(sec.right_lines || []).length" class="side-pre">{{ sec.right_lines.join('\n') }}</pre>
                <div v-else class="small muted">（空）</div>
              </div>
            </div>

            <details v-if="(sec.diff_lines || []).length" class="mt-2 small">
              <summary class="muted" style="cursor: pointer">展开行级 Unified Diff</summary>
              <div class="diff-lines mt-1">
                <div
                  v-for="(line, li) in sec.diff_lines"
                  :key="li"
                  class="diff-line"
                  :class="{
                    'is-add': line.startsWith('+') && !line.startsWith('+++'),
                    'is-del': line.startsWith('-') && !line.startsWith('---'),
                    'is-meta': line.startsWith('@@') || line.startsWith('+++') || line.startsWith('---'),
                  }"
                >
                  {{ line }}
                </div>
              </div>
            </details>
          </el-card>
        </div>
      </el-scrollbar>
    </div>

    <template #footer>
      <el-button @click="emit('update:modelValue', false)">关闭</el-button>
    </template>
  </el-dialog>
</template>

<style scoped>
.diff-bar {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
}

.stats-strip {
  display: flex;
  gap: 10px;
  align-items: center;
}

.sec-stack {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding-right: 4px;
}

.sec-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
}

.side-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 10px;
}

@media (max-width: 720px) {
  .side-grid {
    grid-template-columns: 1fr;
  }
}

.side-col {
  padding: 10px 12px;
  border-radius: 8px;
  background: var(--c-surface-2, #f8fafc);
  border: 1px solid var(--c-line-soft, #e2e8f0);
  min-width: 0;
}

.col-caption {
  font-size: 11.5px;
  font-weight: 600;
  color: var(--c-ink-3, #64748b);
  margin-bottom: 6px;
}

.side-pre {
  margin: 0;
  white-space: pre-wrap;
  word-break: break-word;
  font-family: inherit;
  font-size: 12.5px;
  line-height: 1.6;
}

.diff-lines {
  font-family: var(--font-mono, monospace);
  font-size: 12px;
  border-radius: 6px;
  padding: 8px;
  background: #0f172a;
  color: #e2e8f0;
  overflow-x: auto;
}

.diff-line {
  white-space: pre-wrap;
  word-break: break-word;
  padding: 1px 4px;
}

.diff-line.is-add {
  background: rgba(34, 197, 94, 0.2);
  color: #86efac;
}

.diff-line.is-del {
  background: rgba(239, 68, 68, 0.2);
  color: #fca5a5;
}

.diff-line.is-meta {
  color: #93c5fd;
}
</style>
