<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import {
  ArrowDown,
  Calendar,
  Edit,
  Location,
  OfficeBuilding,
  Plus,
  Position,
  Refresh,
  Right,
  Search,
  Suitcase,
  View,
} from '@element-plus/icons-vue'

import { api } from '../api'
import PageHeader from '../components/PageHeader.vue'
import { STATUS_LABELS, STATUS_ORDER, STATUS_TAG } from '../constants'
import { toast } from '../stores/tasks'
import BoardAppForm from './parts/BoardAppForm.vue'

const route = useRoute()
const router = useRouter()

const loading = ref(false)
const records = ref([]) // 全量记录（含状态字段），列在 computed 里划分
const resumes = ref([])
const q = ref('')
const resumeFilter = ref('')
const formTarget = ref(null) // null=关闭；{}=新建；{id,…}=编辑
const drag = reactive({ id: 0, overStatus: '', overItemId: 0 })
let suppressClick = false // 拖拽起手到 dragend 之间屏蔽卡片 click，防止拖拽结束误跳详情

function sortRecordsInPlace() {
  records.value.sort((a, b) => (a.sort_order || 0) - (b.sort_order || 0) || (b.id || 0) - (a.id || 0))
}

function followupBadge(item) {
  if (!item || item.status === 'rejected' || !item.next_action_at) return null
  const raw = String(item.next_action_at).trim().slice(0, 10)
  const dt = new Date(raw + 'T00:00:00')
  if (Number.isNaN(dt.getTime())) return { label: raw, type: 'info' }
  const now = new Date()
  const today = new Date(now.getFullYear(), now.getMonth(), now.getDate())
  const diffDays = Math.round((dt.getTime() - today.getTime()) / 86400000)
  const shortDate = raw.slice(5)
  if (diffDays < 0) return { label: `已逾期 ${shortDate}`, type: 'danger' }
  if (diffDays === 0) return { label: `今日跟进`, type: 'warning' }
  if (diffDays <= 2) return { label: `${diffDays}天后 ${shortDate}`, type: 'warning' }
  return { label: shortDate, type: 'info' }
}

async function load() {
  loading.value = true
  const res = await api('/api/applications/board')
  loading.value = false
  if (!res.ok) {
    toast(res.error || '看板加载失败', 'err')
    return
  }
  const flat = []
  for (const col of res.data.columns || []) for (const r of col.records || []) flat.push(r)
  // 列内排序与旧版 list_applications 的 ORDER BY sort_order ASC, id DESC 保持一致
  flat.sort((a, b) => (a.sort_order || 0) - (b.sort_order || 0) || (b.id || 0) - (a.id || 0))
  records.value = flat
}

async function loadResumes() {
  const res = await api('/api/resumes?limit=100')
  if (!res.ok) {
    toast(res.error || '简历列表加载失败', 'err')
    return
  }
  resumes.value = res.data || []
}

onMounted(() => {
  load()
  loadResumes()
  const qq = route.query
  const jdId = qq.jd_id || qq.jd
  if (qq.company || qq.role || jdId) {
    formTarget.value = {
      company: String(qq.company || ''),
      role: String(qq.role || ''),
      resume_id: qq.resume_id ? String(qq.resume_id) : '',
      jd_id: jdId ? String(jdId) : '',
      note: qq.score ? '匹配分 ' + qq.score : '',
    }
    router.replace({ path: '/board', query: {} })
  }
})

/* 搜索/简历筛选：前端即时过滤，检索字段与旧后端 list_applications 一致（company/role/note）。
 * 旧版这两个控件实际未参与筛选（q 只用于预填表单），SPA 版补齐为真筛选。 */
const filtered = computed(() => {
  const kw = q.value.trim().toLowerCase()
  const rid = resumeFilter.value
  return records.value.filter((it) => {
    if (rid && String(it.resume_id || '') !== rid) return false
    if (!kw) return true
    return [it.company, it.role, it.note].some((s) => String(s || '').toLowerCase().includes(kw))
  })
})

const columns = computed(() => {
  const cols = STATUS_ORDER.map((s) => ({ status: s, label: STATUS_LABELS[s], records: [] }))
  const byStatus = new Map(cols.map((c) => [c.status, c]))
  for (const it of filtered.value) {
    let col = byStatus.get(it.status)
    if (!col) {
      // 后端 repository.board() 对未知状态 setdefault 追加列，这里保持同款行为
      col = { status: it.status, label: it.status, records: [] }
      byStatus.set(it.status, col)
      cols.push(col)
    }
    col.records.push(it)
  }
  return cols
})

/* 统计口径与后端 repository.board() 一致：(面试+Offer)/总数，保留 1 位小数；拖拽后即时刷新 */
const stats = computed(() => {
  const total = records.value.length
  const interview = records.value.filter((r) => r.status === 'interview' || r.status === 'offer').length
  return {
    interviewRate: total ? Math.round((interview / total) * 1000) / 10 : 0,
    offerCount: records.value.filter((r) => r.status === 'offer').length,
  }
})

function scoreClass(score) {
  return score >= 75 ? 'ok' : score >= 50 ? 'warn' : 'danger'
}

/* 匹配分标签：>=75 成功色 / >=50 警告色 / 其余危险色，与旧版 .badge.ok/.warn/.danger 同口径 */
function scoreTagType(score) {
  const c = scoreClass(score)
  return c === 'ok' ? 'success' : c === 'warn' ? 'warning' : 'danger'
}

function hasScore(item) {
  return item.match_score !== null && item.match_score !== undefined
}

function statusTagType(status) {
  return STATUS_TAG[status] || 'info'
}

/* 「已读」用 plain 效果与「已投」的实心标签区分 */
function statusTagEffect(status) {
  return status === 'read' ? 'plain' : 'light'
}

function openDetail(item) {
  if (suppressClick) return
  router.push('/applications/' + item.id)
}

function openForm(item) {
  formTarget.value = item ? { ...item } : {}
}

/* ---- HTML5 原生拖拽：dragstart / dragover / drop，行为对齐旧 board.js ----
 * 事件直接挂在 el-card 上：Element Plus 的 el-card 是单根节点组件，
 * 非声明的属性与监听器（draggable / dragstart / dragend / click）会落到根 div 上，
 * 因此原生拖拽行为与旧版 div.card-item 完全一致。 */
function onDragStart(ev, item) {
  suppressClick = true
  drag.id = item.id
  if (ev.dataTransfer) {
    ev.dataTransfer.effectAllowed = 'move'
    ev.dataTransfer.setData('text/plain', String(item.id))
  }
}

function onDragEnd() {
  drag.id = 0
  drag.overStatus = ''
  drag.overItemId = 0
  suppressClick = false
}

function onDragOver(ev, status) {
  if (!drag.id) return
  ev.preventDefault()
  if (ev.dataTransfer) ev.dataTransfer.dropEffect = 'move'
  drag.overStatus = status
}

function onCardDragOver(ev, status, targetItem) {
  if (!drag.id) return
  ev.preventDefault()
  ev.stopPropagation()
  if (ev.dataTransfer) ev.dataTransfer.dropEffect = 'move'
  drag.overStatus = status
  drag.overItemId = targetItem && targetItem.id !== drag.id ? targetItem.id : 0
}

function onDragLeave(ev, status) {
  if (drag.overStatus !== status) return
  const related = ev.relatedTarget
  if (related && ev.currentTarget && ev.currentTarget.contains(related)) return
  drag.overStatus = ''
  drag.overItemId = 0
}

async function moveStatus(item, status, extraBody = {}) {
  if (!item) return
  const statusChanged = item.status !== status
  if (!statusChanged && extraBody.sort_order === undefined) return
  const prevStatus = item.status
  const prevSort = item.sort_order
  item.status = status
  if (extraBody.sort_order !== undefined) item.sort_order = extraBody.sort_order
  sortRecordsInPlace()

  const body = { ...extraBody }
  if (statusChanged) body.status = status
  const res = await api('/api/applications/' + item.id, { method: 'PUT', body })
  if (!res.ok) {
    item.status = prevStatus
    item.sort_order = prevSort
    sortRecordsInPlace()
    toast(res.error || '更新失败', 'err')
    return
  }
  if (res.data && typeof res.data === 'object') Object.assign(item, res.data)
  sortRecordsInPlace()
  if (statusChanged) {
    toast('已移动至「' + (STATUS_LABELS[status] || status) + '」', 'ok')
  }
}

function computeInsertSortOrder(colRecords, draggedId, targetId) {
  const peers = colRecords.filter((r) => r.id !== draggedId)
  if (!peers.length) return 0
  const idx = targetId ? peers.findIndex((r) => r.id === targetId) : -1
  if (idx <= 0) {
    return Number(peers[0].sort_order || 0) - 10
  }
  const prevOrder = Number(peers[idx - 1].sort_order || 0)
  const nextOrder = Number(peers[idx].sort_order || 0)
  if (prevOrder < nextOrder) return (prevOrder + nextOrder) / 2
  return prevOrder + 0.5
}

async function onDropOnCard(ev, col, targetItem) {
  ev.preventDefault()
  ev.stopPropagation()
  const id = drag.id || Number(ev.dataTransfer && ev.dataTransfer.getData('text/plain'))
  drag.overStatus = ''
  drag.overItemId = 0
  drag.id = 0
  suppressClick = false
  const item = records.value.find((r) => r.id === id)
  if (!item || (targetItem && item.id === targetItem.id && item.status === col.status)) return
  const nextOrder = computeInsertSortOrder(col.records || [], item.id, targetItem ? targetItem.id : 0)
  await moveStatus(item, col.status, { sort_order: nextOrder })
}

async function onDrop(ev, status) {
  ev.preventDefault()
  const id = drag.id || Number(ev.dataTransfer && ev.dataTransfer.getData('text/plain'))
  const targetId = drag.overItemId
  drag.overStatus = ''
  drag.overItemId = 0
  drag.id = 0
  suppressClick = false
  const item = records.value.find((r) => r.id === id)
  if (!item) return
  if (item.status === status && !targetId) return
  const col = columns.value.find((c) => c.status === status)
  const peers = ((col && col.records) || []).filter((r) => r.id !== item.id)
  const nextOrder = targetId
    ? computeInsertSortOrder((col && col.records) || [], item.id, targetId)
    : peers.length
      ? Number(peers[peers.length - 1].sort_order || 0) + 10
      : 0
  await moveStatus(item, status, { sort_order: nextOrder })
}

async function onSaved() {
  formTarget.value = null
  await load()
}
</script>

<template>
  <div class="spa-page board-page">
    <PageHeader
      title="投递看板"
      subtitle="按阶段追踪求职进度，支持拖拽或点击卡片菜单快速流转状态"
      :icon="Suitcase"
    >
      <template #actions>
        <el-button :icon="Refresh" :loading="loading" @click="load">刷新</el-button>
        <el-button type="primary" :icon="Plus" @click="openForm(null)">新建投递记录</el-button>
      </template>
    </PageHeader>

    <el-card shadow="never" class="board-toolbar">
      <div class="row toolbar-row">
        <el-input
          v-model="q"
          class="grow"
          placeholder="搜索公司 / 岗位 / 备注"
          :prefix-icon="Search"
          clearable
        />
        <el-select v-model="resumeFilter" class="resume-filter" placeholder="全部简历">
          <el-option label="全部简历" value="" />
          <el-option v-for="r in resumes" :key="r.id" :label="r.title" :value="String(r.id)" />
        </el-select>
        <div class="board-stats">
          <el-statistic title="进面比例" :value="stats.interviewRate" suffix="%" class="b-stat" />
          <el-statistic title="Offer" :value="stats.offerCount" class="b-stat is-ok" />
        </div>
      </div>
    </el-card>

    <BoardAppForm v-if="formTarget" :app="formTarget" @close="formTarget = null" @saved="onSaved" />

    <el-card v-if="loading && !records.length" shadow="never" class="board-empty">
      <el-skeleton :rows="5" animated />
    </el-card>

    <!-- 空态：库里一条记录都没有 -->
    <el-card v-else-if="!records.length" shadow="never" class="board-empty">
      <el-empty description="还没有投递记录">
        <el-button type="primary" :icon="Plus" @click="openForm(null)">新建第一条投递</el-button>
      </el-empty>
    </el-card>

    <!-- 空态：筛选后没有命中 -->
    <el-card v-else-if="!filtered.length" shadow="never" class="board-empty">
      <el-empty description="没有匹配的记录，换个关键词或简历筛选试试" />
    </el-card>

    <div v-else class="board">
      <el-card
        v-for="col in columns"
        :key="col.status"
        shadow="never"
        class="board-col"
        :class="['col-' + col.status, { 'is-over': drag.overStatus === col.status }]"
        @dragover="onDragOver($event, col.status)"
        @dragleave="onDragLeave($event, col.status)"
        @drop="onDrop($event, col.status)"
      >
        <template #header>
          <div class="col-head">
            <el-badge :value="col.records.length" :show-zero="true" type="info">
              <el-tag
                :type="statusTagType(col.status)"
                :effect="statusTagEffect(col.status)"
                size="large"
                disable-transitions
              >
                {{ col.label }}
              </el-tag>
            </el-badge>
          </div>
        </template>

        <div class="col-body">
          <el-card
            v-for="item in col.records"
            :key="item.id"
            shadow="never"
            class="board-item"
            :class="{ 'is-dragging': drag.id === item.id, 'is-drop-target': drag.overItemId === item.id }"
            draggable="true"
            @dragstart="onDragStart($event, item)"
            @dragover="onCardDragOver($event, col.status, item)"
            @drop="onDropOnCard($event, col, item)"
            @dragend="onDragEnd"
            @click="openDetail(item)"
          >
            <div class="item-company">
              <el-icon><OfficeBuilding /></el-icon>
              <span class="ellipsis">{{ item.company || '(未填公司)' }}</span>
            </div>
            <div class="item-role">
              <el-icon><Position /></el-icon>
              <span class="ellipsis">{{ item.role || '(未填岗位)' }}</span>
            </div>
            <div v-if="hasScore(item) || item.version || followupBadge(item)" class="item-tags">
              <el-tag v-if="hasScore(item)" :type="scoreTagType(item.match_score)" size="small" effect="light">
                {{ item.match_score }} 分
              </el-tag>
              <el-tag v-if="item.version" size="small" type="info" effect="plain">
                {{ String(item.version.name || '').slice(0, 12) }}
              </el-tag>
              <el-tag
                v-if="followupBadge(item)"
                size="small"
                :type="followupBadge(item).type"
                effect="light"
              >
                <el-icon><Calendar /></el-icon>
                {{ followupBadge(item).label }}
              </el-tag>
            </div>
            <div v-if="item.city" class="item-meta">
              <el-icon><Location /></el-icon>
              <span>{{ item.city }}</span>
            </div>
            <div v-if="item.next_action" class="item-next">
              <el-icon><Right /></el-icon>
              <span class="ellipsis">{{ item.next_action }}</span>
            </div>
            <div class="item-actions" @click.stop>
              <el-button link type="primary" size="small" :icon="View" @click="openDetail(item)">
                详情
              </el-button>
              <el-button link size="small" :icon="Edit" @click="openForm(item)">编辑</el-button>
              <el-dropdown trigger="click" @command="(st) => moveStatus(item, st)">
                <el-button link size="small">
                  移至<el-icon class="el-icon--right"><ArrowDown /></el-icon>
                </el-button>
                <template #dropdown>
                  <el-dropdown-menu>
                    <el-dropdown-item
                      v-for="st in STATUS_ORDER"
                      :key="st"
                      :command="st"
                      :disabled="item.status === st"
                    >
                      {{ STATUS_LABELS[st] }}
                    </el-dropdown-item>
                  </el-dropdown-menu>
                </template>
              </el-dropdown>
            </div>
          </el-card>

          <div v-if="!col.records.length" class="col-hint">拖动卡片到这里</div>
        </div>
      </el-card>
    </div>
  </div>
</template>

<style scoped>
/* 看板视觉：列 = 流水线阶段（列头浅色底 + 阶段色标签），卡片保持安静（白底 + 细阴影），
 * 拖拽悬停时整列高亮。配色沿用 app.css 令牌，不新增全局变量。 */
.board-page {
  max-width: 1480px;
}

/* ---- 顶部工具条 ---- */
.board-toolbar {
  margin-bottom: var(--sp-4);
}

.board-toolbar :deep(.el-card__body) {
  padding: 12px 16px;
}

.toolbar-row {
  align-items: center;
}

.resume-filter {
  width: 190px;
}

.board-stats {
  display: flex;
  gap: 20px;
  margin-left: auto;
  padding-left: 16px;
  border-left: 1px solid var(--c-line-soft);
}

.b-stat :deep(.el-statistic__head) {
  font-size: 11.5px;
  margin-bottom: 2px;
}

.b-stat :deep(.el-statistic__content) {
  font-size: 18px;
  line-height: 1.1;
}

.b-stat :deep(.el-statistic__suffix) {
  font-size: 12px;
  font-weight: 500;
}

.b-stat.is-ok :deep(.el-statistic__content) {
  color: var(--c-ok);
}

@media (max-width: 760px) {
  .board-stats {
    margin-left: 0;
    padding-left: 0;
    border-left: none;
  }
}

/* ---- 列 ---- */
.board {
  display: flex;
  gap: 10px;
  overflow-x: auto;
  padding-bottom: var(--sp-3);
  align-items: flex-start;
}

.board-col.el-card {
  flex: 0 0 232px;
  min-width: 0;
  background: var(--c-surface-3);
  border: 1px solid var(--c-line-soft);
  border-radius: var(--radius-lg);
  box-shadow: none;
  transition: background 0.12s ease, border-color 0.12s ease;
}

@media (min-width: 1200px) {
  .board {
    display: grid;
    grid-template-columns: repeat(6, minmax(0, 1fr));
    overflow-x: visible;
  }
  .board-col.el-card {
    flex: initial;
  }
}

/* 阶段色：列头底色 + 强调色（值与 element-theme.css 的 EP 语义色一致） */
.col-todo {
  --col-accent: #5b6875;
  --col-soft: #eef1f4;
}
.col-applied {
  --col-accent: #1f4e79;
  --col-soft: #e8f0f8;
}
.col-read {
  --col-accent: #4d7799;
  --col-soft: #edf3f8;
}
.col-interview {
  --col-accent: #a8620a;
  --col-soft: #fdf3e2;
}
.col-offer {
  --col-accent: #1c7c54;
  --col-soft: #e6f4ee;
}
.col-rejected {
  --col-accent: #b3261e;
  --col-soft: #fbeaea;
}

.board-col :deep(.el-card__header) {
  padding: 9px 12px;
  background: var(--col-soft);
  border-bottom: 1px solid var(--c-line-soft);
  border-radius: var(--radius-lg) var(--radius-lg) 0 0;
}

.board-col :deep(.el-card__body) {
  padding: 10px;
}

.col-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

/* 数量气泡压在标签右上角，给标签留出右侧内边距，别压住「待投」两个字 */
.col-head :deep(.el-tag) {
  padding-right: 18px;
}

.col-body {
  display: flex;
  flex-direction: column;
  gap: 8px;
  min-height: 56px;
}

.col-hint {
  border: 1px dashed var(--c-line);
  border-radius: var(--radius-sm);
  padding: 12px 8px;
  text-align: center;
  font-size: var(--fs-xxs);
  color: var(--c-ink-faint);
}

/* 拖拽悬停高亮：整列变色 + 虚线框（对齐旧版 .col.over） */
.board-col.is-over.el-card {
  background: var(--c-brand-soft);
  border-color: var(--c-brand-line);
  outline: 2px dashed var(--c-brand-line);
  outline-offset: -2px;
}

/* ---- 卡片项 ---- */
.board-item.el-card {
  background: var(--c-surface);
  border: 1px solid var(--c-line);
  border-radius: var(--radius-sm);
  box-shadow: var(--shadow-sm);
  cursor: grab;
  transition: box-shadow 0.16s ease, border-color 0.16s ease, transform 0.16s ease;
}

.board-item.el-card:hover {
  border-color: var(--c-brand-line);
  box-shadow: var(--shadow);
  transform: translateY(-1px);
}

.board-item.el-card:active {
  cursor: grabbing;
}

.board-item.is-dragging {
  opacity: 0.5;
}

.board-item.is-drop-target.el-card {
  border-top: 2px solid var(--c-brand);
}

.board-item :deep(.el-card__body) {
  padding: 10px 11px;
}

.item-company,
.item-role {
  display: flex;
  align-items: center;
  gap: 5px;
  min-width: 0;
}

.item-company {
  font-size: var(--fs-sm);
  font-weight: 640;
  color: var(--c-ink);
}

.item-role {
  font-size: var(--fs-xs);
  color: var(--c-ink-soft);
  margin-top: 2px;
}

.item-company :deep(.el-icon),
.item-role :deep(.el-icon) {
  flex: 0 0 auto;
  color: var(--c-ink-faint);
  font-size: 13px;
}

.ellipsis {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.item-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 7px;
}

.item-tags :deep(.el-tag + .el-tag) {
  margin-left: 0;
}

.item-meta {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  margin-top: 6px;
  font-size: var(--fs-xxs);
  color: var(--c-ink-faint);
}

.item-next {
  display: flex;
  align-items: center;
  gap: 4px;
  margin-top: 3px;
  font-size: var(--fs-xxs);
  color: var(--c-brand);
}

.item-next :deep(.el-icon) {
  font-size: 11px;
}

.item-actions {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 2px;
  margin-top: 6px;
  padding-top: 6px;
  border-top: 1px solid var(--c-line-soft);
}

.item-actions :deep(.el-button) {
  padding: 0 3px;
  height: 22px;
  font-size: 12px;
}

.item-actions :deep(.el-button + .el-button) {
  margin-left: 0;
}

/* ---- 空态 ---- */
.board-empty {
  border-style: dashed;
}

.board-empty :deep(.el-empty) {
  padding: 26px 0;
}
</style>
