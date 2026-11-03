<script setup>
// 总览页：工作台首页。
// 上半部分：原有统计卡 + 快速入口 + 最近简历 + 投递概览（保留）
// 下半部分：新增「工作总览分析」——简历池健康度、投递漏斗、活动趋势、工作日志、行动建议
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import {
  Aim,
  Bell,
  Briefcase,
  ChatLineSquare,
  CircleCheck,
  Clock,
  CopyDocument,
  DataAnalysis,
  Delete,
  Document,
  DocumentAdd,
  Download,
  Edit,
  Files,
  Grid,
  InfoFilled,
  MagicStick,
  Plus,
  Position,
  Refresh,
  Setting,
  Tickets,
  TrendCharts,
  Upload,
  User,
  Warning,
} from '@element-plus/icons-vue'

import { api } from '../api'
import { toast } from '../stores/tasks'

const router = useRouter()

const stats = ref(null)
const recentResumes = ref([])
const board = ref(null)
const fonts = ref(null)
const overviewData = ref(null)

const statsError = ref('')
const resumesError = ref('')
const boardError = ref('')
const loading = ref(true)
const overviewLoading = ref(true)
const logLimit = ref(20)
const trendDays = ref(30)

const counts = computed(() => (stats.value && stats.value.counts) || {})
const boardStats = computed(
  () => (board.value && board.value.stats) || (stats.value && stats.value.board) || {},
)
const isEmpty = computed(
  () => !!stats.value && !counts.value.resumes && !counts.value.applications && !counts.value.jobs,
)

const recentApps = computed(() => {
  if (!board.value) return []
  const out = []
  for (const col of board.value.columns || []) {
    for (const item of (col.records || []).slice(0, 6)) {
      out.push({ ...item, statusLabel: col.label })
    }
  }
  return out
})

const boardColumns = computed(() => (board.value && board.value.columns) || [])

// ---- 总览分析 ----
const pool = computed(() => (overviewData.value && overviewData.value.pool) || {})
const funnel = computed(() => (overviewData.value && overviewData.value.funnel) || {})
const trend = computed(() => (overviewData.value && overviewData.value.trend) || {})
const workLog = computed(() => (overviewData.value && overviewData.value.log) || [])
const kindSummary = computed(() =>
  ((overviewData.value && overviewData.value.kind_summary) || []).filter((k) => k.kind !== 'delete'),
)
const actions = computed(() => (overviewData.value && overviewData.value.actions) || [])

// 趋势柱状图：用 CSS 画，避免引入图表库
const trendMax = computed(() => {
  const s = trend.value.series || []
  return Math.max(1, ...s.map((x) => x.events))
})
const trendBars = computed(() =>
  (trend.value.series || []).map((x) => ({
    ...x,
    height: Math.round((x.events / trendMax.value) * 100),
    label: x.date.slice(5), // MM-DD
  })),
)

const impactType = { high: 'danger', medium: 'warning', low: 'info' }
const impactLabel = { high: '优先', medium: '建议', low: '可选' }

function scoreColor(v) {
  if (v >= 80) return 'ok'
  if (v >= 60) return 'mid'
  return 'bad'
}

function goLogout() {
  router.push('/board')
}

async function loadOverview(days = trendDays.value, log = logLimit.value) {
  overviewLoading.value = true
  const res = await api(`/api/overview?days=${days}&log_limit=${log}`)
  overviewLoading.value = false
  if (!res.ok) {
    toast(res.error || '总览分析加载失败', 'err')
    return
  }
  overviewData.value = res.data
}

async function changeDays(d) {
  trendDays.value = d
  await loadOverview(d, logLimit.value)
}

async function loadAll() {
  loading.value = true
  const [s, r, b, h] = await Promise.all([
    api('/api/stats'),
    api('/api/resumes?limit=6'),
    api('/api/applications/board'),
    api('/api/health'),
  ])
  loading.value = false
  if (s.ok) stats.value = s.data
  else statsError.value = s.error || '统计加载失败'
  if (r.ok) recentResumes.value = Array.isArray(r.data) ? r.data : []
  else resumesError.value = r.error || '简历加载失败'
  if (b.ok) board.value = b.data
  else boardError.value = b.error || '看板加载失败'
  if (h.ok) fonts.value = h.data.fonts
}

function goto(path) {
  router.push(path)
}

onMounted(async () => {
  await Promise.all([loadAll(), loadOverview()])
})
</script>

<template>
  <div class="spa-page dashboard">
    <!-- ============ 顶部：数据卡 ============ -->
    <div class="spa-page-head">
      <div class="head-text">
        <div class="spa-page-title"><el-icon class="title-icon"><Grid /></el-icon>工作台总览</div>
        <div class="small muted">一眼看清简历池、投递进展与最近的工作记录</div>
      </div>
      <div class="head-actions">
        <el-button :icon="Refresh" :loading="loading" @click="loadAll">刷新</el-button>
      </div>
    </div>

    <el-alert v-if="isEmpty" type="info" show-icon :closable="false" class="mb-3"
      title="还没有任何数据：先建一份简历，或者从岗位库挑一个岗位做匹配分析" />

    <!-- 四张统计卡 -->
    <el-row :gutter="14" class="stat-row">
      <el-col :xs="12" :md="6">
        <div class="stat-card tile-blue">
          <div class="stat-icon"><el-icon><Document /></el-icon></div>
          <div class="stat-body">
            <div class="stat-label">简历</div>
            <div class="stat-value">{{ counts.resumes || 0 }}</div>
            <div class="stat-sub">{{ counts.versions || 0 }} 个版本快照</div>
          </div>
        </div>
      </el-col>
      <el-col :xs="12" :md="6">
        <div class="stat-card tile-teal">
          <div class="stat-icon"><el-icon><Tickets /></el-icon></div>
          <div class="stat-body">
            <div class="stat-label">投递记录</div>
            <div class="stat-value">{{ counts.applications || 0 }}</div>
            <div class="stat-sub">进面率 {{ boardStats.interview_rate || 0 }}%</div>
          </div>
        </div>
      </el-col>
      <el-col :xs="12" :md="6">
        <div class="stat-card tile-amber">
          <div class="stat-icon"><el-icon><Briefcase /></el-icon></div>
          <div class="stat-body">
            <div class="stat-label">岗位库</div>
            <div class="stat-value">{{ counts.jobs || 0 }}</div>
            <div class="stat-sub">已收录岗位</div>
          </div>
        </div>
      </el-col>
      <el-col :xs="12" :md="6">
        <div class="stat-card tile-violet">
          <div class="stat-icon"><el-icon><Clock /></el-icon></div>
          <div class="stat-body">
            <div class="stat-label">工作情况</div>
            <div class="stat-value">{{ counts.timeline || 0 }}</div>
            <div class="stat-sub">条操作记录</div>
          </div>
        </div>
      </el-col>
    </el-row>

    <!-- ============ 分析区：简历池 + 漏斗 ============ -->
    <el-row :gutter="14" class="mt-3">
      <!-- 简历池健康度 -->
      <el-col :xs="24" :lg="14">
        <el-card class="block-card" shadow="never">
          <template #header>
            <div class="card-head">
              <el-icon><DataAnalysis /></el-icon>
              <span>简历池健康度</span>
              <span class="head-note small muted">完整度 / 量化率 / 更新情况</span>
            </div>
          </template>
          <div class="pool-metrics">
            <div class="metric">
              <div class="metric-value">{{ pool.total || 0 }}</div>
              <div class="metric-label">简历总数</div>
            </div>
            <div class="metric">
              <div class="metric-value" :class="scoreColor(pool.avg_completeness)">
                {{ pool.avg_completeness || 0 }}<span class="unit">%</span>
              </div>
              <div class="metric-label">平均完整度</div>
            </div>
            <div class="metric">
              <div class="metric-value" :class="scoreColor(pool.avg_quant_rate)">
                {{ pool.avg_quant_rate || 0 }}<span class="unit">%</span>
              </div>
              <div class="metric-label">平均量化率</div>
            </div>
            <div class="metric">
              <div class="metric-value" :class="pool.stale_count ? 'mid' : 'ok'">
                {{ pool.stale_count || 0 }}
              </div>
              <div class="metric-label">超过30天未更新</div>
            </div>
          </div>
          <el-divider class="my-2" />
          <div v-if="pool.items && pool.items.length" class="pool-list">
            <div v-for="item in pool.items" :key="item.id" class="pool-item" @click="goto('/editor?id=' + item.id)">
              <div class="pool-title-row">
                <el-icon class="pool-icon"><User /></el-icon>
                <span class="pool-title">{{ item.title }}</span>
                <el-tag v-if="item.idle_days > 30" size="small" type="warning" effect="plain">
                  {{ item.idle_days }} 天未更新
                </el-tag>
              </div>
              <div class="pool-bars">
                <div class="bar-line">
                  <span class="bar-label">完整度</span>
                  <el-progress
                    :percentage="item.completeness"
                    :stroke-width="6"
                    :color="item.completeness >= 80 ? '#1c7c54' : item.completeness >= 60 ? '#a8620a' : '#b3261e'"
                  />
                </div>
                <div class="bar-line">
                  <span class="bar-label">量化率</span>
                  <el-progress
                    :percentage="item.quant_rate"
                    :stroke-width="6"
                    :color="item.quant_rate >= 80 ? '#1c7c54' : item.quant_rate >= 60 ? '#a8620a' : '#b3261e'"
                  />
                </div>
              </div>
              <div class="pool-meta small muted">
                {{ item.bullet_count }} 条要点 · 更新于 {{ (item.updated_at || '').slice(0, 10) }}
              </div>
            </div>
          </div>
          <el-empty v-else description="还没有简历" :image-size="60" />
        </el-card>
      </el-col>

      <!-- 投递漏斗 -->
      <el-col :xs="24" :lg="10">
        <el-card class="block-card" shadow="never">
          <template #header>
            <div class="card-head">
              <el-icon><TrendCharts /></el-icon>
              <span>投递转化漏斗</span>
            </div>
          </template>
          <div v-if="funnel.total" class="funnel">
            <div
              v-for="(f, i) in funnel.funnel"
              :key="f.status"
              class="funnel-row"
              :class="{ empty: !f.count }"
            >
              <div class="funnel-label">{{ f.label }}</div>
              <div class="funnel-bar-wrap">
                <div class="funnel-bar" :style="{ width: Math.max(f.rate, 2) + '%', opacity: 1 - i * 0.1 }" />
              </div>
              <div class="funnel-count">{{ f.count }}</div>
            </div>
            <el-divider class="my-2" />
            <div class="conv-grid">
              <div class="conv-item">
                <div class="conv-value">{{ funnel.conversion.submitted }}</div>
                <div class="conv-label">已投出</div>
              </div>
              <div class="conv-item">
                <div class="conv-value" :class="scoreColor(funnel.conversion.interview_rate)">
                  {{ funnel.conversion.interview_rate }}<span class="unit">%</span>
                </div>
                <div class="conv-label">进面率</div>
              </div>
              <div class="conv-item">
                <div class="conv-value">{{ funnel.conversion.offer_rate }}<span class="unit">%</span></div>
                <div class="conv-label">Offer 率</div>
              </div>
            </div>
          </div>
          <el-empty v-else description="还没有投递记录" :image-size="60" />
        </el-card>
      </el-col>
    </el-row>

    <!-- ============ 活动趋势 ============ -->
    <el-card class="block-card mt-3" shadow="never">
      <template #header>
        <div class="card-head">
          <el-icon><TrendCharts /></el-icon>
          <span>活动趋势</span>
          <span class="head-note small muted">
            近 {{ trendDays }} 天共 {{ trend.total_events || 0 }} 次操作，活跃 {{ trend.active_days || 0 }} 天
          </span>
          <div class="head-spacer" />
          <el-radio-group :model-value="trendDays" size="small" @change="changeDays">
            <el-radio-button :value="7">7 天</el-radio-button>
            <el-radio-button :value="30">30 天</el-radio-button>
            <el-radio-button :value="90">90 天</el-radio-button>
          </el-radio-group>
        </div>
      </template>
      <div class="trend-chart">
        <div
          v-for="bar in trendBars"
          :key="bar.date"
          class="trend-col"
          :title="`${bar.date}：${bar.events} 次操作`"
        >
          <div class="trend-bar" :style="{ height: Math.max(bar.height, bar.events ? 4 : 0) + '%' }" />
        </div>
      </div>
      <div class="trend-axis small muted">
        <span>{{ trendBars.length ? trendBars[0].label : '' }}</span>
        <span>每天一根柱，越高表示当天操作越多</span>
        <span>{{ trendBars.length ? trendBars[trendBars.length - 1].label : '' }}</span>
      </div>
    </el-card>

    <!-- ============ 工作日志 + 行动建议 ============ -->
    <el-row :gutter="14" class="mt-3">
      <!-- 工作日志 -->
      <el-col :xs="24" :lg="15">
        <el-card class="block-card" shadow="never">
          <template #header>
            <div class="card-head">
              <el-icon><ChatLineSquare /></el-icon>
              <span>工作日志</span>
              <span class="head-note small muted">最近 {{ workLog.length }} 条操作记录</span>
            </div>
          </template>
          <div v-if="workLog.length" class="log-list">
            <div v-for="log in workLog" :key="log.id" class="log-item">
              <div class="log-dot" :class="'kind-' + (log.kind || 'system')" />
              <div class="log-content">
                <div class="log-line">
                  <el-tag size="small" :type="log.type || 'info'" effect="plain">{{ log.label }}</el-tag>
                  <span class="log-msg">{{ log.message }}</span>
                </div>
                <div class="log-meta small muted">
                  <span v-if="log.resume_title">简历：{{ log.resume_title }}</span>
                  <span v-if="log.company">岗位：{{ log.company }} · {{ log.role }}</span>
                  <span class="log-time">{{ (log.created_at || '').replace('T', ' ').slice(0, 16) }}</span>
                </div>
              </div>
            </div>
          </div>
          <el-empty v-else description="还没有工作记录" :image-size="60" />
        </el-card>
      </el-col>

      <!-- 行动建议 + 日志构成 -->
      <el-col :xs="24" :lg="9">
        <el-card class="block-card" shadow="never">
          <template #header>
            <div class="card-head">
              <el-icon><Aim /></el-icon>
              <span>下一步建议</span>
            </div>
          </template>
          <div v-if="actions.length" class="action-list">
            <div v-for="(a, i) in actions" :key="i" class="action-item" @click="goto(a.to)">
              <div class="action-top">
                <el-tag size="small" :type="impactType[a.impact] || 'info'" effect="light">
                  {{ impactLabel[a.impact] || a.impact }}
                </el-tag>
                <span class="action-title">{{ a.action }}</span>
                <el-icon class="action-arrow"><Position /></el-icon>
              </div>
              <div class="action-why small muted">{{ a.why }}</div>
            </div>
          </div>
          <el-empty v-else description="暂无建议" :image-size="60" />
        </el-card>

        <el-card class="block-card mt-3" shadow="never">
          <template #header>
            <div class="card-head">
              <el-icon><DataAnalysis /></el-icon>
              <span>工作构成</span>
            </div>
          </template>
          <div v-if="kindSummary.length" class="kind-list">
            <div v-for="k in kindSummary" :key="k.kind" class="kind-row">
              <span class="kind-label">{{ k.label }}</span>
              <div class="kind-bar-wrap">
                <div
                  class="kind-bar"
                  :style="{ width: Math.round((k.count / Math.max(1, counts.timeline)) * 100) + '%' }"
                />
              </div>
              <span class="kind-count">{{ k.count }}</span>
            </div>
          </div>
          <el-empty v-else description="暂无数据" :image-size="60" />
        </el-card>
      </el-col>
    </el-row>

    <!-- ============ 最近简历 + 最近投递（保留原有） ============ -->
    <el-row :gutter="14" class="mt-3">
      <el-col :xs="24" :lg="12">
        <el-card class="block-card" shadow="never">
          <template #header>
            <div class="card-head">
              <el-icon><Document /></el-icon>
              <span>最近简历</span>
              <div class="head-spacer" />
              <el-button text size="small" @click="goto('/resumes')">全部 →</el-button>
            </div>
          </template>
          <el-alert v-if="resumesError" :title="resumesError" type="error" show-icon :closable="false" class="mb-2" />
          <el-table v-if="recentResumes.length" :data="recentResumes" size="small" @row-click="(r) => goto('/editor?id=' + r.id)">
            <el-table-column prop="title" label="简历" min-width="150" show-overflow-tooltip />
            <el-table-column prop="owner_name" label="姓名" width="80" />
            <el-table-column label="更新时间" width="140">
              <template #default="{ row }">
                <span class="small muted">{{ (row.updated_at || '').slice(0, 10) }}</span>
              </template>
            </el-table-column>
          </el-table>
          <el-empty v-else description="还没有简历" :image-size="60" />
        </el-card>
      </el-col>

      <el-col :xs="24" :lg="12">
        <el-card class="block-card" shadow="never">
          <template #header>
            <div class="card-head">
              <el-icon><Tickets /></el-icon>
              <span>投递概览</span>
              <div class="head-spacer" />
              <el-button text size="small" @click="goto('/board')">看板 →</el-button>
            </div>
          </template>
          <el-alert v-if="boardError" :title="boardError" type="error" show-icon :closable="false" class="mb-2" />
          <div v-if="boardColumns.length" class="mini-board">
            <el-tag
              v-for="col in boardColumns"
              :key="col.status"
              size="small"
              effect="plain"
              class="mini-tag"
            >
              {{ col.label }} {{ col.count }}
            </el-tag>
          </div>
          <el-table v-if="recentApps.length" :data="recentApps.slice(0, 6)" size="small" class="mt-2">
            <el-table-column label="岗位" min-width="140">
              <template #default="{ row }">
                <span>{{ row.company }}</span>
                <div class="small muted">{{ row.role }}</div>
              </template>
            </el-table-column>
            <el-table-column prop="statusLabel" label="状态" width="90" />
            <el-table-column label="下一步" min-width="120" show-overflow-tooltip>
              <template #default="{ row }">
                <span class="small">{{ row.next_action || '—' }}</span>
              </template>
            </el-table-column>
          </el-table>
          <el-empty v-else description="还没有投递" :image-size="60" />
        </el-card>
      </el-col>
    </el-row>

    <!-- 快速入口 -->
    <el-card class="block-card mt-3" shadow="never">
      <template #header>
        <div class="card-head">
          <el-icon><Grid /></el-icon>
          <span>快速入口</span>
        </div>
      </template>
      <div class="quick-actions">
        <el-button type="primary" :icon="Plus" @click="goto('/resumes')">新建简历</el-button>
        <el-button :icon="Upload" @click="goto('/import')">导入 PDF 简历</el-button>
        <el-button :icon="CopyDocument" @click="goto('/jobs')">粘贴 JD 做匹配分析</el-button>
        <el-button :icon="Tickets" @click="goto('/board')">打开投递看板</el-button>
        <el-button :icon="MagicStick" @click="goto('/ai-analyze')">AI 简历分析</el-button>
        <el-button :icon="Setting" @click="goto('/settings')">设置</el-button>
      </div>
      <div v-if="fonts" class="small muted mt-2">
        渲染字体：{{ fonts.cjk_source || 'CJK' }}（已注册本机中文字体，PDF 跨设备显示一致）
      </div>
    </el-card>
  </div>
</template>

<style scoped>
.dashboard {
  padding-bottom: 8px;
}

.title-icon {
  margin-right: 6px;
  color: var(--c-brand, #1f4e79);
}

.head-actions {
  display: flex;
  gap: 8px;
}

.mt-3 {
  margin-top: 14px;
}

.mb-2 {
  margin-bottom: 8px;
}

.mb-3 {
  margin-bottom: 14px;
}

.my-2 {
  margin: 10px 0;
}

.stat-row {
  margin-bottom: 0;
}

.stat-card {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 14px 16px;
  border-radius: 12px;
  border: 1px solid var(--c-line, #dde3ea);
  background: #fff;
  transition: box-shadow 0.18s ease, transform 0.18s ease;
}

.stat-card:hover {
  box-shadow: 0 4px 14px rgba(23, 43, 77, 0.08);
  transform: translateY(-1px);
}

.stat-icon {
  width: 42px;
  height: 42px;
  border-radius: 10px;
  display: grid;
  place-items: center;
  font-size: 20px;
  flex: none;
}

.tile-blue .stat-icon {
  background: #e8f0f8;
  color: #1f4e79;
}

.tile-teal .stat-icon {
  background: #e4f3ef;
  color: #1c7c54;
}

.tile-amber .stat-icon {
  background: #fdf1e0;
  color: #a8620a;
}

.tile-violet .stat-icon {
  background: #eee9f7;
  color: #5b3fa8;
}

.stat-label {
  font-size: 12px;
  color: var(--c-ink-faint, #8b96a3);
}

.stat-value {
  font-size: 24px;
  font-weight: 700;
  line-height: 1.2;
  color: var(--c-ink, #16202b);
}

.stat-sub {
  font-size: 12px;
  color: var(--c-ink-faint, #8b96a3);
}

.block-card {
  border-radius: 12px;
}

/* 两列并排时卡片高度不一致会留下大片空白：让 el-card 撑满整列 */
:deep(.el-col > .block-card) {
  height: 100%;
}

:deep(.el-col) {
  display: flex;
  flex-direction: column;
}

:deep(.el-col > .el-card) {
  flex: 1;
}

.card-head {
  display: flex;
  align-items: center;
  gap: 6px;
  font-weight: 650;
}

.head-note {
  font-weight: 400;
  margin-left: 4px;
}

.head-spacer {
  flex: 1;
}

/* 简历池 */
.pool-metrics {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 12px;
}

.metric {
  text-align: center;
  padding: 8px 4px;
  border-radius: 10px;
  background: var(--c-surface-2, #f7f9fc);
}

.metric-value {
  font-size: 22px;
  font-weight: 700;
  line-height: 1.3;
}

.metric-value .unit {
  font-size: 12px;
  font-weight: 500;
  margin-left: 1px;
}

.metric-value.ok {
  color: #1c7c54;
}

.metric-value.mid {
  color: #a8620a;
}

.metric-value.bad {
  color: #b3261e;
}

.metric-label {
  font-size: 11.5px;
  color: var(--c-ink-faint, #8b96a3);
  margin-top: 2px;
}

.pool-list {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.pool-item {
  padding: 10px 12px;
  border-radius: 10px;
  border: 1px solid var(--c-line-soft, #e8edf2);
  cursor: pointer;
  transition: border-color 0.16s ease, background 0.16s ease;
}

.pool-item:hover {
  border-color: var(--c-brand, #1f4e79);
  background: var(--c-surface-2, #fafbfd);
}

.pool-title-row {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-bottom: 8px;
}

.pool-icon {
  color: var(--c-brand, #1f4e79);
}

.pool-title {
  font-weight: 600;
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.pool-bars {
  display: flex;
  gap: 16px;
}

.bar-line {
  flex: 1;
  display: flex;
  align-items: center;
  gap: 8px;
}

.bar-label {
  font-size: 12px;
  color: var(--c-ink-faint, #8b96a3);
  flex: none;
  width: 44px;
}

.pool-meta {
  margin-top: 6px;
}

/* 漏斗 */
.funnel {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.funnel-row {
  display: flex;
  align-items: center;
  gap: 10px;
}

.funnel-row.empty {
  opacity: 0.45;
}

.funnel-label {
  width: 52px;
  font-size: 12.5px;
  color: var(--c-ink-2, #3d4a58);
  flex: none;
}

.funnel-bar-wrap {
  flex: 1;
  height: 16px;
  background: var(--c-surface-2, #f2f5f8);
  border-radius: 8px;
  overflow: hidden;
}

.funnel-bar {
  height: 100%;
  border-radius: 8px;
  background: linear-gradient(90deg, #1f4e79, #4a86b8);
  transition: width 0.3s ease;
}

.funnel-count {
  width: 28px;
  text-align: right;
  font-weight: 650;
  font-size: 13px;
}

.conv-grid {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 8px;
}

.conv-item {
  text-align: center;
  padding: 8px 4px;
  border-radius: 10px;
  background: var(--c-surface-2, #f7f9fc);
}

.conv-value {
  font-size: 19px;
  font-weight: 700;
}

.conv-value .unit {
  font-size: 11px;
  margin-left: 1px;
}

.conv-value.ok {
  color: #1c7c54;
}

.conv-value.mid {
  color: #a8620a;
}

.conv-value.bad {
  color: #b3261e;
}

.conv-label {
  font-size: 11.5px;
  color: var(--c-ink-faint, #8b96a3);
}

/* 趋势图 */
.trend-chart {
  display: flex;
  align-items: flex-end;
  gap: 2px;
  height: 110px;
  padding: 6px 0;
  border-bottom: 1px solid var(--c-line-soft, #e8edf2);
}

.trend-col {
  flex: 1;
  display: flex;
  align-items: flex-end;
  height: 100%;
}

.trend-bar {
  width: 100%;
  min-height: 0;
  border-radius: 3px 3px 0 0;
  background: linear-gradient(180deg, #4a86b8, #1f4e79);
  transition: height 0.3s ease, opacity 0.16s ease;
}

.trend-col:hover .trend-bar {
  opacity: 0.75;
}

.trend-axis {
  display: flex;
  justify-content: space-between;
  margin-top: 6px;
}

/* 工作日志 */
.log-list {
  display: flex;
  flex-direction: column;
  gap: 2px;
  max-height: 420px;
  overflow-y: auto;
}

.log-item {
  display: flex;
  gap: 10px;
  padding: 8px 0;
  border-bottom: 1px dashed var(--c-line-soft, #eef2f6);
}

.log-item:last-child {
  border-bottom: none;
}

.log-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  margin-top: 6px;
  flex: none;
  background: var(--c-ink-faint, #8b96a3);
}

.log-dot.kind-create {
  background: #1c7c54;
}

.log-dot.kind-version {
  background: #1f4e79;
}

.log-dot.kind-rewrite,
.log-dot.kind-ai_edit {
  background: #a8620a;
}

.log-dot.kind-status {
  background: #4a86b8;
}

.log-dot.kind-note {
  background: #8b96a3;
}

.log-content {
  flex: 1;
  min-width: 0;
}

.log-line {
  display: flex;
  align-items: flex-start;
  gap: 6px;
}

.log-msg {
  flex: 1;
  min-width: 0;
  font-size: 13px;
  line-height: 1.5;
  word-break: break-word;
}

.log-meta {
  display: flex;
  gap: 12px;
  flex-wrap: wrap;
  margin-top: 2px;
}

.log-time {
  margin-left: auto;
}

/* 行动建议 */
.action-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
  max-height: 300px;
  overflow-y: auto;
  padding-right: 2px;
}

.action-item {
  padding: 10px 12px;
  border-radius: 10px;
  border: 1px solid var(--c-line-soft, #e8edf2);
  cursor: pointer;
  transition: border-color 0.16s ease, background 0.16s ease;
}

.action-item:hover {
  border-color: var(--c-brand, #1f4e79);
  background: var(--c-surface-2, #fafbfd);
}

.action-top {
  display: flex;
  align-items: center;
  gap: 6px;
}

.action-title {
  font-weight: 600;
  font-size: 13px;
  flex: 1;
  min-width: 0;
}

.action-arrow {
  color: var(--c-ink-faint, #8b96a3);
  font-size: 13px;
}

.action-why {
  margin-top: 4px;
  line-height: 1.5;
}

/* 工作构成 */
.kind-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.kind-row {
  display: flex;
  align-items: center;
  gap: 8px;
}

.kind-label {
  width: 52px;
  font-size: 12.5px;
  color: var(--c-ink-2, #3d4a58);
  flex: none;
}

.kind-bar-wrap {
  flex: 1;
  height: 10px;
  background: var(--c-surface-2, #f2f5f8);
  border-radius: 5px;
  overflow: hidden;
}

.kind-bar {
  height: 100%;
  border-radius: 5px;
  background: linear-gradient(90deg, #1f4e79, #6aa5d4);
}

.kind-count {
  width: 32px;
  text-align: right;
  font-size: 12.5px;
  font-weight: 600;
}

/* 迷你看板 */
.mini-board {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.mini-tag {
  font-size: 12px;
}

/* 快速入口 */
.quick-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
}

@media (max-width: 900px) {
  .pool-metrics {
    grid-template-columns: repeat(2, 1fr);
  }

  .pool-bars {
    flex-direction: column;
    gap: 6px;
  }
}
</style>
