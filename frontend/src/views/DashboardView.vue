<script setup>
// 现代组件化工作台总览：统一 KPI 指标、快捷工作流、简历池健康度、转化漏斗、活跃趋势与日志。
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import {
  Briefcase,
  ChatDotRound,
  Clock,
  DataAnalysis,
  Document,
  DocumentCopy,
  Grid,
  Lightning,
  MagicStick,
  Microphone,
  Plus,
  Refresh,
  Tickets,
  Upload,
} from '@element-plus/icons-vue'

import { api } from '../api'
import MetricCard from '../components/MetricCard.vue'
import PageHeader from '../components/PageHeader.vue'
import { toast } from '../stores/tasks'
import ActivityTrendCard from './dashboard/ActivityTrendCard.vue'
import ApplicationFunnelCard from './dashboard/ApplicationFunnelCard.vue'
import FollowupRemindersCard from './dashboard/FollowupRemindersCard.vue'
import ResumePoolCard from './dashboard/ResumePoolCard.vue'
import WorkLogCard from './dashboard/WorkLogCard.vue'

const router = useRouter()

const fonts = ref(null)
const overviewData = ref(null)

const loadError = ref('')
const loading = ref(true)
const overviewLoading = ref(true)
const trendDays = ref(30)

const counts = computed(() => (overviewData.value && overviewData.value.counts) || {})
const pool = computed(() => (overviewData.value && overviewData.value.pool) || {})
const funnel = computed(() => (overviewData.value && overviewData.value.funnel) || {})
const followups = computed(() => (overviewData.value && overviewData.value.followups) || [])
const trend = computed(() => (overviewData.value && overviewData.value.trend) || {})
const workLog = computed(() => (overviewData.value && overviewData.value.log) || [])
const kindSummary = computed(() =>
  ((overviewData.value && overviewData.value.kind_summary) || []).filter((k) => k.kind !== 'delete'),
)
const actions = computed(() => (overviewData.value && overviewData.value.actions) || [])

const interviewRate = computed(() => {
  if (funnel.value && funnel.value.conversion) return funnel.value.conversion.interview_rate || 0
  return 0
})

const isEmpty = computed(
  () =>
    !overviewLoading.value &&
    !!overviewData.value &&
    !counts.value.resumes &&
    !counts.value.applications &&
    !counts.value.jobs,
)

const QUICK_ACTIONS = [
  { label: '导入简历', to: '/import', icon: Upload, primary: true },
  { label: '简历模板', to: '/templates', icon: DocumentCopy },
  { label: '要点诊断', to: '/analyze', icon: DataAnalysis },
  { label: 'AI 简历分析', to: '/ai-analyze', icon: MagicStick },
  { label: 'AI 模拟面试', to: '/interview', icon: Microphone },
  { label: 'AI 智能体对话', to: '/agent', icon: ChatDotRound },
  { label: '投递看板', to: '/board', icon: Tickets },
  { label: '岗位库', to: '/jobs', icon: Briefcase },
]

async function loadOverview(days = trendDays.value) {
  overviewLoading.value = true
  loadError.value = ''
  const res = await api(`/api/overview?days=${days}&log_limit=20`)
  overviewLoading.value = false
  loading.value = false
  if (!res.ok) {
    loadError.value = res.error || '总览分析加载失败'
    toast(loadError.value, 'err')
    return
  }
  overviewData.value = res.data
}

async function changeDays(d) {
  trendDays.value = d
  await loadOverview(d)
}

async function loadHealth() {
  const h = await api('/api/health')
  if (h.ok && h.data) fonts.value = h.data.fonts
}

async function refreshAll() {
  loading.value = true
  await Promise.all([loadOverview(trendDays.value), loadHealth()])
}

function goto(path) {
  if (!path) return
  router.push(path)
}

onMounted(refreshAll)
</script>

<template>
  <div class="spa-page dashboard">
    <PageHeader
      title="工作台总览"
      subtitle="一览简历健康度、投递转化漏斗与近期求职进展"
      :icon="Grid"
    >
      <template #actions>
        <el-button type="primary" :icon="Plus" @click="goto('/resumes/new')">新建简历</el-button>
        <el-button :icon="Refresh" :loading="loading || overviewLoading" @click="refreshAll">刷新</el-button>
      </template>
    </PageHeader>

    <el-alert v-if="loadError" :title="loadError" type="error" show-icon :closable="false" class="mb-3" />

    <el-alert
      v-if="isEmpty"
      type="info"
      show-icon
      :closable="false"
      class="mb-3"
      title="还没有数据：可以先新建或导入一份简历，再到岗位库添加目标职位进行匹配分析"
    />

    <!-- KPI 指标卡 -->
    <section class="kpi-grid">
      <MetricCard
        label="简历数"
        :value="counts.resumes || 0"
        :sub="`${counts.versions || 0} 个历史版本快照`"
        :icon="Document"
        tone="brand"
        hero
        clickable
        @click="goto('/resumes')"
      />
      <MetricCard
        label="投递记录"
        :value="counts.applications || 0"
        :sub="`已投进面率 ${interviewRate}%`"
        :icon="Tickets"
        tone="ok"
        clickable
        @click="goto('/board')"
      />
      <MetricCard
        label="岗位库"
        :value="counts.jobs || 0"
        sub="已收录目标职位"
        :icon="Briefcase"
        tone="warn"
        clickable
        @click="goto('/jobs')"
      />
      <MetricCard
        label="求职动态"
        :value="counts.timeline || 0"
        sub="累计操作记录"
        :icon="Clock"
        tone="violet"
      />
    </section>

    <!-- 常用快捷操作栏（Element Plus Card + Space + Button） -->
    <el-card shadow="never" class="quick-card mt-3">
      <div class="quick-bar">
        <span class="quick-title">
          <el-icon><Lightning /></el-icon>
          快捷入口
        </span>
        <el-space :size="8" wrap>
          <el-button
            v-for="item in QUICK_ACTIONS"
            :key="item.to"
            :type="item.primary ? 'primary' : 'default'"
            :plain="item.primary"
            :icon="item.icon"
            @click="goto(item.to)"
          >
            {{ item.label }}
          </el-button>
        </el-space>
      </div>
    </el-card>

    <!-- 待办跟进与面试提醒 -->
    <div v-if="followups.length" class="mt-3">
      <FollowupRemindersCard :items="followups" @open="(id) => goto('/applications/' + id)" />
    </div>

    <!-- 核心分析：简历池 + 投递漏斗 -->
    <el-row :gutter="16" class="stack-row mt-4">
      <el-col :xs="24" :lg="14">
        <ResumePoolCard
          :pool="pool"
          :loading="overviewLoading"
          @open-resume="(id) => goto('/resumes/' + id)"
          @view-all="goto('/resumes')"
        />
      </el-col>
      <el-col :xs="24" :lg="10">
        <ApplicationFunnelCard
          :funnel="funnel"
          :loading="overviewLoading"
          @view-board="goto('/board')"
        />
      </el-col>
    </el-row>

    <!-- 活动趋势 -->
    <div class="mt-4">
      <ActivityTrendCard
        :trend="trend"
        :days="trendDays"
        :loading="overviewLoading"
        @change-days="changeDays"
      />
    </div>

    <!-- 工作日志 + 下一步建议 + 工作构成 -->
    <div class="mt-4">
      <WorkLogCard
        :work-log="workLog"
        :actions="actions"
        :kind-summary="kindSummary"
        :loading="overviewLoading"
        @navigate="goto"
      />
    </div>

    <div v-if="fonts && !fonts.has_cjk" class="mt-3">
      <el-alert
        type="warning"
        show-icon
        :closable="false"
        title="未检测到系统中文字体，导出 PDF 时中文可能无法正常显示，可在「系统设置 → 运行环境」查看详情。"
      />
    </div>
  </div>
</template>

<style scoped>
/* 不对称 Bento KPI：主卡 1.45fr + 三张等宽卡 */
.kpi-grid {
  display: grid;
  grid-template-columns: 1.45fr 1fr 1fr 1fr;
  gap: 12px;
}

.quick-card :deep(.el-card__body) {
  padding: 11px 14px;
}

.quick-bar {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
}

.quick-title {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 11px;
  font-weight: 600;
  letter-spacing: 0.05em;
  text-transform: uppercase;
  color: var(--fg-muted);
  padding-right: 4px;
}

.quick-title .el-icon {
  color: var(--accent-fg);
  font-size: 14px;
}

@media (max-width: 1040px) {
  .kpi-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

@media (max-width: 580px) {
  .kpi-grid {
    grid-template-columns: 1fr;
  }
}
</style>
