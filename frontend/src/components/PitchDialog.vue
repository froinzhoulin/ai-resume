<script setup>
/* 打招呼话术 / 内推自荐 / 正式求职信生成弹窗（支持中英双语、LLM + 规则兜底、一键复制）。 */
import { computed, ref, watch } from 'vue'
import { ChatLineSquare, CopyDocument, MagicStick, Promotion } from '@element-plus/icons-vue'

import { api } from '../api'
import { toast } from '../stores/tasks'

const props = defineProps({
  modelValue: { type: Boolean, default: false },
  resumeId: { type: [Number, String], default: '' },
  versionId: { type: [Number, String], default: '' },
  jobId: { type: [Number, String], default: '' },
  applicationId: { type: [Number, String], default: '' },
  jdText: { type: String, default: '' },
  company: { type: String, default: '' },
  jobTitle: { type: String, default: '' },
})

const emit = defineEmits(['update:modelValue'])

const style = ref('greeting')
const lang = ref('zh')
const useLlm = ref(true)
const loading = ref(false)
const result = ref(null)
const editableSubject = ref('')
const editableContent = ref('')

const STYLE_OPTIONS = [
  { label: 'BOSS / 猎聘打招呼', value: 'greeting' },
  { label: '内推 / 邮件自荐', value: 'referral' },
  { label: '正式求职信 (Cover Letter)', value: 'cover_letter' },
]

const charCount = computed(() => String(editableContent.value || '').length)

async function generate() {
  loading.value = true
  const body = {
    style: style.value,
    lang: lang.value,
    use_llm: useLlm.value,
    jd_text: props.jdText || '',
    company: props.company || '',
    job_title: props.jobTitle || '',
  }
  if (props.applicationId) body.application_id = Number(props.applicationId)
  if (props.jobId) body.job_id = Number(props.jobId)
  if (props.resumeId) body.resume_id = Number(props.resumeId)
  if (props.versionId) body.version_id = Number(props.versionId)

  const res = await api('/api/ai/pitch', { method: 'POST', body, timeout: 120000 })
  loading.value = false
  if (!res.ok) {
    toast(res.error || '生成失败', 'err')
    return
  }
  result.value = res.data
  editableSubject.value = res.data.subject || ''
  editableContent.value = res.data.content || ''
}

async function copyText(text, label = '正文') {
  const val = String(text || '').trim()
  if (!val) return
  try {
    await navigator.clipboard.writeText(val)
    toast(`已复制${label}到剪贴板`, 'ok')
  } catch {
    const ta = document.createElement('textarea')
    ta.value = val
    document.body.appendChild(ta)
    ta.select()
    document.execCommand('copy')
    ta.remove()
    toast(`已复制${label}到剪贴板`, 'ok')
  }
}

watch(
  () => props.modelValue,
  (open) => {
    if (open && !result.value) generate()
  },
)

watch([style, lang], () => {
  if (props.modelValue) generate()
})
</script>

<template>
  <el-dialog
    :model-value="modelValue"
    width="min(680px, 94vw)"
    align-center
    append-to-body
    @update:model-value="emit('update:modelValue', $event)"
  >
    <template #header>
      <div class="row">
        <el-icon style="color: var(--c-brand)"><Promotion /></el-icon>
        <strong>生成打招呼话术 / 求职信</strong>
        <el-tag v-if="result" size="small" :type="result.source === 'llm' ? 'success' : 'warning'" effect="light">
          {{ result.source === 'llm' ? 'LLM 定制' : '规则模板' }}
        </el-tag>
      </div>
    </template>

    <div class="pitch-toolbar">
      <el-segmented v-model="style" :options="STYLE_OPTIONS" />
      <el-segmented
        v-model="lang"
        :options="[
          { label: '中文', value: 'zh' },
          { label: 'English', value: 'en' },
        ]"
      />
      <el-switch v-model="useLlm" active-text="LLM" inactive-text="模板" />
      <el-button type="primary" plain :icon="MagicStick" :loading="loading" @click="generate">
        重新生成
      </el-button>
    </div>

    <el-skeleton v-if="loading" :rows="6" animated class="mt-3" />

    <div v-else-if="result" class="mt-3 pitch-body">
      <el-alert
        v-for="(w, i) in result.warnings || []"
        :key="i"
        :title="w"
        type="warning"
        show-icon
        :closable="false"
        class="mb-2"
      />

      <div v-if="style !== 'greeting' || editableSubject" class="mb-2">
        <div class="field-head">
          <span class="small muted">邮件 / 自荐标题</span>
          <el-button size="small" link type="primary" :icon="CopyDocument" @click="copyText(editableSubject, '标题')">
            复制标题
          </el-button>
        </div>
        <el-input v-model="editableSubject" placeholder="自荐主题行" />
      </div>

      <div>
        <div class="field-head">
          <span class="small muted">可直接编辑微调的正文（当前 {{ charCount }} 字符）</span>
          <el-button size="small" type="primary" :icon="CopyDocument" @click="copyText(editableContent, '话术正文')">
            一键复制正文
          </el-button>
        </div>
        <el-input v-model="editableContent" type="textarea" :rows="style === 'cover_letter' ? 10 : 6" />
      </div>

      <div v-if="(result.highlights_used || []).length" class="mt-3">
        <div class="small muted mb-1">引用的真实简历亮点：</div>
        <div class="tag-wrap">
          <el-tag v-for="(h, i) in result.highlights_used" :key="i" size="small" effect="plain" type="success">
            {{ h }}
          </el-tag>
        </div>
      </div>

      <div v-if="(result.tips || []).length" class="mt-2 small muted">
        <div v-for="(t, i) in result.tips" :key="i">
          <el-icon><ChatLineSquare /></el-icon> {{ t }}
        </div>
      </div>
    </div>

    <template #footer>
      <el-button @click="emit('update:modelValue', false)">关闭</el-button>
      <el-button
        type="primary"
        :icon="CopyDocument"
        :disabled="!editableContent"
        @click="copyText(editableContent, '话术正文')"
      >
        复制正文
      </el-button>
    </template>
  </el-dialog>
</template>

<style scoped>
.pitch-toolbar {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  align-items: center;
}

.field-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 6px;
}

.tag-wrap {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
</style>
