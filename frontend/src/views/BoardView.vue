<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api } from '../api'
import { toast } from '../stores/tasks'
import BoardAppForm from './parts/BoardAppForm.vue'

/* 列顺序与中文标签：硬编码自后端 app/lexicon.py 的 STATUS_ORDER / STATUS_LABELS
 *（后端没有暴露这两个常量的端点；后端若调整需同步这里）。 */
const STATUS_ORDER = ['todo', 'applied', 'read', 'interview', 'offer', 'rejected']
const STATUS_LABELS = {
  todo: '待投',
  applied: '已投',
  read: '已读',
  interview: '面试',
  offer: 'Offer',
  rejected: '已拒',
}

const route = useRoute()
const router = useRouter()

const loading = ref(false)
const records = ref([]) // 全量记录（含状态字段），列在 computed 里划分
const resumes = ref([])
const q = ref('')
const resumeFilter = ref('')
const formTarget = ref(null) // null=关闭；{}=新建；{id,…}=编辑
const drag = reactive({ id: 0, overStatus: '' })
let suppressClick = false // 拖拽起手到 dragend 之间屏蔽卡片 click，防止拖拽结束误跳详情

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
  // 旧版从诊断页跳转过来时预填新建表单（window.__QUERY__ 的 SPA 等价物）
  const qq = route.query
  if (qq.company || qq.role) {
    formTarget.value = {
      company: String(qq.company || ''),
      role: String(qq.role || ''),
      resume_id: qq.resume_id ? String(qq.resume_id) : '',
      jd_id: qq.jd_id ? String(qq.jd_id) : '',
      note: qq.score ? '来自诊断页，匹配分 ' + qq.score : '',
    }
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

function openDetail(item) {
  if (suppressClick) return
  router.push('/applications/' + item.id)
}

function openForm(item) {
  formTarget.value = item ? { ...item } : {}
}

/* ---- HTML5 原生拖拽：dragstart / dragover / drop，行为对齐旧 board.js ---- */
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
  suppressClick = false
}

function onDragOver(ev, status) {
  if (!drag.id) return
  ev.preventDefault()
  if (ev.dataTransfer) ev.dataTransfer.dropEffect = 'move'
  drag.overStatus = status
}

async function onDrop(ev, status) {
  ev.preventDefault()
  const id = drag.id || Number(ev.dataTransfer && ev.dataTransfer.getData('text/plain'))
  drag.overStatus = ''
  drag.id = 0
  suppressClick = false
  const item = records.value.find((r) => r.id === id)
  if (!item || item.status === status) return
  const prev = item.status
  item.status = status // 乐观更新，失败回滚
  const res = await api('/api/applications/' + item.id, { method: 'PUT', body: { status } })
  if (!res.ok) {
    item.status = prev
    toast(res.error || '状态更新失败', 'err')
    return
  }
  toast('状态已更新', 'ok')
}

async function onSaved() {
  formTarget.value = null
  await load()
}
</script>

<template>
  <div class="spa-page">
    <div class="spa-page-head">
      <div class="spa-page-title">投递看板</div>
      <button class="btn primary" @click="openForm(null)">+ 新建投递记录</button>
    </div>

    <div class="card">
      <div class="row">
        <input v-model="q" type="text" class="grow" placeholder="搜索公司 / 岗位 / 备注">
        <select v-model="resumeFilter" class="w-auto">
          <option value="">全部简历</option>
          <option v-for="r in resumes" :key="r.id" :value="String(r.id)">{{ r.title }}</option>
        </select>
        <button class="btn" :disabled="loading" @click="load">刷新</button>
        <span class="small muted nowrap">进入面试比例 {{ stats.interviewRate }}% · Offer {{ stats.offerCount }}</span>
      </div>
    </div>

    <BoardAppForm v-if="formTarget" :app="formTarget" @close="formTarget = null" @saved="onSaved" />

    <div class="board">
      <div
        v-for="col in columns"
        :key="col.status"
        class="col"
        :class="{ over: drag.overStatus === col.status }"
        @dragover="onDragOver($event, col.status)"
        @drop="onDrop($event, col.status)"
      >
        <h3>{{ col.label }} <span class="badge ghost">{{ col.records.length }}</span></h3>
        <div class="cards">
          <div
            v-for="item in col.records"
            :key="item.id"
            class="card-item"
            draggable="true"
            @dragstart="onDragStart($event, item)"
            @dragend="onDragEnd"
            @click="openDetail(item)"
          >
            <div class="co">{{ item.company || '(未填公司)' }}</div>
            <div class="ro">{{ item.role || '(未填岗位)' }}</div>
            <div class="row mt-1">
              <span
                v-if="item.match_score !== null && item.match_score !== undefined"
                class="badge"
                :class="scoreClass(item.match_score)"
              >{{ item.match_score }} 分</span>
              <span v-if="item.version" class="badge ghost">{{ String(item.version.name || '').slice(0, 12) }}</span>
            </div>
            <div v-if="item.city" class="small muted mt-1">{{ item.city }}</div>
            <div v-if="item.next_action" class="small muted mt-1">→ {{ item.next_action }}</div>
            <div class="row mt-3">
              <router-link class="small" :to="'/applications/' + item.id" @click.stop>详情</router-link>
              <a class="small muted" href="#" @click.prevent.stop="openForm(item)">编辑</a>
            </div>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
/* app.css 已提供 .board/.col/.card-item 的全部观感，这里只补两处交互反馈 */
.col {
  transition: background 0.12s ease;
}
.card-item:hover {
  border-color: var(--c-brand-line);
}
</style>
