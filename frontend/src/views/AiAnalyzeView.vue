<script setup>
// AI 简历分析（针对具体岗位的深度诊断 + 侧边抽屉智能体对话改简历）。
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  ArrowRight,
  ChatDotRound,
  CircleCheckFilled,
  Flag,
  MagicStick,
  Microphone,
  Promotion,
  QuestionFilled,
  Search,
  Setting,
  Upload,
  WarningFilled,
} from '@element-plus/icons-vue'

import { api } from '../api'
import AiChatPanel from '../components/AiChatPanel.vue'
import PageHeader from '../components/PageHeader.vue'
import PitchDialog from '../components/PitchDialog.vue'
import { useAiChat } from '../composables/useAiChat'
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

// 对话抽屉 & 话术弹窗
const chatOpen = ref(false)
const pitchOpen = ref(false)
const chatSessionId = ref('')
const chatKey = ref('')
const chatPanelRef = ref(null)
const chat = useAiChat()

const QUICK_PROMPTS = [
  '帮我把量化不够的要点补上数字',
  '让我的经历更贴合这个岗位的核心要求',
  '把第一段经历的要点改得更有冲击力',
  '按这个 JD 我应该最优先改哪一条？',
]

const ALERT_TYPE = { high: 'error', medium: 'warning', low: 'info' }
const TAG_TYPE = { high: 'danger', medium: 'warning', low: 'info' }
const LEVEL_LABEL = { high: '高', medium: '中', low: '低' }

const selectedJob = computed(() => jobs.value.find((j) => String(j.id) === jobId.value) || null)
const hasResumeTarget = computed(() => !!(resumeId.value || versionId.value))
const hasJdTarget = computed(() => !!(jdText.value.trim() || jobId.value))
const chatBound = computed(() => hasResumeTarget.value && hasJdTarget.value)
const effectiveResumeId = computed(() => (resumeId.value ? Number(resumeId.value) : null))

const scoreClass = (v) => (v >= 75 ? 'score-good' : v >= 50 ? 'score-mid' : 'score-bad')

async function loadOptions() {
  const [r, j, s] = await Promise.all([
    api('/api/resumes?limit=200'),
    api('/api/jobs?limit=200'),
    api('/api/llm/status'),
  ])
  if (r.ok) resumes.value = Array.isArray(r.data) ? r.data : []
  else loadError.value = r.error || '简历列表加载失败'
  if (j.ok) jobs.value = Array.isArray(j.data) ? j.data : []
  if (s.ok && s.data) llmConfigured.value = !!s.data.configured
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
  if (!hasJdTarget.value) {
    toast('请选择岗位或粘贴 JD', 'err')
    return
  }
  if (!hasResumeTarget.value) {
    toast('请先选择一份简历', 'err')
    return
  }
  running.value = true
  result.value = null
  const body = { jd_text: jdText.value.trim(), use_llm: useLlm.value }
  if (jobId.value) body.job_id = Number(jobId.value)
  if (resumeId.value) body.resume_id = Number(resumeId.value)
  if (versionId.value) body.version_id = Number(versionId.value)

  const res = await api('/api/ai/analyze', { method: 'POST', body, timeout: 180000 })
  running.value = false
  if (!res.ok) {
    toast(res.error || 'AI 分析失败', 'err')
    return
  }
  result.value = res.data
  toast(res.data.source === 'llm' ? 'AI 分析完成' : '分析完成（规则引擎）', 'ok')
  if (llmConfigured.value && chatBound.value) await ensureChatSession()
}

function currentChatKey() {
  return [resumeId.value, versionId.value, jobId.value, jdText.value.trim().slice(0, 60)].join('|')
}

async function ensureChatSession(forceNew = false) {
  const key = currentChatKey()
  if (!forceNew && chatSessionId.value && chatKey.value === key) return true
  chatKey.value = key
  chatSessionId.value = ''
  chat.resetLocal()

  const body = { jd_text: jdText.value.trim() }
  if (jobId.value) body.job_id = Number(jobId.value)
  if (resumeId.value) body.resume_id = Number(resumeId.value)
  if (versionId.value) body.version_id = Number(versionId.value)

  const res = await api('/api/ai/sessions', { method: 'POST', body })
  if (!res.ok) {
    chat.chatError.value = res.error || '会话创建失败'
    return false
  }
  chatSessionId.value = res.data.id
  chat.hydrateFromMessages(res.data.messages || [], res.data)
  return true
}

async function openChat() {
  chatOpen.value = true
  if (llmConfigured.value && chatBound.value) {
    await ensureChatSession()
  }
}

async function handleSend(text) {
  if (!chatSessionId.value) {
    const ok = await ensureChatSession()
    if (!ok) return
  }
  await chat.sendMessage(chatSessionId.value, text, {
    onRestoreInput: (raw) => chatPanelRef.value && chatPanelRef.value.restoreInput(raw),
  })
}

async function handleResetChat() {
  const ok = await ensureChatSession(true)
  if (ok) toast('已开启新会话', 'ok')
}

onMounted(async () => {
  await loadOptions()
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
  if (q.auto === '1' && hasResumeTarget.value && hasJdTarget.value) {
    await run()
  }
})
</script>

<template>
  <div class="spa-page ai-analyze-page">
    <PageHeader
      title="AI 简历分析"
      subtitle="站在目标岗位招聘官视角输出总评、优势、差距、优先行动与面试预判"
      :icon="MagicStick"
    >
      <template #actions>
        <el-button
          :icon="Promotion"
          :disabled="!hasResumeTarget"
          @click="pitchOpen = true"
        >
          打招呼话术 / 求职信
        </el-button>
        <el-button
          :icon="Microphone"
          :disabled="!hasResumeTarget"
          @click="router.push({ path: '/interview', query: { ...(resumeId ? { resume_id: resumeId } : {}), ...(versionId ? { version_id: versionId } : {}), ...(jobId ? { job_id: jobId } : {}) } })"
        >
          AI 模拟面试
        </el-button>
        <el-button type="primary" plain :icon="ChatDotRound" @click="openChat">
          对话改简历
        </el-button>
      </template>
    </PageHeader>

    <el-alert v-if="!llmConfigured" type="warning" show-icon :closable="false" class="mb-4">
      <template #title>
        <span>当前未配置大模型，将使用规则引擎输出基线报告；配置 LLM 后可获得更深入的招聘官解读与对话改写。</span>
        <el-button type="primary" link :icon="Setting" class="ml-2" @click="router.push('/settings')">
          前往配置
          <el-icon class="el-icon--right"><ArrowRight /></el-icon>
        </el-button>
      </template>
    </el-alert>

    <el-row :gutter="16" class="stack-row">
      <!-- 左侧配置栏 -->
      <el-col :xs="24" :lg="9">
        <div class="left-stack">
          <el-card shadow="never">
            <template #header>
              <div class="card-head"><el-icon><Search /></el-icon><span>分析对象</span></div>
            </template>
            <el-form label-position="top">
              <el-form-item label="选择简历">
                <el-select
                  v-model="resumeId"
                  filterable
                  clearable
                  placeholder="请选择一份简历"
                  style="width: 100%"
                  @change="loadVersions"
                >
                  <el-option
                    v-for="r in resumes"
                    :key="r.id"
                    :label="`${r.title}${r.owner_name ? ' · ' + r.owner_name : ''}`"
                    :value="String(r.id)"
                  />
                </el-select>
              </el-form-item>

              <el-form-item label="版本快照（可选）">
                <el-select
                  v-model="versionId"
                  clearable
                  placeholder="默认使用当前版本"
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

              <el-form-item label="目标岗位（可选，选后自动填充 JD）" class="mb-0">
                <el-select
                  v-model="jobId"
                  filterable
                  clearable
                  placeholder="从岗位库选择，或在下方直接粘贴 JD"
                  style="width: 100%"
                  @change="pickJob"
                >
                  <el-option
                    v-for="j in jobs"
                    :key="j.id"
                    :label="`${j.company} · ${j.title}${j.city ? '（' + j.city + '）' : ''}`"
                    :value="String(j.id)"
                  />
                </el-select>
              </el-form-item>
            </el-form>
          </el-card>

          <el-card shadow="never">
            <template #header>
              <div class="card-head"><el-icon><Upload /></el-icon><span>岗位 JD</span></div>
            </template>
            <el-input
              v-model="jdText"
              type="textarea"
              :rows="9"
              placeholder="粘贴目标岗位的职位描述、任职要求与加分项…"
            />
            <div class="run-bar mt-3">
              <el-switch v-model="useLlm" active-text="优先 LLM" inactive-text="仅规则" />
              <el-button type="primary" :icon="MagicStick" :loading="running" @click="run">
                {{ running ? '分析中…' : '开始 AI 分析' }}
              </el-button>
            </div>
          </el-card>
        </div>
      </el-col>

      <!-- 右侧深度报告 -->
      <el-col :xs="24" :lg="15">
        <el-alert v-if="loadError" :title="loadError" type="error" show-icon :closable="false" class="mb-3" />

        <el-card v-if="running" shadow="never">
          <el-skeleton :rows="8" animated />
        </el-card>

        <el-card v-else-if="!result" shadow="never" class="empty-card">
          <el-empty description="在左侧选择简历与岗位 JD 后，点击「开始 AI 分析」生成招聘官评估报告" />
        </el-card>

        <div v-else class="report-stack">
          <el-card shadow="never">
            <div class="score-hero">
              <div class="score-badge">
                <span class="score-num" :class="scoreClass(result.score)">{{ result.score }}</span>
                <span class="score-unit">分</span>
              </div>
              <div class="score-info">
                <div class="score-verdict">{{ result.verdict }}</div>
                <div class="row mt-2">
                  <el-tag :type="result.source === 'llm' ? 'success' : 'warning'" effect="light" size="small">
                    {{ result.source === 'llm' ? 'LLM 深度分析' : '规则引擎' }}
                  </el-tag>
                  <el-tag v-for="(v, k) in result.breakdown" :key="k" effect="plain" size="small">
                    {{ { keyword_coverage: '关键词', skill_coverage: '技能', semantic_similarity: '语义', quantification: '量化' }[k] || k }}
                    {{ v }}
                  </el-tag>
                  <el-tag
                    v-if="result.semantic_details && result.semantic_details.semantic_mode"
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
              class="mb-2"
            />
          </el-card>

          <el-card shadow="never">
            <template #header>
              <div class="card-head">
                <el-icon style="color: var(--c-ok)"><CircleCheckFilled /></el-icon>
                <span>优势（{{ (result.strengths || []).length }}）</span>
              </div>
            </template>
            <el-empty v-if="!(result.strengths || []).length" description="暂无优势条目" :image-size="56" />
            <div v-else class="item-list">
              <el-card v-for="(s, i) in result.strengths || []" :key="'s' + i" shadow="never" class="list-item-card">
                <div class="row">
                  <el-tag type="success" effect="light" size="small">优势</el-tag>
                  <span class="item-point">{{ s.point }}</span>
                </div>
                <div v-if="s.evidence" class="small muted mt-1">依据：{{ s.evidence }}</div>
              </el-card>
            </div>
          </el-card>

          <el-card shadow="never">
            <template #header>
              <div class="card-head">
                <el-icon style="color: var(--c-danger)"><WarningFilled /></el-icon>
                <span>与岗位的差距（{{ (result.gaps || []).length }}）</span>
              </div>
            </template>
            <el-empty v-if="!(result.gaps || []).length" description="暂未发现明显差距" :image-size="56" />
            <div v-else class="item-list">
              <el-alert
                v-for="(g, i) in result.gaps || []"
                :key="'g' + i"
                :type="ALERT_TYPE[g.level] || 'info'"
                :closable="false"
                show-icon
              >
                <template #title>
                  <div class="row">
                    <span class="item-point">{{ g.point }}</span>
                    <el-tag :type="TAG_TYPE[g.level] || 'info'" size="small" effect="light">
                      影响 {{ LEVEL_LABEL[g.level] || g.level }}
                    </el-tag>
                  </div>
                </template>
                <div v-if="g.suggestion" class="small mt-1">建议：{{ g.suggestion }}</div>
              </el-alert>
            </div>
          </el-card>

          <el-card shadow="never">
            <template #header>
              <div class="card-head">
                <el-icon style="color: var(--c-brand)"><Flag /></el-icon>
                <span>优先行动（{{ (result.priority_actions || []).length }}）</span>
              </div>
            </template>
            <el-empty v-if="!(result.priority_actions || []).length" description="暂无优先行动" :image-size="56" />
            <el-table v-else :data="result.priority_actions" size="small" border stripe>
              <el-table-column type="index" label="#" width="46" />
              <el-table-column prop="action" label="行动建议" min-width="200" />
              <el-table-column prop="why" label="原因" min-width="160" />
              <el-table-column label="影响" width="84">
                <template #default="{ row }">
                  <el-tag :type="TAG_TYPE[row.impact] || 'info'" size="small" effect="light">
                    {{ LEVEL_LABEL[row.impact] || row.impact }}
                  </el-tag>
                </template>
              </el-table-column>
            </el-table>
          </el-card>

          <el-card shadow="never">
            <template #header>
              <div class="card-head">
                <el-icon style="color: var(--c-warn)"><QuestionFilled /></el-icon>
                <span>面试官可能追问（{{ (result.interview_questions || []).length }}）</span>
              </div>
            </template>
            <el-empty v-if="!(result.interview_questions || []).length" description="暂无面试预判" :image-size="56" />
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
        </div>
      </el-col>
    </el-row>

    <!-- 侧边抽屉：全高 AI 流式改简历 -->
    <el-drawer
      v-model="chatOpen"
      title="AI 简历修改助手"
      size="min(520px, 94vw)"
      class="ai-chat-drawer"
      append-to-body
    >
      <el-alert
        v-if="!llmConfigured"
        type="warning"
        show-icon
        :closable="false"
        class="mb-3"
        title="对话修改依赖大模型，请先在「系统设置」配置 LLM 连接。"
      />
      <el-alert
        v-else-if="!chatBound"
        type="info"
        show-icon
        :closable="false"
        class="mb-3"
        title="请先在页面左侧选择一份简历并填写/选中岗位 JD，再开始对话。"
      />
      <AiChatPanel
        ref="chatPanelRef"
        :timeline="chat.timeline.value"
        :sending="chat.sending.value"
        :disabled="!llmConfigured || !chatBound"
        :can-edit-resume="!!effectiveResumeId"
        :resume-id="effectiveResumeId"
        :snapshot-version-id="chat.lastSnapshot.value"
        :proposals="chat.proposals.value"
        :proposal-busy="chat.proposalBusy.value"
        :chat-error="chat.chatError.value"
        :quick-prompts="QUICK_PROMPTS"
        empty-title="结合这份岗位描述润色简历"
        empty-hint="可以先查看修改建议，再决定是否应用到简历。"
        reset-label="新会话"
        @send="handleSend"
        @stop="chat.stop"
        @reset="handleResetChat"
        @undone="chat.lastSnapshot.value = null"
        @apply-proposal="(id) => chat.resolveProposal(chatSessionId, id, true)"
        @discard-proposal="(id) => chat.resolveProposal(chatSessionId, id, false)"
      />
    </el-drawer>

    <PitchDialog
      v-model="pitchOpen"
      :resume-id="resumeId"
      :version-id="versionId"
      :job-id="jobId"
      :jd-text="jdText"
      :company="selectedJob ? selectedJob.company : ''"
      :job-title="selectedJob ? selectedJob.title : ''"
    />
  </div>
</template>

<style scoped>
.left-stack,
.report-stack {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.run-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
}

.empty-card {
  min-height: 320px;
  display: grid;
  place-items: center;
}

.score-hero {
  display: flex;
  align-items: center;
  gap: 16px;
}

.score-badge {
  width: 82px;
  height: 82px;
  flex: 0 0 82px;
  border-radius: 20px;
  display: flex;
  align-items: baseline;
  justify-content: center;
  gap: 2px;
  padding-top: 24px;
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

.summary-text {
  margin: 0 0 10px;
  font-size: 13.5px;
  line-height: 1.75;
  color: var(--c-ink-2);
}

.dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  display: inline-block;
}

.dot.ok { background: var(--c-ok); }
.dot.err { background: var(--c-danger); }
.dot.brand { background: var(--c-brand); }
.dot.warn { background: var(--c-warn); }

.item-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.list-item-card {
  background: var(--c-surface-2);
}

.list-item-card :deep(.el-card__body) {
  padding: 10px 14px;
}

.item-point {
  font-weight: 600;
  font-size: 13.5px;
  color: var(--c-ink);
}

.ml-2 {
  margin-left: 8px;
}
</style>
