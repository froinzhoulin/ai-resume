<script setup>
// /import：简历导入（1.6 PDF 反向解析 / 2.1 文本提取）。
// import.html 的 Vue 3 迁移：
// - PDF「解析并保存」走异步任务（POST /api/resumes/import/async + pollTask 轮询，显示进度）；
// - 「仅解析预览」与粘贴文本走同步端点（create=false 只解析不建简历）；
// - 新增流程：先预览（置信度 / 警告 / 未识别片段），确认后 POST /api/resumes 创建。
import { computed, ref } from 'vue'

import { api } from '../api'
import { pollTask, taskState, toast } from '../stores/tasks'

import MiscImportPreview from './parts/MiscImportPreview.vue'

// ---- 文件选择 / 拖拽 ----
const dropOver = ref(false)
const picked = ref(null)
const fileInput = ref(null)

function setPicked(f) {
  picked.value = f || null
}

function onDrop(ev) {
  dropOver.value = false
  const f = ev.dataTransfer && ev.dataTransfer.files && ev.dataTransfer.files[0]
  if (f) setPicked(f)
}

function pickFile() {
  if (fileInput.value) fileInput.value.click()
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
</script>

<template>
  <div class="spa-page spa-import-page">
    <div class="spa-page-head">
      <div>
        <div class="spa-page-title">导入简历</div>
        <div class="small muted">模块 1.6 / 2.1 / 2.2 · PDF 文本层解析，扫描件可走 OCR 兜底（需在设置中启用）</div>
      </div>
    </div>

    <div class="split">
      <div>
        <div class="spa-card">
          <h2>方式一：上传 PDF 简历</h2>
          <div
            class="drop-zone"
            :class="{ over: dropOver }"
            @click="pickFile"
            @dragenter.prevent="dropOver = true"
            @dragover.prevent="dropOver = true"
            @dragleave.prevent="dropOver = false"
            @drop.prevent="onDrop"
          >
            <template v-if="picked">
              已选择：<strong>{{ picked.name }}</strong>（{{ Math.round(picked.size / 1024) }} KB）
            </template>
            <template v-else>把 PDF 拖到这里，或点击选择文件</template>
            <div class="small mt-1">文本型 PDF 解析效果最好；扫描件需启用 OCR（准确率受图像质量限制）</div>
          </div>
          <input ref="fileInput" type="file" accept="application/pdf" style="display: none" @change="setPicked($event.target.files[0])" />
          <div class="row mt-3">
            <input v-model="title" type="text" class="grow" placeholder="保存为简历的名称（留空自动取名）" />
          </div>
          <div class="row mt-1">
            <button class="btn primary" type="button" :disabled="busy" @click="uploadSave">解析并保存（后台任务）</button>
            <button class="btn" type="button" :disabled="busy" @click="uploadPreview">仅解析预览</button>
          </div>
          <p class="hint mt-1">大文件建议用「解析并保存」，会走后台任务并实时显示进度；想先看解析效果就用「仅解析预览」。</p>
        </div>

        <div class="spa-card">
          <h2>方式二：粘贴简历文本</h2>
          <textarea id="paste-text" v-model="pasteText" rows="10" placeholder="从 PDF / Word 里复制全文粘贴到这里，效果通常比自动解析更可靠"></textarea>
          <div class="row mt-1">
            <button class="btn primary" type="button" :disabled="busy" @click="parsePaste(createOnPaste)">解析文本</button>
            <label class="row small w-auto">
              <input v-model="createOnPaste" type="checkbox" />
              同时保存为简历
            </label>
          </div>
          <p class="hint mt-1">不勾选「同时保存为简历」时只解析出预览，确认无误后再点右侧「确认创建为简历」。</p>
        </div>
      </div>

      <div>
        <div class="spa-card">
          <h2>解析结果</h2>

          <div v-if="currentTask" class="mb-3">
            <div class="small muted">后台解析中：{{ currentTask.message || '排队中' }}</div>
            <div class="bar mt-1">
              <span :style="{ width: Math.max(4, Math.round(currentTask.progress || 0)) + '%' }"></span>
            </div>
          </div>

          <div v-if="busy && !currentTask" class="small muted">解析中…（文本型 PDF 通常 1-3 秒）</div>

          <MiscImportPreview :data="result" @create="createFromPreview" />

          <div v-if="creating" class="small muted mt-1">正在创建简历…</div>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
h2 {
  font-size: 15px;
  font-weight: 650;
  margin: 0 0 10px;
}
</style>
