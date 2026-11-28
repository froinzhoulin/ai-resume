<script setup>
// 系统设置 · 备份与导出标签页：ZIP 备份、JSON 全量导出、在线恢复与导出记录清理。
import { ref } from 'vue'
import { ElMessageBox } from 'element-plus/es/components/message-box/index'
import { Delete, Document, Download, RefreshLeft, TopRight, Upload } from '@element-plus/icons-vue'

import { api } from '../../api'
import { toast } from '../../stores/tasks'

defineProps({
  backups: { type: Array, default: () => [] },
  exports: { type: Array, default: () => [] },
})

const emit = defineEmits(['refresh', 'restored'])

const backupResult = ref('')
const backingUp = ref(false)
const exportingJson = ref(false)
const restoring = ref(false)
const restoreInputRef = ref(null)
const restoreMode = ref('replace')

async function backup() {
  if (backingUp.value) return
  backingUp.value = true
  const res = await api('/api/backup', { method: 'POST' })
  backingUp.value = false
  if (!res.ok) {
    toast(res.error || '备份失败', 'err')
    return
  }
  backupResult.value = res.data.filename
  toast('已生成备份：' + res.data.filename, 'ok')
  emit('refresh')
}

async function exportJson() {
  if (exportingJson.value) return
  exportingJson.value = true
  const res = await api('/api/backup/export-json', { method: 'POST' })
  exportingJson.value = false
  if (!res.ok) {
    toast(res.error || '导出失败', 'err')
    return
  }
  backupResult.value = res.data.filename
  toast('已导出：' + res.data.filename, 'ok')
  emit('refresh')
}

async function restoreFromExisting(row) {
  if (!row || restoring.value) return
  try {
    await ElMessageBox.confirm(
      `确定用备份「${row.filename}」恢复数据吗？系统会在恢复前自动创建一份 pre-restore 安全备份，并保留本机已配置的 API Key。`,
      '确认恢复备份',
      { type: 'warning', confirmButtonText: '确认恢复', cancelButtonText: '取消' },
    )
  } catch {
    return
  }
  restoring.value = true
  const res = await api('/api/backup/restore', {
    method: 'POST',
    body: { filename: row.filename, mode: restoreMode.value, restore_config: true },
  })
  restoring.value = false
  if (!res.ok) {
    toast(res.error || '恢复失败', 'err')
    return
  }
  const c = (res.data && res.data.counts) || {}
  toast(
    `恢复成功（简历 ${c.resumes ?? 0} / 版本 ${c.versions ?? 0} / 岗位 ${c.jobs ?? 0} / 投递 ${c.applications ?? 0}），已留存安全备份 ${res.data.safety_backup || ''}`,
    'ok',
  )
  emit('restored')
}

function triggerRestoreUpload() {
  if (restoreInputRef.value) {
    restoreInputRef.value.value = ''
    restoreInputRef.value.click()
  }
}

async function onRestoreFilePicked(e) {
  const file = e && e.target && e.target.files && e.target.files[0]
  if (!file) return
  if (!/\.(zip|json)$/i.test(file.name)) {
    toast('仅支持 .zip 或 .json 格式的备份文件', 'err')
    return
  }
  try {
    await ElMessageBox.confirm(
      `即将从文件「${file.name}」${restoreMode.value === 'merge' && /\.json$/i.test(file.name) ? '合并导入' : '覆盖恢复'}数据。执行前会自动生成一份本地安全备份。是否继续？`,
      '上传恢复确认',
      { type: 'warning', confirmButtonText: '开始恢复', cancelButtonText: '取消' },
    )
  } catch {
    return
  }
  const fd = new FormData()
  fd.append('file', file)
  fd.append('mode', restoreMode.value)
  fd.append('restore_config', 'true')
  restoring.value = true
  const res = await api('/api/backup/restore', { method: 'POST', body: fd })
  restoring.value = false
  if (!res.ok) {
    toast(res.error || '上传恢复失败', 'err')
    return
  }
  if (res.data && res.data.kind === 'single_resume_json' && res.data.resume) {
    toast(`已导入单份简历：#${res.data.resume.id} ${res.data.resume.title}`, 'ok')
  } else {
    const c = (res.data && res.data.counts) || {}
    toast(
      `恢复完成（简历 ${c.resumes ?? 0} / 版本 ${c.versions ?? 0} / 岗位 ${c.jobs ?? 0} / 投递 ${c.applications ?? 0}）`,
      'ok',
    )
  }
  emit('restored')
}

async function deleteExportFile(filename) {
  const res = await api('/api/exports/' + encodeURIComponent(filename), { method: 'DELETE' })
  if (!res.ok) {
    toast(res.error || '删除失败', 'err')
    return
  }
  toast('已删除导出文件', 'ok')
  emit('refresh')
}

async function cleanup() {
  const res = await api('/api/maintenance/cleanup-exports?keep=200', { method: 'POST' })
  if (!res.ok) {
    toast(res.error || '清理失败', 'err')
    return
  }
  toast('已清理 ' + res.data.removed + ' 个旧文件', 'ok')
  emit('refresh')
}

function fmtTime(s) {
  return String(s || '').replace('T', ' ').slice(0, 16)
}

function kb(size) {
  return Math.round((size || 0) / 1024) + ' KB'
}
</script>

<template>
  <el-card class="block-card" shadow="never">
    <template #header>
      <div class="card-head">
        <el-icon class="card-head-icon"><Download /></el-icon>
        <span>数据备份与导出记录</span>
      </div>
    </template>

    <div class="form-actions-left">
      <el-button type="primary" :icon="Download" :loading="backingUp" @click="backup">
        {{ backingUp ? '正在备份…' : '立即备份（ZIP）' }}
      </el-button>
      <el-button :icon="Document" :loading="exportingJson" @click="exportJson">
        {{ exportingJson ? '正在导出…' : '导出全部数据（JSON）' }}
      </el-button>
      <el-button type="warning" plain :icon="Upload" :loading="restoring" @click="triggerRestoreUpload">
        {{ restoring ? '正在恢复…' : '上传备份恢复 / 导入 JSON' }}
      </el-button>
      <el-select v-model="restoreMode" size="default" style="width: 170px" title="JSON 恢复模式">
        <el-option label="JSON 覆盖恢复 (replace)" value="replace" />
        <el-option label="JSON 增量合并 (merge)" value="merge" />
      </el-select>
      <input
        ref="restoreInputRef"
        type="file"
        accept=".zip,.json"
        style="display: none"
        @change="onRestoreFilePicked"
      />
    </div>

    <el-alert
      v-if="backupResult"
      class="mt-3"
      type="success"
      show-icon
      :closable="false"
      title="备份文件已生成"
    >
      <el-link
        :href="'/backups/' + encodeURIComponent(backupResult)"
        target="_blank"
        rel="noopener noreferrer"
        type="primary"
        :icon="Download"
      >
        {{ backupResult }}
      </el-link>
    </el-alert>

    <div class="section-title mt-3">备份文件</div>
    <el-table v-if="backups.length" :data="backups" size="small" border stripe>
      <el-table-column label="备份文件" min-width="220">
        <template #default="{ row }">
          <span class="small mono">{{ row.filename }}</span>
        </template>
      </el-table-column>
      <el-table-column label="大小" width="100">
        <template #default="{ row }">
          <span class="small">{{ kb(row.size) }}</span>
        </template>
      </el-table-column>
      <el-table-column label="时间" width="150">
        <template #default="{ row }">
          <span class="small muted">{{ fmtTime(row.created_at) }}</span>
        </template>
      </el-table-column>
      <el-table-column label="操作" width="185" align="right">
        <template #default="{ row }">
          <div class="row end">
            <el-button
              size="small"
              type="warning"
              plain
              :icon="RefreshLeft"
              :loading="restoring"
              @click="restoreFromExisting(row)"
            >
              恢复
            </el-button>
            <el-button
              size="small"
              tag="a"
              :icon="Download"
              :href="'/backups/' + encodeURIComponent(row.filename)"
              target="_blank"
              rel="noopener noreferrer"
            >
              下载
            </el-button>
          </div>
        </template>
      </el-table-column>
    </el-table>
    <el-empty v-else description="还没有备份文件" :image-size="52" />

    <div class="section-title mt-3">导出的文件</div>
    <el-table v-if="exports.length" :data="exports" size="small" border stripe>
      <el-table-column label="文件" min-width="240">
        <template #default="{ row }">
          <span class="small">{{ row.display_name }}</span>
          <el-tag size="small" effect="plain" type="info" class="kind-tag">{{ row.kind }}</el-tag>
        </template>
      </el-table-column>
      <el-table-column label="大小" width="100">
        <template #default="{ row }">
          <span class="small">{{ kb(row.size) }}</span>
        </template>
      </el-table-column>
      <el-table-column label="操作" width="150" align="right">
        <template #default="{ row }">
          <div class="row end">
            <el-button
              size="small"
              tag="a"
              :icon="TopRight"
              :href="row.url"
              target="_blank"
              rel="noopener noreferrer"
            >
              打开
            </el-button>
            <el-popconfirm title="删除这个导出文件？" width="190" @confirm="deleteExportFile(row.filename)">
              <template #reference>
                <el-button size="small" type="danger" plain :icon="Delete" />
              </template>
            </el-popconfirm>
          </div>
        </template>
      </el-table-column>
    </el-table>
    <el-empty v-else description="还没有导出文件记录" :image-size="52" />

    <div class="mt-3">
      <el-popconfirm
        title="清理旧导出（保留最近 200 个）？"
        width="240"
        confirm-button-text="清理"
        cancel-button-text="取消"
        @confirm="cleanup"
      >
        <template #reference>
          <el-button size="small" :icon="Delete">清理旧导出（保留最近 200 个）</el-button>
        </template>
      </el-popconfirm>
    </div>
  </el-card>
</template>

<style scoped>
.block-card {
  margin-bottom: 12px;
}

.card-head {
  display: flex;
  align-items: center;
  gap: 8px;
}

.card-head-icon {
  color: var(--el-color-primary, #1f4e79);
  font-size: 15px;
}

.form-actions-left {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}

.section-title {
  font-size: 13px;
  font-weight: 650;
  color: var(--el-text-color-regular, #3d4a58);
  margin-bottom: 8px;
}

.kind-tag {
  margin-left: 6px;
}
</style>
