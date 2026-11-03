<script setup>
// /ai-analyze：AI 简历分析（针对岗位的深度诊断）。
// 与「要点诊断」的区别：这里以招聘官视角输出可读报告——
// 总评 / 优势 / 差距 / 优先行动 / 面试预判；LLM 优先，没配 Key 时用规则版兜底。
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { Aim, Refresh, Search, Setting, Upload } from '@element-plus/icons-vue'

import { api } from '../api'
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
</style>
