<script setup>
// /analyze：诊断与匹配（2.3 覆盖率 / 2.4 语义 / 2.5 量化 / 2.6 空泛词 / 2.7 HR 追问 /
// 2.8 ATS / 2.9 改写建议 + 4.3 匹配打分 + 1.3 JD 裁剪）。
// analyze.html + analyze.js 的 Vue 3 迁移：把原来的 innerHTML 拼接改为模板渲染，
// 保留全部加固逻辑（分析失败必须提示、裁剪需先选简历、改写可一键替换）。
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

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

const scoreClass = (v) => (v >= 75 ? 'ok' : v >= 50 ? 'mid' : 'bad')

const bulletIssues = computed(() => {
  const bullets = (analyzeResult.value && analyzeResult.value.bullets) || []
  return bullets.filter((b) => b.issues && b.issues.length)
})

const summary = computed(() => (analyzeResult.value && analyzeResult.value.summary) || {})

async function loadResumes() {
  const res = await api('/api/resumes?limit=200')
  if (!res.ok) {
    toast(res.error || '简历列表加载失败', 'err')
    return
  }
  resumes.value = Array.isArray(res.data) ? res.data : []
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
  if (qResume) resumeId.value = String(qResume)
  const qVersion = route.query.version_id
  if (qVersion) versionId.value = String(qVersion)
  const pending = sessionStorage.getItem('pendingJd')
  if (pending) {
    jdText.value = pending
    sessionStorage.removeItem('pendingJd')
  }
})
</script>

<template>
  <div class="spa-page">
    <div class="spa-page-head">
      <div>
        <div class="spa-page-title">要点诊断</div>
        <div class="small muted">模块 2.3 / 2.4 / 2.5 / 2.6 / 2.7 / 2.8 / 2.9 + 模块 4.3 匹配打分</div>
      </div>
    </div>

    <div class="spa-card">
      <h2>1. 选择简历</h2>
      <div class="row">
        <select v-model="resumeId" class="grow">
          <option value="">（使用默认最新版本）</option>
          <option v-for="r in resumes" :key="r.id" :value="String(r.id)">{{ r.title }}</option>
        </select>
        <select v-model="versionId" style="width: auto">
          <option value="">默认版本</option>
          <option v-for="v in versions" :key="v.id" :value="String(v.id)">
            {{ v.name }}{{ v.is_default ? '（默认）' : '' }}
          </option>
        </select>
      </div>
    </div>

    <div class="spa-card">
      <h2>2. 粘贴目标岗位 JD</h2>
      <textarea
        v-model="jdText"
        rows="12"
        placeholder="把 JD 全文粘进来：岗位职责 + 任职要求 + 加分项。关键词覆盖率、语义相似度、匹配分都基于这段文本。"
      ></textarea>
      <div class="grid c2 mt-1">
        <div><label>公司（可选，用于存入岗位库）</label><input v-model="company" type="text" /></div>
        <div><label>岗位名称（可选）</label><input v-model="jobTitle" type="text" /></div>
      </div>
      <div class="row mt-1">
        <label class="row small spa-check"><input v-model="saveJob" type="checkbox" /> 存入岗位库（自动去重，投递时可留存 JD 快照）</label>
        <label class="row small spa-check"><input v-model="useLlm" type="checkbox" /> 改写建议使用 LLM（未配置则自动用规则）</label>
      </div>
      <div class="row mt-1">
        <button class="btn primary" type="button" :disabled="running" @click="run">
          {{ running ? '分析中…' : '开始分析' }}
        </button>
        <button class="btn" type="button" :disabled="tailoring" @click="tailor">
          {{ tailoring ? '裁剪中…' : '按 JD 裁剪 bullet' }}
        </button>
        <button class="btn" type="button" :disabled="rewriting" @click="rewrite(null)">
          生成改写建议
        </button>
        <button class="btn" type="button" :disabled="rewriting" @click="runFollowups">HR 可能追问</button>
      </div>
    </div>

    <div class="spa-card">
      <h2>3. 操作</h2>
      <div class="small muted">{{ actionNote }}</div>
      <div v-if="matchResult" class="row mt-1">
        <button v-if="resumeId" class="btn small" type="button" @click="saveVersion">保存为裁剪版本</button>
        <button class="btn small" type="button" @click="toBoard">生成投递记录</button>
        <span class="small muted">匹配分 {{ matchResult.score }}，建议：优先投递 75 分以上岗位</span>
      </div>
      <div v-if="tailorResult" class="row mt-1">
        <span class="badge ok">
          匹配分 {{ tailorResult.match_before }} → {{ tailorResult.match_after }}
        </span>
        <span class="badge ghost">要点 {{ tailorResult.before.bullet_count }} → {{ tailorResult.after.bullet_count }}</span>
        <router-link
          v-if="tailorResult.version"
          class="btn small"
          :to="{ path: '/resumes/' + resumeId, query: { version: tailorResult.version.id } }"
        >
          查看新版本
        </router-link>
      </div>
      <div v-if="tailorResult" class="small muted mt-1">{{ tailorResult.note }}</div>
    </div>

    <!-- 匹配总览 -->
    <div class="spa-card">
      <h2>匹配总览</h2>
      <div v-if="!matchResult" class="empty">粘贴 JD 后点击「开始分析」。</div>
      <template v-else>
        <div class="spa-score-row">
          <div class="score-ring">
            <div class="score-num" :class="scoreClass(matchResult.score)">{{ matchResult.score }}</div>
          </div>
          <div>
            <div><strong>{{ matchResult.verdict }}</strong></div>
            <div class="small muted">加权：关键词 42% · 技能 18% · 语义 25% · 量化 15%</div>
          </div>
        </div>
        <div class="mt-2">
          <div v-for="[key, label] in BREAKDOWN_LABELS" :key="key" class="spa-bar-row">
            <div class="spread small"><span>{{ label }}</span><span>{{ matchResult.breakdown[key] || 0 }}</span></div>
            <div class="bar" :class="(matchResult.breakdown[key] || 0) >= 75 ? 'ok' : (matchResult.breakdown[key] || 0) >= 45 ? 'warn' : 'danger'">
              <span :style="{ width: Math.max(2, Math.min(100, matchResult.breakdown[key] || 0)) + '%' }"></span>
            </div>
          </div>
        </div>
        <ul v-if="matchResult.advice && matchResult.advice.length" class="small mt-1 spa-ul">
          <li v-for="(a, i) in matchResult.advice" :key="i">{{ a }}</li>
        </ul>
      </template>
    </div>

    <!-- 关键词覆盖率 -->
    <div class="spa-card">
      <h2>关键词覆盖率（2.3）</h2>
      <div v-if="!matchResult || !matchResult.coverage" class="small muted">-</div>
      <template v-else>
        <div class="row">
          <span class="badge" :class="matchResult.coverage.coverage >= 70 ? 'ok' : 'warn'">
            覆盖率 {{ matchResult.coverage.coverage }}%
          </span>
          <span class="badge ghost">命中 {{ matchResult.coverage.hit_count }}/{{ matchResult.coverage.total_count }}</span>
          <span class="badge ghost">技能覆盖 {{ matchResult.coverage.skill_coverage }}%</span>
        </div>
        <div class="small muted mt-1">{{ matchResult.coverage.suggestion }}</div>
        <template v-if="matchResult.coverage.missing && matchResult.coverage.missing.length">
          <h3>缺失关键词（按权重）</h3>
          <div>
            <span v-for="k in matchResult.coverage.missing.slice(0, 18)" :key="k.term" class="chip miss">
              {{ k.term }} <small>{{ k.weight }}</small>
            </span>
          </div>
        </template>
        <template v-if="matchResult.coverage.hit && matchResult.coverage.hit.length">
          <h3>已命中</h3>
          <div>
            <span v-for="k in matchResult.coverage.hit.slice(0, 24)" :key="k.term" class="chip hit">
              {{ k.term }}<small v-if="k.matched_as && k.matched_as !== k.term"> ←{{ k.matched_as }}</small>
            </span>
          </div>
        </template>
      </template>
    </div>

    <!-- 要点诊断 -->
    <div class="spa-card">
      <h2>要点诊断（2.5 / 2.6）</h2>
      <div v-if="!analyzeResult" class="small muted">-</div>
      <template v-else>
        <div class="row">
          <span class="badge">量化率 {{ summary.quant_rate || 0 }}%</span>
          <span class="badge" :class="(summary.cliche_count || 0) > 0 ? 'warn' : 'ghost'">
            空泛词 {{ summary.cliche_count || 0 }} 处
          </span>
          <span class="badge ghost">弱动词开头 {{ summary.weak_bullet_count || 0 }} 条</span>
        </div>
        <div v-if="analyzeResult.cliches && analyzeResult.cliches.top && analyzeResult.cliches.top.length" class="mt-1">
          <span v-for="c in analyzeResult.cliches.top" :key="c.word" class="chip miss">{{ c.word }} ×{{ c.count }}</span>
        </div>
        <div v-if="!bulletIssues.length" class="small muted mt-1">所有要点都合格。</div>
        <details v-else open class="mt-1">
          <summary>查看逐条诊断（{{ bulletIssues.length }} 条有问题）</summary>
          <div v-for="b in bulletIssues.slice(0, 25)" :key="b.path" class="bullet-item" :class="b.severity === 'ok' ? '' : b.severity">
            <div>{{ b.text }}</div>
            <ul class="small spa-ul">
              <li v-for="(iss, i) in b.issues" :key="i" class="issue" :class="b.severity">{{ iss }}</li>
            </ul>
            <div class="row mt-1">
              <button class="btn small" type="button" @click="rewrite([b.path])">改写这条</button>
              <span class="small muted mono">{{ b.path }}</span>
            </div>
          </div>
        </details>
      </template>
    </div>

    <!-- ATS -->
    <div class="spa-card">
      <h2>ATS 兼容性（2.8）</h2>
      <div v-if="!analyzeResult || !analyzeResult.ats" class="small muted">-</div>
      <template v-else>
        <div class="row">
          <span class="badge" :class="analyzeResult.ats.score >= 80 ? 'ok' : 'warn'">{{ analyzeResult.ats.score }} 分</span>
          <span class="badge ghost">来源：{{ analyzeResult.ats.source === 'pdf' ? 'PDF 结构分析' : '文本启发式' }}</span>
        </div>
        <ul v-if="analyzeResult.ats.risks && analyzeResult.ats.risks.length" class="small mt-1 spa-ul">
          <li v-for="(r, i) in analyzeResult.ats.risks" :key="i" class="issue" :class="r.level === 'low' ? 'medium' : ''">
            {{ r.message }}
          </li>
        </ul>
        <div v-else class="small muted mt-1">未发现明显 ATS 风险。</div>
        <p class="hint mt-1">说明：上传 PDF 后重新导入可获得基于版面结构（分栏、表格、字体、页眉页脚）的更准确判断。</p>
      </template>
    </div>

    <!-- 改写建议 / HR 追问 -->
    <div class="spa-card">
      <h2>改写建议与 HR 追问（2.7 / 2.9）</h2>
      <div v-if="rewriting" class="small muted">生成中…（未配置 LLM 时会用规则引擎）</div>

      <template v-if="followups">
        <div class="row">
          <span class="badge" :class="followups.source === 'llm' ? 'ok' : 'warn'">
            {{ followups.source === 'llm' ? 'LLM 生成' : '规则清单' }}
          </span>
          <span class="badge ghost">{{ (followups.questions || []).length }} 个问题</span>
        </div>
        <ul v-if="followups.warnings && followups.warnings.length" class="small spa-ul spa-warn">
          <li v-for="(w, i) in followups.warnings" :key="i">{{ w }}</li>
        </ul>
        <ol class="small mt-1 spa-ol">
          <li v-for="(q, i) in followups.questions || []" :key="i" class="spa-li">
            {{ q.question }}
            <div class="muted spa-why">{{ q.why }}<span v-if="q.path" class="mono"> · {{ q.path }}</span></div>
          </li>
        </ol>
      </template>

      <template v-if="rewriteResult">
        <div class="row mt-1">
          <span class="badge" :class="rewriteResult.source === 'llm' ? 'ok' : 'warn'">
            {{ rewriteResult.source === 'llm' ? 'LLM 生成' : '规则引擎' }}
          </span>
          <span class="badge ghost">{{ (rewriteResult.suggestions || []).length }} 条建议</span>
        </div>
        <ul v-if="rewriteResult.warnings && rewriteResult.warnings.length" class="small spa-ul spa-warn">
          <li v-for="(w, i) in rewriteResult.warnings" :key="i">{{ w }}</li>
        </ul>
        <div v-for="s in rewriteResult.suggestions || []" :key="s.path" class="bullet-item mt-1">
          <div class="small muted">原句</div>
          <div>{{ s.original }}</div>
          <div class="small muted mt-1">建议改写</div>
          <textarea v-model="s.improved" rows="2"></textarea>
          <ul v-if="s.reason && s.reason.length" class="small spa-ul">
            <li v-for="(r, i) in s.reason" :key="i">{{ r }}</li>
          </ul>
          <ul v-if="s.hints && s.hints.length" class="small spa-ul spa-hint">
            <li v-for="(h, i) in s.hints" :key="i">{{ h }}</li>
          </ul>
          <details v-if="s.hr_followups && s.hr_followups.length" class="mt-1">
            <summary>HR 可能追问</summary>
            <ul class="small spa-ul">
              <li v-for="(q, i) in s.hr_followups" :key="i">{{ q }}</li>
            </ul>
          </details>
          <div class="row mt-1">
            <button v-if="resumeId" class="btn small primary" type="button" @click="applyRewrite(s)">一键替换到简历</button>
            <span v-else class="small muted">选择具体简历后可一键替换</span>
          </div>
        </div>
      </template>

      <div v-if="!rewriteResult && !followups && !rewriting" class="small muted">点击「生成改写建议」或「HR 可能追问」。</div>
    </div>
  </div>
</template>

<style scoped>
h2 {
  font-size: 15px;
  font-weight: 650;
  margin: 0 0 10px;
}

h3 {
  font-size: 13px;
  font-weight: 600;
  margin: 10px 0 6px;
}

.spa-check {
  margin: 0;
}

.spa-score-row {
  display: flex;
  align-items: center;
  gap: 16px;
}

.spa-bar-row {
  margin-bottom: 6px;
}

.spa-ul {
  margin: 6px 0 0 16px;
}

.spa-ol {
  margin: 8px 0 0 18px;
}

.spa-li {
  margin-bottom: 6px;
}

.spa-why {
  font-size: 11.5px;
}

.spa-warn {
  color: #a8620a;
}

.spa-hint {
  color: #1f4e79;
}
</style>
