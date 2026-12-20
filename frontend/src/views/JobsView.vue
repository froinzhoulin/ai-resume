<script setup>
// /jobs：岗位库（4.2 去重归一化 / 4.3 匹配排序 / 4.4 适配器）。
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessageBox } from 'element-plus/es/components/message-box/index'
import {
  Briefcase,
  CollectionTag,
  Delete,
  MagicStick,
  Plus,
  Position,
  Refresh,
  Search,
  Setting,
  TopRight,
  Upload,
} from '@element-plus/icons-vue'

import { api } from '../api'
import PageHeader from '../components/PageHeader.vue'
import { pollTask, taskState, toast } from '../stores/tasks'
import JobClipperDialog from './jobs/JobClipperDialog.vue'
import JobImportDialog from './jobs/JobImportDialog.vue'

const route = useRoute()
const router = useRouter()

// ---- 岗位列表 + 关键词筛选 ----
const jobs = ref([])
const keyword = ref(String(route.query.q || ''))
const listLoading = ref(false)

async function loadJobs() {
  listLoading.value = true
  const res = await api('/api/jobs?limit=200&q=' + encodeURIComponent(keyword.value.trim()))
  listLoading.value = false
  if (!res.ok) {
    toast(res.error || '岗位列表加载失败', 'err')
    return
  }
  jobs.value = Array.isArray(res.data) ? res.data : []
}

// ---- 手动新增 ----
const blankForm = () => ({ company: '', title: '', city: '', salary: '', url: '', raw_text: '', adapter: 'manual' })
const form = reactive(blankForm())
const saving = ref(false)

async function addJob() {
  if (!form.company.trim() && !form.title.trim()) {
    toast('公司与岗位至少填一个', 'err')
    return
  }
  saving.value = true
  const res = await api('/api/jobs', { method: 'POST', body: { ...form } })
  saving.value = false
  if (!res.ok) {
    toast(res.error || '保存岗位失败', 'err')
    return
  }
  toast(res.data && res.data.deduped ? '已存在同一岗位，已更新其 JD 内容' : '岗位已保存', 'ok')
  Object.assign(form, blankForm())
  clearMatchCache()
  loadJobs()
}

// ---- 弹窗状态 ----
const importOpen = ref(false)
const clipperOpen = ref(false)

function onJobsImported() {
  clearMatchCache()
  loadJobs()
}

// ---- 按简历排序 ----
const resumes = ref([])
const sortResumeId = ref('')
const sortCity = ref('')
const sortKeyword = ref('')
const rankItems = ref([])
const rankDone = ref(false)
const ranking = ref(false)
const rankMeta = ref(null)
const rankTaskId = ref('')
const rankTask = computed(() => (rankTaskId.value && taskState.tasks[rankTaskId.value]) || null)

async function loadResumes() {
  const res = await api('/api/resumes?limit=100')
  if (!res.ok) {
    toast(res.error || '简历列表加载失败', 'err')
    return
  }
  resumes.value = Array.isArray(res.data) ? res.data : []
}

async function doRank() {
  ranking.value = true
  rankMeta.value = null
  const body = { limit: 30, city: sortCity.value.trim(), keyword: sortKeyword.value.trim() }
  if (sortResumeId.value) body.resume_id = Number(sortResumeId.value)
  const res = await api('/api/jobs/rank/async', { method: 'POST', body })
  if (!res.ok) {
    ranking.value = false
    toast(res.error || '岗位排序失败', 'err')
    return
  }
  rankTaskId.value = res.data.task_id
  const task = await pollTask(rankTaskId.value, { timeout: 300000 })
  ranking.value = false
  if (!task || task.status !== 'done') {
    toast((task && task.error) || '岗位排序超时或失败', 'err')
    return
  }
  if (task.result && task.result.ok === false) {
    toast(task.result.error || '岗位排序失败', 'err')
    return
  }
  const data = (task.result && task.result.data) || task.result || {}
  rankItems.value = data.items || []
  rankMeta.value = data
  rankDone.value = true
}

function toBoard(rowOrId) {
  if (rowOrId && typeof rowOrId === 'object') {
    const query = {
      jd_id: String(rowOrId.job_id || rowOrId.id || ''),
      company: rowOrId.company || '',
      role: rowOrId.title || '',
    }
    if (sortResumeId.value) query.resume_id = String(sortResumeId.value)
    if (rowOrId.score !== undefined && rowOrId.score !== null) query.score = String(rowOrId.score)
    router.push({ path: '/board', query })
    return
  }
  router.push({ path: '/board', query: { jd_id: String(rowOrId) } })
}

// ---- 单条匹配打分（行内展开） ----
const openMatchId = ref(0)
const matchResults = reactive({})
const matchingId = ref(0)
const expandKeys = ref([])

function clearMatchCache() {
  for (const k of Object.keys(matchResults)) delete matchResults[k]
  openMatchId.value = 0
  expandKeys.value = []
}

watch(sortResumeId, () => clearMatchCache())

async function toggleMatch(job) {
  if (openMatchId.value === job.id) {
    openMatchId.value = 0
    expandKeys.value = []
    return
  }
  openMatchId.value = job.id
  expandKeys.value = [job.id]
  await loadMatch(job)
}

async function loadMatch(job) {
  if (matchResults[job.id] || matchingId.value === job.id) return
  matchingId.value = job.id
  const body = { job_id: job.id }
  if (sortResumeId.value) body.resume_id = Number(sortResumeId.value)
  const res = await api('/api/match', { method: 'POST', body })
  matchingId.value = 0
  if (!res.ok) {
    openMatchId.value = 0
    expandKeys.value = []
    toast(res.error || '匹配打分失败', 'err')
    return
  }
  matchResults[job.id] = res.data
}

function onExpandChange(row, expandedRows) {
  const isExpanded = Array.isArray(expandedRows)
    ? expandedRows.some((r) => r.id === row.id)
    : !!expandedRows
  if (isExpanded) {
    openMatchId.value = row.id
    expandKeys.value = [row.id]
    loadMatch(row)
  } else {
    if (openMatchId.value === row.id) openMatchId.value = 0
    expandKeys.value = []
  }
}

const BREAKDOWN_LABELS = [
  ['keyword_coverage', '关键词覆盖率'],
  ['skill_coverage', '技能覆盖'],
  ['semantic_similarity', '语义相似度'],
  ['quantification', '量化程度'],
]

function breakdownValue(row, key) {
  const b = (matchResults[row.id] && matchResults[row.id].breakdown) || {}
  const n = Number(b[key] || 0)
  return Math.min(100, Math.max(0, n))
}

// ---- 删除 ----
async function removeJob(job) {
  try {
    await ElMessageBox.confirm(`删除岗位「${job.company || job.title || job.id}」？`, '删除岗位', {
      type: 'warning',
      confirmButtonText: '删除',
      cancelButtonText: '取消',
    })
  } catch {
    return
  }
  const res = await api('/api/jobs/' + job.id, { method: 'DELETE' })
  if (!res.ok) {
    toast(res.error || '删除失败', 'err')
    return
  }
  toast('岗位已删除', 'ok')
  if (openMatchId.value === job.id) {
    openMatchId.value = 0
    expandKeys.value = []
  }
  loadJobs()
}

// ---- 适配器 ----
const adapterInfo = ref(null)

async function loadAdapters() {
  try {
    const res = await api('/api/jobs/adapters')
    adapterInfo.value = res?.data || res
  } catch {
    adapterInfo.value = null
  }
}

const adapterRows = computed(() => {
  const rows = []
  const info = adapterInfo.value
  if (info && Array.isArray(info.adapters)) {
    for (const a of info.adapters) {
      rows.push({
        label: a.label,
        status: '已实现',
        type: 'success',
        desc: '把该来源的岗位归一化为统一结构',
      })
    }
  }
  if (info && Array.isArray(info.pending)) {
    for (const p of info.pending) {
      rows.push({
        label: p.label,
        status: '待做',
        type: 'info',
        desc: p.reason + '；接入点已预留（实现 JobAdapter.fetch 即可）',
      })
    }
  }
  rows.push({
    label: '全自动无人值守投递',
    status: '不做',
    type: 'danger',
    desc: '封号与合规风险高，MVP 明确放弃，改为手动投递 + 系统记录',
  })
  return rows
})

function fmtTime(s) {
  return String(s || '').replace('T', ' ').slice(0, 16)
}

function scoreClass(v) {
  const n = Number(v || 0)
  if (n >= 75) return 'ok'
  if (n >= 50) return 'warn'
  return 'danger'
}

function scoreTagType(v) {
  const n = Number(v || 0)
  if (n >= 75) return 'success'
  if (n >= 50) return 'warning'
  return 'danger'
}

function progressStatus(v) {
  const n = Number(v || 0)
  if (n >= 75) return 'success'
  if (n >= 50) return 'warning'
  return 'exception'
}

onMounted(async () => {
  await loadJobs()
  loadResumes()
  loadAdapters()
  const focusId = Number(route.query.job_id || 0)
  if (focusId) {
    const hit = jobs.value.find((j) => Number(j.id) === focusId)
    if (hit) toggleMatch(hit)
  }
})
</script>

<template>
  <div class="spa-page">
    <PageHeader
      title="岗位库"
      subtitle="录入、批量导入或用浏览器扩展/小书签收藏 JD，自动去重并按简历匹配度排序"
      :icon="Briefcase"
      :badge="`${jobs.length} 个岗位`"
    >
      <template #actions>
        <el-button :icon="Refresh" @click="loadJobs">刷新</el-button>
        <el-button :icon="CollectionTag" @click="clipperOpen = true">浏览器求职助手</el-button>
        <el-button type="primary" :icon="Upload" @click="importOpen = true">批量导入 JSON</el-button>
      </template>
    </PageHeader>

    <el-row :gutter="16">
      <!-- 添加岗位 -->
      <el-col :xs="24" :md="15">
        <el-card class="block-card" shadow="never">
          <template #header>
            <div class="card-head">
              <el-icon class="card-head-icon"><Plus /></el-icon>
              <span>添加岗位</span>
              <el-tag size="small" type="info" effect="plain" class="head-note">自动去重归一化</el-tag>
            </div>
          </template>

          <el-form :model="form" label-position="top" @submit.prevent="addJob">
            <el-row :gutter="16">
              <el-col :xs="24" :sm="12" :md="8">
                <el-form-item label="公司 *">
                  <el-input v-model="form.company" placeholder="如：某某科技" />
                </el-form-item>
              </el-col>
              <el-col :xs="24" :sm="12" :md="8">
                <el-form-item label="岗位名称 *">
                  <el-input v-model="form.title" placeholder="如：后端工程师" />
                </el-form-item>
              </el-col>
              <el-col :xs="24" :sm="12" :md="8">
                <el-form-item label="城市">
                  <el-input v-model="form.city" placeholder="如：杭州" />
                </el-form-item>
              </el-col>
              <el-col :xs="24" :sm="12" :md="8">
                <el-form-item label="薪资">
                  <el-input v-model="form.salary" placeholder="如：30-50K" />
                </el-form-item>
              </el-col>
              <el-col :xs="24" :sm="12" :md="8">
                <el-form-item label="链接">
                  <el-input v-model="form.url" placeholder="https://…" />
                </el-form-item>
              </el-col>
              <el-col :xs="24" :sm="12" :md="8">
                <el-form-item label="来源适配器">
                  <el-select v-model="form.adapter" class="full">
                    <el-option value="manual" label="手动粘贴 JD" />
                    <el-option value="json" label="JSON 导入" />
                  </el-select>
                </el-form-item>
              </el-col>
              <el-col :span="24">
                <el-form-item label="JD 全文">
                  <el-input
                    v-model="form.raw_text"
                    type="textarea"
                    :rows="6"
                    placeholder="粘贴岗位职责 + 任职要求"
                  />
                </el-form-item>
              </el-col>
            </el-row>

            <div class="form-actions">
              <el-button :icon="Upload" @click="importOpen = true">批量导入 JSON</el-button>
              <el-button type="primary" :icon="Plus" :loading="saving" @click="addJob">
                {{ saving ? '保存中…' : '保存岗位' }}
              </el-button>
            </div>
          </el-form>
        </el-card>
      </el-col>

      <!-- 站点适配器架构 -->
      <el-col :xs="24" :md="9">
        <el-card class="block-card" shadow="never">
          <template #header>
            <div class="card-head">
              <el-icon class="card-head-icon"><Setting /></el-icon>
              <span>站点适配器架构</span>
            </div>
          </template>
          <el-table :data="adapterRows" size="small" border>
            <el-table-column label="适配器" min-width="170">
              <template #default="{ row }">
                <div>{{ row.label }}</div>
                <div class="small muted">{{ row.desc }}</div>
              </template>
            </el-table-column>
            <el-table-column label="状态" width="86" align="center">
              <template #default="{ row }">
                <el-tag size="small" effect="light" :type="row.type">{{ row.status }}</el-tag>
              </template>
            </el-table-column>
          </el-table>
        </el-card>
      </el-col>
    </el-row>

    <!-- 按简历排序 -->
    <el-card class="block-card" shadow="never">
      <template #header>
        <div class="card-head">
          <el-icon class="card-head-icon"><MagicStick /></el-icon>
          <span>按简历排序岗位</span>
          <el-tag size="small" type="info" effect="plain" class="head-note">批量智能打分</el-tag>
        </div>
      </template>

      <el-form :inline="true" label-position="left" class="rank-form" @submit.prevent="doRank">
        <el-form-item label="简历">
          <el-select v-model="sortResumeId" placeholder="使用默认最新版本简历" class="rank-select">
            <el-option value="" label="使用默认最新版本简历" />
            <el-option v-for="r in resumes" :key="r.id" :value="String(r.id)" :label="r.title" />
          </el-select>
        </el-form-item>
        <el-form-item label="城市">
          <el-input v-model="sortCity" placeholder="限定城市" class="rank-city" />
        </el-form-item>
        <el-form-item label="关键词">
          <el-input v-model="sortKeyword" placeholder="关键词过滤" class="rank-keyword" />
        </el-form-item>
        <el-form-item>
          <el-button type="primary" :icon="MagicStick" :loading="ranking" @click="doRank">
            {{ ranking ? '打分中…' : '开始排序' }}
          </el-button>
        </el-form-item>
      </el-form>

      <el-progress
        v-if="ranking && rankTask"
        :percentage="Math.round(rankTask.progress || 0)"
        :stroke-width="8"
        class="mb-3"
      />
      <div v-if="ranking && rankTask" class="small muted mb-3">{{ rankTask.message || '排队中…' }}</div>

      <el-alert
        v-if="rankMeta?.truncated"
        type="warning"
        :closable="false"
        :title="`本次按筛选条件分析了最新的 ${rankMeta.candidate_count} 个岗位。缩小筛选范围可定位更早的岗位。`"
      />

      <el-alert
        v-if="rankMeta"
        class="mb-3"
        :type="rankMeta.semantic_mode === 'embedding' ? 'success' : 'info'"
        :title="rankMeta.semantic_mode === 'embedding'
          ? `本次语义计算：Embedding（${rankMeta.remote_calls || 0} 次远端调用，${rankMeta.duration_ms || 0} ms）`
          : `本次语义计算：本地 TF-IDF（${rankMeta.duration_ms || 0} ms）`"
        :description="rankMeta.fallback_reason ? `已自动回退：${rankMeta.fallback_reason}` : ''"
        show-icon
        :closable="false"
      />

      <div v-if="!rankDone" class="hint">
        选择简历后点击「开始排序」，将按匹配分从高到低排列岗位库。
      </div>
      <el-empty
        v-else-if="!rankItems.length"
        description="没有可排序的岗位（岗位库为空或过滤过严）。"
        :image-size="72"
      />
      <el-table v-else :data="rankItems" border stripe size="small" row-key="job_id">
        <el-table-column label="#" width="52" align="center">
          <template #default="{ $index }">{{ $index + 1 }}</template>
        </el-table-column>
        <el-table-column label="公司 / 岗位" min-width="170">
          <template #default="{ row }">
            <div class="cell-strong">{{ row.company }}</div>
            <div class="small muted">{{ row.title }} · {{ row.city }}</div>
          </template>
        </el-table-column>
        <el-table-column label="匹配分" width="140">
          <template #default="{ row }">
            <el-tag size="small" effect="light" :type="scoreTagType(row.score)">{{ row.score }}</el-tag>
            <div class="small muted">{{ row.verdict }}</div>
          </template>
        </el-table-column>
        <el-table-column label="缺失关键词" min-width="170">
          <template #default="{ row }">
            <el-tag
              v-for="k in row.missing_top || []"
              :key="k"
              size="small"
              effect="plain"
              type="danger"
              class="tag-item"
            >
              {{ k }}
            </el-tag>
            <span v-if="!(row.missing_top || []).length" class="small muted">-</span>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="128" align="right">
          <template #default="{ row }">
            <el-button size="small" type="primary" plain :icon="Position" @click="toBoard(row)">
              记录投递
            </el-button>
          </template>
        </el-table-column>
      </el-table>
    </el-card>

    <!-- 岗位库 -->
    <el-card class="block-card" shadow="never">
      <template #header>
        <div class="card-head">
          <el-icon class="card-head-icon"><Briefcase /></el-icon>
          <span>岗位库</span>
          <el-tag size="small" effect="plain" type="info">{{ jobs.length }}</el-tag>
        </div>
      </template>

      <div class="filter-row">
        <el-input
          v-model="keyword"
          class="filter-input"
          clearable
          :prefix-icon="Search"
          placeholder="搜索公司 / 岗位 / 城市 / JD 内容（回车筛选）"
          @keydown.enter="loadJobs"
          @clear="loadJobs"
        />
        <el-button type="primary" :icon="Search" :loading="listLoading" @click="loadJobs">
          {{ listLoading ? '加载中…' : '筛选' }}
        </el-button>
      </div>

      <el-empty v-if="!jobs.length" description="岗位库为空，先在上方添加一个 JD。" :image-size="72" />
      <el-table
        v-else
        :data="jobs"
        row-key="id"
        border
        stripe
        size="small"
        v-loading="listLoading"
        :expand-row-keys="expandKeys"
        @expand-change="onExpandChange"
      >
        <el-table-column type="expand" width="40">
          <template #default="{ row }">
            <div class="match-panel">
              <div v-if="matchingId === row.id" class="small muted">打分中…</div>
              <template v-else-if="matchResults[row.id]">
                <div class="match-head">
                  <div class="match-score" :class="scoreClass(matchResults[row.id].score)">
                    <span class="num">{{ matchResults[row.id].score }}</span>
                  </div>
                  <div class="match-head-text">
                    <div class="match-verdict">{{ matchResults[row.id].verdict }}</div>
                    <div class="small muted">四维明细</div>
                  </div>
                </div>
                <el-row :gutter="16" class="match-grid">
                  <el-col
                    v-for="[key, label] in BREAKDOWN_LABELS"
                    :key="key"
                    :xs="12"
                    :sm="6"
                  >
                    <div class="dim-label">{{ label }}</div>
                    <el-progress
                      :percentage="breakdownValue(row, key)"
                      :status="progressStatus(breakdownValue(row, key))"
                      :stroke-width="6"
                      :show-text="false"
                    />
                    <div class="small muted num">{{ breakdownValue(row, key) }}%</div>
                  </el-col>
                </el-row>
                <el-alert
                  v-if="matchResults[row.id].semantic_details"
                  class="mt-2"
                  :type="matchResults[row.id].semantic_details.fallback ? 'warning' : 'info'"
                  :title="matchResults[row.id].semantic_details.semantic_mode === 'embedding'
                    ? `语义：Embedding · ${matchResults[row.id].semantic_details.embedding_model}`
                    : '语义：本地 TF-IDF'"
                  :description="matchResults[row.id].semantic_details.fallback_reason || ''"
                  :closable="false"
                  show-icon
                />
                <ul
                  v-if="matchResults[row.id].advice && matchResults[row.id].advice.length"
                  class="match-advice small"
                >
                  <li v-for="(a, i) in matchResults[row.id].advice" :key="i">{{ a }}</li>
                </ul>
              </template>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="公司 / 岗位" min-width="190">
          <template #default="{ row }">
            <div class="cell-strong">{{ row.company }}</div>
            <div class="small muted">{{ row.title }}</div>
            <el-link
              v-if="row.url"
              :href="row.url"
              target="_blank"
              rel="noopener noreferrer"
              type="primary"
              :icon="TopRight"
              class="small"
            >
              原链接
            </el-link>
          </template>
        </el-table-column>
        <el-table-column label="城市" width="100">
          <template #default="{ row }">{{ row.city }}</template>
        </el-table-column>
        <el-table-column label="薪资" width="110">
          <template #default="{ row }">
            <span class="small">{{ row.salary }}</span>
          </template>
        </el-table-column>
        <el-table-column label="关键词" min-width="170">
          <template #default="{ row }">
            <el-tag
              v-for="k in (row.keywords || []).slice(0, 6)"
              :key="k.term"
              size="small"
              effect="plain"
              type="info"
              class="tag-item"
            >
              {{ k.term }}
            </el-tag>
            <span v-if="!(row.keywords || []).length" class="small muted">-</span>
          </template>
        </el-table-column>
        <el-table-column label="更新时间" width="140">
          <template #default="{ row }">
            <span class="small muted">{{ fmtTime(row.updated_at) }}</span>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="196" align="right" fixed="right">
          <template #default="{ row }">
            <el-button size="small" :icon="MagicStick" @click="toggleMatch(row)">
              {{ openMatchId === row.id ? '收起' : '匹配打分' }}
            </el-button>
            <el-button size="small" type="danger" plain :icon="Delete" @click="removeJob(row)">
              删除
            </el-button>
          </template>
        </el-table-column>
      </el-table>
    </el-card>

    <JobImportDialog v-model="importOpen" @imported="onJobsImported" />
    <JobClipperDialog v-model="clipperOpen" />
  </div>
</template>

<style scoped>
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

.head-note {
  margin-left: auto;
  font-weight: 400;
}

.full {
  width: 100%;
}

.form-actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
}

.rank-form {
  margin-bottom: 4px;
}

.rank-select {
  width: 230px;
}

.rank-city {
  width: 120px;
}

.rank-keyword {
  width: 150px;
}

.filter-row {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 12px;
}

.filter-input {
  flex: 1;
  min-width: 200px;
}

.cell-strong {
  font-weight: 600;
  color: var(--el-text-color-primary, #16202b);
}

.tag-item {
  margin: 2px 4px 2px 0;
}

.match-panel {
  padding: 6px 12px 10px 4px;
}

.match-head {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-bottom: 10px;
}

.match-score {
  min-width: 56px;
  height: 40px;
  padding: 0 10px;
  border-radius: 10px;
  display: grid;
  place-items: center;
  font-size: 19px;
  font-weight: 700;
  font-variant-numeric: tabular-nums;
}

.match-score.ok {
  background: var(--c-ok-soft, #e6f4ee);
  color: var(--c-ok, #1c7c54);
}

.match-score.warn {
  background: var(--c-warn-soft, #fdf3e2);
  color: var(--c-warn, #a8620a);
}

.match-score.danger {
  background: var(--c-danger-soft, #fbeaea);
  color: var(--c-danger, #b3261e);
}

.match-verdict {
  font-weight: 600;
  color: var(--el-text-color-primary, #16202b);
}

.match-grid {
  row-gap: 6px;
}

.dim-label {
  font-size: 12px;
  color: var(--el-text-color-secondary, #5b6875);
  margin-bottom: 4px;
}

.match-advice {
  margin: 10px 0 0 16px;
  color: var(--el-text-color-regular, #3d4a58);
}
</style>
