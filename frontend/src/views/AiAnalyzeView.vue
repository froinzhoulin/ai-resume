<script setup>
// /ai-analyze：AI 简历分析（针对岗位的深度诊断）。
// 与「要点诊断」的区别：这里以招聘官视角输出可读报告——
// 总评 / 优势 / 差距 / 优先行动 / 面试预判；LLM 优先，没配 Key 时用规则版兜底。
import { computed, nextTick, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import {
  Aim,
  ChatDotRound,
  CircleCheckFilled,
  CircleCloseFilled,
  Close,
  MagicStick,
  QuestionFilled,
  Refresh,
  RefreshRight,
  Search,
  Setting,
  Upload,
} from '@element-plus/icons-vue'

import { api, streamApi } from '../api'
import AiUndoBar from '../components/AiUndoBar.vue'
import { toast } from '../stores/tasks'

const route = useRoute()
const router = useRouter()
const llmConfigured = ref(true)

const resumes = ref([])
const jobs = ref([])
const resumeId = ref('')
const versions = ref([])
const versionId = ref('')
const jobId = ref('')
const jdText = ref('')
const useLlm = ref(true)

const running = ref(false)
const result = ref(null)
const loadError = ref('')

// ---- 对话智能体（会话内保留上下文） ----
const chatSessionId = ref('')
const chatMessages = ref([])
const chatInput = ref('')
const sending = ref(false)
const chatKey = ref('')
const chatError = ref('')
const chatScrollRef = ref(null)
// 工具调用记录：{name, arguments, result, ok} —— 展示 AI 动手改了什么
const toolCalls = ref([])
// 最近一轮 AI 写操作的「修改前快照」版本 id：有值就显示撤销横幅
const lastSnapshot = ref(null)
// 抽屉对话框开关
const chatOpen = ref(false)

// 常用开场白：降低「不知道能问什么」的门槛
const QUICK_PROMPTS = [
  '帮我把量化不够的要点补上数字',
  '让我的经历更贴合这个岗位的要求',
  '把第一条经历的要点改得更有冲击力',
  '我该优先改哪一条？',
]

// 是否已绑定简历（没绑定的话 AI 改不了任何东西）
const chatBound = computed(() => !!(resumeId.value || versionId.value))

async function openChat() {
  chatOpen.value = true
}

// 抽屉打开时确保会话已就绪（懒创建，避免每次进页面都建会话）
async function onChatOpen() {
  if (!llmConfigured.value || !chatBound.value) return
  await ensureChatSession()
  scrollChatToBottom()
}

function useQuickPrompt(text) {
  chatInput.value = text
}

// 新消息后滚到底部（等 DOM 更新完）
function scrollChatToBottom() {
  nextTick(() => {
    const el = chatScrollRef.value
    if (el) el.scrollTop = el.scrollHeight
  })
}

const LEVEL_TYPE = { high: 'error', medium: 'warning', low: 'info' }
const LEVEL_LABEL = { high: '高', medium: '中', low: '低' }
const IMPACT_TYPE = { high: 'danger', medium: 'warning', low: 'info' }

const selectedJob = computed(() => jobs.value.find((j) => String(j.id) === jobId.value) || null)

const scoreClass = (v) => (v >= 75 ? 'ok' : v >= 50 ? 'mid' : 'bad')

async function loadOptions() {
  const [r, j, s] = await Promise.all([
    api('/api/resumes?limit=200'),
    api('/api/jobs?limit=200'),
    api('/api/llm/status'),
  ])
  if (r.ok) resumes.value = Array.isArray(r.data) ? r.data : []
  else loadError.value = r.error || '简历列表加载失败'
  if (j.ok) jobs.value = Array.isArray(j.data) ? j.data : []
  // 未配置 LLM 时页面顶部给出配置引导（LLM 版报告比规则版深入得多）
  if (s.ok && s.data) llmConfigured.value = !!s.data.configured
}

function goSettings() {
  router.push('/settings')
}

async function loadVersions() {
  versions.value = []
  versionId.value = ''
  if (!resumeId.value) return
  const res = await api('/api/resumes/' + resumeId.value + '/versions')
  if (!res.ok) {
    toast(res.error || '版本列表加载失败', 'err')
    return
  }
  versions.value = Array.isArray(res.data) ? res.data : []
}

function pickJob() {
  const job = selectedJob.value
  if (!job) {
    jdText.value = ''
    return
  }
  jdText.value = job.raw_text || ''
  toast(`已载入岗位「${job.title}」的 JD`, 'ok')
}

async function run() {
  if (!jdText.value.trim() && !jobId.value) {
    toast('请选择岗位或粘贴 JD', 'err')
    return
  }
  running.value = true
  result.value = null
  const body = { jd_text: jdText.value.trim(), use_llm: useLlm.value }
  if (jobId.value) body.job_id = Number(jobId.value)
  if (versionId.value) body.version_id = Number(versionId.value)
  else if (resumeId.value) body.resume_id = Number(resumeId.value)
  else {
    running.value = false
    toast('请先选择一份简历', 'err')
    return
  }
  const res = await api('/api/ai/analyze', { method: 'POST', body })
  running.value = false
  if (!res.ok) {
    toast(res.error || 'AI 分析失败', 'err')
    return
  }
  result.value = res.data
  toast(res.data.source === 'llm' ? 'AI 分析完成' : '分析完成（规则引擎）', 'ok')
  // 报告出来后预热对话会话（用户点悬浮按钮时能立刻开聊）
  if (llmConfigured.value && chatBound.value) await ensureChatSession()
}

// ---- 对话会话 ----

function currentChatKey() {
  return [resumeId.value, versionId.value, jobId.value, jdText.value.trim().slice(0, 60)].join('|')
}

async function ensureChatSession() {
  const key = currentChatKey()
  if (chatSessionId.value && chatKey.value === key) return
  chatKey.value = key
  chatSessionId.value = ''
  chatMessages.value = []
  chatError.value = ''
  lastSnapshot.value = null
  const body = { jd_text: jdText.value.trim() }
  if (jobId.value) body.job_id = Number(jobId.value)
  if (versionId.value) body.version_id = Number(versionId.value)
  else if (resumeId.value) body.resume_id = Number(resumeId.value)
  const res = await api('/api/ai/sessions', { method: 'POST', body })
  if (!res.ok) {
    chatError.value = res.error || '会话创建失败'
    return
  }
  chatSessionId.value = res.data.id
  // 恢复历史：role=tool 的记录还原成工具卡片，其余作为聊天消息
  const restored = res.data.messages || []
  chatMessages.value = restored.filter((m) => m.role !== 'tool')
  toolCalls.value = restored
    .filter((m) => m.role === 'tool')
    .map((m) => {
      try {
        return JSON.parse(m.content)
      } catch {
        return null
      }
    })
    .filter(Boolean)
  scrollChatToBottom()
}

async function sendChat() {
  const text = chatInput.value.trim()
  if (!text || sending.value) return
  if (!chatSessionId.value) {
    await ensureChatSession()
    if (!chatSessionId.value) return
  }
  sending.value = true
  chatError.value = ''
  // 乐观显示用户消息
  chatMessages.value.push({ id: 'local-' + Date.now(), role: 'user', content: text, created_at: '' })
  chatInput.value = ''
  scrollChatToBottom()

  const assistantMsg = { id: 'stream-' + Date.now(), role: 'assistant', content: '', loading: true, created_at: '' }
  chatMessages.value.push(assistantMsg)

  const res = await streamApi('/api/ai/sessions/' + chatSessionId.value + '/messages/stream', {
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
      assistantMsg.created_at = data.message?.created_at || ''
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
      const idx = chatMessages.value.indexOf(assistantMsg)
      if (idx !== -1) chatMessages.value.splice(idx, 1)
    }
  }
  scrollChatToBottom()
}

// 工具调用的中文描述
const TOOL_LABELS = {
  update_bullet: '改写要点',
  add_bullet: '新增要点',
  remove_bullet: '删除要点',
  update_basics: '更新基本信息',
  save_version: '保存版本',
  get_resume_snapshot: '读取简历',
}

function toolLabel(t) {
  const base = TOOL_LABELS[t.name] || t.name
  const path = t.arguments && t.arguments.path
  return path ? `${base} · ${path}` : base
}

async function resetChat() {
  chatKey.value = ''
  await ensureChatSession()
  toast('已开启新会话', 'ok')
}

onMounted(async () => {
  await loadOptions()
  // 深链预填：?resume_id=1&job_id=2[&auto=1]
  const q = route.query
  if (q.resume_id) {
    resumeId.value = String(q.resume_id)
    await loadVersions()
  }
  if (q.version_id) versionId.value = String(q.version_id)
  if (q.job_id) {
    jobId.value = String(q.job_id)
    pickJob()
  }
  if (q.auto === '1' && (resumeId.value || versionId.value)) {
    await run()
  }
})
</script>

<template>
  <div class="spa-page">
    <div class="spa-page-head">
      <div class="head-text">
        <div class="spa-page-title"><el-icon class="page-icon"><Aim /></el-icon>AI 简历分析</div>
        <div class="small muted">
          以招聘官视角针对目标岗位分析简历：总评 / 优势 / 差距 / 优先行动 / 面试预判。未配置 LLM 时使用规则引擎兜底。
        </div>
      </div>
    </div>

    <el-row :gutter="16">
      <!-- 左：输入区 -->
      <el-col :xs="24" :md="9">
        <el-card class="block-card" shadow="never">
          <template #header>
            <div class="card-head"><el-icon><Search /></el-icon><span>分析对象</span></div>
          </template>
          <el-form label-position="top">
            <el-form-item label="简历">
              <el-select v-model="resumeId" class="w-full" placeholder="选择简历" @change="loadVersions">
                <el-option v-for="r in resumes" :key="r.id" :label="r.title" :value="String(r.id)" />
              </el-select>
            </el-form-item>
            <el-form-item label="版本（可选）">
              <el-select v-model="versionId" class="w-full" placeholder="默认版本">
                <el-option label="默认版本" value="" />
                <el-option
                  v-for="v in versions"
                  :key="v.id"
                  :label="v.name + (v.is_default ? '（默认）' : '')"
                  :value="String(v.id)"
                />
              </el-select>
            </el-form-item>
            <el-form-item label="目标岗位（可选，选后自动载入 JD）">
              <el-select v-model="jobId" class="w-full" placeholder="从岗位库选择" clearable @change="pickJob">
                <el-option
                  v-for="j in jobs"
                  :key="j.id"
                  :label="(j.company || '未命名公司') + ' · ' + (j.title || '')"
                  :value="String(j.id)"
                />
              </el-select>
            </el-form-item>
          </el-form>
        </el-card>

        <el-card class="block-card" shadow="never">
          <template #header>
            <div class="card-head"><el-icon><Upload /></el-icon><span>岗位 JD</span></div>
          </template>
          <el-input
            v-model="jdText"
            type="textarea"
            :rows="8"
            placeholder="选择岗位后自动填充；也可直接粘贴岗位职责 + 任职要求"
          />
          <div class="row mt-2">
            <el-switch v-model="useLlm" active-text="使用 LLM" inactive-text="仅规则" />
            <el-button type="primary" :icon="Refresh" :loading="running" class="ml-auto" @click="run">
              {{ running ? '分析中…' : '开始 AI 分析' }}
            </el-button>
          </div>
        </el-card>
      </el-col>

      <!-- 右：结果区 -->
      <el-col :xs="24" :md="15">
        <el-alert
          v-if="!llmConfigured"
          type="info"
          show-icon
          :closable="false"
          class="mb-2"
          title="尚未接入大模型，当前使用规则引擎分析"
        >
          <div class="llm-guide">
            <span class="small">接入后报告会由 LLM 生成，更深入、更贴合岗位语境（设置页支持一键填入常见厂商）。</span>
            <el-button size="small" type="primary" :icon="Setting" @click="goSettings">去接入大模型</el-button>
          </div>
        </el-alert>
        <el-alert v-if="loadError" :title="loadError" type="error" show-icon :closable="false" class="mb-2" />

        <el-card v-if="!result" class="block-card" shadow="never">
          <el-empty description="选择简历与岗位后，点击「开始 AI 分析」" />
        </el-card>

        <template v-else>
          <!-- 总评卡 -->
          <el-card class="block-card" shadow="never">
            <div class="score-row">
              <div class="score-ring">
                <span class="score-num" :class="scoreClass(result.score)">{{ result.score }}</span>
              </div>
              <div class="score-meta">
                <div class="score-verdict">{{ result.verdict }}</div>
                <div class="mt-1">
                  <el-tag :type="result.source === 'llm' ? 'success' : 'warning'" effect="light">
                    {{ result.source === 'llm' ? 'LLM 分析' : '规则引擎' }}
                  </el-tag>
                  <el-tag v-for="(v, k) in result.breakdown" :key="k" class="ml-1" effect="plain" size="small">
                    {{ { keyword_coverage: '关键词', skill_coverage: '技能', semantic_similarity: '语义', quantification: '量化' }[k] || k }}
                    {{ v }}
                  </el-tag>
                  <el-tag
                    v-if="result.semantic_details && result.semantic_details.semantic_mode"
                    class="ml-1"
                    size="small"
                    effect="plain"
                    :type="result.semantic_details.fallback ? 'warning' : 'info'"
                    :title="result.semantic_details.fallback_reason || ''"
                  >
                    {{ result.semantic_details.semantic_mode === 'embedding' ? 'Embedding' : '本地 TF-IDF' }}
                    <template v-if="result.semantic_details.fallback"> · 已回退</template>
                  </el-tag>
                </div>
              </div>
            </div>
            <el-divider />
            <p class="summary-text">{{ result.summary }}</p>
            <el-alert
              v-for="(w, i) in result.warnings || []"
              :key="'w' + i"
              :title="w"
              type="warning"
              show-icon
              :closable="false"
              class="mb-1"
            />
          </el-card>

          <!-- 优势 -->
          <el-card class="block-card" shadow="never">
            <template #header>
              <div class="card-head"><span class="dot ok"></span><span>优势（{{ (result.strengths || []).length }}）</span></div>
            </template>
            <el-empty v-if="!(result.strengths || []).length" description="暂无" :image-size="60" />
            <div v-for="(s, i) in result.strengths || []" :key="'s' + i" class="list-item">
              <el-tag type="success" effect="plain" size="small" class="mr-1">优势</el-tag>
              <span class="item-point">{{ s.point }}</span>
              <div v-if="s.evidence" class="small muted">依据：{{ s.evidence }}</div>
            </div>
          </el-card>

          <!-- 差距 -->
          <el-card class="block-card" shadow="never">
            <template #header>
              <div class="card-head"><span class="dot err"></span><span>与岗位的差距（{{ (result.gaps || []).length }}）</span></div>
            </template>
            <el-empty v-if="!(result.gaps || []).length" description="暂无" :image-size="60" />
            <el-alert
              v-for="(g, i) in result.gaps || []"
              :key="'g' + i"
              :type="LEVEL_TYPE[g.level] || 'info'"
              :closable="false"
              show-icon
              class="mb-1"
            >
              <template #title>
                <span class="item-point">{{ g.point }}</span>
                <el-tag :type="LEVEL_TYPE[g.level] || 'info'" size="small" class="ml-1">影响 {{ LEVEL_LABEL[g.level] || g.level }}</el-tag>
              </template>
              <div v-if="g.suggestion" class="small">建议：{{ g.suggestion }}</div>
            </el-alert>
          </el-card>

          <!-- 优先行动 -->
          <el-card class="block-card" shadow="never">
            <template #header>
              <div class="card-head"><span class="dot brand"></span><span>优先行动（{{ (result.priority_actions || []).length }}）</span></div>
            </template>
            <el-empty v-if="!(result.priority_actions || []).length" description="暂无" :image-size="60" />
            <el-table v-else :data="result.priority_actions" size="small" border stripe>
              <el-table-column type="index" label="#" width="46" />
              <el-table-column prop="action" label="行动" min-width="200" />
              <el-table-column prop="why" label="原因" min-width="160" />
              <el-table-column label="影响" width="88">
                <template #default="{ row }">
                  <el-tag :type="IMPACT_TYPE[row.impact] || 'info'" size="small" effect="plain">
                    {{ LEVEL_LABEL[row.impact] || row.impact }}
                  </el-tag>
                </template>
              </el-table-column>
            </el-table>
          </el-card>

          <!-- 面试预判 -->
          <el-card class="block-card" shadow="never">
            <template #header>
              <div class="card-head"><span class="dot warn"></span><span>面试预判（{{ (result.interview_questions || []).length }}）</span></div>
            </template>
            <el-empty v-if="!(result.interview_questions || []).length" description="暂无" :image-size="60" />
            <el-timeline v-else>
              <el-timeline-item
                v-for="(q, i) in result.interview_questions || []"
                :key="'q' + i"
                :type="i === 0 ? 'primary' : 'info'"
                :hollow="i !== 0"
              >
                {{ q }}
              </el-timeline-item>
            </el-timeline>
          </el-card>

        </template>
      </el-col>
    </el-row>

    <!-- 悬浮按钮：唤起 AI 简历修改助手 -->
    <button class="ai-fab" type="button" title="AI 修改简历" @click="openChat">
      <el-icon :size="20"><MagicStick /></el-icon>
      <span class="fab-text">AI 修改简历</span>
    </button>

    <!-- 抽屉对话框：与 AI 教练对话，直接改简历 -->
    <el-drawer
      v-model="chatOpen"
      :with-header="false"
      size="520px"
      class="ai-chat-drawer"
      @open="onChatOpen"
    >
      <div class="drawer-head">
        <div class="drawer-title">
          <el-icon class="drawer-icon"><MagicStick /></el-icon>
          <span>AI 修改简历</span>
          <el-tag v-if="chatSessionId" size="small" type="info" effect="plain" class="ml-1">
            会话 {{ chatSessionId }}
          </el-tag>
        </div>
        <div class="drawer-actions">
          <el-tooltip content="同一会话内保留上下文；换简历/岗位会自动新建会话" placement="bottom">
            <el-icon class="help-icon"><QuestionFilled /></el-icon>
          </el-tooltip>
          <el-button size="small" text :icon="RefreshRight" :disabled="sending" @click="resetChat">新会话</el-button>
          <el-button size="small" text :icon="Close" @click="chatOpen = false" />
        </div>
      </div>

      <div class="drawer-body">
        <el-alert
          v-if="!llmConfigured"
          type="warning"
          show-icon
          :closable="false"
          title="对话需要大模型：请在设置页接入后使用"
          class="mb-2"
        />
        <el-alert
          v-else-if="!chatBound"
          type="info"
          show-icon
          :closable="false"
          title="请先在左侧选择简历与岗位，AI 才能针对性地帮你改"
          class="mb-2"
        />
        <el-alert v-if="chatError" :title="chatError" type="error" show-icon :closable="false" class="mb-2" />

        <div ref="chatScrollRef" class="chat-messages drawer-messages">
          <div v-if="!chatMessages.length && !toolCalls.length" class="chat-empty">
            <el-icon :size="26"><ChatDotRound /></el-icon>
            <div class="empty-title">说说你想怎么改</div>
            <div class="small muted">
              AI 会先读懂你的简历和这个岗位，再直接改成可用的文字。试试：
            </div>
            <div class="quick-prompts">
              <button
                v-for="(q, i) in QUICK_PROMPTS"
                :key="i"
                type="button"
                class="quick-prompt"
                :disabled="sending || !llmConfigured || !chatBound"
                @click="useQuickPrompt(q)"
              >
                {{ q }}
              </button>
            </div>
          </div>

          <!-- 工具调用记录：AI 动手改简历的过程 -->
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

          <div v-for="(m, i) in chatMessages" :key="m.id || i" class="msg" :class="m.role">
            <div class="bubble">{{ m.content }}</div>
          </div>
          <div v-if="sending" class="msg assistant">
            <div class="bubble typing">思考中<span class="dots"><i></i><i></i><i></i></span></div>
          </div>
        </div>
      </div>

      <div class="drawer-foot">
        <AiUndoBar
          v-if="lastSnapshot && resumeId"
          :resume-id="resumeId"
          :version-id="lastSnapshot"
          class="mb-2"
          @undone="lastSnapshot = null"
        />
        <el-input
          v-model="chatInput"
          type="textarea"
          :rows="3"
          resize="none"
          placeholder="想让 AI 怎么改？例如「把第一条要点改得更量化」（Ctrl+Enter 发送）"
          :disabled="!llmConfigured || !chatBound || sending"
          @keydown.ctrl.enter="sendChat"
        />
        <div class="foot-actions">
          <span class="small muted">AI 改动前会自动存快照，可整轮撤销；记录可在时间线查看</span>
          <el-button
            type="primary"
            :loading="sending"
            :disabled="!llmConfigured || !chatBound || !chatInput.trim()"
            @click="sendChat"
          >
            发送
          </el-button>
        </div>
      </div>
    </el-drawer>
  </div>
</template>

<style scoped>
.head-text {
  min-width: 0;
}

.page-icon {
  margin-right: 6px;
  color: var(--c-brand, #1f4e79);
}

.block-card {
  margin-bottom: 14px;
}

.block-card:last-child {
  margin-bottom: 0;
}

.card-head {
  display: flex;
  align-items: center;
  gap: 6px;
  font-weight: 650;
}

.w-full {
  width: 100%;
}

.row {
  display: flex;
  align-items: center;
  gap: 10px;
}

.mt-1 {
  margin-top: 6px;
}

.mt-2 {
  margin-top: 12px;
}

.mb-1 {
  margin-bottom: 6px;
}

.mb-2 {
  margin-bottom: 12px;
}

.ml-1 {
  margin-left: 6px;
}

.ml-auto {
  margin-left: auto;
}

.mr-1 {
  margin-right: 6px;
}

.score-row {
  display: flex;
  align-items: center;
  gap: 18px;
}

.score-ring {
  width: 88px;
  height: 88px;
  border-radius: 50%;
  border: 3px solid var(--c-line, #dde3ea);
  display: grid;
  place-items: center;
  flex: 0 0 88px;
}

.score-num {
  font-size: 30px;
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
  font-size: 16px;
  font-weight: 650;
}

.summary-text {
  margin: 0;
  line-height: 1.8;
  color: var(--c-ink-2, #3d4a58);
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

.dot.warn {
  background: var(--c-warn, #a8620a);
}

.dot.brand {
  background: var(--c-brand, #1f4e79);
}

.llm-guide {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
  margin-top: 4px;
}

/* ---- 悬浮按钮 ---- */
.ai-fab {
  position: fixed;
  right: 26px;
  bottom: 26px;
  z-index: 2000;
  display: inline-flex;
  align-items: center;
  gap: 8px;
  padding: 12px 18px;
  border: none;
  border-radius: 999px;
  background: linear-gradient(135deg, #1f4e79, #3d7cb0);
  color: #fff;
  font-size: 14px;
  font-weight: 600;
  cursor: pointer;
  box-shadow: 0 6px 20px rgba(31, 78, 121, 0.35);
  transition: transform 0.16s ease, box-shadow 0.16s ease;
}

.ai-fab:hover {
  transform: translateY(-2px);
  box-shadow: 0 10px 26px rgba(31, 78, 121, 0.45);
}

.ai-fab:active {
  transform: translateY(0);
}

.fab-text {
  white-space: nowrap;
}

/* ---- 抽屉 ---- */
.drawer-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding-bottom: 12px;
  border-bottom: 1px solid var(--c-line-soft, #e8edf2);
  flex: none;
}

.drawer-title {
  display: flex;
  align-items: center;
  gap: 6px;
  font-weight: 650;
  font-size: 15px;
}

.drawer-icon {
  color: var(--c-brand, #1f4e79);
}

.drawer-actions {
  display: flex;
  align-items: center;
  gap: 2px;
}

.drawer-body {
  flex: 1;
  min-height: 0;
  display: flex;
  flex-direction: column;
  padding: 12px 0;
}

.drawer-messages {
  flex: 1;
  max-height: none;
  overflow-y: auto;
}

.drawer-foot {
  flex: none;
  padding-top: 10px;
  border-top: 1px solid var(--c-line-soft, #e8edf2);
}

.foot-actions {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  margin-top: 8px;
}

.empty-title {
  font-weight: 650;
  font-size: 14px;
  color: var(--c-ink, #16202b);
}

.quick-prompts {
  display: flex;
  flex-direction: column;
  gap: 6px;
  width: 100%;
  margin-top: 6px;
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

.chat-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.chat-actions {
  display: flex;
  align-items: center;
  gap: 4px;
}

.help-icon {
  color: var(--c-ink-faint, #8b96a3);
  cursor: help;
}

.chat-messages {
  max-height: 380px;
  min-height: 120px;
  overflow-y: auto;
  padding: 4px 2px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.chat-empty {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 8px;
  padding: 26px 12px;
  text-align: center;
  color: var(--c-ink-faint, #8b96a3);
}

.msg {
  display: flex;
}

.msg.user {
  justify-content: flex-end;
}

.msg .bubble {
  max-width: 86%;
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
  color: var(--c-ink, #16202b);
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

.chat-input {
  display: flex;
  align-items: flex-end;
  gap: 8px;
  margin-top: 10px;
}

.chat-tip {
  margin-top: 6px;
}

/* 工具调用记录 */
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
</style>
