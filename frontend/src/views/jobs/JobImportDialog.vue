<script setup>
// 岗位库 JSON 批量导入弹窗。
import { ref } from 'vue'
import { Upload } from '@element-plus/icons-vue'

import { api } from '../../api'
import { toast } from '../../stores/tasks'

const visible = defineModel({ type: Boolean, default: false })
const emit = defineEmits(['imported'])

const importJson = ref('')
const importResult = ref(null)
const importing = ref(false)

async function doImport() {
  let items = null
  try {
    items = JSON.parse(importJson.value)
  } catch (e) {
    toast('JSON 解析失败：' + (e && e.message ? e.message : e), 'err')
    return
  }
  if (!Array.isArray(items)) {
    toast('请提供 JSON 数组', 'err')
    return
  }
  importing.value = true
  const res = await api('/api/jobs/import', { method: 'POST', body: { items, adapter: 'json' } })
  importing.value = false
  if (!res.ok) {
    toast(res.error || '批量导入失败', 'err')
    return
  }
  importResult.value = res.data
  toast(`导入完成：新增 ${res.data.created} 条，去重更新 ${res.data.updated} 条`, 'ok')
  emit('imported', res.data)
}
</script>

<template>
  <el-dialog
    v-model="visible"
    title="批量导入 JSON"
    width="min(660px, 94vw)"
    :close-on-click-modal="false"
    append-to-body
  >
    <p class="hint mt-0">
      粘贴 JSON 数组，自动按「公司 + 岗位 + 城市」去重；导入结果会写进岗位库并可继续手动编辑。
    </p>
    <pre class="raw">[
  {"company": "某公司", "title": "后端工程师", "city": "杭州", "salary": "30-50K",
   "url": "https://...", "raw_text": "岗位职责：…\n任职要求：…"}
]</pre>
    <el-input
      v-model="importJson"
      type="textarea"
      :rows="8"
      placeholder="粘贴 JSON 数组"
      class="mono"
    />

    <el-alert
      v-if="importResult"
      class="mt-3"
      type="success"
      show-icon
      :closable="false"
      :title="`导入完成：新增 ${importResult.created} 条，去重更新 ${importResult.updated} 条`"
    />
    <el-alert
      v-if="importResult && importResult.errors && importResult.errors.length"
      class="mt-3"
      type="error"
      show-icon
      :closable="false"
      title="部分条目未能导入"
    >
      <ul class="import-errors">
        <li v-for="(e, i) in importResult.errors" :key="i">{{ e }}</li>
      </ul>
    </el-alert>

    <template #footer>
      <el-button @click="visible = false">关闭</el-button>
      <el-button type="primary" :icon="Upload" :loading="importing" @click="doImport">
        {{ importing ? '导入中…' : '执行导入' }}
      </el-button>
    </template>
  </el-dialog>
</template>

<style scoped>
pre.raw {
  background: var(--el-fill-color-light, #fafbfd);
  border: 1px solid var(--el-border-color-lighter, #eef2f6);
  border-radius: 8px;
  padding: 8px 10px;
  overflow-x: auto;
  font-size: 12px;
  line-height: 1.6;
  margin: 8px 0;
}

.import-errors {
  margin: 6px 0 0 16px;
}
</style>
