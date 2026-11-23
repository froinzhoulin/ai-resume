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
  Check,
  DataAnalysis,
  EditPen,
  Files,
  MagicStick,
  Position,
  Promotion,
  View,
} from '@element-plus/icons-vue'

import { api } from '../api'
import { toast } from '../stores/tasks'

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
const matching = ref(false)
const rewriting = ref(false)
const tailoring = ref(false)

const matchResult = ref(null)
const analyzeResult = ref(null)
const rewriteResult = ref(null)
const followups = ref(null)
const tailorResult = ref(null)
const actionNote = ref('分析后这里会显示可执行的下一步（保存版本、生成投递记录等）。')

const BREAKDOWN_LABELS = [
  ['keyword_coverage', '关键词覆盖率'],
  ['skill_coverage', '核心技能覆盖率'],
  ['semantic_similarity', '语义相似度'],
  ['quantification', '量化程度'],
]

/* 结果页签 */
const resultTab = ref('overview')
/* 要点诊断折叠面板默认展开 */
const openIssuePanel = ref(['issues'])

const scoreClass = (v) => (v >= 75 ? 'ok' : v >= 50 ? 'mid' : 'bad')

const bulletIssues = computed(() => {
  const bullets = (analyzeResult.value && analyzeResult.value.bullets) || []
  return bullets.filter((b) => b.issues && b.issues.length)
})

const summary = computed(() => (analyzeResult.value && analyzeResult.value.summary) || {})

/* 匹配分分档：沿用旧版阈值（>=75 绿 / >=50 黄 / 其余红） */
const scoreTone = computed(() => scoreClass((matchResult.value && matchResult.value.score) || 0))
const scoreColor = computed(() => {
  const v = (matchResult.value && matchResult.value.score) || 0
  return v >= 75 ? 'var(--c-ok, #1c7c54)' : v >= 50 ? 'var(--c-warn, #a8620a)' : 'var(--c-danger, #b3261e)'
})
const scoreTagType = computed(() => {
  const v = (matchResult.value && matchResult.value.score) || 0
  return v >= 75 ? 'success' : v >= 50 ? 'warning' : 'danger'
})

/* 覆盖率数据 */
const semanticMeta = computed(() => (matchResult.value && matchResult.value.semantic_details) || null)
const coverage = computed(() => (matchResult.value && matchResult.value.coverage) || null)
const missingKeywords = computed(() => (coverage.value && coverage.value.missing) || [])
const hitKeywords = computed(() => (coverage.value && coverage.value.hit) || [])

/* 四维分数：原始值用于展示，进度条按 0~100 夹取 */
function dimRaw(key) {
  const bd = matchResult.value && matchResult.value.breakdown
  return (bd && bd[key]) || 0
}
function dimPct(key) {
  return Math.max(2, Math.min(100, dimRaw(key)))
}
function dimColor(key) {
  const v = dimRaw(key)
  return v >= 75 ? 'var(--c-ok, #1c7c54)' : v >= 45 ? 'var(--c-warn, #a8620a)' : 'var(--c-danger, #b3261e)'
}

/* ATS 风险等级 → el-alert 类型 */
function atsAlertType(level) {
  if (level === 'high') return 'error'
  if (level === 'medium') return 'warning'
  return 'info'
}
/* 要点严重级别 → el-alert 类型 */
function bulletAlertType(severity) {
  if (severity === 'high') return 'error'
  if (severity === 'medium') return 'warning'
  if (severity === 'ok') return 'success'
  return 'info'
}

async function loadResumes() {
  const res = await api('/api/resumes?limit=200')
  if (!res.ok) {
    toast(res.error || '简历列表加载失败', 'err')
    return
  }
  resumes.value = Array.isArray(res.data) ? res.data : []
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
  if (!body.jd_text) {
    toast('请先粘贴 JD', 'err')
    return
  }
  running.value = true
  matchResult.value = null
  analyzeResult.value = null
  if (saveJob.value) {
    body.save_job = true
    body.company = company.value
    body.title = jobTitle.value
  }
  const res = await api('/api/match', { method: 'POST', body })
  if (!res.ok) {
    running.value = false
    toast(res.error || '匹配打分失败', 'err')
    return
  }
  matchResult.value = res.data
  toast('分析完成：匹配分 ' + res.data.score, 'ok')

  const analyzeRes = await api('/api/analyze', { method: 'POST', body })
  running.value = false
  if (analyzeRes.ok) {
    analyzeResult.value = analyzeRes.data
  } else {
    // 加固点：分析失败必须提示，不许静默跳过（旧版已修）
    toast(analyzeRes.error || '要点诊断失败', 'err')
  }
}

async function saveVersion() {
  if (!resumeId.value) {
    toast('请先选择一份具体简历', 'err')
    return
  }
  const res = await api('/api/resumes/' + resumeId.value + '/versions', {
    method: 'POST',
    body: {
      name: 'JD 定制版 ' + new Date().toLocaleString(),
      profile: null,
      note: '来自诊断页，匹配分 ' + (matchResult.value ? matchResult.value.score : ''),
    },
  })
  if (!res.ok) {
    toast(res.error || '保存版本失败', 'err')
    return
  }
  toast('已保存版本', 'ok')
  loadVersions()
}

function toBoard() {
  const params = {
    company: company.value || '（未填公司）',
    role: jobTitle.value || '（未填岗位）',
    resume_id: resumeId.value || '',
    score: matchResult.value ? matchResult.value.score : '',
  }
  if (matchResult.value && matchResult.value.job && matchResult.value.job.id) params.jd_id = matchResult.value.job.id
  router.push({ path: '/board', query: params })
}

async function rewrite(paths) {
  const body = payloadBase()
  body.mode = 'bullets'
  body.paths = paths || null
  body.use_llm = useLlm.value
  rewriting.value = true
  rewriteResult.value = null
  const res = await api('/api/rewrite', { method: 'POST', body })
  rewriting.value = false
  if (!res.ok) {
    toast(res.error || '改写建议生成失败', 'err')
    return
  }
  rewriteResult.value = res.data
  resultTab.value = 'rewrite'
}

async function runFollowups() {
  const body = payloadBase()
  body.mode = 'followups'
  body.use_llm = useLlm.value
  rewriting.value = true
  followups.value = null
  const res = await api('/api/rewrite', { method: 'POST', body })
  rewriting.value = false
  if (!res.ok) {
    toast(res.error || 'HR 追问生成失败', 'err')
    return
  }
  followups.value = res.data
  resultTab.value = 'rewrite'
}

async function applyRewrite(sug) {
  if (!resumeId.value) {
    toast('选择具体简历后可一键替换', 'err')
    return
  }
  const res = await api('/api/resumes/' + resumeId.value + '/apply-rewrite', {
    method: 'POST',
    body: { path: sug.path, text: sug.improved },
  })
  if (!res.ok) {
    toast(res.error || '替换失败', 'err')
    return
  }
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
  tailoring.value = true
  tailorResult.value = null
  const res = await api('/api/resumes/' + resumeId.value + '/tailor', {
    method: 'POST',
    body: { jd_text: jdText.value.trim(), save_version: true, version_name: '裁剪版 ' + new Date().toLocaleString() },
  })
  tailoring.value = false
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
    <div class="spa-page-head">
      <div>
        <div class="spa-page-title">要点诊断</div>
        <div class="small muted">模块 2.3 / 2.4 / 2.5 / 2.6 / 2.7 / 2.8 / 2.9 + 模块 4.3 匹配打分</div>
      </div>
      <div class="row">
        <el-tag v-if="matchResult" :type="scoreTagType" effect="dark" size="large">
          匹配分 {{ matchResult.score }}
        </el-tag>
      </div>
    </div>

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
              <el-select v-model="resumeId" class="w-100" placeholder="（使用默认最新版本）">
                <el-option label="（使用默认最新版本）" value="" />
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
              <el-col :span="12">
                <el-form-item label="公司（可选）">
                  <el-input v-model="company" placeholder="用于存入岗位库" />
                </el-form-item>
              </el-col>
              <el-col :span="12">
                <el-form-item label="岗位名称（可选）">
                  <el-input v-model="jobTitle" placeholder="用于生成投递记录" />
                </el-form-item>
              </el-col>
            </el-row>
          </el-form>

          <el-checkbox v-model="saveJob">存入岗位库（自动去重，投递时可留存 JD 快照）</el-checkbox>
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
                匹配分 {{ tailorResult.match_before }} → {{ tailorResult.match_after }}
              </el-tag>
              <el-tag type="info" effect="plain">
                要点 {{ tailorResult.before.bullet_count }} → {{ tailorResult.after.bullet_count }}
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
        <el-card shadow="never" class="panel">
          <el-tabs v-model="resultTab">
            <!-- 匹配总览 -->
            <el-tab-pane label="匹配总览" name="overview">
              <el-empty
                v-if="!matchResult"
                description="粘贴 JD 后点击「开始分析」。"
                :image-size="96"
              />
              <template v-else>
                <div class="score-panel" :class="scoreTone">
                  <div class="score-left">
                    <div class="score-num">{{ matchResult.score }}</div>
                    <div class="score-caption">匹配总分</div>
                    <div class="score-verdict">{{ matchResult.verdict }}</div>
                    <div class="small muted">加权：关键词 42% · 技能 18% · 语义 25% · 量化 15%</div>
                  </div>
                  <div class="score-right">
                    <el-descriptions :column="1" border size="small">
                      <el-descriptions-item label="总分">{{ matchResult.score }}</el-descriptions-item>
                      <el-descriptions-item label="结论">{{ matchResult.verdict }}</el-descriptions-item>
                      <el-descriptions-item label="建议">
                        {{ (matchResult.advice || []).length }} 条待优化
                      </el-descriptions-item>
                      <el-descriptions-item v-if="coverage" label="关键词命中">
                        {{ coverage.hit_count }}/{{ coverage.total_count }}
                      </el-descriptions-item>
                    </el-descriptions>
                  </div>
                </div>

                <el-alert
                  v-if="semanticMeta"
                  class="mt-3"
                  :type="semanticMeta.fallback ? 'warning' : 'info'"
                  :title="semanticMeta.semantic_mode === 'embedding'
                    ? `语义计算：Embedding · ${semanticMeta.embedding_model}`
                    : '语义计算：本地 TF-IDF'"
                  :description="semanticMeta.fallback
                    ? `Embedding 不可用，已自动回退：${semanticMeta.fallback_reason}`
                    : `简历 ${semanticMeta.resume_chunks} 块 · JD ${semanticMeta.jd_chunks} 块 · 远端调用 ${semanticMeta.remote_calls} 次`"
                  show-icon
                  :closable="false"
                />

                <div class="mt-3">
                  <div v-for="[key, label] in BREAKDOWN_LABELS" :key="key" class="dim-row">
                    <div class="spread small">
                      <span>{{ label }}</span>
                      <span class="num muted">{{ dimRaw(key) }}</span>
                    </div>
                    <el-progress
                      :percentage="dimPct(key)"
                      :color="dimColor(key)"
                      :stroke-width="8"
                      :show-text="false"
                    />
                  </div>
                </div>

                <ul v-if="matchResult.advice && matchResult.advice.length" class="advice-list">
                  <li v-for="(a, i) in matchResult.advice" :key="i">{{ a }}</li>
                </ul>
              </template>
            </el-tab-pane>

            <!-- 关键词覆盖率 -->
            <el-tab-pane name="coverage">
              <template #label>
                <span class="tab-label">
                  关键词覆盖率
                  <el-badge v-if="missingKeywords.length" :value="missingKeywords.length" class="tab-badge" />
                </span>
              </template>
              <el-empty v-if="!coverage" description="分析后显示关键词命中情况" :image-size="96" />
              <template v-else>
                <el-descriptions :column="3" border size="small">
                  <el-descriptions-item label="覆盖率">{{ coverage.coverage }}%</el-descriptions-item>
                  <el-descriptions-item label="命中">
                    {{ coverage.hit_count }}/{{ coverage.total_count }}
                  </el-descriptions-item>
                  <el-descriptions-item label="技能覆盖">{{ coverage.skill_coverage }}%</el-descriptions-item>
                </el-descriptions>

                <el-alert v-if="coverage.suggestion" type="info" :closable="false" show-icon class="mt-3">
                  {{ coverage.suggestion }}
                </el-alert>

                <template v-if="missingKeywords.length">
                  <div class="block-title mt-3">缺失关键词（按权重）</div>
                  <el-space wrap>
                    <el-tag
                      v-for="k in missingKeywords.slice(0, 18)"
                      :key="k.term"
                      type="danger"
                      effect="light"
                      size="small"
                    >
                      {{ k.term }} {{ k.weight }}
                    </el-tag>
                  </el-space>
                </template>

                <template v-if="hitKeywords.length">
                  <div class="block-title mt-3">已命中</div>
                  <el-space wrap>
                    <el-tag
                      v-for="k in hitKeywords.slice(0, 24)"
                      :key="k.term"
                      type="success"
                      effect="plain"
                      size="small"
                    >
                      {{ k.term }}<span v-if="k.matched_as && k.matched_as !== k.term"> ←{{ k.matched_as }}</span>
                    </el-tag>
                  </el-space>
                </template>
              </template>
            </el-tab-pane>

            <!-- 要点诊断 -->
            <el-tab-pane label="要点诊断" name="bullets">
              <el-empty v-if="!analyzeResult" description="分析后逐条诊断要点" :image-size="96" />
              <template v-else>
                <div class="row">
                  <el-tag effect="light">量化率 {{ summary.quant_rate || 0 }}%</el-tag>
                  <el-tag :type="(summary.cliche_count || 0) > 0 ? 'warning' : 'info'" effect="light">
                    空泛词 {{ summary.cliche_count || 0 }} 处
                  </el-tag>
                  <el-tag type="info" effect="plain">弱动词开头 {{ summary.weak_bullet_count || 0 }} 条</el-tag>
                </div>

                <div v-if="analyzeResult.cliches && analyzeResult.cliches.top && analyzeResult.cliches.top.length" class="mt-3">
                  <div class="block-title">高频空泛词</div>
                  <el-space wrap>
                    <el-tag
                      v-for="c in analyzeResult.cliches.top"
                      :key="c.word"
                      type="danger"
                      effect="plain"
                      size="small"
                    >
                      {{ c.word }} ×{{ c.count }}
                    </el-tag>
                  </el-space>
                </div>

                <el-alert
                  v-if="!bulletIssues.length"
                  class="mt-3"
                  type="success"
                  :closable="false"
                  show-icon
                  title="所有要点都合格。"
                />

                <el-collapse v-else v-model="openIssuePanel" class="mt-3">
                  <el-collapse-item :title="'逐条诊断（' + bulletIssues.length + ' 条有问题）'" name="issues">
                    <el-card
                      v-for="b in bulletIssues.slice(0, 25)"
                      :key="b.path"
                      shadow="never"
                      class="issue-card"
                      :class="b.severity"
                    >
                      <div class="issue-text">{{ b.text }}</div>
                      <el-alert
                        v-for="(iss, i) in b.issues"
                        :key="i"
                        class="mt-2"
                        :type="bulletAlertType(b.severity)"
                        :title="iss"
                        :closable="false"
                        show-icon
                      />
                      <div class="row mt-2">
                        <el-button size="small" :icon="MagicStick" @click="rewrite([b.path])">改写这条</el-button>
                        <span class="small muted mono">{{ b.path }}</span>
                      </div>
                    </el-card>
                  </el-collapse-item>
                </el-collapse>
              </template>
            </el-tab-pane>

            <!-- ATS -->
            <el-tab-pane label="ATS 兼容性" name="ats">
              <el-empty v-if="!analyzeResult || !analyzeResult.ats" description="分析后显示 ATS 体检结果" :image-size="96" />
              <template v-else>
                <el-descriptions :column="2" border size="small">
                  <el-descriptions-item label="评分">
                    <el-tag :type="analyzeResult.ats.score >= 80 ? 'success' : 'warning'" effect="light">
                      {{ analyzeResult.ats.score }} 分
                    </el-tag>
                  </el-descriptions-item>
                  <el-descriptions-item label="来源">
                    {{ analyzeResult.ats.source === 'pdf' ? 'PDF 结构分析' : '文本启发式' }}
                  </el-descriptions-item>
                </el-descriptions>

                <div v-if="analyzeResult.ats.risks && analyzeResult.ats.risks.length" class="mt-3">
                  <el-alert
                    v-for="(r, i) in analyzeResult.ats.risks"
                    :key="i"
                    class="mb-2"
                    :type="atsAlertType(r.level)"
                    :title="r.message"
                    :closable="false"
                    show-icon
                  />
                </div>
                <el-alert
                  v-else
                  class="mt-3"
                  type="success"
                  :closable="false"
                  show-icon
                  title="未发现明显 ATS 风险。"
                />

                <el-alert
                  class="mt-3"
                  type="info"
                  :closable="false"
                  title="说明：上传 PDF 后重新导入可获得基于版面结构（分栏、表格、字体、页眉页脚）的更准确判断。"
                />
              </template>
            </el-tab-pane>

            <!-- 改写与追问 -->
            <el-tab-pane label="改写与追问" name="rewrite">
              <div v-if="rewriting" class="small muted">生成中…（未配置 LLM 时会用规则引擎）</div>

              <template v-if="followups">
                <div class="block-title">HR 可能追问</div>
                <div class="row mb-2">
                  <el-tag :type="followups.source === 'llm' ? 'success' : 'warning'" effect="light">
                    {{ followups.source === 'llm' ? 'LLM 生成' : '规则清单' }}
                  </el-tag>
                  <el-tag type="info" effect="plain">{{ (followups.questions || []).length }} 个问题</el-tag>
                </div>
                <el-alert
                  v-for="(w, i) in followups.warnings || []"
                  :key="i"
                  class="mb-2"
                  type="warning"
                  :title="w"
                  :closable="false"
                  show-icon
                />
                <el-timeline>
                  <el-timeline-item
                    v-for="(q, i) in followups.questions || []"
                    :key="i"
                    placement="top"
                    :timestamp="q.path || ''"
                  >
                    <div class="q-text">{{ q.question }}</div>
                    <div class="small muted">{{ q.why }}</div>
                  </el-timeline-item>
                </el-timeline>
              </template>

              <template v-if="rewriteResult">
                <div class="block-title">改写建议</div>
                <div class="row mb-2">
                  <el-tag :type="rewriteResult.source === 'llm' ? 'success' : 'warning'" effect="light">
                    {{ rewriteResult.source === 'llm' ? 'LLM 生成' : '规则引擎' }}
                  </el-tag>
                  <el-tag type="info" effect="plain">{{ (rewriteResult.suggestions || []).length }} 条建议</el-tag>
                </div>
                <el-alert
                  v-for="(w, i) in rewriteResult.warnings || []"
                  :key="i"
                  class="mb-2"
                  type="warning"
                  :title="w"
                  :closable="false"
                  show-icon
                />

                <el-card
                  v-for="s in rewriteResult.suggestions || []"
                  :key="s.path"
                  shadow="never"
                  class="rewrite-card"
                >
                  <div class="small muted">原句</div>
                  <div class="rewrite-original">{{ s.original }}</div>

                  <div class="small muted mt-2">建议改写（可直接编辑）</div>
                  <el-input v-model="s.improved" type="textarea" :rows="2" />

                  <ul v-if="s.reason && s.reason.length" class="reason-list">
                    <li v-for="(r, i) in s.reason" :key="i">{{ r }}</li>
                  </ul>
                  <ul v-if="s.hints && s.hints.length" class="reason-list hint-list">
                    <li v-for="(h, i) in s.hints" :key="i">{{ h }}</li>
                  </ul>

                  <el-collapse v-if="s.hr_followups && s.hr_followups.length" class="mt-2">
                    <el-collapse-item :title="'HR 可能追问（' + s.hr_followups.length + '）'" name="hf">
                      <ul class="reason-list">
                        <li v-for="(q, i) in s.hr_followups" :key="i">{{ q }}</li>
                      </ul>
                    </el-collapse-item>
                  </el-collapse>

                  <div class="row mt-2">
                    <el-button v-if="resumeId" size="small" type="primary" :icon="Check" @click="applyRewrite(s)">
                      一键替换到简历
                    </el-button>
                    <span v-else class="small muted">选择具体简历后可一键替换</span>
                  </div>
                </el-card>
              </template>

              <el-empty
                v-if="!rewriteResult && !followups && !rewriting"
                description="点击「生成改写建议」或「HR 可能追问」。"
                :image-size="96"
              />
            </el-tab-pane>
          </el-tabs>
        </el-card>
      </el-col>
    </el-row>
  </div>
</template>

<style scoped>
.analyze-page {
  max-width: 1320px;
}

/* 面板标题：语义图标 + 文字 */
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

/* 辅助卡片：靠底色区分层次 */
.rail-card {
  --el-card-bg-color: var(--c-surface-2, #fafbfd);
  margin-bottom: 12px;
}

.rail-card :deep(.el-card__body) {
  padding: 12px 14px 14px;
}

.panel :deep(.el-card__body) {
  padding: 6px 16px 18px;
}

.panel :deep(.el-card__header) {
  padding: 10px 16px;
}

/* 匹配分：这块是页面的视觉焦点 */
.score-panel {
  display: flex;
  gap: 20px;
  align-items: stretch;
  padding: 18px 20px;
  border-radius: var(--radius-lg, 14px);
  border: 1px solid var(--c-line, #dde3ea);
  background: var(--c-surface-2, #fafbfd);
}

.score-panel.ok {
  background: var(--c-ok-soft, #e6f4ee);
  border-color: var(--c-ok-line, #c4e3d5);
}

.score-panel.warn {
  background: var(--c-warn-soft, #fdf3e2);
  border-color: var(--c-warn-line, #efd7ac);
}

.score-panel.bad {
  background: var(--c-danger-soft, #fbeaea);
  border-color: var(--c-danger-line, #f0c9c6);
}

.score-left {
  flex: 0 0 210px;
}

.score-num {
  font-size: 54px;
  font-weight: 750;
  line-height: 1;
  letter-spacing: -0.02em;
  font-variant-numeric: tabular-nums;
  color: var(--c-ink, #16202b);
}

.score-panel.ok .score-num {
  color: var(--c-ok, #1c7c54);
}

.score-panel.warn .score-num {
  color: var(--c-warn, #a8620a);
}

.score-panel.bad .score-num {
  color: var(--c-danger, #b3261e);
}

.score-caption {
  font-size: 12px;
  color: var(--c-ink-soft, #5b6875);
  margin-top: 2px;
}

.score-verdict {
  font-size: 15px;
  font-weight: 650;
  margin: 8px 0 4px;
  color: var(--c-ink, #16202b);
}

.score-right {
  flex: 1;
  min-width: 0;
}

/* 四维分数 */
.dim-row {
  margin-bottom: 10px;
}

.dim-row .spread {
  margin-bottom: 2px;
}

/* 建议列表 */
.advice-list {
  margin: 14px 0 0 18px;
  font-size: 13px;
  color: var(--c-ink-2, #3d4a58);
}

.advice-list li {
  margin-bottom: 4px;
}

/* 小节标题 */
.block-title {
  font-size: 13px;
  font-weight: 650;
  color: var(--c-ink-2, #3d4a58);
  margin-bottom: 8px;
}

/* 页签上的缺失关键词计数 */
.tab-label {
  display: inline-flex;
  align-items: center;
  gap: 8px;
}

.tab-badge :deep(.el-badge__content) {
  position: static;
  transform: none;
}

/* 要点诊断条目 */
.issue-card {
  margin-bottom: 10px;
}

.issue-card.high {
  border-left: 3px solid var(--c-danger, #b3261e);
}

.issue-card.medium {
  border-left: 3px solid var(--c-warn, #a8620a);
}

.issue-card.ok {
  border-left: 3px solid var(--c-ok, #1c7c54);
}

.issue-text {
  font-size: 13px;
  line-height: 1.6;
  color: var(--c-ink, #16202b);
}

/* 改写建议卡片 */
.rewrite-card {
  margin-bottom: 10px;
}

.rewrite-original {
  font-size: 13px;
  line-height: 1.6;
  color: var(--c-ink-2, #3d4a58);
}

.reason-list {
  margin: 8px 0 0 18px;
  font-size: 12px;
  color: var(--c-ink-soft, #5b6875);
}

.reason-list li {
  margin-bottom: 3px;
}

.hint-list {
  color: var(--c-brand, #1f4e79);
}

/* HR 追问 */
.q-text {
  font-size: 13px;
  font-weight: 600;
  color: var(--c-ink, #16202b);
  margin-bottom: 2px;
}

@media (max-width: 768px) {
  .score-panel {
    flex-direction: column;
    gap: 14px;
  }

  .score-left {
    flex: 1 1 auto;
  }
}

/* 空态收紧：默认 el-empty 上下留白太大 */
:deep(.el-empty) {
  padding: 14px 0;
}

:deep(.el-empty__description) {
  margin-top: 6px;
}

:deep(.el-empty__description p) {
  font-size: 12.5px;
}
</style>
