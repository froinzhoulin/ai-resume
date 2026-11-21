<script setup>
// AI 智能体分析（独立界面）：上传简历 → AI 点评 → 对话改简历。
// 与 /ai-analyze 的区别：这里不要求先有岗位，主打「上传即点评」，
// 点评完可以直接在右侧对话框让智能体调用工具改简历。
import { computed, nextTick, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import {
  Aim,
  CircleCheckFilled,
  CircleCloseFilled,
  Document,
  MagicStick,
  Refresh,
  RefreshRight,
  Upload,
  UploadFilled,
} from '@element-plus/icons-vue'

import { api, streamApi } from '../api'
import AiUndoBar from '../components/AiUndoBar.vue'
import { toast } from '../stores/tasks'

const router = useRouter()

const llmConfigured = ref(true)
const running = ref(false)
const error = ref('')

// 上传方式：pdf / text / library（从我的简历选）
const sourceMode = ref('library')
const pastedText = ref('')
const titleInput = ref('')
const saveAsResume = ref(true)
const fileList = ref([])
const uploadRef = ref(null)

// 从简历库选择
const resumes = ref([])
const resumeId = ref('')
const versions = ref([])
const versionId = ref('')

// 点评结果
const review = ref(null)
const hasReviewed = computed(() => !!review.value)

// 智能体会话
const sessionId = ref('')
const messages = ref([])
const toolCalls = ref([])
const chatInput = ref('')
const sending = ref(false)
const chatError = ref('')
const chatScrollRef = ref(null)
// 最近一轮 AI 写操作的「修改前快照」版本 id：有值就显示撤销横幅
const lastSnapshot = ref(null)

// 关注点提示词（可选）：让点评更有倾向性
const focusInput = ref('')
const FOCUS_PRESETS = [
  '重点看技术深度和项目含金量',
  '我是在校生，按实习/校招标准看',
  '想转到管理岗，看领导力体现',
  '帮我校准到外企，关注英文表达',
]

const SEVERITY_TYPE = { high: 'danger', medium: 'warning', low: 'info' }
const SEVERITY_LABEL = { high: '严重', medium: '中等', low: '轻微' }
const IMPACT_LABEL = { high: '优先', medium: '建议', low: '可选' }
const IMPACT_TYPE = { high: 'danger', medium: 'warning', low: 'info' }

const scoreClass = (v) => (v >= 75 ? 'ok' : v >= 50 ? 'mid' : 'bad')

const QUICK_PROMPTS = [
  '帮我改掉最严重的那几个问题',
  '把这些经历改得更有说服力',
  '帮我补上缺失的量化结果',
  '这份简历适合投什么岗位？',
]

function scrollChatToBottom() {
  nextTick(() => {
    const el = chatScrollRef.value
    if (el) el.scrollTop = el.scrollHeight
  })
}

async function loadStatus() {
  const res = await api('/api/llm/status')
  if (res.ok && res.data) llmConfigured.value = !!res.data.configured
}

function onFileChange(uploadFile, files) {
  fileList.value = files.slice(-1)
}

function clearFile() {
  fileList.value = []
  uploadRef.value && uploadRef.value.clearFiles()
}

// 上传 PDF / 粘贴文本 / 选已有简历 → 点评
async function startReview() {
  error.value = ''
  const hasFile = fileList.value.length > 0
  if (sourceMode.value === 'pdf' && !hasFile) {
    toast('请先选择一份 PDF 简历', 'err')
    return
  }
  if (sourceMode.value === 'text' && !pastedText.value.trim()) {
    toast('请粘贴简历文本', 'err')
    return
  }
  if (sourceMode.value === 'library' && !resumeId.value) {
    toast('请先选择一份我的简历', 'err')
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
    // 直接用库里已有的简历：可指定版本快照，点评结果也能直接对应到这份简历去改
    const body = { use_llm: llmConfigured.value, open_session: true, focus }
    if (versionId.value) body.version_id = Number(versionId.value)
    else body.resume_id = Number(resumeId.value)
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
        // 与 PDF 模式语义一致：解析出的结构是否存为简历（存了智能体才有工具可调）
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
  messages.value = []
  toolCalls.value = []
  toast(res.data.source === 'llm' ? 'AI 点评完成' : '点评完成（规则引擎）', 'ok')
}

// ---- 从简历库选择 ----
async function loadResumes() {
  const res = await api('/api/resumes?limit=200')
  if (res.ok) resumes.value = Array.isArray(res.data) ? res.data : []
}

async function onResumeChange() {
  versionId.value = ''
  versions.value = []
  if (!resumeId.value) return
  const res = await api('/api/resumes/' + resumeId.value + '/versions')
  if (res.ok) versions.value = Array.isArray(res.data) ? res.data : []
}

async function sendChat() {
  const text = chatInput.value.trim()
  if (!text || sending.value) return
  if (!sessionId.value) {
    toast('请先上传简历完成点评', 'err')
    return
  }
  sending.value = true
  chatError.value = ''
  messages.value.push({ id: 'local-' + Date.now(), role: 'user', content: text })
  chatInput.value = ''
  scrollChatToBottom()

  // 占位 assistant 消息，实时接收流式 token
  const assistantMsg = { id: 'stream-' + Date.now(), role: 'assistant', content: '', loading: true }
  messages.value.push(assistantMsg)

  const res = await streamApi('/api/ai/sessions/' + sessionId.value + '/messages/stream', {
    body: { content: text },
  }, (event, data) => {
    if (event === 'chunk' && data && data.delta) {
      assistantMsg.content += data.delta
      scrollChatToBottom()
    } else if (event === 'tool' && data && data.tool) {
      toolCalls.value.push(data.tool)
      scrollChatToBottom()
    } else if (event === 'done' && data) {
      assistantMsg.id = data.message?.id || assistantMsg.id
      assistantMsg.content = data.reply || assistantMsg.content
      lastSnapshot.value = data.snapshot_version_id || null
      scrollChatToBottom()
    } else if (event === 'error' && data && data.error) {
      chatError.value = data.error
    }
  })

  assistantMsg.loading = false
  sending.value = false
  if (!res.ok) {
    chatError.value = res.error || '发送失败'
    if (!assistantMsg.content) {
      const idx = messages.value.indexOf(assistantMsg)
      if (idx !== -1) messages.value.splice(idx, 1)
    }
  }
  scrollChatToBottom()
}

function useQuickPrompt(q) {
  chatInput.value = q
}

function resetAll() {
  review.value = null
  sessionId.value = ''
  messages.value = []
  toolCalls.value = []
  lastSnapshot.value = null
  chatInput.value = ''
  error.value = ''
  titleInput.value = ''
  pastedText.value = ''
  clearFile()
}

function gotoEditor() {
  const rid = review.value && review.value.resume_id
  if (rid) router.push('/resumes/' + rid)
  else router.push('/resumes')
}

const TOOL_LABELS = {
  update_bullet: '改写要点',
  add_bullet: '新增要点',
  remove_bullet: '删除要点',
  update_basics: '更新基本信息',
  save_version: '保存版本',
  get_resume_snapshot: '读取简历',
}

function toolLabel(t) {
  return TOOL_LABELS[t.name] || t.name
}

onMounted(async () => {
  await Promise.all([loadStatus(), loadResumes()])
})
</script>

<template>
  <div class="spa-page agent-page">
    <div class="spa-page-head">
      <div class="head-text">
        <div class="spa-page-title"><el-icon class="title-icon"><MagicStick /></el-icon>AI 智能体分析</div>
        <div class="small muted">
          上传一份简历，AI 以招聘顾问视角点评并给出修改方案；点评后可继续对话，让智能体直接动手改简历
        </div>
      </div>
      <div class="head-actions">
        <el-button v-if="hasReviewed" :icon="Refresh" @click="resetAll">重新分析</el-button>
      </div>
    </div>

    <el-alert
      v-if="!llmConfigured"
      type="info"
      show-icon
      :closable="false"
      class="mb-3"
      title="尚未接入大模型，当前使用规则引擎点评"
    >
      <div class="llm-guide">
        <span class="small">接入后点评会更深入、更贴近招聘官视角，智能体也能真正调用工具改简历。</span>
        <el-button size="small" type="primary" @click="router.push('/settings')">去接入大模型</el-button>
      </div>
    </el-alert>

    <!-- ============ 上传区 ============ -->
    <el-card v-if="!hasReviewed" class="block-card upload-card" shadow="never">
      <div class="upload-head">
        <el-icon :size="30" class="upload-icon"><UploadFilled /></el-icon>
        <div class="upload-title">上传简历，交给 AI 点评</div>
        <div class="small muted">支持 PDF，也可以直接粘贴文本。解析后不会长期保存原始文件。</div>
      </div>

      <el-segmented
        v-model="sourceMode"
        :options="[
          { label: '我的简历', value: 'library' },
          { label: '上传 PDF', value: 'pdf' },
          { label: '粘贴文本', value: 'text' },
        ]"
        class="mt-3"
      />

      <!-- 从简历库选 -->
      <div v-if="sourceMode === 'library'" class="mt-3">
        <el-form label-position="top">
          <el-form-item label="选择简历">
            <el-select
              v-model="resumeId"
              class="w-full"
              placeholder="从我的简历里选一份"
              @change="onResumeChange"
            >
              <el-option
                v-for="r in resumes"
                :key="r.id"
                :label="r.title + (r.owner_name ? ' · ' + r.owner_name : '')"
                :value="String(r.id)"
              />
            </el-select>
          </el-form-item>
          <el-form-item label="版本（可选，默认用当前内容）">
            <el-select v-model="versionId" class="w-full" placeholder="当前简历内容" clearable>
              <el-option
                v-for="v in versions"
                :key="v.id"
                :label="v.name + (v.is_default ? '（默认）' : '')"
                :value="String(v.id)"
              />
            </el-select>
          </el-form-item>
        </el-form>
        <div class="small muted mt-1">
          {{ resumes.length ? `共 ${resumes.length} 份简历可选` : '还没有简历，去「新建简历」或上传一份' }}
        </div>
      </div>

      <div v-else-if="sourceMode === 'pdf'" class="mt-3">
        <el-upload
          ref="uploadRef"
          drag
          accept=".pdf"
          :auto-upload="false"
          :limit="1"
          :file-list="fileList"
          :on-change="onFileChange"
          :on-exceed="() => toast('一次只能分析一份简历', 'err')"
        >
          <el-icon class="el-icon--upload"><UploadFilled /></el-icon>
          <div class="el-upload__text">把 PDF 拖到这里，或<em>点击选择文件</em></div>
          <template #tip>
            <div class="small muted mt-1">单个文件不超过 12MB，页数不超过 300 页</div>
          </template>
        </el-upload>
      </div>

      <div v-else class="mt-3">
        <el-input
          v-model="pastedText"
          type="textarea"
          :rows="12"
          placeholder="把简历全文粘贴到这里，AI 会先解析结构再点评"
        />
      </div>

      <!-- 关注点：可选提示词，让点评更有倾向性 -->
      <div class="focus-block mt-3">
        <div class="focus-label">
          <el-icon><Aim /></el-icon>
          <span>想让 AI 重点关注什么？</span>
          <span class="small muted">可选，留空按通用标准点评</span>
        </div>
        <el-input
          v-model="focusInput"
          type="textarea"
          :rows="2"
          resize="none"
          maxlength="300"
          show-word-limit
          placeholder="例如：重点看技术深度和项目含金量 / 我是在校生，按校招标准看 / 想转管理岗"
        />
        <div class="focus-presets">
          <button
            v-for="(p, i) in FOCUS_PRESETS"
            :key="i"
            type="button"
            class="focus-chip"
            :class="{ active: focusInput === p }"
            @click="focusInput = focusInput === p ? '' : p"
          >
            {{ p }}
          </button>
        </div>
      </div>

      <div class="upload-options mt-3">
        <template v-if="sourceMode !== 'library'">
          <el-input v-model="titleInput" placeholder="简历名称（可选，留空自动用姓名）" class="title-input" />
          <el-checkbox v-model="saveAsResume">同时存为我的简历</el-checkbox>
        </template>
        <el-button type="primary" size="large" :loading="running" :icon="MagicStick" @click="startReview">
          {{ running ? '分析中…' : '开始 AI 点评' }}
        </el-button>
      </div>

      <el-alert v-if="error" :title="error" type="error" show-icon :closable="false" class="mt-3" />
    </el-card>

    <!-- ============ 结果区：点评 + 对话 ============ -->
    <el-row v-else :gutter="14">
      <!-- 左：点评 -->
      <el-col :xs="24" :lg="14">
        <el-card class="block-card" shadow="never">
          <div class="score-row">
            <div class="score-ring">
              <span class="score-num" :class="scoreClass(review.score)">{{ review.score }}</span>
            </div>
            <div class="score-meta">
              <div class="score-verdict">{{ review.verdict }}</div>
              <div class="mt-1">
                <el-tag :type="review.source === 'llm' ? 'success' : 'warning'" effect="light">
                  {{ review.source === 'llm' ? 'AI 点评' : '规则引擎' }}
                </el-tag>
                <el-tag v-if="review.resume && review.resume.title" class="ml-1" effect="plain" size="small">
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
            class="mb-1"
          />
          <div v-if="review.match_ready" class="match-ready">
            <el-icon><Aim /></el-icon>
            <span>{{ review.match_ready }}</span>
          </div>
        </el-card>

        <!-- 亮点 -->
        <el-card class="block-card mt-3" shadow="never">
          <template #header>
            <div class="card-head"><span class="dot ok"></span><span>亮点（{{ (review.strengths || []).length }}）</span></div>
          </template>
          <el-empty v-if="!(review.strengths || []).length" description="暂无" :image-size="56" />
          <div v-for="(s, i) in review.strengths || []" :key="'s' + i" class="list-item">
            <el-tag type="success" effect="plain" size="small" class="mr-1">亮点</el-tag>
            <span class="item-point">{{ s.point }}</span>
            <div v-if="s.evidence" class="small muted">依据：{{ s.evidence }}</div>
          </div>
        </el-card>

        <!-- 问题清单 -->
        <el-card class="block-card mt-3" shadow="never">
          <template #header>
            <div class="card-head"><span class="dot err"></span><span>需要改进（{{ (review.issues || []).length }}）</span></div>
          </template>
          <el-empty v-if="!(review.issues || []).length" description="暂无" :image-size="56" />
          <div v-for="(it, i) in review.issues || []" :key="'i' + i" class="issue-item">
            <div class="issue-top">
              <el-tag :type="SEVERITY_TYPE[it.severity] || 'info'" size="small" effect="light">
                {{ SEVERITY_LABEL[it.severity] || it.severity }}
              </el-tag>
              <span class="issue-point">{{ it.point }}</span>
            </div>
            <div v-if="it.why" class="issue-why small">
              <span class="kv">为什么</span>{{ it.why }}
            </div>
            <div v-if="it.fix" class="issue-fix small">
              <span class="kv">怎么改</span>{{ it.fix }}
            </div>
          </div>
        </el-card>

        <!-- 行动建议 -->
        <el-card class="block-card mt-3" shadow="never">
          <template #header>
            <div class="card-head"><span class="dot brand"></span><span>优先动作（{{ (review.suggestions || []).length }}）</span></div>
          </template>
          <el-empty v-if="!(review.suggestions || []).length" description="暂无" :image-size="56" />
          <div v-for="(sg, i) in review.suggestions || []" :key="'g' + i" class="sugg-item">
            <el-tag :type="IMPACT_TYPE[sg.impact] || 'info'" size="small" effect="plain">
              {{ IMPACT_LABEL[sg.impact] || sg.impact }}
            </el-tag>
            <span class="sugg-action">{{ sg.action }}</span>
          </div>
        </el-card>

        <div v-if="review.resume_id" class="mt-3">
          <el-button type="primary" plain :icon="Document" @click="gotoEditor">去编辑器查看这份简历</el-button>
        </div>
      </el-col>

      <!-- 右：智能体对话 -->
      <el-col :xs="24" :lg="10">
        <el-card class="block-card chat-panel" shadow="never">
          <template #header>
            <div class="chat-head">
              <div class="card-head">
                <el-icon class="brand-icon"><MagicStick /></el-icon>
                <span>让智能体帮你改</span>
              </div>
              <el-button size="small" text :icon="RefreshRight" :disabled="sending" @click="messages = []; toolCalls = []; lastSnapshot = null">
                清空对话
              </el-button>
            </div>
          </template>

          <el-alert v-if="chatError" :title="chatError" type="error" show-icon :closable="false" class="mb-2" />
          <el-alert
            v-if="!sessionId"
            type="info"
            show-icon
            :closable="false"
            title="会话未就绪，请重新分析一次"
            class="mb-2"
          />

          <div ref="chatScrollRef" class="chat-messages">
            <div v-if="!messages.length && !toolCalls.length" class="chat-empty">
              <el-icon :size="24"><MagicStick /></el-icon>
              <div class="small muted">点评看完了？直接告诉智能体你想怎么改，它会写进简历：</div>
              <div class="quick-prompts">
                <button
                  v-for="(q, i) in QUICK_PROMPTS"
                  :key="i"
                  type="button"
                  class="quick-prompt"
                  :disabled="sending || !llmConfigured || !sessionId"
                  @click="useQuickPrompt(q)"
                >
                  {{ q }}
                </button>
              </div>
            </div>

            <div v-for="(t, i) in toolCalls" :key="'t' + i" class="tool-item" :class="{ failed: !t.ok }">
              <el-icon class="tool-icon">
                <component :is="t.ok ? CircleCheckFilled : CircleCloseFilled" />
              </el-icon>
              <div class="tool-body">
                <div class="tool-title">
                  {{ toolLabel(t) }}
                  <el-tag size="small" :type="t.ok ? 'success' : 'danger'" effect="plain">
                    {{ t.ok ? '已执行' : '失败' }}
                  </el-tag>
                </div>
                <div v-if="t.result && (t.result.message || t.result.error)" class="small muted">
                  {{ t.result.message || t.result.error }}
                </div>
                <div v-if="t.result && t.result.new && t.result.old" class="small tool-diff">
                  <span class="old">{{ t.result.old }}</span>
                  <span class="arrow">↓</span>
                  <span class="new">{{ t.result.new }}</span>
                </div>
              </div>
            </div>

            <div v-for="(m, i) in messages" :key="m.id || i" class="msg" :class="m.role">
              <div class="bubble">{{ m.content }}</div>
            </div>
            <div v-if="sending" class="msg assistant">
              <div class="bubble typing">思考中<span class="dots"><i></i><i></i><i></i></span></div>
            </div>
          </div>

          <AiUndoBar
            v-if="lastSnapshot && review && review.resume_id"
            :resume-id="review.resume_id"
            :version-id="lastSnapshot"
            class="mb-2"
            @undone="lastSnapshot = null"
          />

          <div class="chat-input">
            <el-input
              v-model="chatInput"
              type="textarea"
              :rows="3"
              resize="none"
              placeholder="想让 AI 怎么改？（Ctrl+Enter 发送）"
              :disabled="!llmConfigured || !sessionId || sending"
              @keydown.ctrl.enter="sendChat"
            />
            <el-button
              type="primary"
              :loading="sending"
              :disabled="!llmConfigured || !sessionId || !chatInput.trim()"
              @click="sendChat"
            >
              发送
            </el-button>
          </div>
          <div class="small muted chat-tip">智能体会把改动直接写进简历，可在时间线查看</div>
        </el-card>
      </el-col>
    </el-row>
  </div>
</template>

<style scoped>
.title-icon {
  margin-right: 6px;
  color: var(--c-brand, #1f4e79);
}

.head-actions {
  display: flex;
  gap: 8px;
}

.mt-1 {
  margin-top: 6px;
}

.mt-3 {
  margin-top: 14px;
}

.mb-1 {
  margin-bottom: 6px;
}

.mb-2 {
  margin-bottom: 8px;
}

.mb-3 {
  margin-bottom: 14px;
}

.ml-1 {
  margin-left: 6px;
}

.mr-1 {
  margin-right: 6px;
}

.llm-guide {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
  margin-top: 4px;
}

.block-card {
  border-radius: 12px;
}

/* 上传区 */
.upload-card {
  max-width: 860px;
  margin: 0 auto;
}

.upload-head {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 6px;
  text-align: center;
  padding: 8px 0 4px;
}

.upload-icon {
  color: var(--c-brand, #1f4e79);
}

.upload-title {
  font-size: 17px;
  font-weight: 700;
  color: var(--c-ink, #16202b);
}

.upload-options {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
}

.title-input {
  max-width: 280px;
}

.w-full {
  width: 100%;
}

/* ---- 关注点输入区 ---- */
.focus-block {
  padding: 14px 16px;
  border-radius: 12px;
  background: linear-gradient(180deg, #f8fbff 0%, #f3f7fc 100%);
  border: 1px solid var(--c-brand-line, #cfe0f2);
}

.focus-label {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-bottom: 8px;
  font-size: 13px;
  font-weight: 600;
  color: var(--c-brand, #1f4e79);
}

.focus-label .small.muted {
  font-weight: 400;
  margin-left: auto;
  color: var(--c-ink-faint, #8b96a3);
}

.focus-presets {
  display: flex;
  flex-wrap: wrap;
  gap: 7px;
  margin-top: 10px;
}

.focus-chip {
  padding: 5px 12px;
  border-radius: 999px;
  border: 1px solid var(--c-line, #dde3ea);
  background: #fff;
  font-size: 12.5px;
  color: var(--c-ink-2, #3d4a58);
  cursor: pointer;
  transition: all 0.16s ease;
  white-space: nowrap;
}

.focus-chip:hover {
  border-color: var(--c-brand, #1f4e79);
  color: var(--c-brand, #1f4e79);
  background: var(--c-brand-soft, #e8f0f8);
  transform: translateY(-1px);
}

.focus-chip.active {
  border-color: var(--c-brand, #1f4e79);
  background: var(--c-brand, #1f4e79);
  color: #fff;
  box-shadow: 0 2px 8px rgba(31, 78, 121, 0.25);
}

/* 点评结果 */
.card-head {
  display: flex;
  align-items: center;
  gap: 6px;
  font-weight: 650;
}

.brand-icon {
  color: var(--c-brand, #1f4e79);
}

.score-row {
  display: flex;
  align-items: center;
  gap: 18px;
}

.score-ring {
  width: 84px;
  height: 84px;
  border-radius: 50%;
  border: 3px solid var(--c-line, #dde3ea);
  display: grid;
  place-items: center;
  flex: 0 0 84px;
}

.score-num {
  font-size: 28px;
  font-weight: 750;
  line-height: 1;
}

.score-num.ok {
  color: var(--c-ok, #1c7c54);
}

.score-num.mid {
  color: var(--c-warn, #a8620a);
}

.score-num.bad {
  color: var(--c-danger, #b3261e);
}

.score-verdict {
  font-size: 15px;
  font-weight: 650;
}

.impression {
  margin: 12px 0 8px;
  line-height: 1.8;
  color: var(--c-ink-2, #3d4a58);
}

.match-ready {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-top: 8px;
  padding: 8px 12px;
  border-radius: 8px;
  background: var(--c-surface-2, #f7f9fc);
  font-size: 13px;
  color: var(--c-brand, #1f4e79);
}

.list-item {
  padding: 6px 0;
  border-bottom: 1px dashed var(--c-line-soft, #e8edf2);
}

.list-item:last-child {
  border-bottom: none;
}

.item-point {
  font-weight: 550;
}

.issue-item {
  padding: 10px 0;
  border-bottom: 1px dashed var(--c-line-soft, #e8edf2);
}

.issue-item:last-child {
  border-bottom: none;
}

.issue-top {
  display: flex;
  align-items: flex-start;
  gap: 6px;
}

.issue-point {
  flex: 1;
  min-width: 0;
  font-weight: 550;
  font-size: 13px;
  line-height: 1.5;
  word-break: break-word;
}

.issue-why,
.issue-fix {
  margin-top: 5px;
  line-height: 1.6;
  color: var(--c-ink-2, #3d4a58);
  padding-left: 2px;
}

.issue-fix {
  color: var(--c-ok, #1c7c54);
}

.kv {
  display: inline-block;
  min-width: 40px;
  font-weight: 600;
  color: var(--c-ink-faint, #8b96a3);
  margin-right: 4px;
}

.sugg-item {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 7px 0;
}

.sugg-action {
  font-size: 13px;
}

/* 对话区 */
.chat-panel {
  position: sticky;
  top: 16px;
}

.chat-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.chat-messages {
  height: 420px;
  overflow-y: auto;
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 4px 2px;
}

.chat-empty {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 8px;
  padding: 18px 8px;
  text-align: center;
  color: var(--c-ink-faint, #8b96a3);
}

.quick-prompts {
  display: flex;
  flex-direction: column;
  gap: 6px;
  width: 100%;
  margin-top: 4px;
}

.quick-prompt {
  width: 100%;
  text-align: left;
  padding: 8px 12px;
  border-radius: 8px;
  border: 1px solid var(--c-line, #dde3ea);
  background: #fff;
  font-size: 12.5px;
  color: var(--c-ink-2, #3d4a58);
  cursor: pointer;
  transition: border-color 0.14s ease, background 0.14s ease;
}

.quick-prompt:hover:not(:disabled) {
  border-color: var(--c-brand, #1f4e79);
  background: var(--c-surface-2, #f7f9fc);
}

.quick-prompt:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.msg {
  display: flex;
}

.msg.user {
  justify-content: flex-end;
}

.msg .bubble {
  max-width: 88%;
  padding: 8px 12px;
  border-radius: 12px;
  line-height: 1.7;
  font-size: 13px;
  white-space: pre-wrap;
  word-break: break-word;
}

.msg.user .bubble {
  background: var(--c-brand, #1f4e79);
  color: #fff;
  border-bottom-right-radius: 4px;
}

.msg.assistant .bubble {
  background: var(--c-surface-3, #f2f5f8);
  border-bottom-left-radius: 4px;
}

.msg .bubble.typing {
  color: var(--c-ink-faint, #8b96a3);
}

.dots {
  display: inline-flex;
  gap: 3px;
  margin-left: 4px;
}

.dots i {
  width: 4px;
  height: 4px;
  border-radius: 50%;
  background: currentColor;
  animation: blink 1s infinite ease-in-out;
}

.dots i:nth-child(2) {
  animation-delay: 0.15s;
}

.dots i:nth-child(3) {
  animation-delay: 0.3s;
}

@keyframes blink {
  0%,
  80%,
  100% {
    opacity: 0.25;
  }
  40% {
    opacity: 1;
  }
}

.tool-item {
  display: flex;
  gap: 8px;
  padding: 8px 10px;
  border-radius: 10px;
  background: var(--c-ok-soft, #e6f4ee);
  border: 1px solid var(--c-ok-line, #c4e3d5);
}

.tool-item.failed {
  background: var(--c-danger-soft, #fbeaea);
  border-color: var(--c-danger-line, #f0c9c6);
}

.tool-icon {
  color: var(--c-ok, #1c7c54);
  flex: none;
  margin-top: 1px;
}

.tool-item.failed .tool-icon {
  color: var(--c-danger, #b3261e);
}

.tool-body {
  min-width: 0;
  flex: 1;
}

.tool-title {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 12.5px;
  font-weight: 600;
  color: var(--c-ink-2, #3d4a58);
}

.tool-diff {
  margin-top: 3px;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.tool-diff .old {
  color: var(--c-ink-faint, #8b96a3);
  text-decoration: line-through;
}

.tool-diff .arrow {
  color: var(--c-ink-faint, #8b96a3);
}

.tool-diff .new {
  color: var(--c-ink, #16202b);
  font-weight: 500;
}

.chat-input {
  display: flex;
  align-items: flex-end;
  gap: 8px;
  margin-top: 10px;
}

.chat-tip {
  margin-top: 6px;
}

.dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  display: inline-block;
}

.dot.ok {
  background: var(--c-ok, #1c7c54);
}

.dot.err {
  background: var(--c-danger, #b3261e);
}

.dot.brand {
  background: var(--c-brand, #1f4e79);
}

@media (max-width: 1200px) {
  .chat-panel {
    position: static;
    margin-top: 14px;
  }
}
</style>
