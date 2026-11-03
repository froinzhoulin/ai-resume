<script setup>
// /import：简历导入（1.6 PDF 反向解析 / 2.1 文本提取）。
// Element Plus 组件化改版：接口、字段名、行为与改版前 1:1 对应，只换皮。
// - PDF「解析并保存」走异步任务（POST /api/resumes/import/async + pollTask 轮询，显示进度）；
// - 「仅解析预览」与粘贴文本走同步端点（create=false 只解析不建简历）；
// - 新增流程：先预览（置信度 / 警告 / 未识别片段），确认后 POST /api/resumes 创建。
import { computed, ref } from 'vue'
import { Document, MagicStick, Upload, UploadFilled, View } from '@element-plus/icons-vue'

import { api } from '../api'
import { pollTask, taskState, toast } from '../stores/tasks'

import MiscImportPreview from './parts/MiscImportPreview.vue'

// ---- 文件选择 / 拖拽（el-upload 拖拽区，:auto-upload="false" 不自动上传） ----
const picked = ref(null)
const uploadRef = ref(null)

function setPicked(f) {
  picked.value = f || null
}

// el-upload 的 change 回调：只取原始 File，真实请求仍由下面的 FormData 逻辑发起
function onFileChange(uploadFile) {
  const raw = uploadFile && uploadFile.raw
  if (!raw) return
  setPicked(raw)
}

function clearPicked() {
  setPicked(null)
  if (uploadRef.value && uploadRef.value.clearFiles) uploadRef.value.clearFiles()
}

const pickedLabel = computed(() =>
  picked.value ? `已选择：${picked.value.name}（${Math.round(picked.value.size / 1024)} KB）` : '',
)

// ---- 共用状态 ----
const title = ref('')
const busy = ref(false)
const result = ref(null)
const taskId = ref('')

const currentTask = computed(() => (taskId.value ? taskState.tasks[taskId.value] : null))

// 后台任务进度：保持原来的「至少 4%」显示习惯
const taskProgress = computed(() => {
  const t = currentTask.value
  return Math.max(4, Math.round((t && t.progress) || 0))
})

function markFailed(message) {
  toast(message, 'err')
}

// ---- 同步解析（PDF 预览 / 粘贴文本） ----
async function importSync(formData, createLabel) {
  busy.value = true
  taskId.value = ''
  result.value = null
  const res = await api('/api/resumes/import', { method: 'POST', body: formData })
  busy.value = false
  if (!res.ok) {
    markFailed(res.error || '解析失败')
    return
  }
  result.value = res.data
  if (res.data.resume) {
    toast(`已保存为简历 #${res.data.resume.id}（${createLabel}）`, 'ok')
  } else {
    toast('解析完成，请检查预览后确认创建', 'ok')
  }
}

function uploadPreview() {
  if (!picked.value) {
    toast('请先选择 PDF 文件', 'err')
    return
  }
  const fd = new FormData()
  fd.append('file', picked.value)
  fd.append('create', 'false')
  fd.append('title', title.value.trim())
  importSync(fd, '预览')
}

function parsePaste(create) {
  const value = pasteText.value.trim()
  if (!value) {
    toast('请先粘贴文本', 'err')
    return
  }
  const fd = new FormData()
  fd.append('text', value)
  fd.append('create', create ? 'true' : 'false')
  fd.append('title', title.value.trim())
  importSync(fd, '粘贴')
}

// ---- 异步导入（PDF，create=true 照旧直接建简历） ----
async function uploadSave() {
  if (!picked.value) {
    toast('请先选择 PDF 文件', 'err')
    return
  }
  busy.value = true
  result.value = null
  taskId.value = ''
  const fd = new FormData()
  fd.append('file', picked.value)
  fd.append('create', 'true')
  fd.append('title', title.value.trim())
  const res = await api('/api/resumes/import/async', { method: 'POST', body: fd })
  if (!res.ok) {
    busy.value = false
    markFailed(res.error || '任务提交失败')
    return
  }
  taskId.value = res.data.task_id
  const task = await pollTask(taskId.value, { timeout: 300000 })
  busy.value = false
  taskId.value = ''
  if (!task || task.status !== 'done') {
    markFailed('解析任务' + (task && task.error ? '失败：' + task.error : '超时或被中断'))
    return
  }
  result.value = task.result || {}
  if (result.value.resume) toast(`已保存为简历 #${result.value.resume.id}`, 'ok')
  else toast('解析完成，但未创建简历（解析结果为空）', 'err')
}

// ---- 预览确认创建（create=false 路径） ----
const creating = ref(false)

async function createFromPreview() {
  const data = result.value
  if (!data || !data.profile) {
    toast('没有可创建的解析结果', 'err')
    return
  }
  creating.value = true
  const name = basicsName(data.profile)
  const res = await api('/api/resumes', {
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
    markFailed(res.error || '创建简历失败')
    return
  }
  result.value = { ...data, resume: res.data }
  toast(`已创建简历 #${res.data.id}`, 'ok')
}

function basicsName(profile) {
  const b = (profile && profile.basics) || {}
  return String(b.name || '').trim()
}

// ---- 粘贴文本 ----
const pasteText = ref('')
const createOnPaste = ref(true)

// ---- 解析结果摘要（置信度 / 未识别片段 / ATS） ----
const previewConfidence = computed(() =>
  result.value && result.value.confidence !== undefined ? result.value.confidence : null,
)
const previewUnmatched = computed(() => (result.value && result.value.unmatched) || [])
const previewWarnings = computed(() => (result.value && result.value.warnings) || [])
const previewAts = computed(() => (result.value && result.value.ats) || null)
const previewSource = computed(() => {
  if (!result.value) return ''
  return result.value.source === 'ocr' ? 'OCR 兜底' : 'PDF 文本层'
})
</script>

<template>
  <div class="spa-page spa-import-page">
    <div class="spa-page-head">
      <div class="head-text">
        <div class="spa-page-title">
          <el-icon class="page-icon"><Upload /></el-icon>导入简历
        </div>
        <div class="small muted">
          模块 1.6 / 2.1 / 2.2 · PDF 文本层解析，扫描件可走 OCR 兜底（需在设置中启用）
        </div>
      </div>
    </div>

    <el-row :gutter="16">
      <!-- 左侧：两个导入入口 -->
      <el-col :xs="24" :md="14">
        <el-card class="block-card" shadow="never">
          <template #header>
            <div class="card-head">
              <el-icon class="card-head-icon"><UploadFilled /></el-icon>
              <span>方式一：上传 PDF 简历</span>
            </div>
          </template>

          <el-upload
            ref="uploadRef"
            class="pdf-upload"
            drag
            :auto-upload="false"
            :show-file-list="false"
            accept="application/pdf"
            :on-change="onFileChange"
          >
            <el-icon class="el-icon--upload"><UploadFilled /></el-icon>
            <div class="el-upload__text">把 PDF 拖到这里，或<em>点击选择文件</em></div>
            <template #tip>
              <div class="el-upload__tip">
                文本型 PDF 解析效果最好；扫描件需启用 OCR（准确率受图像质量限制）
              </div>
            </template>
          </el-upload>

          <div v-if="picked" class="picked-row">
            <el-tag type="info" effect="plain">
              <el-icon><Document /></el-icon>{{ pickedLabel }}
            </el-tag>
            <el-button size="small" text @click="clearPicked">移除</el-button>
          </div>

          <el-form label-position="top" class="mt-3" @submit.prevent="uploadPreview">
            <el-form-item label="简历名称">
              <el-input v-model="title" placeholder="保存为简历的名称（留空自动取名）" />
            </el-form-item>
            <div class="form-actions">
              <el-button type="primary" :loading="busy" @click="uploadSave">
                <el-icon><Upload /></el-icon>解析并保存（后台任务）
              </el-button>
              <el-button :disabled="busy" @click="uploadPreview">
                <el-icon><View /></el-icon>仅解析预览
              </el-button>
            </div>
          </el-form>

          <p class="hint mt-1">
            大文件建议用「解析并保存」，会走后台任务并实时显示进度；想先看解析效果就用「仅解析预览」。
          </p>
        </el-card>

        <el-card class="block-card" shadow="never">
          <template #header>
            <div class="card-head">
              <el-icon class="card-head-icon"><MagicStick /></el-icon>
              <span>方式二：粘贴简历文本</span>
            </div>
          </template>

          <el-form label-position="top" @submit.prevent="parsePaste(createOnPaste)">
            <el-form-item label="简历文本">
              <el-input
                id="paste-text"
                v-model="pasteText"
                type="textarea"
                :rows="10"
                placeholder="从 PDF / Word 里复制全文粘贴到这里，效果通常比自动解析更可靠"
              />
            </el-form-item>
            <div class="form-actions">
              <el-switch v-model="createOnPaste" active-text="同时保存为简历" />
              <el-button type="primary" :loading="busy" @click="parsePaste(createOnPaste)">
                <el-icon><MagicStick /></el-icon>解析文本
              </el-button>
            </div>
          </el-form>

          <p class="hint mt-1">
            不勾选「同时保存为简历」时只解析出预览，确认无误后再点右侧「确认创建为简历」。
          </p>
        </el-card>
      </el-col>

      <!-- 右侧：解析结果 -->
      <el-col :xs="24" :md="10">
        <el-card class="block-card" shadow="never">
          <template #header>
            <div class="card-head">
              <el-icon class="card-head-icon"><Document /></el-icon>
              <span>解析结果</span>
              <el-tag v-if="result && result.resume" size="small" effect="plain" type="success">
                已创建 #{{ result.resume.id }}
              </el-tag>
            </div>
          </template>

          <div v-if="currentTask" class="task-progress">
            <div class="small muted">后台解析中：{{ currentTask.message || '排队中' }}</div>
            <el-progress :percentage="taskProgress" :stroke-width="8" />
          </div>

          <div v-if="busy && !currentTask" class="small muted">解析中…（文本型 PDF 通常 1-3 秒）</div>

          <template v-if="result">
            <!-- 解析摘要：置信度 / 未识别片段 / ATS -->
            <el-descriptions :column="2" border size="small" class="mt-3">
              <el-descriptions-item label="解析置信度">
                <span :class="previewConfidence >= 70 ? 'score-ok' : 'score-warn'">
                  {{ previewConfidence }}%
                </span>
              </el-descriptions-item>
              <el-descriptions-item label="解析来源">{{ previewSource }}</el-descriptions-item>
              <el-descriptions-item label="未识别片段">
                {{ previewUnmatched.length }} 行
              </el-descriptions-item>
              <el-descriptions-item label="ATS 启发式评分">
                {{ previewAts ? previewAts.score + ' 分' : '未检查' }}
              </el-descriptions-item>
            </el-descriptions>

            <el-alert
              v-if="previewUnmatched.length"
              class="mt-3"
              type="warning"
              show-icon
              :closable="false"
              :title="`有 ${previewUnmatched.length} 行未识别，建议对照原文手动补录`"
            >
              <span class="small">
                解析结果下方「未识别片段」里是没能归类的原始行，逐条确认后可在简历编辑器里补齐。
              </span>
            </el-alert>

            <el-alert
              v-if="previewWarnings.length"
              class="mt-3"
              type="info"
              show-icon
              :closable="false"
              :title="`解析过程有 ${previewWarnings.length} 条提示`"
            >
              <ul class="alert-list small">
                <li v-for="(w, i) in previewWarnings" :key="i">{{ w }}</li>
              </ul>
            </el-alert>

            <div class="preview-body mt-3">
              <MiscImportPreview :data="result" @create="createFromPreview" />
            </div>

            <div v-if="creating" class="small muted mt-1">正在创建简历…</div>
          </template>

          <el-empty
            v-else-if="!busy && !currentTask"
            description="还没有解析结果，先在左侧选一个 PDF 或粘贴文本。"
            :image-size="72"
          />
        </el-card>
      </el-col>
    </el-row>
  </div>
</template>

<style scoped>
/* 页头 */
.head-text {
  min-width: 0;
}

.spa-page-title {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.page-icon {
  color: var(--el-color-primary, #1f4e79);
  font-size: 18px;
}

/* 卡片通用间距与标题行 */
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

/* 上传区 */
.pdf-upload {
  display: block;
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

/* 表单动作行 */
.form-actions {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 8px;
}

/* 后台任务进度 */
.task-progress {
  margin-bottom: 12px;
}

/* 解析摘要里的分数色 */
.score-ok {
  color: var(--c-ok, #1c7c54);
  font-weight: 600;
}

.score-warn {
  color: var(--c-warn, #a8620a);
  font-weight: 600;
}

/* 提示列表 */
.alert-list {
  margin: 4px 0 0 16px;
}

/* 解析结果正文（内嵌预览组件） */
.preview-body {
  border-top: 1px solid var(--el-border-color-lighter, #eef2f6);
  padding-top: 10px;
}
</style>
