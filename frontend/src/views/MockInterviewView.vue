<script setup>
/* AI 模拟面试官工作台：多风格追问、实时 STAR 诊断、参考高分答法与一键归档投递记录。 */
import { computed, nextTick, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  CircleCheckFilled,
  Delete,
  Finished,
  FolderChecked,
  MagicStick,
  Microphone,
  Plus,
  Promotion,
  Suitcase,
  WarningFilled,
} from '@element-plus/icons-vue'

import { api, streamApi } from '../api'
import PageHeader from '../components/PageHeader.vue'
import { toast } from '../stores/tasks'

const route = useRoute()
const router = useRouter()

const resumes = ref([])
const versions = ref([])
const jobs = ref([])
const applications = ref([])
const history = ref([])

const resumeId = ref('')
const versionId = ref('')
const jobId = ref('')
const applicationId = ref('')
const company = ref('')
const jobTitle = ref('')
const jdText = ref('')
const style = ref('tech')
const useLlm = ref(true)

const starting = ref(false)
const answering = ref(false)
const finishing = ref(false)
const archiving = ref(false)
const session = ref(null)
const draftAnswer = ref('')
const streamingReply = ref('')
const pendingCandidateTurn = ref(null)
const chatScrollRef = ref(null)

const STYLE_OPTIONS = [
  { label: '技术深挖面', value: 'tech' },
  { label: 'HR 行为面', value: 'hr' },
  { label: '压力质询面', value: 'pressure' },
]

const STAR_LABELS = {
  situation: 'S 情境背景',
  task: 'T 任务目标',
  action: 'A 个人行动',
  result: 'R 量化结果',
}

const isCompleted = computed(() => session.value && session.value.status === 'completed')
const report = computed(() => (session.value && session.value.report) || {})

async function loadOptions() {
  const [rRes, jRes, aRes, hRes] = await Promise.all([
    api('/api/resumes?limit=200'),
    api('/api/jobs?limit=200'),
    api('/api/applications?limit=200'),
    api('/api/interviews?limit=25'),
  ])
  if (rRes.ok) resumes.value = Array.isArray(rRes.data) ? rRes.data : []
  if (jRes.ok) jobs.value = Array.isArray(jRes.data) ? jRes.data : []
  if (aRes.ok) applications.value = Array.isArray(aRes.data) ? aRes.data : []
  if (hRes.ok) history.value = Array.isArray(hRes.data) ? hRes.data : []
}

async function loadVersions() {
  versions.value = []
  versionId.value = ''
  if (!resumeId.value) return
  const res = await api(`/api/resumes/${resumeId.value}/versions`)
  if (res.ok) versions.value = Array.isArray(res.data) ? res.data : []
}

function onJobPick() {
  const hit = jobs.value.find((j) => String(j.id) === String(jobId.value))
  if (!hit) return
  company.value = hit.company || company.value
  jobTitle.value = hit.title || jobTitle.value
  jdText.value = hit.raw_text || jdText.value
}

async function onAppPick() {
  const id = applicationId.value
  if (!id) return
  const res = await api('/api/applications/' + id)
  if (!res.ok || applicationId.value !== id) return
  const hit = res.data
  const submitted = hit.submission_snapshot
  const material = submitted?.resume
  company.value = submitted?.company || hit.company || ''
  jobTitle.value = submitted?.role || hit.role || ''
  jdText.value = submitted?.jd_text ?? hit.jd_snapshot ?? ''
  if (material) {
    const resumeExists = material.resume_id && resumes.value.some((r) => r.id === material.resume_id)
    resumeId.value = resumeExists ? String(material.resume_id) : ''
    const jobExists = submitted.jd_id && jobs.value.some((j) => j.id === submitted.jd_id)
    jobId.value = jobExists ? String(submitted.jd_id) : ''
  } else {
    resumeId.value = hit.resume_id ? String(hit.resume_id) : ''
    jobId.value = hit.jd_id ? String(hit.jd_id) : ''
  }
  await loadVersions()
  if (applicationId.value !== id) return
  const requestedVersion = material ? material.version_id : hit.version_id
  if (requestedVersion && versions.value.some((v) => v.id === requestedVersion)) {
    versionId.value = String(requestedVersion)
  }
}

async function scrollToBottom() {
  await nextTick()
  const el = chatScrollRef.value
  if (el && el.wrapRef) el.wrapRef.scrollTop = el.wrapRef.scrollHeight
}

async function startNew() {
  if (!applicationId.value && !resumeId.value && !resumes.value.length) {
    toast('请先创建或选择一份简历', 'err')
    return
  }
  starting.value = true
  const body = {
    style: style.value,
    use_llm: useLlm.value,
    company: company.value.trim(),
    job_title: jobTitle.value.trim(),
    jd_text: jdText.value.trim(),
  }
  if (resumeId.value) body.resume_id = Number(resumeId.value)
  if (versionId.value) body.version_id = Number(versionId.value)
  if (jobId.value) body.job_id = Number(jobId.value)
  if (applicationId.value) body.application_id = Number(applicationId.value)

  const res = await api('/api/interviews', { method: 'POST', body, timeout: 120000 })
  starting.value = false
  if (!res.ok) {
    toast(res.error || '启动模拟面试失败', 'err')
    return
  }
  session.value = res.data
  draftAnswer.value = ''
  const hRes = await api('/api/interviews?limit=25')
  if (hRes.ok) history.value = Array.isArray(hRes.data) ? hRes.data : []
  scrollToBottom()
}

async function openHistorySession(id) {
  const res = await api(`/api/interviews/${id}`)
  if (!res.ok) {
    toast(res.error || '读取面试记录失败', 'err')
    return
  }
  session.value = res.data
  if (res.data.application_id) applicationId.value = String(res.data.application_id)
  scrollToBottom()
}

async function removeSession(id) {
  const res = await api(`/api/interviews/${id}`, { method: 'DELETE' })
  if (!res.ok) {
    toast(res.error || '删除失败', 'err')
    return
  }
  if (session.value && session.value.id === id) session.value = null
  history.value = history.value.filter((h) => h.id !== id)
  toast('已删除模拟面试记录', 'ok')
}

async function sendAnswer() {
  const text = draftAnswer.value.trim()
  if (!text || !session.value || answering.value) return
  answering.value = true
  streamingReply.value = ''
  pendingCandidateTurn.value = { content: text, evaluation: null }
  draftAnswer.value = ''
  const sid = session.value.id
  scrollToBottom()

  const res = await streamApi(
    `/api/interviews/${sid}/answer/stream`,
    {
      body: { content: text, use_llm: useLlm.value },
      timeout: 150000,
    },
    (ev, payload) => {
      if (ev === 'evaluation' && payload && payload.evaluation && pendingCandidateTurn.value) {
        pendingCandidateTurn.value = { ...pendingCandidateTurn.value, evaluation: payload.evaluation }
        scrollToBottom()
      } else if (ev === 'delta' && payload && payload.content) {
        streamingReply.value += payload.content
        scrollToBottom()
      }
    },
  )

  answering.value = false
  pendingCandidateTurn.value = null
  streamingReply.value = ''

  if (!res.ok) {
    draftAnswer.value = text
    toast(res.error || '提交回答失败', 'err')
    return
  }
  if (res.data && res.data.session) {
    session.value = res.data.session
  }
  const hRes = await api('/api/interviews?limit=25')
  if (hRes.ok) history.value = Array.isArray(hRes.data) ? hRes.data : []
  scrollToBottom()
}

async function finishNow() {
  if (!session.value || finishing.value) return
  finishing.value = true
  const res = await api(`/api/interviews/${session.value.id}/finish?use_llm=${useLlm.value}`, {
    method: 'POST',
    timeout: 120000,
  })
  finishing.value = false
  if (!res.ok) {
    toast(res.error || '生成总评失败', 'err')
    return
  }
  session.value = res.data
  toast('已结束问答并生成整场复盘报告', 'ok')
  scrollToBottom()
}

async function archiveSession() {
  if (!session.value || archiving.value) return
  if (!applicationId.value && !session.value.application_id) {
    toast('请选择一条已有的投递记录，报告已保存在面试历史', 'err')
    return
  }
  archiving.value = true
  const body = { append_note: true }
  if (applicationId.value) body.application_id = Number(applicationId.value)
  const res = await api(`/api/interviews/${session.value.id}/archive`, { method: 'POST', body })
  archiving.value = false
  if (!res.ok) {
    toast(res.error || '归档失败', 'err')
    return
  }
  session.value.archived_at = res.data.archived_at
  session.value.application_id = res.data.application_id
  applicationId.value = String(res.data.application_id)
  toast(`已将面试复盘归档至投递记录 #${res.data.application_id}`, 'ok')
}

onMounted(async () => {
  await loadOptions()
  const q = route.query
  if (q.resume_id) {
    resumeId.value = String(q.resume_id)
    await loadVersions()
  } else if (resumes.value.length) {
    resumeId.value = String(resumes.value[0].id)
    await loadVersions()
  }
  if (q.version_id) versionId.value = String(q.version_id)
  if (q.job_id) {
    jobId.value = String(q.job_id)
    onJobPick()
  }
  if (q.application_id) {
    applicationId.value = String(q.application_id)
    onAppPick()
  }
})
</script>

<template>
  <div class="spa-page interview-page">
    <PageHeader
      title="AI 模拟面试官"
      subtitle="围绕简历项目细节与目标岗位 JD 逐轮深挖，实时给出 STAR 评分、示范答法与投递复盘归档"
      :icon="Microphone"
    >
      <template #actions>
        <el-button v-if="session" :icon="Plus" @click="session = null">新开一场面试</el-button>
      </template>
    </PageHeader>

    <el-row :gutter="16" class="stack-row">
      <!-- 左栏：面试配置与历史场次 -->
      <el-col :xs="24" :lg="8">
        <div class="left-stack">
          <el-card shadow="never">
            <template #header>
              <div class="card-head">
                <el-icon><MagicStick /></el-icon>
                <span>面试官与岗位设定</span>
              </div>
            </template>

            <el-form label-position="top">
              <el-form-item label="面试风格">
                <el-segmented v-model="style" :options="STYLE_OPTIONS" block />
              </el-form-item>

              <el-form-item label="关联投递卡片（可选，方便结束后一键归档）">
                <el-select
                  v-model="applicationId"
                  clearable
                  filterable
                  placeholder="选择看板中的投递记录"
                  style="width: 100%"
                  @change="onAppPick"
                >
                  <el-option
                    v-for="a in applications"
                    :key="a.id"
                    :label="`${a.company} · ${a.role}`"
                    :value="String(a.id)"
                  />
                </el-select>
              </el-form-item>

              <el-form-item label="候选人简历">
                <el-select v-model="resumeId" filterable placeholder="选择简历" style="width: 100%" @change="loadVersions">
                  <el-option v-for="r in resumes" :key="r.id" :label="r.title" :value="String(r.id)" />
                </el-select>
              </el-form-item>

              <el-form-item v-if="versions.length" label="指定版本快照（可选）">
                <el-select v-model="versionId" clearable placeholder="默认当前主简历" style="width: 100%">
                  <el-option v-for="v in versions" :key="v.id" :label="v.name" :value="String(v.id)" />
                </el-select>
              </el-form-item>

              <el-form-item label="从岗位库载入 JD（可选）">
                <el-select
                  v-model="jobId"
                  clearable
                  filterable
                  placeholder="选择目标岗位"
                  style="width: 100%"
                  @change="onJobPick"
                >
                  <el-option
                    v-for="j in jobs"
                    :key="j.id"
                    :label="`${j.company} · ${j.title}`"
                    :value="String(j.id)"
                  />
                </el-select>
              </el-form-item>

              <el-form-item label="岗位 JD 摘要" class="mb-2">
                <el-input v-model="jdText" type="textarea" :rows="4" placeholder="粘贴目标岗位职责与要求（留空则纯按简历深挖）" />
              </el-form-item>

              <div class="run-bar mt-3">
                <el-switch v-model="useLlm" active-text="优先 LLM" inactive-text="离线规则" />
                <el-button type="primary" :icon="Microphone" :loading="starting" @click="startNew">
                  {{ starting ? '正在入场…' : '开始模拟面试' }}
                </el-button>
              </div>
            </el-form>
          </el-card>

          <el-card shadow="never">
            <template #header>
              <div class="card-head">
                <span>历史模拟场次（{{ history.length }}）</span>
              </div>
            </template>
            <el-empty v-if="!history.length" description="暂无模拟面试记录" :image-size="48" />
            <div v-else class="hist-list">
              <div
                v-for="h in history"
                :key="h.id"
                class="hist-item"
                :class="{ 'is-active': session && session.id === h.id }"
                @click="openHistorySession(h.id)"
              >
                <div class="hist-main">
                  <div class="hist-title">
                    {{ h.company || h.job_title ? `${h.company} ${h.job_title}`.trim() : h.style_label }}
                  </div>
                  <div class="small muted">
                    {{ h.style_label }} · 已答 {{ h.answered_count }}/{{ h.planned_total }} 题
                    <el-tag v-if="h.report && h.report.overall_score" size="small" type="success" effect="plain">
                      {{ h.report.overall_score }} 分
                    </el-tag>
                  </div>
                </div>
                <el-button
                  size="small"
                  text
                  type="danger"
                  :icon="Delete"
                  @click.stop="removeSession(h.id)"
                />
              </div>
            </div>
          </el-card>
        </div>
      </el-col>

      <!-- 右栏：实时面试室与 STAR 复盘报告 -->
      <el-col :xs="24" :lg="16">
        <el-card v-if="!session" shadow="never" class="empty-room">
          <el-empty description="在左侧选定简历、面试风格与目标 JD 后，点击「开始模拟面试」进入演练室" />
        </el-card>

        <div v-else class="room-stack">
          <el-card shadow="never">
            <template #header>
              <div class="room-head">
                <div class="row">
                  <el-tag type="primary" effect="light">{{ session.style_label }}</el-tag>
                  <strong>{{ session.company || session.job_title ? `${session.company} · ${session.job_title}` : '针对性项目深挖' }}</strong>
                  <span class="small muted">进度 {{ session.answered_count }} / {{ session.planned_total }} 题</span>
                </div>
                <div class="row">
                  <el-button
                    v-if="!isCompleted && session.answered_count > 0"
                    size="small"
                    type="warning"
                    plain
                    :icon="Finished"
                    :loading="finishing"
                    @click="finishNow"
                  >
                    提前结束并出报告
                  </el-button>
                  <el-button
                    v-if="isCompleted && (applicationId || session.application_id)"
                    size="small"
                    type="success"
                    :icon="FolderChecked"
                    :loading="archiving"
                    @click="archiveSession"
                  >
                    {{ session.archived_at ? '同步至关联投递' : '归档至选定投递' }}
                  </el-button>
                  <el-button
                    v-if="session.application_id"
                    size="small"
                    :icon="Suitcase"
                    @click="router.push('/applications/' + session.application_id)"
                  >
                    查看投递卡片
                  </el-button>
                </div>
              </div>
            </template>

            <el-scrollbar ref="chatScrollRef" max-height="500px" class="turn-scroll">
              <div class="turn-list">
                <div
                  v-for="t in session.turns"
                  :key="t.id"
                  class="turn-bubble"
                  :class="t.role === 'interviewer' ? 'is-interviewer' : 'is-candidate'"
                >
                  <div class="turn-role">
                    {{ t.role === 'interviewer' ? '面试官' : '我的作答' }}
                  </div>
                  <div class="turn-text">{{ t.content }}</div>

                  <!-- 候选人每轮回答后的 STAR 即时点评卡片 -->
                  <div v-if="t.role === 'candidate' && t.evaluation && t.evaluation.score !== undefined" class="eval-box">
                    <div class="eval-top">
                      <strong>本轮 STAR 诊断得分：{{ t.evaluation.score }} 分</strong>
                      <div class="star-pills">
                        <el-tag
                          v-for="(label, k) in STAR_LABELS"
                          :key="k"
                          size="small"
                          :type="t.evaluation.star_check && t.evaluation.star_check[k] ? 'success' : 'info'"
                          effect="light"
                        >
                          {{ label }} {{ t.evaluation.star_check && t.evaluation.star_check[k] ? '✓' : '待补' }}
                        </el-tag>
                      </div>
                    </div>

                    <div v-if="(t.evaluation.strengths || []).length" class="small mt-1">
                      <el-icon style="color: var(--c-ok)"><CircleCheckFilled /></el-icon>
                      亮点：{{ t.evaluation.strengths.join('；') }}
                    </div>
                    <div v-if="(t.evaluation.improvements || []).length" class="small mt-1">
                      <el-icon style="color: var(--c-warn)"><WarningFilled /></el-icon>
                      改进建议：{{ t.evaluation.improvements.join('；') }}
                    </div>
                    <details v-if="t.evaluation.sample_answer" class="small mt-1">
                      <summary class="muted" style="cursor: pointer">查看高分回答示范框架</summary>
                      <div class="sample-text mt-1">{{ t.evaluation.sample_answer }}</div>
                    </details>
                  </div>
                </div>

                <!-- 流式提交期间的即时作答与追问预览气泡 -->
                <div v-if="pendingCandidateTurn" class="turn-bubble is-candidate">
                  <div class="turn-role">我的作答</div>
                  <div class="turn-text">{{ pendingCandidateTurn.content }}</div>
                  <div
                    v-if="pendingCandidateTurn.evaluation && pendingCandidateTurn.evaluation.score !== undefined"
                    class="eval-box"
                  >
                    <div class="eval-top">
                      <strong>本轮 STAR 诊断得分：{{ pendingCandidateTurn.evaluation.score }} 分</strong>
                    </div>
                  </div>
                </div>

                <div v-if="answering" class="turn-bubble is-interviewer">
                  <div class="turn-role">面试官</div>
                  <div class="turn-text">{{ streamingReply || '正在评估作答并组织下一问…' }}</div>
                </div>
              </div>
            </el-scrollbar>

            <!-- 答题输入区 -->
            <div v-if="!isCompleted" class="answer-box mt-3">
              <el-input
                v-model="draftAnswer"
                type="textarea"
                :rows="4"
                placeholder="建议按 STAR 结构作答：当时面临什么背景与目标（S/T）→ 你主导采取了什么关键动作（A）→ 最终带来了什么量化结果（R）…"
                @keydown.ctrl.enter.prevent="sendAnswer"
              />
              <div class="row end mt-2">
                <span class="small muted">Ctrl + Enter 快捷发送</span>
                <el-button
                  type="primary"
                  :icon="Promotion"
                  :loading="answering"
                  :disabled="!draftAnswer.trim()"
                  @click="sendAnswer"
                >
                  {{ answering ? '面试官评估追问中…' : '提交回答' }}
                </el-button>
              </div>
            </div>
          </el-card>

          <!-- 面试完成后的综合复盘报告 -->
          <el-card v-if="isCompleted && report.verdict" shadow="never" class="report-card">
            <template #header>
              <div class="room-head">
                <strong>本场模拟面试综合复盘报告</strong>
                <el-tag size="large" :type="report.overall_score >= 75 ? 'success' : 'warning'" effect="dark">
                  总评 {{ report.overall_score }} 分
                </el-tag>
              </div>
            </template>

            <p class="verdict-line">{{ report.verdict }}</p>

            <el-row :gutter="12" class="mt-2">
              <el-col :xs="24" :md="12">
                <div class="sub-title">突出表现</div>
                <ul class="clean-ul">
                  <li v-for="(h, i) in report.highlights || []" :key="i">{{ h }}</li>
                </ul>
              </el-col>
              <el-col :xs="24" :md="12">
                <div class="sub-title">暴露短板与重点追问区</div>
                <ul class="clean-ul">
                  <li v-for="(w, i) in report.weak_spots || []" :key="i">{{ w }}</li>
                </ul>
              </el-col>
            </el-row>

            <div v-if="(report.action_plan || []).length" class="mt-2">
              <div class="sub-title">下一步备战行动清单</div>
              <ul class="clean-ul">
                <li v-for="(a, i) in report.action_plan" :key="i">{{ a }}</li>
              </ul>
            </div>
          </el-card>
        </div>
      </el-col>
    </el-row>
  </div>
</template>

<style scoped>
.left-stack,
.room-stack {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.run-bar,
.room-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
}

.empty-room {
  min-height: 360px;
  display: grid;
  place-items: center;
}

.hist-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.hist-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 8px 10px;
  border-radius: 8px;
  border: 1px solid var(--c-line-soft, #e2e8f0);
  cursor: pointer;
  transition: background 0.15s;
}

.hist-item:hover,
.hist-item.is-active {
  background: var(--c-brand-soft, #eff6ff);
  border-color: var(--c-brand, #2563eb);
}

.hist-title {
  font-size: 13px;
  font-weight: 600;
}

.turn-list {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding-right: 6px;
}

.turn-bubble {
  padding: 12px 14px;
  border-radius: 12px;
  line-height: 1.65;
}

.turn-bubble.is-interviewer {
  background: var(--c-surface-2, #f8fafc);
  border: 1px solid var(--c-line-soft, #e2e8f0);
}

.turn-bubble.is-candidate {
  background: var(--accent-weak);
  border: 1px solid color-mix(in srgb, var(--accent) 30%, transparent);
}

.turn-role {
  font-size: 11.5px;
  font-weight: 700;
  color: var(--c-ink-3, #64748b);
  margin-bottom: 4px;
}

.turn-text {
  white-space: pre-wrap;
  word-break: break-word;
  font-size: 13.5px;
}

.eval-box {
  margin-top: 10px;
  padding: 10px 12px;
  border-radius: 8px;
  background: var(--bg-panel-solid);
  border: 1px dashed color-mix(in srgb, var(--accent) 45%, transparent);
}

.eval-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
}

.star-pills {
  display: flex;
  gap: 4px;
  flex-wrap: wrap;
}

.sample-text {
  padding: 8px;
  border-radius: 6px;
  background: var(--bg-subtle);
  color: var(--fg-secondary);
}

.verdict-line {
  font-size: 15px;
  font-weight: 600;
  margin: 0 0 8px;
}

.sub-title {
  font-size: 13px;
  font-weight: 700;
  margin-bottom: 6px;
}

.clean-ul {
  margin: 0;
  padding-left: 18px;
  font-size: 13px;
  line-height: 1.7;
}
</style>
