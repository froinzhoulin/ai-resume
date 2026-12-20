<script setup>
// AI 智能体分析与对话修改：Element Plus Card + Segmented + CheckTag + Form + Alert + 统一语义图标。
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import {
  Aim,
  ArrowRight,
  ChatDotRound,
  CircleCheckFilled,
  Document,
  Files,
  Flag,
  MagicStick,
  Refresh,
  Setting,
  Tickets,
  UploadFilled,
  WarningFilled,
} from '@element-plus/icons-vue'

import { api } from '../api'
import AiChatPanel from '../components/AiChatPanel.vue'
import PageHeader from '../components/PageHeader.vue'
import { useAiChat } from '../composables/useAiChat'
import { MAX_UPLOAD_BYTES, MAX_UPLOAD_MB, SUPPORTED_RESUME_ACCEPT } from '../constants'
import { toast } from '../stores/tasks'

const router = useRouter()

const llmConfigured = ref(true)
const running = ref(false)
const error = ref('')

// 输入来源：library（我的简历）/ pdf / text
const sourceMode = ref('library')
const pastedText = ref('')
const titleInput = ref('')
const saveAsResume = ref(true)
const fileList = ref([])
const uploadRef = ref(null)

const SOURCE_OPTIONS = [
  { label: '我的简历', value: 'library', icon: Files },
  { label: '上传文件', value: 'pdf', icon: UploadFilled },
  { label: '粘贴文本', value: 'text', icon: Tickets },
]

// 从简历库选择
const resumes = ref([])
const resumeId = ref('')
const versions = ref([])
const versionId = ref('')

// 点评结果与会话
const review = ref(null)
const sessionId = ref('')
const chatPanelRef = ref(null)
const hasReviewed = computed(() => !!review.value)

const focusInput = ref('')
const FOCUS_PRESETS = [
  '重点看技术深度和项目含金量',
  '我是在校生，按实习/校招标准看',
  '想转到管理岗，看领导力体现',
  '帮我校准到外企，关注英文表达',
]

const QUICK_PROMPTS = [
  '帮我改掉最严重的那几个问题',
  '把这些经历改得更有说服力',
  '帮我补上缺失的量化结果',
  '这份简历适合投什么岗位？',
]

const SEVERITY_TYPE = { high: 'danger', medium: 'warning', low: 'info' }
const SEVERITY_LABEL = { high: '严重', medium: '中等', low: '轻微' }
const IMPACT_LABEL = { high: '优先', medium: '建议', low: '可选' }
const IMPACT_TYPE = { high: 'danger', medium: 'warning', low: 'info' }

const scoreClass = (v) => (v >= 75 ? 'score-good' : v >= 50 ? 'score-mid' : 'score-bad')

const effectiveResumeId = computed(() => {
  if (review.value && review.value.resume_id) return review.value.resume_id
  return sourceMode.value === 'library' && resumeId.value ? Number(resumeId.value) : null
})

const chat = useAiChat()

async function loadStatus() {
  const res = await api('/api/llm/status')
  if (res.ok && res.data) llmConfigured.value = !!res.data.configured
}

async function loadResumes() {
  const res = await api('/api/resumes?limit=200')
  if (res.ok) resumes.value = Array.isArray(res.data) ? res.data : []
}

async function onResumeChange() {
  versionId.value = ''
  versions.value = []
  if (!resumeId.value) return
  const res = await api('/api/resumes/' + resumeId.value + '/versions')
  if (!res.ok) {
    toast(res.error || '版本列表加载失败', 'err')
    return
  }
  versions.value = Array.isArray(res.data) ? res.data : []
}

function onFileChange(uploadFile, files) {
  const raw = uploadFile && uploadFile.raw
  if (raw && raw.size > MAX_UPLOAD_BYTES) {
    toast(`文件体积不能超过 ${MAX_UPLOAD_MB}MB`, 'err')
    fileList.value = []
    return
  }
  fileList.value = files.slice(-1)
}

function onFileExceed(files) {
  const first = files && files[0]
  if (!first) return
  if (first.size > MAX_UPLOAD_BYTES) {
    toast(`文件体积不能超过 ${MAX_UPLOAD_MB}MB`, 'err')
    return
  }
  fileList.value = [{ name: first.name, size: first.size, raw: first, uid: Date.now() }]
}

function onFileRemove() {
  fileList.value = []
}

async function startReview() {
  error.value = ''
  if (sourceMode.value === 'pdf' && !fileList.value.length) {
    toast('请先选择一份简历文件', 'err')
    return
  }
  if (sourceMode.value === 'text' && !pastedText.value.trim()) {
    toast('请粘贴简历文本', 'err')
    return
  }
  if (sourceMode.value === 'library' && !resumeId.value) {
    toast('请先选择一份已有简历', 'err')
    return
  }

  running.value = true
  let res
  const focus = focusInput.value.trim()
  if (sourceMode.value === 'pdf') {
    const form = new FormData()
    form.append('file', fileList.value[0].raw)
    form.append('title', titleInput.value.trim())
    form.append('use_llm', String(llmConfigured.value))
    form.append('save', String(saveAsResume.value))
    form.append('focus', focus)
    res = await api('/api/agent/review/upload', { method: 'POST', body: form, timeout: 180000 })
  } else if (sourceMode.value === 'library') {
    const body = { use_llm: llmConfigured.value, open_session: true, focus, resume_id: Number(resumeId.value) }
    if (versionId.value) body.version_id = Number(versionId.value)
    res = await api('/api/agent/review', { method: 'POST', timeout: 180000, body })
  } else {
    res = await api('/api/agent/review', {
      method: 'POST',
      timeout: 180000,
      body: {
        text: pastedText.value.trim(),
        title: titleInput.value.trim(),
        use_llm: llmConfigured.value,
        open_session: true,
        save: saveAsResume.value,
        focus,
      },
    })
  }
  running.value = false

  if (!res.ok) {
    error.value = res.error || '分析失败'
    toast(error.value, 'err')
    return
  }
  review.value = res.data
  sessionId.value = res.data.session_id || ''
  chat.resetLocal()
  if (saveAsResume.value && sourceMode.value !== 'library') loadResumes()
  toast(res.data.source === 'llm' ? 'AI 点评完成' : '点评完成（规则引擎）', 'ok')
}

async function handleSend(text) {
  if (!sessionId.value) {
    toast('请先完成简历点评', 'err')
    return
  }
  await chat.sendMessage(sessionId.value, text, {
    onRestoreInput: (raw) => chatPanelRef.value && chatPanelRef.value.restoreInput(raw),
  })
}

async function handleResetChat() {
  chat.resetLocal()
  if (!effectiveResumeId.value) return
  const body = {
    resume_id: Number(effectiveResumeId.value),
    jd_text: focusInput.value.trim() || '综合优化简历表达与量化成果',
    job_title: '简历智能体优化',
  }
  const res = await api('/api/ai/sessions', { method: 'POST', body })
  if (res.ok && res.data) {
    sessionId.value = res.data.id
    toast('已开启全新对话', 'ok')
  }
}

function resetAll() {
  chat.resetLocal()
  review.value = null
  sessionId.value = ''
  error.value = ''
  titleInput.value = ''
  pastedText.value = ''
  fileList.value = []
  uploadRef.value && uploadRef.value.clearFiles()
}

function gotoEditor() {
  if (effectiveResumeId.value) router.push('/resumes/' + effectiveResumeId.value)
  else router.push('/resumes')
}

onMounted(async () => {
  await Promise.all([loadStatus(), loadResumes()])
})
</script>

<template>
  <div class="spa-page agent-page">
    <PageHeader
      title="AI 智能体对话"
      subtitle="选择或上传一份简历，先获取招聘顾问视角的点评报告，再直接对话让智能体帮你改写落地"
      :icon="ChatDotRound"
    >
      <template #actions>
        <el-button v-if="hasReviewed && effectiveResumeId" :icon="Document" @click="gotoEditor">
          在编辑器中打开
        </el-button>
        <el-button v-if="hasReviewed" :icon="Refresh" @click="resetAll">重新选择简历</el-button>
      </template>
    </PageHeader>

    <el-alert
      v-if="!llmConfigured"
      type="warning"
      show-icon
      :closable="false"
      class="mb-4"
    >
      <template #title>
        <span>未配置大模型连接：当前可使用规则点评，配置后将启用招聘官深度点评与智能体对话改简历。</span>
        <el-button type="primary" link :icon="Setting" class="ml-2" @click="router.push('/settings')">
          前往配置
          <el-icon class="el-icon--right"><ArrowRight /></el-icon>
        </el-button>
      </template>
    </el-alert>

    <!-- ============ 阶段一：选择 / 上传简历 ============ -->
    <el-card v-if="!hasReviewed" class="setup-card" shadow="never">
      <div class="setup-hero">
        <div class="hero-icon"><el-icon :size="24"><MagicStick /></el-icon></div>
        <h2 class="hero-title">选择一份简历，开启 AI 顾问点评</h2>
        <p class="hero-sub">支持直接挑选简历库版本、上传 PDF 或粘贴文本，原始上传文件解析后即自动清理</p>
      </div>

      <div class="setup-body">
        <el-segmented v-model="sourceMode" :options="SOURCE_OPTIONS">
          <template #default="{ item }">
            <el-icon><component :is="item.icon" /></el-icon>
            <span>{{ item.label }}</span>
          </template>
        </el-segmented>

        <!-- 方式 1：我的简历 -->
        <el-form v-if="sourceMode === 'library'" label-position="top" class="mode-box">
          <el-form-item label="选择简历">
            <el-select
              v-model="resumeId"
              filterable
              clearable
              placeholder="请选择一份简历"
              style="width: 100%"
              @change="onResumeChange"
            >
              <el-option
                v-for="r in resumes"
                :key="r.id"
                :label="`${r.title}${r.owner_name ? ' · ' + r.owner_name : ''}`"
                :value="String(r.id)"
              />
            </el-select>
          </el-form-item>
          <el-form-item label="历史版本（可选，默认使用当前内容）" class="mb-0">
            <el-select
              v-model="versionId"
              clearable
              placeholder="使用当前简历内容"
              :disabled="!resumeId || !versions.length"
              style="width: 100%"
            >
              <el-option
                v-for="v in versions"
                :key="v.id"
                :label="v.name + (v.is_default ? '（默认）' : '')"
                :value="String(v.id)"
              />
            </el-select>
          </el-form-item>
          <div class="small muted mt-2">
            <template v-if="resumes.length">简历库共有 {{ resumes.length }} 份简历可选</template>
            <template v-else>
              简历库为空，可直接切换到「上传 PDF」或
              <el-button link type="primary" @click="router.push('/resumes/new')">新建一份简历</el-button>
            </template>
          </div>
        </el-form>

        <!-- 方式 2：上传多格式简历文件 -->
        <div v-else-if="sourceMode === 'pdf'" class="mode-box">
          <el-upload
            ref="uploadRef"
            v-model:file-list="fileList"
            drag
            :auto-upload="false"
            :limit="1"
            :accept="SUPPORTED_RESUME_ACCEPT"
            :on-change="onFileChange"
            :on-exceed="onFileExceed"
            :on-remove="onFileRemove"
          >
            <el-icon class="el-icon--upload"><UploadFilled /></el-icon>
            <div class="el-upload__text">把简历文件拖到这里，或 <em>点击选择文件</em></div>
            <template #tip>
              <div class="small muted mt-1">支持 PDF / Word(.docx) / Markdown / TXT / JSON，单文件不超过 12MB</div>
            </template>
          </el-upload>
        </div>

        <!-- 方式 3：粘贴文本 -->
        <div v-else class="mode-box">
          <el-input
            v-model="pastedText"
            type="textarea"
            :rows="7"
            placeholder="把简历全文粘贴到这里（个人信息、工作经历、项目经历、技能等）…"
          />
        </div>

        <!-- 重点关注方向 -->
        <el-card shadow="never" class="focus-card">
          <div class="focus-head mb-2">
            <span class="focus-title">
              <el-icon><Aim /></el-icon>
              想让 AI 重点关注什么？
            </span>
            <span class="small muted">可选，留空按通用标准全面点评</span>
          </div>
          <el-input
            v-model="focusInput"
            type="textarea"
            :rows="2"
            maxlength="300"
            show-word-limit
            placeholder="例如：重点看架构深度与业务数据含金量 / 我是校招生按实习标准评估"
          />
          <el-space :size="6" wrap class="mt-2">
            <el-check-tag
              v-for="p in FOCUS_PRESETS"
              :key="p"
              :checked="focusInput === p"
              @change="focusInput = focusInput === p ? '' : p"
            >
              <el-icon><MagicStick /></el-icon>
              {{ p }}
            </el-check-tag>
          </el-space>
        </el-card>

        <!-- 保存选项（非简历库模式） -->
        <div v-if="sourceMode !== 'library'" class="save-row">
          <el-checkbox v-model="saveAsResume">同时存入我的简历库（存入后智能体可直接动手改写）</el-checkbox>
          <el-input
            v-if="saveAsResume"
            v-model="titleInput"
            placeholder="自定义简历名称（留空自动生成）"
            style="max-width: 260px"
          />
        </div>

        <el-alert v-if="error" :title="error" type="error" show-icon :closable="false" />

        <div class="start-row">
          <el-button type="primary" size="large" :icon="MagicStick" :loading="running" @click="startReview">
            {{ running ? '正在深度分析中…' : '开始 AI 点评' }}
          </el-button>
        </div>
      </div>
    </el-card>

    <!-- ============ 阶段二：左侧点评报告 + 右侧流式智能体对话 ============ -->
    <el-row v-else :gutter="16" class="stack-row">
      <el-col :xs="24" :lg="13">
        <div class="report-stack">
          <el-card shadow="never">
            <div class="score-hero">
              <div class="score-badge">
                <span class="score-num" :class="scoreClass(review.score)">{{ review.score }}</span>
                <span class="score-unit">分</span>
              </div>
              <div class="score-info">
                <div class="score-verdict">{{ review.verdict }}</div>
                <div class="row mt-1">
                  <el-tag :type="review.source === 'llm' ? 'success' : 'warning'" effect="light" size="small">
                    {{ review.source === 'llm' ? 'AI 深度点评' : '规则引擎点评' }}
                  </el-tag>
                  <el-tag v-if="review.resume && review.resume.title" effect="plain" size="small">
                    {{ review.resume.title }}
                  </el-tag>
                </div>
              </div>
            </div>
            <p class="impression">{{ review.impression }}</p>
            <el-alert
              v-for="(w, i) in review.warnings || []"
              :key="'w' + i"
              :title="w"
              type="warning"
              show-icon
              :closable="false"
              class="mb-2"
            />
            <el-alert
              v-if="review.match_ready"
              :title="review.match_ready"
              type="info"
              show-icon
              :closable="false"
              class="mt-2"
            />
          </el-card>

          <el-card shadow="never">
            <template #header>
              <div class="card-head">
                <el-icon style="color: var(--c-ok)"><CircleCheckFilled /></el-icon>
                <span>核心亮点（{{ (review.strengths || []).length }}）</span>
              </div>
            </template>
            <el-empty v-if="!(review.strengths || []).length" description="暂无亮点记录" :image-size="56" />
            <div v-else class="item-list">
              <el-card v-for="(s, i) in review.strengths || []" :key="'s' + i" shadow="never" class="review-item-card">
                <div class="ri-head">
                  <el-tag type="success" effect="light" size="small">亮点</el-tag>
                  <span class="ri-title">{{ s.point }}</span>
                </div>
                <div v-if="s.evidence" class="small muted mt-1">依据：{{ s.evidence }}</div>
              </el-card>
            </div>
          </el-card>

          <el-card shadow="never">
            <template #header>
              <div class="card-head">
                <el-icon style="color: var(--c-danger)"><WarningFilled /></el-icon>
                <span>需要改进（{{ (review.issues || []).length }}）</span>
              </div>
            </template>
            <el-empty v-if="!(review.issues || []).length" description="暂未发现明显问题" :image-size="56" />
            <div v-else class="item-list">
              <el-card v-for="(it, i) in review.issues || []" :key="'i' + i" shadow="never" class="review-item-card">
                <div class="ri-head">
                  <el-tag :type="SEVERITY_TYPE[it.severity] || 'info'" size="small" effect="light">
                    {{ SEVERITY_LABEL[it.severity] || it.severity }}
                  </el-tag>
                  <span class="ri-title">{{ it.point }}</span>
                </div>
                <div v-if="it.why" class="ri-detail small">
                  <el-tag size="small" type="info" effect="plain" class="mr-1">原因</el-tag>
                  {{ it.why }}
                </div>
                <div v-if="it.fix" class="ri-detail small">
                  <el-tag size="small" type="success" effect="light" class="mr-1">建议</el-tag>
                  {{ it.fix }}
                </div>
              </el-card>
            </div>
          </el-card>

          <el-card shadow="never">
            <template #header>
              <div class="card-head">
                <el-icon style="color: var(--c-brand)"><Flag /></el-icon>
                <span>优先动作（{{ (review.suggestions || []).length }}）</span>
              </div>
            </template>
            <el-empty v-if="!(review.suggestions || []).length" description="暂无优先动作" :image-size="56" />
            <div v-else class="item-list">
              <div v-for="(sg, i) in review.suggestions || []" :key="'g' + i" class="sugg-row">
                <el-tag :type="IMPACT_TYPE[sg.impact] || 'info'" size="small" effect="light">
                  {{ IMPACT_LABEL[sg.impact] || sg.impact }}
                </el-tag>
                <span class="sugg-text">{{ sg.action }}</span>
              </div>
            </div>
          </el-card>
        </div>
      </el-col>

      <el-col :xs="24" :lg="11">
        <el-card class="chat-card" shadow="never">
          <template #header>
            <div class="card-head">
              <el-icon style="color: var(--c-brand)"><MagicStick /></el-icon>
              <span>智能体改简历助手</span>
              <div class="head-spacer" />
              <el-tag v-if="effectiveResumeId" size="small" type="success" effect="light">可生成修改建议</el-tag>
              <el-tag v-else size="small" type="info" effect="light">只读模式</el-tag>
            </div>
          </template>
          <AiChatPanel
            ref="chatPanelRef"
            :timeline="chat.timeline.value"
            :sending="chat.sending.value"
            :disabled="!llmConfigured || !sessionId"
            :can-edit-resume="!!effectiveResumeId"
            :resume-id="effectiveResumeId"
            :snapshot-version-id="chat.lastSnapshot.value"
            :proposals="chat.proposals.value"
            :proposal-busy="chat.proposalBusy.value"
            :chat-error="chat.chatError.value"
            :quick-prompts="QUICK_PROMPTS"
            empty-title="告诉我你想改哪些内容"
            empty-hint="确认应用后会保存修改前的快照。"
            reset-label="开启新对话"
            @send="handleSend"
            @stop="chat.stop"
            @reset="handleResetChat"
            @undone="chat.lastSnapshot.value = null"
            @apply-proposal="(id) => chat.resolveProposal(sessionId, id, true)"
            @discard-proposal="(id) => chat.resolveProposal(sessionId, id, false)"
          />
        </el-card>
      </el-col>
    </el-row>
  </div>
</template>

<style scoped>
.setup-card {
  max-width: 780px;
  margin: 0 auto;
}

.setup-hero {
  text-align: center;
  padding: 8px 0 18px;
}

.hero-icon {
  width: 52px;
  height: 52px;
  margin: 0 auto 12px;
  border-radius: 16px;
  display: grid;
  place-items: center;
  background: linear-gradient(135deg, var(--c-brand-soft) 0%, #d4e6f9 100%);
  color: var(--c-brand);
}

.hero-title {
  margin: 0;
  font-size: 18px;
  font-weight: 700;
  color: var(--c-ink);
}

.hero-sub {
  margin: 6px 0 0;
  font-size: 13px;
  color: var(--c-ink-soft);
}

.setup-body {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.focus-card {
  background: var(--c-surface-2);
}

.focus-card :deep(.el-card__body) {
  padding: 14px 16px;
}

.focus-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
}

.focus-title {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 13px;
  font-weight: 600;
  color: var(--c-ink);
}

.focus-title .el-icon {
  color: var(--c-brand);
}

.save-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}

.start-row {
  display: flex;
  justify-content: flex-start;
  padding-top: 4px;
}

.report-stack {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.score-hero {
  display: flex;
  align-items: center;
  gap: 16px;
}

.score-badge {
  width: 78px;
  height: 78px;
  flex: 0 0 78px;
  border-radius: 20px;
  display: flex;
  align-items: baseline;
  justify-content: center;
  gap: 2px;
  padding-top: 22px;
  background: var(--c-surface-2);
  border: 1px solid var(--c-line-soft);
}

.score-badge .score-num {
  font-size: 30px;
}

.score-unit {
  font-size: 12px;
  color: var(--c-ink-faint);
}

.score-verdict {
  font-size: 16px;
  font-weight: 700;
  color: var(--c-ink);
}

.impression {
  margin: 14px 0 12px;
  font-size: 13.5px;
  line-height: 1.7;
  color: var(--c-ink-2);
}

.item-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.review-item-card {
  background: var(--c-surface-2);
}

.review-item-card :deep(.el-card__body) {
  padding: 10px 14px;
}

.ri-head {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.ri-title {
  font-size: 13.5px;
  font-weight: 600;
  color: var(--c-ink);
}

.ri-detail {
  margin-top: 6px;
  color: var(--c-ink-2);
  line-height: 1.6;
}

.mr-1 {
  margin-right: 6px;
}

.ml-2 {
  margin-left: 8px;
}

.sugg-row {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  padding: 8px 0;
  border-bottom: 1px solid var(--c-line-soft);
}

.sugg-row:last-child {
  border-bottom: none;
}

.sugg-text {
  font-size: 13.5px;
  color: var(--c-ink);
  line-height: 1.55;
}

.chat-card {
  position: sticky;
  top: calc(var(--topbar-h, 56px) + 16px);
  height: calc(100vh - var(--topbar-h, 56px) - 44px);
  display: flex;
  flex-direction: column;
}

.chat-card :deep(.el-card__body) {
  flex: 1;
  min-height: 0;
  display: flex;
  flex-direction: column;
}

@media (max-width: 992px) {
  .chat-card {
    position: static;
    height: 620px;
  }
}
</style>
