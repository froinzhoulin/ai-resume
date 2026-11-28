<script setup>
/* 简历历史版本管理卡片（含一键可视化结构对比入口）。 */
import { Delete, Document, DocumentCopy, Download, Files, Finished, Refresh, Star } from '@element-plus/icons-vue'

const props = defineProps({
  versions: { type: Array, default: () => [] },
  templates: { type: Array, default: () => [] },
  versionName: { type: String, default: '' },
  verTemplate: { type: String, default: 'cn_pro' },
  verLang: { type: String, default: 'zh' },
  savingVersion: { type: Boolean, default: false },
  activeVersionId: { type: [Number, String], default: null },
})

const emit = defineEmits([
  'update:versionName',
  'update:verTemplate',
  'update:verLang',
  'save-version',
  'load-version',
  'set-default',
  'export-version',
  'delete-version',
  'compare-version',
])

function templateName(id) {
  const hit = props.templates.find((t) => t.id === id)
  return hit ? hit.label || hit.name || hit.id : id || 'cn_pro'
}

function versionTime(v) {
  return String(v.created_at || '').replace('T', ' ').slice(0, 16)
}
</script>

<template>
  <el-card shadow="never">
    <template #header>
      <div class="card-head">
        <el-icon><Files /></el-icon>
        <span>版本快照管理（{{ versions.length }}）</span>
        <span class="small muted">投递不同岗位时可分别留存快照</span>
        <el-button
          v-if="versions.length"
          size="small"
          type="primary"
          plain
          :icon="DocumentCopy"
          style="margin-left: auto"
          @click="emit('compare-version', null)"
        >
          多版本对比 / 合并
        </el-button>
      </div>
    </template>

    <div class="ver-bar mb-3">
      <el-input
        :model-value="versionName"
        placeholder="输入版本名称，如：投递字节后端-精简版"
        style="flex: 1; min-width: 200px"
        @update:model-value="emit('update:versionName', $event)"
      />
      <el-select
        :model-value="verTemplate"
        style="width: 170px"
        @update:model-value="emit('update:verTemplate', $event)"
      >
        <el-option v-for="t in templates" :key="t.id" :label="t.label || t.name || t.id" :value="t.id" />
      </el-select>
      <el-select
        :model-value="verLang"
        style="width: 100px"
        @update:model-value="emit('update:verLang', $event)"
      >
        <el-option label="中文" value="zh" />
        <el-option label="English" value="en" />
      </el-select>
      <el-button type="primary" plain :icon="Finished" :loading="savingVersion" @click="emit('save-version')">
        存为新版本
      </el-button>
    </div>

    <el-table v-if="versions.length" :data="versions" size="small" stripe>
      <el-table-column label="版本名称" min-width="180">
        <template #default="{ row }">
          <div class="row">
            <strong>{{ row.name }}</strong>
            <el-tag v-if="row.is_default" size="small" type="success" effect="light">默认</el-tag>
            <el-tag v-if="String(activeVersionId) === String(row.id)" size="small" type="warning" effect="light">
              当前已载入
            </el-tag>
          </div>
          <div v-if="row.note" class="small muted">{{ row.note }}</div>
        </template>
      </el-table-column>
      <el-table-column label="模板" width="150" show-overflow-tooltip>
        <template #default="{ row }">
          <span class="small">{{ templateName(row.template) }}</span>
        </template>
      </el-table-column>
      <el-table-column label="创建时间" width="142">
        <template #default="{ row }">
          <span class="small muted num">{{ versionTime(row) }}</span>
        </template>
      </el-table-column>
      <el-table-column label="操作" min-width="330" align="right">
        <template #default="{ row }">
          <div class="row end">
            <el-button size="small" text type="primary" :icon="DocumentCopy" @click="emit('compare-version', row)">
              对比
            </el-button>
            <el-button size="small" text type="primary" :icon="Refresh" @click="emit('load-version', row)">
              载入
            </el-button>
            <el-button
              v-if="!row.is_default"
              size="small"
              text
              :icon="Star"
              @click="emit('set-default', row)"
            >
              设默认
            </el-button>
            <el-button size="small" text :icon="Download" @click="emit('export-version', row, 'pdf')">
              PDF
            </el-button>
            <el-button size="small" text :icon="Document" @click="emit('export-version', row, 'docx')">
              Word
            </el-button>
            <el-button size="small" text type="danger" :icon="Delete" @click="emit('delete-version', row)">
              删除
            </el-button>
          </div>
        </template>
      </el-table-column>
    </el-table>
    <el-empty v-else description="暂无历史版本，保存当前简历后可随时打快照" :image-size="56" />
  </el-card>
</template>

<style scoped>
.ver-bar {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
}
</style>
