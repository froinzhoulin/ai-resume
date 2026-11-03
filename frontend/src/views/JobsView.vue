<script setup>
// /jobs：岗位库（4.2 去重归一化 / 4.3 匹配排序 / 4.4 适配器）。
// jobs.html 的 Vue 3 迁移：单条匹配从 alert 改为行内展开面板，其余功能照搬。
import { onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'

import { api } from '../api'
import { toast } from '../stores/tasks'

const router = useRouter()

// ---- 岗位列表 + 关键词筛选 ----
const jobs = ref([])
const keyword = ref('')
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
  loadJobs()
}

// ---- 批量导入 JSON ----
const importOpen = ref(false)
const importJson = ref('')
const importResult = ref(null)
const importing = ref(false)

async function doImport() {
  let items = null
  try {
    items = JSON.parse(importJson.value)
  } catch (e) {
    toast('JSON 解析失败：' + (e && e.message ? e.message : e), 'err')
    return
  }
  if (!Array.isArray(items)) {
    toast('请提供 JSON 数组', 'err')
    return
  }
  importing.value = true
  const res = await api('/api/jobs/import', { method: 'POST', body: { items, adapter: 'json' } })
  importing.value = false
  if (!res.ok) {
    toast(res.error || '批量导入失败', 'err')
    return
  }
  importResult.value = res.data
  toast(`导入完成：新增 ${res.data.created} 条，去重更新 ${res.data.updated} 条`, 'ok')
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
  const body = { limit: 30, city: sortCity.value.trim(), keyword: sortKeyword.value.trim() }
  if (sortResumeId.value) body.resume_id = Number(sortResumeId.value)
  const res = await api('/api/jobs/rank', { method: 'POST', body })
  ranking.value = false
  if (!res.ok) {
    toast(res.error || '岗位排序失败', 'err')
    return
  }
  rankItems.value = res.data.items || []
  rankDone.value = true
}

function toBoard(jobId) {
  router.push({ path: '/board', query: { jd: String(jobId) } })
}

// ---- 单条匹配打分（行内展开） ----
const openMatchId = ref(0)
const matchResults = reactive({})
const matchingId = ref(0)

async function toggleMatch(job) {
  if (openMatchId.value === job.id) {
    openMatchId.value = 0
    return
  }
  openMatchId.value = job.id
  if (matchResults[job.id]) return
  matchingId.value = job.id
  const body = { job_id: job.id }
  if (sortResumeId.value) body.resume_id = Number(sortResumeId.value)
  const res = await api('/api/match', { method: 'POST', body })
  matchingId.value = 0
  if (!res.ok) {
    openMatchId.value = 0
    toast(res.error || '匹配打分失败', 'err')
    return
  }
  matchResults[job.id] = res.data
}

const BREAKDOWN_LABELS = [
  ['keyword_coverage', '关键词覆盖率'],
  ['skill_coverage', '技能覆盖'],
  ['semantic_similarity', '语义相似度'],
  ['quantification', '量化程度'],
]

// ---- 删除 ----
async function removeJob(job) {
  if (!confirm(`删除岗位「${job.company || job.title || job.id}」？`)) return
  const res = await api('/api/jobs/' + job.id, { method: 'DELETE' })
  if (!res.ok) {
    toast(res.error || '删除失败', 'err')
    return
  }
  toast('岗位已删除', 'ok')
  if (openMatchId.value === job.id) openMatchId.value = 0
  loadJobs()
}

// ---- 适配器 ----
const adapterInfo = ref(null)

async function loadAdapters() {
  const res = await api('/api/jobs/adapters')
  if (!res.ok) {
    toast(res.error || '适配器信息加载失败', 'err')
    return
  }
  adapterInfo.value = res.data
}

function fmtTime(s) {
  return String(s || '').replace('T', ' ').slice(0, 16)
}

onMounted(() => {
  loadJobs()
  loadResumes()
  loadAdapters()
})
</script>

<template>
  <div class="spa-page">
    <div class="spa-page-head">
      <div>
        <div class="spa-page-title">岗位库</div>
        <div class="small muted">手动粘贴或批量导入 JD，自动去重归一化 + 匹配打分排序；平台抓取与自动投递按需求文档列入待做</div>
      </div>
    </div>

    <!-- 添加岗位 -->
    <div class="spa-card">
      <h2>添加岗位（4.2 去重归一化）</h2>
      <div class="grid c3">
        <div><label>公司 *</label><input v-model="form.company" type="text" /></div>
        <div><label>岗位名称 *</label><input v-model="form.title" type="text" /></div>
        <div><label>城市</label><input v-model="form.city" type="text" /></div>
        <div><label>薪资</label><input v-model="form.salary" type="text" /></div>
        <div><label>链接</label><input v-model="form.url" type="text" /></div>
        <div>
          <label>来源适配器</label>
          <select v-model="form.adapter">
            <option value="manual">手动粘贴 JD</option>
            <option value="json">JSON 导入</option>
          </select>
        </div>
      </div>
      <div class="mt-1"><label>JD 全文</label><textarea v-model="form.raw_text" rows="6" placeholder="粘贴岗位职责 + 任职要求"></textarea></div>
      <div class="row end mt-1">
        <button class="btn" type="button" @click="importOpen = true">批量导入 JSON</button>
        <button class="btn primary" type="button" :disabled="saving" @click="addJob">{{ saving ? '保存中…' : '保存岗位' }}</button>
      </div>

      <details :open="importOpen" class="mt-1" @toggle="importOpen = $event.target.open">
        <summary>批量导入格式（数组，自动按 公司+岗位+城市 去重）</summary>
        <pre class="raw">[
  {"company": "某公司", "title": "后端工程师", "city": "杭州", "salary": "30-50K",
   "url": "https://...", "raw_text": "岗位职责：…\n任职要求：…"}
]</pre>
        <textarea v-model="importJson" rows="6" class="mono" placeholder="粘贴 JSON 数组"></textarea>
        <div class="row mt-1">
          <button class="btn small" type="button" :disabled="importing" @click="doImport">{{ importing ? '导入中…' : '执行导入' }}</button>
        </div>
        <div v-if="importResult" class="small mt-1">
          新增 <strong>{{ importResult.created }}</strong> 条，去重更新 <strong>{{ importResult.updated }}</strong> 条
          <ul v-if="importResult.errors && importResult.errors.length" class="issue import-errors">
            <li v-for="(e, i) in importResult.errors" :key="i">{{ e }}</li>
          </ul>
        </div>
      </details>
    </div>

    <!-- 按简历排序 -->
    <div class="spa-card">
      <h2>按简历排序岗位（4.3）</h2>
      <div class="row">
        <select v-model="sortResumeId" class="grow">
          <option value="">使用默认最新版本简历</option>
          <option v-for="r in resumes" :key="r.id" :value="String(r.id)">{{ r.title }}</option>
        </select>
        <input v-model="sortCity" type="text" placeholder="限定城市" style="width: 120px" />
        <input v-model="sortKeyword" type="text" placeholder="关键词过滤" style="width: 140px" />
        <button class="btn primary" type="button" :disabled="ranking" @click="doRank">{{ ranking ? '打分中…' : '开始排序' }}</button>
      </div>
      <div class="mt-3">
        <div v-if="!rankDone" class="small muted">选择简历后点击「开始排序」，将按匹配分从高到低排列岗位库。</div>
        <div v-else-if="!rankItems.length" class="empty">没有可排序的岗位（岗位库为空或过滤过严）。</div>
        <table v-else>
          <thead>
            <tr><th>#</th><th>公司 / 岗位</th><th>匹配分</th><th>缺失关键词</th><th>操作</th></tr>
          </thead>
          <tbody>
            <tr v-for="(it, i) in rankItems" :key="it.job_id">
              <td class="num">{{ i + 1 }}</td>
              <td>
                <strong>{{ it.company }}</strong>
                <div class="small">{{ it.title }} · {{ it.city }}</div>
              </td>
              <td>
                <span class="badge" :class="it.score >= 75 ? 'ok' : it.score >= 50 ? 'warn' : 'danger'">{{ it.score }}</span>
                <div class="small muted">{{ it.verdict }}</div>
              </td>
              <td><span v-for="k in it.missing_top || []" :key="k" class="chip miss">{{ k }}</span></td>
              <td><button class="btn small" type="button" @click="toBoard(it.job_id)">记录投递</button></td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>

    <!-- 岗位库 -->
    <div class="spa-card">
      <h2>岗位库 <span class="badge ghost">{{ jobs.length }}</span></h2>
      <div class="row mb-3">
        <input
          v-model="keyword"
          type="search"
          class="grow"
          placeholder="搜索公司 / 岗位 / 城市 / JD 内容（回车筛选）"
          @keydown.enter="loadJobs"
        />
        <button class="btn" type="button" :disabled="listLoading" @click="loadJobs">{{ listLoading ? '加载中…' : '筛选' }}</button>
      </div>
      <div v-if="!jobs.length" class="empty">岗位库为空，先在上方添加一个 JD。</div>
      <table v-else>
        <thead>
          <tr><th>公司 / 岗位</th><th>城市</th><th>薪资</th><th>关键词</th><th>更新时间</th><th>操作</th></tr>
        </thead>
        <tbody>
          <template v-for="j in jobs" :key="j.id">
            <tr>
              <td>
                <strong>{{ j.company }}</strong>
                <div class="small">{{ j.title }}</div>
                <a v-if="j.url" class="small" :href="j.url" target="_blank" rel="noopener">原链接</a>
              </td>
              <td>{{ j.city }}</td>
              <td class="small">{{ j.salary }}</td>
              <td><span v-for="k in (j.keywords || []).slice(0, 6)" :key="k.term" class="chip">{{ k.term }}</span></td>
              <td class="small muted">{{ fmtTime(j.updated_at) }}</td>
              <td class="row">
                <button class="btn small" type="button" @click="toggleMatch(j)">
                  {{ openMatchId === j.id ? '收起' : '匹配打分' }}
                </button>
                <button class="btn small danger" type="button" @click="removeJob(j)">删除</button>
              </td>
            </tr>
            <tr v-if="openMatchId === j.id">
              <td colspan="6" class="match-cell">
                <div v-if="matchingId === j.id" class="small muted">打分中…</div>
                <div v-else-if="matchResults[j.id]">
                  <div class="row">
                    <span class="badge" :class="matchResults[j.id].score >= 75 ? 'ok' : matchResults[j.id].score >= 50 ? 'warn' : 'danger'">
                      匹配分 {{ matchResults[j.id].score }}
                    </span>
                    <span class="small muted">{{ matchResults[j.id].verdict }}</span>
                  </div>
                  <div class="row mt-1">
                    <span v-for="[key, label] in BREAKDOWN_LABELS" :key="key" class="small">
                      {{ label }} <strong class="num">{{ matchResults[j.id].breakdown[key] }}%</strong>
                    </span>
                  </div>
                  <ul v-if="matchResults[j.id].advice && matchResults[j.id].advice.length" class="small match-advice">
                    <li v-for="(a, i) in matchResults[j.id].advice" :key="i">{{ a }}</li>
                  </ul>
                </div>
              </td>
            </tr>
          </template>
        </tbody>
      </table>
    </div>

    <!-- 站点适配器 -->
    <div class="spa-card">
      <h2>站点适配器架构（4.4）</h2>
      <table>
        <thead><tr><th>适配器</th><th>状态</th><th>说明</th></tr></thead>
        <tbody>
          <tr v-for="a in adapterInfo ? adapterInfo.adapters : []" :key="a.name">
            <td>{{ a.label }}</td>
            <td><span class="badge ok">已实现</span></td>
            <td class="small muted">把该来源的岗位归一化为统一结构</td>
          </tr>
          <tr v-for="p in adapterInfo ? adapterInfo.pending : []" :key="p.name">
            <td>{{ p.label }}</td>
            <td><span class="badge ghost">待做</span></td>
            <td class="small muted">{{ p.reason }}；接入点已预留（实现 JobAdapter.fetch 即可）</td>
          </tr>
          <tr>
            <td>全自动无人值守投递</td>
            <td><span class="badge danger">不做</span></td>
            <td class="small muted">封号与合规风险高，MVP 明确放弃，改为手动投递 + 系统记录</td>
          </tr>
        </tbody>
      </table>
    </div>
  </div>
</template>

<style scoped>
h2 {
  font-size: 15px;
  font-weight: 650;
  margin: 0 0 10px;
}

.import-errors {
  margin: 6px 0 0 16px;
}

.match-cell {
  background: var(--c-surface-3, #f2f4f7);
}

.match-advice {
  margin: 6px 0 0 16px;
}

pre.raw {
  background: var(--c-surface-3, #f2f4f7);
  border: 1px solid var(--c-line, #e5e7eb);
  border-radius: 8px;
  padding: 8px 10px;
  overflow-x: auto;
  font-size: var(--fs-xs, 12px);
  line-height: 1.6;
  margin: 8px 0;
}
</style>
