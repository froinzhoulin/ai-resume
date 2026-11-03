<script setup>
// 总览页：Element Plus 组件化改版。
// 功能逻辑与旧版 1:1 对应（同样的 4 个接口、同样的字段与错误分支），只换皮。
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import {
  Briefcase,
  CopyDocument,
  DataAnalysis,
  Document,
  Files,
  Grid,
  InfoFilled,
  MagicStick,
  Plus,
  Refresh,
  Tickets,
  Upload,
} from '@element-plus/icons-vue'

import { api } from '../api'
import { toast } from '../stores/tasks'

const router = useRouter()

const stats = ref(null) // /api/stats -> {counts, board:{interview_rate,offer_count}, recent}
const recentResumes = ref([]) // 最近 6 份简历（对齐旧版 dashboard）
const board = ref(null) // /api/applications/board -> {columns, stats}
const fonts = ref(null) // /api/health -> fonts

const statsError = ref('')
const resumesError = ref('')
const boardError = ref('')
const loading = ref(true)

const counts = computed(() => (stats.value && stats.value.counts) || {})
// 优先用看板端点自己的 stats；看板失败时退回 /api/stats 里带的那份
const boardStats = computed(
  () => (board.value && board.value.stats) || (stats.value && stats.value.board) || {},
)
const isEmpty = computed(
  () =>
    !!stats.value && !counts.value.resumes && !counts.value.applications && !counts.value.jobs,
)

// 照旧模板：看板每列取前 6 条，按列顺序展平成「最近投递」表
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

// 统计卡：数值/去向与旧版 .grid.c4 里的四张卡完全一致
const statCards = computed(() => [
  { label: '简历', value: counts.value.resumes ?? 0, to: '/resumes', icon: Document },
  { label: '版本快照', value: counts.value.versions ?? 0, to: '/resumes', icon: Files },
  { label: '投递记录', value: counts.value.applications ?? 0, to: '/board', icon: Tickets },
  { label: '岗位库', value: counts.value.jobs ?? 0, to: '/jobs', icon: Briefcase },
])

// 快速入口：与旧版五个 router-link 目标一一对应
const quickEntries = [
  { label: '新建简历', to: '/resumes/new', icon: Plus, primary: true },
  { label: '导入 PDF 简历', to: '/import', icon: Upload },
  { label: '粘贴 JD 做匹配分析', to: '/analyze', icon: MagicStick },
  { label: '打开投递看板', to: '/board', icon: Grid },
  { label: '岗位库排序', to: '/jobs', icon: CopyDocument },
]

function fmtTime(s) {
  return String(s || '')
    .replace('T', ' ')
    .slice(0, 16)
}

// 旧 barClass：>=75 绿 / >=45 橙 / 否则红 → el-progress 的 status
function progressStatus(v) {
  const n = Number(v || 0)
  if (n >= 75) return 'success'
  if (n >= 45) return 'warning'
  return 'exception'
}

// 旧 colBadgeClass：offer 为 ok，count 为 0 为 ghost，其余默认 → el-tag 的 type/effect
function colTagType(col) {
  if (col.status === 'offer') return 'success'
  if (col.count === 0) return 'info'
  return 'primary'
}

function colTagEffect(col) {
  if (col.status === 'offer') return 'light'
  if (col.count === 0) return 'plain'
  return 'light'
}

// 投递状态标签：沿用旧版语义色思路（Offer 绿 / 面试橙 / 拒 红 / 其余 中性）
function statusTagType(label) {
  const s = String(label || '').toLowerCase()
  if (s.includes('offer') || s.includes('录') || s.includes('接受')) return 'success'
  if (s.includes('interview') || s.includes('面试')) return 'warning'
  if (s.includes('reject') || s.includes('拒') || s.includes('放弃') || s.includes('结束'))
    return 'danger'
  return 'info'
}

function scoreClass(v) {
  const n = Number(v || 0)
  if (n >= 75) return 'ok'
  if (n >= 45) return 'warn'
  return 'danger'
}

function timelineType(kind) {
  const k = String(kind || '').toLowerCase()
  if (k.includes('fail') || k.includes('error')) return 'danger'
  if (k.includes('done') || k.includes('ok')) return 'success'
  return 'primary'
}

function go(path) {
  router.push(path)
}

async function load() {
  loading.value = true
  const [s, r, b, f] = await Promise.all([
    api('/api/stats'),
    api('/api/resumes?limit=6'),
    api('/api/applications/board'),
    api('/api/health'),
  ])
  if (s.ok) {
    stats.value = s.data
    statsError.value = ''
  } else {
    statsError.value = s.error || '加载失败'
    toast('统计数据加载失败：' + statsError.value, 'err')
  }
  if (r.ok) {
    recentResumes.value = r.data || []
    resumesError.value = ''
  } else {
    recentResumes.value = []
    resumesError.value = r.error || '加载失败'
    toast('最近简历加载失败：' + resumesError.value, 'err')
  }
  if (b.ok) {
    board.value = b.data
    boardError.value = ''
  } else {
    board.value = null
    boardError.value = b.error || '加载失败'
    toast('投递概览加载失败：' + boardError.value, 'err')
  }
  if (f.ok) {
    fonts.value = (f.data && f.data.fonts) || null
  } else {
    fonts.value = null
    toast('渲染字体信息加载失败：' + (f.error || '加载失败'), 'err')
  }
  loading.value = false
}

onMounted(load)
</script>

<template>
  <div class="spa-page">
    <div class="spa-page-head">
      <div class="head-text">
        <div class="spa-page-title">
          <el-icon class="page-icon"><DataAnalysis /></el-icon>总览
        </div>
        <div class="small muted">简历、投递与岗位的整体情况</div>
      </div>
      <div class="head-actions">
        <el-button type="primary" @click="go('/resumes/new')">
          <el-icon><Plus /></el-icon>新建简历
        </el-button>
        <el-button @click="go('/analyze')">
          <el-icon><MagicStick /></el-icon>JD 匹配分析
        </el-button>
      </div>
    </div>

    <!-- 主数据（/api/stats）失败：整页错误态 -->
    <el-alert
      v-if="statsError"
      type="error"
      show-icon
      :closable="false"
      title="统计数据加载失败"
      class="page-alert"
    >
      <div class="alert-body">
        <span>{{ statsError }}</span>
        <el-button size="small" type="danger" plain :loading="loading" @click="load">
          <el-icon><Refresh /></el-icon>重试
        </el-button>
      </div>
    </el-alert>

    <el-card v-else-if="loading" class="block-card" shadow="never">
      <el-skeleton :rows="6" animated />
    </el-card>

    <template v-else>
      <!-- 快速入口 -->
      <el-card class="block-card" shadow="never">
        <template #header>
          <div class="card-head">
            <el-icon class="card-head-icon"><Grid /></el-icon>
            <span>快速入口</span>
          </div>
        </template>
        <div class="quick-row">
          <el-button
            v-for="entry in quickEntries"
            :key="entry.label"
            :type="entry.primary ? 'primary' : 'default'"
            @click="go(entry.to)"
          >
            <el-icon><component :is="entry.icon" /></el-icon>{{ entry.label }}
          </el-button>
        </div>
        <p v-if="fonts" class="hint mt-3 mb-0">
          <el-icon class="hint-icon"><InfoFilled /></el-icon>
          渲染字体：{{ fonts.regular }}
          <template v-if="fonts.has_cjk">（已注册本机中文字体，PDF 跨设备显示一致）</template>
          <template v-else>（CID 字体，建议安装微软雅黑或思源黑体）</template>
        </p>
      </el-card>

      <!-- 空库引导 -->
      <el-card v-if="isEmpty" class="block-card guide-card" shadow="never">
        <template #header>
          <div class="card-head">
            <el-icon class="card-head-icon"><InfoFilled /></el-icon>
            <span>开始使用</span>
          </div>
        </template>
        <p class="mb-0">
          库里还没有数据：先
          <router-link to="/resumes/new">新建一份简历</router-link>
          或
          <router-link to="/import">导入 PDF 简历</router-link>
          ，之后可以在 <router-link to="/analyze">JD 匹配分析</router-link> 里做诊断，
          投递后到 <router-link to="/board">看板</router-link> 跟踪进度。
        </p>
      </el-card>

      <!-- 统计卡 -->
      <el-row :gutter="12" class="stat-row">
        <el-col v-for="s in statCards" :key="s.label" :xs="12" :sm="12" :md="6">
          <router-link :to="s.to" class="stat-link">
            <el-card shadow="hover" class="stat-card">
              <div class="stat-inner">
                <span class="stat-icon">
                  <el-icon><component :is="s.icon" /></el-icon>
                </span>
                <el-statistic :value="s.value" :title="s.label" />
              </div>
            </el-card>
          </router-link>
        </el-col>
      </el-row>

      <el-row :gutter="12">
        <el-col :xs="24" :md="16">
          <!-- 最近简历 -->
          <el-card class="block-card" shadow="never">
            <template #header>
              <div class="card-head">
                <el-icon class="card-head-icon"><Document /></el-icon>
                <span>最近简历</span>
                <router-link class="small head-link" to="/resumes">全部 →</router-link>
              </div>
            </template>

            <el-alert
              v-if="resumesError"
              type="error"
              show-icon
              :closable="false"
              title="最近简历加载失败"
            >
              <div class="alert-body">
                <span>{{ resumesError }}</span>
                <el-button size="small" type="danger" plain :loading="loading" @click="load">
                  <el-icon><Refresh /></el-icon>重试
                </el-button>
              </div>
            </el-alert>

            <el-table
              v-else-if="recentResumes.length"
              :data="recentResumes"
              border
              stripe
              size="small"
            >
              <el-table-column label="名称" min-width="180">
                <template #default="{ row }">
                  <router-link class="row-title" :to="'/resumes/' + row.id">{{ row.title }}</router-link>
                  <div class="small muted">{{ row.owner_name || '-' }}</div>
                </template>
              </el-table-column>
              <el-table-column label="完整度" width="140">
                <template #default="{ row }">
                  <el-progress
                    :percentage="Number(row.stats?.completeness ?? 0)"
                    :status="progressStatus(row.stats?.completeness)"
                    :stroke-width="6"
                    :show-text="false"
                  />
                  <div class="small muted">{{ row.stats?.completeness ?? 0 }}%</div>
                </template>
              </el-table-column>
              <el-table-column label="要点" width="80" align="center">
                <template #default="{ row }">{{ row.stats?.bullet_count ?? 0 }}</template>
              </el-table-column>
              <el-table-column label="版本" min-width="150">
                <template #default="{ row }">
                  {{ row.version_count }}
                  <el-tag v-if="row.default_version" size="small" effect="plain" type="info">
                    {{ String(row.default_version.name || '').slice(0, 14) }}
                  </el-tag>
                </template>
              </el-table-column>
              <el-table-column label="更新时间" width="130">
                <template #default="{ row }">
                  <span class="small muted">{{ fmtTime(row.updated_at) }}</span>
                </template>
              </el-table-column>
            </el-table>

            <el-empty v-else description="还没有简历，先新建一份或导入 PDF。">
              <el-button type="primary" size="small" @click="go('/resumes/new')">
                <el-icon><Plus /></el-icon>新建一份
              </el-button>
              <el-button size="small" @click="go('/import')">
                <el-icon><Upload /></el-icon>导入 PDF
              </el-button>
            </el-empty>
          </el-card>

          <!-- 投递概览 -->
          <el-card class="block-card" shadow="never">
            <template #header>
              <div class="card-head">
                <el-icon class="card-head-icon"><Tickets /></el-icon>
                <span>投递概览</span>
                <router-link class="small head-link" to="/board">看板 →</router-link>
              </div>
            </template>

            <el-alert
              v-if="boardError"
              type="error"
              show-icon
              :closable="false"
              title="投递概览加载失败"
            >
              <div class="alert-body">
                <span>{{ boardError }}</span>
                <el-button size="small" type="danger" plain :loading="loading" @click="load">
                  <el-icon><Refresh /></el-icon>重试
                </el-button>
              </div>
            </el-alert>

            <template v-else>
              <div class="tag-row">
                <el-tag
                  v-for="col in boardColumns"
                  :key="col.status"
                  :type="colTagType(col)"
                  :effect="colTagEffect(col)"
                >
                  {{ col.label }} {{ col.count }}
                </el-tag>
              </div>

              <div class="metric-row">
                <div class="metric">
                  <span class="metric-label">进入面试比例</span>
                  <span class="metric-value">{{ boardStats.interview_rate ?? 0 }}%</span>
                </div>
                <div class="metric">
                  <span class="metric-label">已拿 Offer</span>
                  <span class="metric-value">{{ boardStats.offer_count ?? 0 }}</span>
                </div>
              </div>

              <el-table v-if="recentApps.length" :data="recentApps" border stripe size="small">
                <el-table-column label="公司" min-width="150">
                  <template #default="{ row }">
                    <router-link class="row-title" :to="'/applications/' + row.id">
                      {{ row.company }}
                    </router-link>
                  </template>
                </el-table-column>
                <el-table-column label="岗位" min-width="140">
                  <template #default="{ row }">{{ row.role }}</template>
                </el-table-column>
                <el-table-column label="状态" width="100">
                  <template #default="{ row }">
                    <el-tag size="small" :type="statusTagType(row.statusLabel)" effect="light">
                      {{ row.statusLabel }}
                    </el-tag>
                  </template>
                </el-table-column>
                <el-table-column label="匹配分" width="90" align="center">
                  <template #default="{ row }">
                    <strong v-if="row.match_score !== null && row.match_score !== undefined" :class="'score-' + scoreClass(row.match_score)">
                      {{ row.match_score }}
                    </strong>
                    <template v-else>-</template>
                  </template>
                </el-table-column>
                <el-table-column label="下一步" min-width="150">
                  <template #default="{ row }">
                    <span class="small muted">{{ row.next_action || '-' }}</span>
                  </template>
                </el-table-column>
              </el-table>

              <el-empty v-else description="还没有投递记录，去看板新建一条。" :image-size="80">
                <el-button size="small" @click="go('/board')">
                  <el-icon><Tickets /></el-icon>打开看板
                </el-button>
              </el-empty>
            </template>
          </el-card>
        </el-col>

        <el-col :xs="24" :md="8">
          <!-- 操作时间线 -->
          <el-card class="block-card" shadow="never">
            <template #header>
              <div class="card-head">
                <el-icon class="card-head-icon"><DataAnalysis /></el-icon>
                <span>操作时间线</span>
              </div>
            </template>
            <el-timeline v-if="stats.recent && stats.recent.length" class="timeline">
              <el-timeline-item
                v-for="e in stats.recent"
                :key="e.id"
                :timestamp="fmtTime(e.created_at)"
                placement="top"
                :type="timelineType(e.kind)"
                size="normal"
              >
                <div class="tl-message">{{ e.message }}</div>
                <div class="small muted">{{ e.kind }}</div>
              </el-timeline-item>
            </el-timeline>
            <el-empty v-else description="暂无操作记录。" :image-size="80" />
          </el-card>

          <!-- MVP 范围说明（照搬旧版文案） -->
          <el-card class="block-card" shadow="never">
            <template #header>
              <div class="card-head">
                <el-icon class="card-head-icon"><InfoFilled /></el-icon>
                <span>MVP 范围说明</span>
              </div>
            </template>
            <p class="small muted mb-0">
              已实现：模块 1（结构化录入 / 多模板 PDF / Word / 中英双语 / JD 裁剪 / PDF 反向解析）、
              模块 2（文本提取 / 关键词覆盖率 / 语义相似度 / 量化检测 / 空泛词诊断 / ATS 启发式 / 改写建议 / HR 追问）、
              模块 3（多版本、版本-投递关联、状态看板、时间线、FTS5 全文检索）、
              模块 4 仅匹配打分与去重归一化（适配器可插拔，平台抓取与自动投递按需求文档列入待做）、
              模块 5（SQLite、任务队列 + WebSocket、LLM 接入、备份）。
            </p>
          </el-card>
        </el-col>
      </el-row>
    </template>
  </div>
</template>

<style scoped>
/* 页头：标题带图标，右侧按钮成组 */
.head-text {
  min-width: 0;
}

.head-actions {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}

.spa-page-title {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.page-icon {
  color: var(--el-color-primary, #1f4e79);
  font-size: 18px;
}

/* 卡片通用间距与标题行 */
.block-card {
  margin-bottom: 12px;
}

.card-head {
  display: flex;
  align-items: center;
  gap: 8px;
}

.card-head-icon {
  color: var(--el-color-primary, #1f4e79);
  font-size: 15px;
}

.head-link {
  margin-left: auto;
  font-weight: 400;
}

/* 错误条：文案与重试按钮同排 */
.alert-body {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}

.page-alert {
  margin-bottom: 12px;
}

/* 快速入口 */
.quick-row {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.hint-icon {
  color: var(--el-text-color-secondary, #5b6875);
  vertical-align: -2px;
  margin-right: 2px;
}

/* 空库引导卡：轻微品牌底色，跟普通卡片区分 */
.guide-card {
  background: var(--c-brand-soft, #e8f0f8);
  border-color: var(--c-brand-line, #cfe0f2);
}

/* 统计卡 */
.stat-row {
  margin-bottom: 12px;
}

.stat-link {
  display: block;
  text-decoration: none;
  color: inherit;
}

.stat-link:hover {
  text-decoration: none;
}

.stat-inner {
  display: flex;
  align-items: center;
  gap: 12px;
}

.stat-icon {
  flex: none;
  width: 38px;
  height: 38px;
  border-radius: 10px;
  display: grid;
  place-items: center;
  font-size: 19px;
  color: var(--el-color-primary, #1f4e79);
  background: var(--el-color-primary-light-9, #e8f0f8);
}

/* 投递概览的指标条 */
.tag-row {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.metric-row {
  display: flex;
  gap: 10px;
  margin: 10px 0 12px;
}

.metric {
  flex: 0 1 auto;
  min-width: 150px;
  padding: 8px 14px;
  border-radius: 10px;
  background: var(--el-fill-color-light, #fafbfd);
  border: 1px solid var(--el-border-color-lighter, #eef2f6);
}

.metric-label {
  display: block;
  font-size: 12px;
  color: var(--el-text-color-secondary, #5b6875);
}

.metric-value {
  font-size: 20px;
  font-weight: 700;
  line-height: 1.3;
  font-variant-numeric: tabular-nums;
}

/* 表格里的标题链接 */
.row-title {
  color: var(--el-color-primary, #1f4e79);
  text-decoration: none;
}

.row-title:hover {
  text-decoration: underline;
}

/* 匹配分沿用项目语义色 */
.score-ok {
  color: var(--c-ok, #1c7c54);
}

.score-warn {
  color: var(--c-warn, #a8620a);
}

.score-danger {
  color: var(--c-danger, #b3261e);
}

/* 时间线 */
.timeline {
  padding-left: 2px;
}

.timeline :deep(.el-timeline-item__timestamp) {
  font-variant-numeric: tabular-nums;
}

.tl-message {
  line-height: 1.6;
}
</style>
