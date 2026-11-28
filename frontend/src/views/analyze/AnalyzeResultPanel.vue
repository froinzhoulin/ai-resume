<script setup>
// 要点诊断右侧结果面板：匹配总览、关键词覆盖率、逐条要点诊断、ATS 兼容性与改写/追问建议。
import { computed, ref } from 'vue'
import {
  Check,
  Checked,
  CollectionTag,
  EditPen,
  List,
  MagicStick,
  TrendCharts,
} from '@element-plus/icons-vue'

const props = defineProps({
  matchResult: { type: Object, default: null },
  analyzeResult: { type: Object, default: null },
  rewriteResult: { type: Object, default: null },
  followups: { type: Object, default: null },
  rewriting: { type: Boolean, default: false },
  resumeId: { type: [String, Number], default: '' },
})

const resultTab = defineModel('resultTab', { type: String, default: 'overview' })
const emit = defineEmits(['rewrite', 'apply-rewrite'])

const BREAKDOWN_LABELS = [
  ['keyword_coverage', '关键词覆盖率'],
  ['skill_coverage', '核心技能覆盖率'],
  ['semantic_similarity', '语义相似度'],
  ['quantification', '量化程度'],
]

const openIssuePanel = ref(['issues'])

const scoreClass = (v) => (v >= 75 ? 'ok' : v >= 50 ? 'mid' : 'bad')
const scoreTone = computed(() => scoreClass((props.matchResult && props.matchResult.score) || 0))

const bulletIssues = computed(() => {
  const bullets = (props.analyzeResult && props.analyzeResult.bullets) || []
  return bullets.filter((b) => b.issues && b.issues.length)
})

const summary = computed(() => (props.analyzeResult && props.analyzeResult.summary) || {})
const semanticMeta = computed(() => (props.matchResult && props.matchResult.semantic_details) || null)
const coverage = computed(() => (props.matchResult && props.matchResult.coverage) || null)
const missingKeywords = computed(() => (coverage.value && coverage.value.missing) || [])
const hitKeywords = computed(() => (coverage.value && coverage.value.hit) || [])

function dimRaw(key) {
  const bd = props.matchResult && props.matchResult.breakdown
  return (bd && bd[key]) || 0
}
function dimPct(key) {
  return Math.max(2, Math.min(100, dimRaw(key)))
}
function dimColor(key) {
  const v = dimRaw(key)
  return v >= 75 ? 'var(--c-ok, #1c7c54)' : v >= 45 ? 'var(--c-warn, #a8620a)' : 'var(--c-danger, #b3261e)'
}
function atsAlertType(level) {
  if (level === 'high') return 'error'
  if (level === 'medium') return 'warning'
  return 'info'
}
function bulletAlertType(severity) {
  if (severity === 'high') return 'error'
  if (severity === 'medium') return 'warning'
  if (severity === 'ok') return 'success'
  return 'info'
}
</script>

<template>
  <el-card shadow="never" class="panel">
    <el-tabs v-model="resultTab">
      <!-- 匹配总览 -->
      <el-tab-pane name="overview">
        <template #label>
          <span class="tab-label">
            <el-icon><TrendCharts /></el-icon>
            匹配总览
          </span>
        </template>
        <el-empty v-if="!matchResult" description="粘贴 JD 后点击「开始分析」。" :image-size="96" />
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
                <el-descriptions-item label="建议">{{ (matchResult.advice || []).length }} 条待优化</el-descriptions-item>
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
            :title="
              semanticMeta.semantic_mode === 'embedding'
                ? `语义计算：Embedding · ${semanticMeta.embedding_model}`
                : '语义计算：本地 TF-IDF'
            "
            :description="
              semanticMeta.fallback
                ? `Embedding 不可用，已自动回退：${semanticMeta.fallback_reason}`
                : `简历 ${semanticMeta.resume_chunks} 块 · JD ${semanticMeta.jd_chunks} 块 · 远端调用 ${semanticMeta.remote_calls} 次`
            "
            show-icon
            :closable="false"
          />

          <div class="mt-3">
            <div v-for="[key, label] in BREAKDOWN_LABELS" :key="key" class="dim-row">
              <div class="spread small">
                <span>{{ label }}</span>
                <span class="num muted">{{ dimRaw(key) }}</span>
              </div>
              <el-progress :percentage="dimPct(key)" :color="dimColor(key)" :stroke-width="8" :show-text="false" />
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
            <el-icon><CollectionTag /></el-icon>
            关键词覆盖率
            <el-badge v-if="missingKeywords.length" :value="missingKeywords.length" class="tab-badge" />
          </span>
        </template>
        <el-empty v-if="!coverage" description="分析后显示关键词命中情况" :image-size="96" />
        <template v-else>
          <el-descriptions :column="3" border size="small">
            <el-descriptions-item label="覆盖率">{{ coverage.coverage }}%</el-descriptions-item>
            <el-descriptions-item label="命中">{{ coverage.hit_count }}/{{ coverage.total_count }}</el-descriptions-item>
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
              <el-tag v-for="k in hitKeywords.slice(0, 24)" :key="k.term" type="success" effect="plain" size="small">
                {{ k.term }}<span v-if="k.matched_as && k.matched_as !== k.term">（{{ k.matched_as }}）</span>
              </el-tag>
            </el-space>
          </template>
        </template>
      </el-tab-pane>

      <!-- 要点诊断 -->
      <el-tab-pane name="bullets">
        <template #label>
          <span class="tab-label">
            <el-icon><List /></el-icon>
            要点诊断
          </span>
        </template>
        <el-empty v-if="!analyzeResult" description="分析后逐条诊断要点" :image-size="96" />
        <template v-else>
          <div class="row">
            <el-tag effect="light">量化率 {{ summary.quant_rate || 0 }}%</el-tag>
            <el-tag :type="(summary.cliche_count || 0) > 0 ? 'warning' : 'info'" effect="light">
              空泛词 {{ summary.cliche_count || 0 }} 处
            </el-tag>
            <el-tag type="info" effect="plain">弱动词开头 {{ summary.weak_bullet_count || 0 }} 条</el-tag>
          </div>

          <div
            v-if="analyzeResult.cliches && analyzeResult.cliches.top && analyzeResult.cliches.top.length"
            class="mt-3"
          >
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
                  <el-button size="small" :icon="MagicStick" @click="emit('rewrite', [b.path])">改写这条</el-button>
                  <span class="small muted mono">{{ b.path }}</span>
                </div>
              </el-card>
            </el-collapse-item>
          </el-collapse>
        </template>
      </el-tab-pane>

      <!-- ATS -->
      <el-tab-pane name="ats">
        <template #label>
          <span class="tab-label">
            <el-icon><Checked /></el-icon>
            ATS 兼容性
          </span>
        </template>
        <el-empty
          v-if="!analyzeResult || !analyzeResult.ats"
          description="分析后显示 ATS 体检结果"
          :image-size="96"
        />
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
      <el-tab-pane name="rewrite">
        <template #label>
          <span class="tab-label">
            <el-icon><EditPen /></el-icon>
            改写与追问
          </span>
        </template>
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
          <el-alert
            v-if="rewriteResult.error"
            type="warning"
            show-icon
            :closable="false"
            :title="rewriteResult.error"
            class="mb-2"
          />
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

          <el-card v-for="s in rewriteResult.suggestions || []" :key="s.path" shadow="never" class="rewrite-card">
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
              <el-button v-if="resumeId" size="small" type="primary" :icon="Check" @click="emit('apply-rewrite', s)">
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
</template>

<style scoped>
.panel :deep(.el-card__body) {
  padding: 6px 16px 18px;
}

.panel :deep(.el-card__header) {
  padding: 10px 16px;
}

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

.score-panel.mid,
.score-panel.warn {
  background: var(--c-warn-soft, #fffbeb);
  border-color: var(--c-warn-line, #fde68a);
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

.score-panel.mid .score-num,
.score-panel.warn .score-num {
  color: var(--c-warn, #b45309);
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

.dim-row {
  margin-bottom: 10px;
}

.dim-row .spread {
  margin-bottom: 2px;
}

.advice-list {
  margin: 14px 0 0 18px;
  font-size: 13px;
  color: var(--c-ink-2, #3d4a58);
}

.advice-list li {
  margin-bottom: 4px;
}

.block-title {
  font-size: 13px;
  font-weight: 650;
  color: var(--c-ink-2, #3d4a58);
  margin-bottom: 8px;
}

.tab-label {
  display: inline-flex;
  align-items: center;
  gap: 8px;
}

.tab-badge :deep(.el-badge__content) {
  position: static;
  transform: none;
}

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
