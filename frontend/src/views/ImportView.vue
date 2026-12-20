<script setup>
// 简历导入：支持文字型 PDF / 扫描件 OCR / 直接粘贴文本。
import { computed, onUnmounted, ref } from 'vue'
import { Delete, Document, MagicStick, Upload, UploadFilled, View } from '@element-plus/icons-vue'

import { api } from '../api'
import PageHeader from '../components/PageHeader.vue'
import { MAX_UPLOAD_BYTES, MAX_UPLOAD_MB, SUPPORTED_RESUME_ACCEPT, SUPPORTED_RESUME_EXT_RE } from '../constants'
import { pollTask, taskState, toast } from '../stores/tasks'
import MiscImportPreview from './parts/MiscImportPreview.vue'

const picked = ref(null)
const uploadRef = ref(null)
const title = ref('')
const busy = ref(false)
const result = ref(null)
const taskId = ref('')
const creating = ref(false)
const pasteText = ref('')
const createOnPaste = ref(true)
const useLlmParse = ref(false)

let pollAbort = null

function onFileChange(uploadFile) {
  const raw = uploadFile && uploadFile.raw
  if (!raw) return
  if (!SUPPORTED_RESUME_EXT_RE.test(raw.name)) {
    toast('仅支持上传 PDF / Word (.docx) / Markdown (.md) / TXT / JSON 文件', 'err')
    clearPicked()
    return
  }
  if (raw.size > MAX_UPLOAD_BYTES) {
    toast(`文件体积不能超过 ${MAX_UPLOAD_MB}MB`, 'err')
    clearPicked()
    return
  }
  picked.value = raw
}

function clearPicked() {
  picked.value = null
  if (uploadRef.value && uploadRef.value.clearFiles) uploadRef.value.clearFiles()
}

const pickedLabel = computed(() =>
  picked.value ? `${picked.value.name}（${Math.round(picked.value.size / 1024)} KB）` : '',
)

const currentTask = computed(() => (taskId.value ? taskState.tasks[taskId.value] : null))
const taskProgress = computed(() => Math.max(4, Math.round((currentTask.value && currentTask.value.progress) || 0)))

async function importSync(formData, createLabel) {
  busy.value = true
  taskId.value = ''
  result.value = null
  const res = await api('/api/resumes/import', { method: 'POST', body: formData })
  busy.value = false
  if (!res.ok) {
    toast(res.error || '解析失败', 'err')
    return
  }
  result.value = res.data
  if (res.data.reused) toast(`已使用上次导入的简历 #${res.data.resume.id}`, 'ok')
  else if (res.data.resume) toast(`已保存为简历 #${res.data.resume.id}（${createLabel}）`, 'ok')
  else toast('解析完成，请核对预览后确认创建', 'ok')
}

function uploadPreview() {
  if (!picked.value) {
    toast('请先选择简历文件', 'err')
    return
  }
  const fd = new FormData()
  fd.append('file', picked.value)
  fd.append('create', 'false')
  fd.append('title', title.value.trim())
  fd.append('use_llm', useLlmParse.value ? 'true' : 'false')
  importSync(fd, '预览')
}

function parsePaste(create) {
  const value = pasteText.value.trim()
  if (!value) {
    toast('请先粘贴简历文本', 'err')
    return
  }
  const fd = new FormData()
  fd.append('text', value)
  fd.append('create', create ? 'true' : 'false')
  fd.append('title', title.value.trim())
  fd.append('use_llm', useLlmParse.value ? 'true' : 'false')
  importSync(fd, '粘贴')
}

async function uploadSave() {
  if (!picked.value) {
    toast('请先选择简历文件', 'err')
    return
  }
  busy.value = true
  result.value = null
  taskId.value = ''
  const fd = new FormData()
  fd.append('file', picked.value)
  fd.append('create', 'true')
  fd.append('title', title.value.trim())
  fd.append('use_llm', useLlmParse.value ? 'true' : 'false')
  const res = await api('/api/resumes/import/async', { method: 'POST', body: fd })
  if (!res.ok) {
    busy.value = false
    toast(res.error || '任务提交失败', 'err')
    return
  }
  taskId.value = res.data.task_id
  pollAbort = new AbortController()
  const task = await pollTask(taskId.value, { timeout: 300000, signal: pollAbort.signal })
  pollAbort = null
  busy.value = false
  taskId.value = ''
  if (!task || task.status !== 'done') {
    if (task !== null) toast('解析任务' + (task && task.error ? '失败：' + task.error : '超时或被中断'), 'err')
    return
  }
  result.value = task.result || {}
  if (result.value.reused) toast(`已使用上次导入的简历 #${result.value.resume.id}`, 'ok')
  else if (!result.value.resume) toast('解析完成，但未创建简历（解析结果为空）', 'err')
}

async function createFromPreview() {
  const data = result.value
  if (!data || !data.profile || creating.value) return
  creating.value = true
  const name = String((data.profile.basics && data.profile.basics.name) || '').trim()
  const res = data.import_receipt
    ? await api('/api/resumes/import/confirm', {
        method: 'POST',
        body: {
          receipt: data.import_receipt,
          title: title.value.trim(),
          profile: data.profile,
          source: data.source || 'text',
          confidence: data.confidence || 0,
        },
      })
    : await api('/api/resumes', {
        method: 'POST',
        body: {
          title: title.value.trim() || (name ? `${name}的简历` : '导入的简历'),
          profile: data.profile,
          lang: 'zh',
          tags: ['导入'],
        },
      })
  creating.value = false
  if (!res.ok) {
    toast(res.error || '创建简历失败', 'err')
    return
  }
  const resume = data.import_receipt ? res.data.resume : res.data
  const reused = Boolean(data.import_receipt && res.data.reused)
  result.value = { ...data, resume, reused }
  toast(reused ? `已使用上次导入的简历 #${resume.id}` : `已创建简历 #${resume.id}`, 'ok')
}

const previewConfidence = computed(() =>
  result.value && result.value.confidence !== undefined ? result.value.confidence : null,
)
const previewUnmatched = computed(() => (result.value && result.value.unmatched) || [])
const previewWarnings = computed(() => (result.value && result.value.warnings) || [])
const previewSource = computed(() => {
  if (!result.value) return ''
  const map = {
    text: '纯文本 / 粘贴',
    ocr: 'OCR 识别',
    docx: 'Word 文档 (.docx)',
    markdown: 'Markdown (.md)',
    json: '结构化 JSON',
    text_layer: 'PDF 文本层',
  }
  const base = map[result.value.source] || 'PDF 文本层'
  return result.value.parser === 'llm' ? `${base} + AI 智能结构化` : base
})

onUnmounted(() => {
  if (pollAbort) pollAbort.abort()
})
</script>

<template>
  <div class="spa-page import-page">
    <PageHeader
      title="导入简历"
      subtitle="支持 PDF、Word (.docx)、Markdown (.md)、JSON 多格式提取，可选开启 AI 智能结构化纠偏"
      :icon="Upload"
    >
      <template #actions>
        <el-switch v-model="useLlmParse" active-text="启用 AI 智能结构化纠偏" inactive-text="本地启发式解析" />
      </template>
    </PageHeader>

    <el-row :gutter="16" class="stack-row">
      <el-col :xs="24" :lg="13">
        <div class="left-stack">
          <el-card shadow="never">
            <template #header>
              <div class="card-head">
                <el-icon><UploadFilled /></el-icon>
                <span>方式一：上传简历文件（PDF / Word / Markdown / JSON）</span>
              </div>
            </template>

            <el-upload
              ref="uploadRef"
              class="pdf-upload"
              drag
              :auto-upload="false"
              :show-file-list="false"
              accept=".pdf,.docx,.md,.markdown,.txt,.json,application/pdf"
              :on-change="onFileChange"
            >
              <el-icon class="el-icon--upload"><UploadFilled /></el-icon>
              <div class="el-upload__text">把 PDF / Word / Markdown / JSON 拖到这里，或 <em>点击选择文件</em></div>
              <template #tip>
                <div class="small muted mt-1">支持单文件 ≤ 12MB；原件解析完成后自动清理，不留存服务器</div>
              </template>
            </el-upload>

            <div v-if="picked" class="picked-row">
              <el-tag type="primary" effect="light">
                <el-icon><Document /></el-icon> {{ pickedLabel }}
              </el-tag>
              <el-button size="small" text type="danger" :icon="Delete" @click="clearPicked">移除</el-button>
            </div>

            <el-form label-position="top" class="mt-3" @submit.prevent="uploadSave">
              <el-form-item label="简历名称（可选）">
                <el-input v-model="title" placeholder="保存入库时的简历名称，留空将自动命名" />
              </el-form-item>
              <div class="row end">
                <el-button :disabled="busy" :icon="View" @click="uploadPreview">仅解析预览</el-button>
                <el-button type="primary" :loading="busy" :icon="Upload" @click="uploadSave">
                  解析并保存（后台任务）
                </el-button>
              </div>
            </el-form>
          </el-card>

          <el-card shadow="never">
            <template #header>
              <div class="card-head">
                <el-icon><MagicStick /></el-icon>
                <span>方式二：粘贴简历文本</span>
              </div>
            </template>

            <el-form label-position="top" @submit.prevent="parsePaste(createOnPaste)">
              <el-form-item label="简历全文">
                <el-input
                  v-model="pasteText"
                  type="textarea"
                  :rows="9"
                  placeholder="从 Word / PDF / 网页复制简历全文粘贴到这里…"
                />
              </el-form-item>
              <div class="spread">
                <el-switch v-model="createOnPaste" active-text="解析后直接保存入库" />
                <el-button type="primary" :loading="busy" :icon="MagicStick" @click="parsePaste(createOnPaste)">
                  解析文本
                </el-button>
              </div>
            </el-form>
          </el-card>
        </div>
      </el-col>

      <el-col :xs="24" :lg="11">
        <el-card shadow="never" class="result-card">
          <template #header>
            <div class="card-head">
              <el-icon><Document /></el-icon>
              <span>解析预览</span>
              <div class="head-spacer" />
              <el-tag v-if="result && result.resume" size="small" effect="light" type="success">
                已入库 #{{ result.resume.id }}
              </el-tag>
            </div>
          </template>

          <div v-if="currentTask" class="mb-3">
            <div class="small muted mb-1">后台解析中：{{ currentTask.message || '排队中…' }}</div>
            <el-progress :percentage="taskProgress" :stroke-width="7" />
          </div>

          <el-skeleton v-else-if="busy" :rows="6" animated />

          <template v-else-if="result">
            <div class="row mb-3">
              <el-tag :type="previewConfidence >= 70 ? 'success' : 'warning'" effect="light">
                置信度 {{ previewConfidence ?? '-' }}%
              </el-tag>
              <el-tag type="info" effect="plain">来源：{{ previewSource }}</el-tag>
              <el-tag v-if="previewUnmatched.length" type="warning" effect="plain">
                {{ previewUnmatched.length }} 行未归类
              </el-tag>
            </div>

            <el-alert
              v-if="previewWarnings.length"
              class="mb-3"
              type="warning"
              show-icon
              :closable="false"
              :title="`解析提示（${previewWarnings.length} 条）`"
            >
              <ul class="spa-ul small">
                <li v-for="(w, i) in previewWarnings" :key="i">{{ w }}</li>
              </ul>
            </el-alert>

            <MiscImportPreview :data="result" :creating="creating" @create="createFromPreview" />
          </template>

          <el-empty v-else description="在左侧上传 PDF 或粘贴文本即可查看结构化预览" :image-size="72" />
        </el-card>
      </el-col>
    </el-row>
  </div>
</template>

<style scoped>
.left-stack {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.pdf-upload :deep(.el-upload),
.pdf-upload :deep(.el-upload-dragger) {
  width: 100%;
}

.picked-row {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: 10px;
}
</style>
