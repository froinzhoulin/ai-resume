<script setup>
// /analyze：诊断与匹配（2.3 覆盖率 / 2.4 语义 / 2.5 量化 / 2.6 空泛词 / 2.7 HR 追问 /
// 2.8 ATS / 2.9 改写建议 + 4.3 匹配打分 + 1.3 JD 裁剪）。
// analyze.html + analyze.js 的 Vue 3 迁移：把原来的 innerHTML 拼接改为模板渲染，
// 保留全部加固逻辑（分析失败必须提示、裁剪需先选简历、改写可一键替换）。
//
// 本轮改造：视图层换成 Element Plus 组件（el-form / el-tabs / el-progress / el-tag /
// el-alert / el-card / el-descriptions / el-timeline / el-empty …），
// 脚本逻辑、字段名与所有加固分支一字未改。
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  Aim,
  ChatDotRound,
  DataAnalysis,
  EditPen,
  Files,
  MagicStick,
  Position,
  Promotion,
  Right,
  View,
} from '@element-plus/icons-vue'

import { api } from '../api'
import PageHeader from '../components/PageHeader.vue'
import { toast } from '../stores/tasks'
import AnalyzeResultPanel from './analyze/AnalyzeResultPanel.vue'

const route = useRoute()
const router = useRouter()

// ---- 选择简历与版本 ----
const resumes = ref([])
const resumeId = ref('')
const versions = ref([])
const versionId = ref('')

const jdText = ref('')
const company = ref('')
const jobTitle = ref('')
const saveJob = ref(true)
const useLlm = ref(true)

const running = ref(false)
const rewriting = ref(false)
const tailoring = ref(false)

const matchResult = ref(null)
const analyzeResult = ref(null)
const rewriteResult = ref(null)
const followups = ref(null)
const tailorResult = ref(null)
const actionNote = ref('分析后这里会显示可执行的下一步（保存版本、生成投递记录等）。')

const resultTab = ref('overview')

// 分析结果必须与当前输入一致：JD / 简历 / 版本 / 公司 / 岗位任一变化都作废旧结果，
// 避免把旧匹配分、旧岗位 ID 带进投递表单或版本快照。
const resultInputs = computed(() =>
  [jdText.value.trim(), resumeId.value, versionId.value, company.value.trim(), jobTitle.value.trim()].join('\u0000'),
)
let analysisSeq = 0

function clearResults(message = '') {
  analysisSeq += 1
  matchResult.value = null
  analyzeResult.value = null
  rewriteResult.value = null
  followups.value = null
  tailorResult.value = null
  if (message) actionNote.value = message
}

watch(resultInputs, () => {
  if (!matchResult.value && !analyzeResult.value && !rewriteResult.value && !followups.value && !tailorResult.value) {
    return
  }
  clearResults('目标岗位或简历已变更，请重新点击「开始分析」后再生成投递记录或保存版本。')
})

const scoreTagType = computed(() => {
  const v = (matchResult.value && matchResult.value.score) || 0
  return v >= 75 ? 'success' : v >= 50 ? 'warning' : 'danger'
})

async function loadResumes() {
  const res = await api('/api/resumes?limit=200')
  if (!res.ok) {
    toast(res.error || '简历列表加载失败', 'err')
    return
  }
  resumes.value = Array.isArray(res.data) ? res.data : []
  if (!resumeId.value && resumes.value.length && !route.query.resume_id) {
    resumeId.value = String(resumes.value[0].id)
  }
}

async function loadVersions() {
  // 保留当前选择：深链 ?version_id=N 或切换简历时，被无条件清空会导致下拉回到「默认版本」。
  // 只有当这个版本确实不在新简历的版本列表里，才回退到默认。
  const keep = versionId.value
  versionId.value = ''
  versions.value = []
  if (!resumeId.value) return
  const res = await api('/api/resumes/' + resumeId.value + '/versions')
  if (!res.ok) {
    toast(res.error || '版本列表加载失败', 'err')
    return
  }
  versions.value = Array.isArray(res.data) ? res.data : []
  if (keep && versions.value.some((v) => String(v.id) === String(keep))) {
    versionId.value = String(keep)
  }
}

watch(resumeId, loadVersions)

function payloadBase() {
  const body = { jd_text: jdText.value.trim() }
  if (versionId.value) body.version_id = Number(versionId.value)
  else if (resumeId.value) body.resume_id = Number(resumeId.value)
  return body
}

async function run() {
  const body = payloadBase()
  if (!body.resume_id && !body.version_id) {
    toast('请先选择一份简历', 'err')
    return
  }
  if (!body.jd_text) {
    toast('请先粘贴 JD', 'err')
    return
  }
  const seq = ++analysisSeq
  const key = resultInputs.value
  running.value = true
  matchResult.value = null
  analyzeResult.value = null
  rewriteResult.value = null
  followups.value = null
  tailorResult.value = null
  const matchBody = { ...body }
  const canSaveJob = !!(company.value.trim() || jobTitle.value.trim())
  if (saveJob.value && canSaveJob) {
    matchBody.save_job = true
    matchBody.company = company.value.trim()
    matchBody.title = jobTitle.value.trim()
  } else if (saveJob.value) {
    // 公司/岗位是可选字段，留空不应拦住分析；JD 仍会随投递记录保存。
    toast('未填写公司或岗位名称，本次不存入岗位库；JD 将随投递记录保存', 'info')
  }
  const res = await api('/api/match', { method: 'POST', body: matchBody })
  if (seq !== analysisSeq || key !== resultInputs.value) {
    running.value = false
    return
  }
  if (!res.ok) {
    running.value = false
    toast(res.error || '匹配打分失败', 'err')
    return
  }
  matchResult.value = res.data
  actionNote.value = '分析完成：可保存为版本，或生成投递记录（JD、所选版本会一并带入）。'
  toast('分析完成：匹配分 ' + res.data.score, 'ok')

  // /api/analyze 不重复传 jd_text 以避免二次触发远端 Embedding 匹配
  const diagBody = {}
  if (body.version_id) diagBody.version_id = body.version_id
  else if (body.resume_id) diagBody.resume_id = body.resume_id
  const analyzeRes = await api('/api/analyze', { method: 'POST', body: diagBody })
  if (seq !== analysisSeq || key !== resultInputs.value) {
    running.value = false
    return
  }
  running.value = false
  if (analyzeRes.ok) {
    analyzeResult.value = analyzeRes.data
  } else {
    toast(analyzeRes.error || '要点诊断失败', 'err')
  }
}

// 读取当前诊断所用的内容源：选中的历史版本，否则主简历。
async function loadAnalysisSource() {
  if (versionId.value) {
    const res = await api('/api/versions/' + versionId.value)
    if (!res.ok) {
      toast(res.error || '版本加载失败', 'err')
      return null
    }
    if (String(res.data.resume_id) !== String(resumeId.value)) {
      toast('所选版本不属于当前简历', 'err')
      return null
    }
    return res.data
  }
  const res = await api('/api/resumes/' + resumeId.value)
  if (!res.ok) {
    toast(res.error || '简历加载失败', 'err')
    return null
  }
  return res.data
}

async function saveVersion() {
  if (!resumeId.value) {
    toast('请先选择一份具体简历', 'err')
    return
  }
  if (!matchResult.value) {
    toast('请先完成分析', 'err')
    return
  }
  const source = await loadAnalysisSource()
  if (!source) return
  const fallback = versions.value.find((v) => v.is_default) || versions.value[0]
  const body = {
    name: 'JD 定制版 ' + new Date().toLocaleString(),
    profile: source.profile,
    template: source.template || fallback?.template || 'cn_pro',
    lang: source.lang || fallback?.lang || 'zh',
    note: '来自诊断页，匹配分 ' + matchResult.value.score,
  }
  const customStyle = source.custom_style || fallback?.custom_style
  if (customStyle) body.custom_style = customStyle
  if (matchResult.value.job && matchResult.value.job.id) body.jd_id = matchResult.value.job.id
  const res = await api('/api/resumes/' + resumeId.value + '/versions', { method: 'POST', body })
  if (!res.ok) {
    toast(res.error || '保存版本失败', 'err')
    return
  }
  toast(versionId.value ? '已基于所选版本保存新版本，主简历未更改' : '已保存版本', 'ok')
  loadVersions()
}

function toBoard() {
  if (!matchResult.value) {
    toast('请先完成分析', 'err')
    return
  }
  const params = {
    company: company.value.trim(),
    role: jobTitle.value.trim(),
    resume_id: resumeId.value || '',
    version_id: versionId.value || '',
    score: matchResult.value.score,
  }
  sessionStorage.removeItem('pendingBoardJd')
  if (matchResult.value.job && matchResult.value.job.id) {
    params.jd_id = matchResult.value.job.id
  } else if (jdText.value.trim()) {
    // 未存入岗位库时，把本次粘贴的 JD 临时带到投递表单作为 JD 快照。
    sessionStorage.setItem('pendingBoardJd', jdText.value.trim())
  }
  router.push({ path: '/board', query: params })
}

async function rewrite(paths) {
  const body = payloadBase()
  if (!body.jd_text) {
    toast('请先粘贴 JD', 'err')
    return
  }
  const key = resultInputs.value
  body.mode = 'bullets'
  body.paths = paths || null
  body.use_llm = useLlm.value
  rewriting.value = true
  rewriteResult.value = null
  const res = await api('/api/rewrite', { method: 'POST', body })
  rewriting.value = false
  if (key !== resultInputs.value) {
    toast('岗位或简历已变更，请重新生成改写建议', 'info')
    return
  }
  if (!res.ok) {
    toast(res.error || '改写建议生成失败', 'err')
    return
  }
  rewriteResult.value = res.data
  resultTab.value = 'rewrite'
}

async function runFollowups() {
  const body = payloadBase()
  if (!body.jd_text) {
    toast('请先粘贴 JD', 'err')
    return
  }
  const key = resultInputs.value
  body.mode = 'followups'
  body.use_llm = useLlm.value
  rewriting.value = true
  followups.value = null
  const res = await api('/api/rewrite', { method: 'POST', body })
  rewriting.value = false
  if (key !== resultInputs.value) {
    toast('岗位或简历已变更，请重新生成 HR 追问', 'info')
    return
  }
  if (!res.ok) {
    toast(res.error || 'HR 追问生成失败', 'err')
    return
  }
  followups.value = res.data
  resultTab.value = 'rewrite'
}

async function applyRewrite(sug) {
  const source = rewriteResult.value
  if (versionId.value || !source?.resume_revision || String(source.source_resume_id) !== String(resumeId.value)) {
    toast('请基于当前主简历重新生成建议', 'err')
    return
  }
  const res = await api('/api/resumes/' + resumeId.value + '/apply-rewrite', {
    method: 'POST',
    body: {
      path: sug.path,
      text: sug.improved,
      expected_text: sug.original,
      expected_revision: source.resume_revision,
    },
  })
  if (!res.ok) {
    toast(res.error || '替换失败', 'err')
    return
  }
  source.resume_revision = res.data.revision
  sug.original = sug.improved
  toast('已替换并保存', 'ok')
}

async function tailor() {
  if (!jdText.value.trim()) {
    toast('请先粘贴 JD', 'err')
    return
  }
  if (!resumeId.value) {
    toast('裁剪需要先选择一份具体简历', 'err')
    return
  }
  const key = resultInputs.value
  tailoring.value = true
  tailorResult.value = null
  const body = {
    jd_text: jdText.value.trim(),
    save_version: true,
    version_name: '裁剪版 ' + new Date().toLocaleString(),
  }
  if (versionId.value) body.version_id = Number(versionId.value)
  const res = await api('/api/resumes/' + resumeId.value + '/tailor', { method: 'POST', body })
  tailoring.value = false
  if (key !== resultInputs.value) {
    toast('岗位或简历已变更，请重新裁剪', 'info')
    return
  }
  if (!res.ok) {
    toast(res.error || '裁剪失败', 'err')
    return
  }
  tailorResult.value = res.data
  toast('裁剪完成，已存为新版本', 'ok')
  loadVersions()
}

onMounted(async () => {
  await loadResumes()
  // 跨页约定：从岗位页跳来时带 resume_id 预填；sessionStorage.pendingJd 带 JD 文本
  const qResume = route.query.resume_id
  const qVersion = route.query.version_id
  if (qResume) {
    resumeId.value = String(qResume)
    // 先等版本列表加载完（loadVersions 会重置 versionId），再设深链版本，
    // 否则会被 watch(resumeId) 触发的 loadVersions 覆盖回「默认版本」。
    await loadVersions()
  }
  if (qVersion) versionId.value = String(qVersion)
  const pending = sessionStorage.getItem('pendingJd')
  if (pending) {
    jdText.value = pending
    sessionStorage.removeItem('pendingJd')
  }
})
</script>

<template>
  <div class="spa-page analyze-page">
    <PageHeader
      title="要点诊断"
      subtitle="按目标岗位 JD 诊断关键词覆盖率、语义匹配度、要点量化与 ATS 版面风险"
      :icon="DataAnalysis"
    >
      <template #actions>
        <el-tag v-if="matchResult" :type="scoreTagType" effect="dark" size="large">
          匹配分 {{ matchResult.score }}
        </el-tag>
      </template>
    </PageHeader>

    <el-row :gutter="16">
      <!-- 左：输入 -->
      <el-col :xs="24" :lg="9">
        <el-card shadow="never" class="rail-card">
          <template #header>
            <span class="panel-title">
              <el-icon><Aim /></el-icon>
              目标岗位与简历
            </span>
          </template>

          <el-form label-position="top">
            <el-form-item label="简历">
              <el-select v-model="resumeId" class="w-100" placeholder="请选择一份简历">
                <el-option v-for="r in resumes" :key="r.id" :label="r.title" :value="String(r.id)" />
              </el-select>
            </el-form-item>
            <el-form-item label="版本">
              <el-select v-model="versionId" class="w-100" placeholder="默认版本">
                <el-option label="默认版本" value="" />
                <el-option
                  v-for="v in versions"
                  :key="v.id"
                  :label="v.name + (v.is_default ? '（默认）' : '')"
                  :value="String(v.id)"
                />
              </el-select>
            </el-form-item>
            <el-form-item label="目标岗位 JD">
              <el-input
                v-model="jdText"
                type="textarea"
                :rows="10"
                placeholder="把 JD 全文粘进来：岗位职责 + 任职要求 + 加分项。关键词覆盖率、语义相似度、匹配分都基于这段文本。"
              />
            </el-form-item>
            <el-row :gutter="10">
              <el-col :xs="24" :sm="12">
                <el-form-item label="公司（可选）">
                  <el-input v-model="company" placeholder="用于存入岗位库" />
                </el-form-item>
              </el-col>
              <el-col :xs="24" :sm="12">
                <el-form-item label="岗位名称（可选）">
                  <el-input v-model="jobTitle" placeholder="用于生成投递记录" />
                </el-form-item>
              </el-col>
            </el-row>
          </el-form>

          <el-checkbox v-model="saveJob">存入岗位库（填写公司或岗位名称后生效，自动去重）</el-checkbox>
          <el-checkbox v-model="useLlm">改写建议使用 LLM（未配置则自动用规则）</el-checkbox>

          <div class="row mt-3">
            <el-button type="primary" :icon="DataAnalysis" :loading="running" @click="run">
              {{ running ? '分析中…' : '开始分析' }}
            </el-button>
            <el-button :icon="MagicStick" :loading="tailoring" @click="tailor">
              {{ tailoring ? '裁剪中…' : '按 JD 裁剪 bullet' }}
            </el-button>
            <el-button :icon="EditPen" :disabled="rewriting" @click="rewrite(null)">生成改写建议</el-button>
            <el-button :icon="ChatDotRound" :disabled="rewriting" @click="runFollowups">HR 可能追问</el-button>
          </div>
        </el-card>

        <el-card shadow="never" class="rail-card">
          <template #header>
            <span class="panel-title">
              <el-icon><Promotion /></el-icon>
              后续动作
            </span>
          </template>
          <div class="small muted">{{ actionNote }}</div>
          <div v-if="matchResult" class="row mt-2">
            <el-button v-if="resumeId" size="small" :icon="Files" @click="saveVersion">保存为裁剪版本</el-button>
            <el-button size="small" :icon="Position" @click="toBoard">生成投递记录</el-button>
          </div>
          <div v-if="matchResult" class="small muted mt-2">
            匹配分 {{ matchResult.score }}，建议：优先投递 75 分以上岗位
          </div>
          <template v-if="tailorResult">
            <div class="row mt-2">
              <el-tag type="success" effect="light">
                匹配分 {{ tailorResult.match_before }}
                <el-icon><Right /></el-icon>
                {{ tailorResult.match_after }}
              </el-tag>
              <el-tag type="info" effect="plain">
                要点 {{ tailorResult.before.bullet_count }}
                <el-icon><Right /></el-icon>
                {{ tailorResult.after.bullet_count }}
              </el-tag>
              <router-link
                v-if="tailorResult.version"
                v-slot="{ href, navigate }"
                custom
                :to="{ path: '/resumes/' + resumeId, query: { version: tailorResult.version.id } }"
              >
                <el-button size="small" type="primary" plain :icon="View" tag="a" :href="href" @click="navigate">
                  查看新版本
                </el-button>
              </router-link>
            </div>
            <p class="small muted mt-2">{{ tailorResult.note }}</p>
          </template>
        </el-card>
      </el-col>

      <!-- 右：结果 -->
      <el-col :xs="24" :lg="15">
        <AnalyzeResultPanel
          v-model:result-tab="resultTab"
          :match-result="matchResult"
          :analyze-result="analyzeResult"
          :rewrite-result="rewriteResult"
          :followups="followups"
          :rewriting="rewriting"
          :resume-id="versionId ? '' : resumeId"
          @rewrite="rewrite"
          @apply-rewrite="applyRewrite"
        />
      </el-col>
    </el-row>
  </div>
</template>

<style scoped>
.analyze-page {
  max-width: 1320px;
}

.panel-title {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-weight: 650;
  font-size: 14px;
  color: var(--c-ink, #16202b);
}

.panel-title .el-icon {
  color: var(--c-brand, #1f4e79);
}

.rail-card {
  --el-card-bg-color: var(--c-surface-2, #fafbfd);
  margin-bottom: 12px;
}

.rail-card :deep(.el-card__body) {
  padding: 12px 14px 14px;
}
</style>
