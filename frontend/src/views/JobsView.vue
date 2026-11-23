<script setup>
// /jobs：岗位库（4.2 去重归一化 / 4.3 匹配排序 / 4.4 适配器）。
// Element Plus 组件化改版：接口、字段名、行为与改版前 1:1 对应，只换皮。
// 单条匹配仍是行内展开面板（el-table 的 expand 列 + expand-row-keys 同步），
// 没有把打分结果塞回 alert。
import { computed, onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessageBox } from 'element-plus'
import {
  Briefcase,
  CollectionTag,
  CopyDocument,
  Delete,
  MagicStick,
  Plus,
  Refresh,
  Search,
  Setting,
  Upload,
} from '@element-plus/icons-vue'

import { api } from '../api'
import { pollTask, taskState, toast } from '../stores/tasks'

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

// ---- 批量导入 JSON（对话框，取代原来的 <details>） ----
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

// ---- 浏览器一键抓取 (Bookmarklet) ----
const clipperOpen = ref(false)
const copied = ref(false)

const bookmarkletCode = computed(() => {
  return `javascript:(function(){try{var s=window.getSelection().toString().trim(),h=window.location.hostname,t='',c='',sa='',ci='',r='';if(h.indexOf('zhipin.com')!==-1){t=(document.querySelector('.name h1')||document.querySelector('.job-name')||document.querySelector('.name')||{}).innerText||'';c=(document.querySelector('.company-info a')||document.querySelector('.company-name')||{}).innerText||'';sa=(document.querySelector('.salary')||{}).innerText||'';ci=(document.querySelector('.text-desc')||document.querySelector('.job-city')||{}).innerText||'';r=(document.querySelector('.job-sec-text')||document.querySelector('.job-detail-section')||{}).innerText||'';}else if(h.indexOf('liepin.com')!==-1){t=(document.querySelector('.name-box .name')||document.querySelector('.job-title')||{}).innerText||'';c=(document.querySelector('.company-info-box .name')||document.querySelector('.company-name')||{}).innerText||'';sa=(document.querySelector('.salary')||{}).innerText||'';ci=(document.querySelector('.city')||{}).innerText||'';r=(document.querySelector('.job-intro-container')||document.querySelector('.paragraph')||{}).innerText||'';}else if(h.indexOf('lagou.com')!==-1){t=(document.querySelector('.job-name .name')||{}).innerText||'';c=(document.querySelector('.company-name')||{}).innerText||'';sa=(document.querySelector('.salary')||{}).innerText||'';ci=(document.querySelector('.job-address')||{}).innerText||'';r=(document.querySelector('.job-detail')||{}).innerText||'';}else if(h.indexOf('zhaopin.com')!==-1){t=(document.querySelector('.summary-plane__title')||{}).innerText||'';c=(document.querySelector('.company__title')||{}).innerText||'';sa=(document.querySelector('.summary-plane__salary')||{}).innerText||'';ci=(document.querySelector('.summary-plane__city')||{}).innerText||'';r=(document.querySelector('.describtion__detail-content')||{}).innerText||'';}if(!t){var h1=document.querySelector('h1');t=h1?h1.innerText.trim():document.title.split(/[-_|]/)[0].trim();}if(s&&s.length>20){r=s;}else if(!r){var m=document.querySelector('article')||document.querySelector('main')||document.body;r=m?m.innerText.slice(0,4000):'';}t=t.replace(/\\s+/g,' ').trim().slice(0,100);c=c.replace(/\\s+/g,' ').trim().slice(0,100);sa=sa.replace(/\\s+/g,' ').trim().slice(0,50);ci=ci.replace(/\\s+/g,' ').trim().slice(0,50);var box=document.createElement('div');box.style.cssText='position:fixed;top:24px;right:24px;z-index:999999;background:#1e293b;color:#f8fafc;padding:16px 20px;border-radius:12px;box-shadow:0 10px 25px -5px rgba(0,0,0,0.3);font-family:system-ui,-apple-system,sans-serif;font-size:14px;max-width:360px;line-height:1.5;transition:opacity 0.3s;border:1px solid rgba(255,255,255,0.1);';box.innerHTML='<div style=\"font-weight:600;margin-bottom:6px;\">🚀 正在抓取至 AI 工作台...</div>';document.body.appendChild(box);fetch('http://127.0.0.1:8765/api/jobs/clip',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({title:t||'未命名职位',company:c||'未知公司',salary:sa,city:ci,url:window.location.href,raw_text:r,adapter:'bookmarklet'})}).then(function(res){return res.json();}).then(function(data){if(data&&data.ok){var j=data.data||{};var sc=j.match_score!==undefined?'<div style=\"margin-top:8px;padding-top:8px;border-top:1px solid rgba(255,255,255,0.15);color:#38bdf8;\">🎯 简历匹配度：<strong>'+j.match_score+' 分</strong></div>':'';box.innerHTML='<div style=\"color:#4ade80;font-weight:600;\">✅ 岗位已抓取！</div><div style=\"font-size:13px;color:#e2e8f0;margin-top:4px;\">'+(j.company||'')+' · '+(j.title||'')+'</div>'+sc;setTimeout(function(){box.style.opacity='0';setTimeout(function(){box.remove();},300);},4500);}else{box.innerHTML='<div style=\"color:#f87171;font-weight:600;\">❌ 抓取失败：'+((data&&data.error)||'未知错误')+'</div>';setTimeout(function(){box.remove();},4000);}}).catch(function(){box.innerHTML='<div style=\"color:#f87171;font-weight:600;\">❌ 无法连接 AI 求职工作台</div><div style=\"font-size:12px;color:#cbd5e1;margin-top:4px;\">请确保本地后端服务运行中 (http://127.0.0.1:8765)</div>';setTimeout(function(){box.remove();},5000);});}catch(e){alert('小书签错误: '+e.message);}})();`
})

function copyBookmarklet() {
  if (navigator && navigator.clipboard && navigator.clipboard.writeText) {
    navigator.clipboard.writeText(bookmarkletCode.value)
    copied.value = true
    toast('已复制小书签代码到剪贴板', 'ok')
    setTimeout(() => {
      copied.value = false
    }, 3000)
  } else {
    toast('浏览器不支持自动复制，请手动复制输入框内容', 'warn')
  }
}

function showDragTip() {
  toast('请直接拖拽此按钮至浏览器书签栏（或点击右侧复制脚本手动添加）', 'info')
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

function toBoard(jobId) {
  router.push({ path: '/board', query: { jd: String(jobId) } })
}

// ---- 单条匹配打分（行内展开） ----
const openMatchId = ref(0)
const matchResults = reactive({})
const matchingId = ref(0)
// el-table 的受控展开行（与 openMatchId 同步）
const expandKeys = ref([])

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

// 展开面板取不到分数就现打一次（点箭头展开与点按钮等价）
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

// el-table 展开箭头的手动展开/收起
function onExpandChange(row, expanded) {
  if (expanded) {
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

// 四维明细取值（后端给的是百分数）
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
    return // 用户取消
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

// 适配器表：已实现 / 待做 / 不做 三类，文案与改版前逐条一致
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

// 旧版 badge 阈值：>=75 绿 / >=50 橙 / 其余红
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

onMounted(() => {
  loadJobs()
  loadResumes()
  loadAdapters()
})
</script>

<template>
  <div class="spa-page">
    <div class="spa-page-head">
      <div class="head-text">
        <div class="spa-page-title">
          <el-icon class="page-icon"><Briefcase /></el-icon>岗位库
        </div>
        <div class="small muted">
          手动粘贴或批量导入 JD，自动去重归一化 + 匹配打分排序；平台抓取与自动投递按需求文档列入待做
        </div>
      </div>
      <div class="head-actions">
        <el-button @click="loadJobs">
          <el-icon><Refresh /></el-icon>刷新
        </el-button>
        <el-button @click="clipperOpen = true">
          <el-icon><CollectionTag /></el-icon>浏览器抓取 (Bookmarklet)
        </el-button>
        <el-button type="primary" @click="importOpen = true">
          <el-icon><Upload /></el-icon>批量导入 JSON
        </el-button>
      </div>
    </div>

    <el-row :gutter="16">
      <!-- 添加岗位 -->
      <el-col :xs="24" :md="15">
        <el-card class="block-card" shadow="never">
          <template #header>
            <div class="card-head">
              <el-icon class="card-head-icon"><Plus /></el-icon>
              <span>添加岗位</span>
              <span class="small muted head-note">4.2 去重归一化</span>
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
              <el-button @click="importOpen = true">
                <el-icon><Upload /></el-icon>批量导入 JSON
              </el-button>
              <el-button type="primary" :loading="saving" @click="addJob">
                <el-icon><Plus /></el-icon>{{ saving ? '保存中…' : '保存岗位' }}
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
              <span class="small muted head-note">4.4</span>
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
          <span class="small muted head-note">4.3</span>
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
          <el-button type="primary" :loading="ranking" @click="doRank">
            <el-icon><MagicStick /></el-icon>{{ ranking ? '打分中…' : '开始排序' }}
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
        <el-table-column label="操作" width="120" align="right">
          <template #default="{ row }">
            <el-button size="small" type="primary" plain @click="toBoard(row.job_id)">记录投递</el-button>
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
        />
        <el-button type="primary" :loading="listLoading" @click="loadJobs">
          <el-icon><Search /></el-icon>{{ listLoading ? '加载中…' : '筛选' }}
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
            <a v-if="row.url" class="small" :href="row.url" target="_blank" rel="noopener">原链接</a>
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
        <el-table-column label="操作" width="190" align="right" fixed="right">
          <template #default="{ row }">
            <el-button size="small" @click="toggleMatch(row)">
              <el-icon><MagicStick /></el-icon>{{ openMatchId === row.id ? '收起' : '匹配打分' }}
            </el-button>
            <el-button size="small" type="danger" plain @click="removeJob(row)">
              <el-icon><Delete /></el-icon>删除
            </el-button>
          </template>
        </el-table-column>
      </el-table>
    </el-card>

    <!-- 批量导入 JSON -->
    <el-dialog
      v-model="importOpen"
      title="批量导入 JSON"
      width="660px"
      :close-on-click-modal="false"
      append-to-body
    >
      <p class="hint mt-0">
        粘贴 JSON 数组，自动按「公司 + 岗位 + 城市」去重；导入结果会写进岗位库并可继续手动编辑。
      </p>
      <pre class="raw">[
  {"company": "某公司", "title": "后端工程师", "city": "杭州", "salary": "30-50K",
   "url": "https://...", "raw_text": "岗位职责：…\n任职要求：…"}
]</pre>
      <el-input
        v-model="importJson"
        type="textarea"
        :rows="8"
        placeholder="粘贴 JSON 数组"
        class="mono"
      />

      <el-alert
        v-if="importResult"
        class="mt-3"
        type="success"
        show-icon
        :closable="false"
        :title="`导入完成：新增 ${importResult.created} 条，去重更新 ${importResult.updated} 条`"
      />
      <el-alert
        v-if="importResult && importResult.errors && importResult.errors.length"
        class="mt-3"
        type="error"
        show-icon
        :closable="false"
        title="部分条目未能导入"
      >
        <ul class="import-errors">
          <li v-for="(e, i) in importResult.errors" :key="i">{{ e }}</li>
        </ul>
      </el-alert>

      <template #footer>
        <el-button @click="importOpen = false">关闭</el-button>
        <el-button type="primary" :loading="importing" @click="doImport">
          <el-icon><Upload /></el-icon>{{ importing ? '导入中…' : '执行导入' }}
        </el-button>
      </template>
    </el-dialog>

    <!-- 浏览器一键抓取 Bookmarklet 对话框 -->
    <el-dialog
      v-model="clipperOpen"
      title="📌 浏览器一键抓取 JD（书签小工具）"
      width="680px"
      :close-on-click-modal="false"
      append-to-body
    >
      <div class="clipper-intro">
        无需安装任何浏览器扩展，只需将下方按钮拖入浏览器书签栏，即可在浏览 BOSS直聘、猎聘、智联等网站时一键将岗位与 JD 录入工作台，并实时查看简历匹配分！
      </div>

      <div class="clipper-drag-area">
        <div class="drag-title">步骤 1：拖拽下方按钮到书签栏</div>
        <div class="drag-action-row">
          <a
            :href="bookmarkletCode"
            class="bookmarklet-btn"
            @click.prevent="showDragTip"
            title="把此按钮拖拽到浏览器书签栏"
          >
            📌 抓取到 AI 工作台
          </a>
          <el-button @click="copyBookmarklet">
            <el-icon><CopyDocument /></el-icon>{{ copied ? '已复制！' : '复制小书签代码' }}
          </el-button>
        </div>
        <div class="drag-hint muted small">
          💡 如果书签栏未显示，可在 Chrome / Edge 中按 <kbd>Ctrl+Shift+B</kbd>（Mac: <kbd>Cmd+Shift+B</kbd>）显示书签栏。
        </div>
      </div>

      <div class="clipper-steps">
        <div class="drag-title">步骤 2：在任意招聘网站使用</div>
        <div class="feature-grid">
          <div class="feature-box">
            <div class="fb-title">🟢 BOSS直聘 / 猎聘 / 智联 / 拉勾</div>
            <div class="fb-desc">在任意职位详情页点击书签，秒级自动解析公司、职位名称、薪资、城市与 JD 描述。</div>
          </div>
          <div class="feature-box">
            <div class="fb-title">🌐 任意网页 / 公众号文章</div>
            <div class="fb-desc">遇到非标准招聘页面，先用鼠标选中职位描述文本，再点击书签，选中文本将直接作为 JD 录入。</div>
          </div>
          <div class="feature-box">
            <div class="fb-title">🎯 实时简历匹配反馈</div>
            <div class="fb-desc">抓取成功后，网页右上角将弹出精美悬浮卡片，即时反馈与当前默认简历的匹配得分与技能重合度。</div>
          </div>
          <div class="feature-box">
            <div class="fb-title">🛡️ 本地安全与自动去重</div>
            <div class="fb-desc">数据仅保存在您本机的 SQLite 数据库中；重复抓取相同公司与岗位会自动更新去重，不产生垃圾数据。</div>
          </div>
        </div>
      </div>

      <template #footer>
        <el-button type="primary" @click="clipperOpen = false">我知道了</el-button>
      </template>
    </el-dialog>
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

.head-note {
  margin-left: auto;
  font-weight: 400;
}

/* 表单：标签在上，栅格分栏 */
.full {
  width: 100%;
}

.form-actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
}

/* 排序工具条 */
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

/* 关键词筛选行 */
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

/* 表格里的强标题 */
.cell-strong {
  font-weight: 600;
  color: var(--el-text-color-primary, #16202b);
}

/* 标签间距（el-tag + .el-tag 的 margin-left 规则不覆盖行内换行） */
.tag-item {
  margin: 2px 4px 2px 0;
}

/* 匹配打分展开面板 */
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

/* JSON 示例 */
pre.raw {
  background: var(--el-fill-color-light, #fafbfd);
  border: 1px solid var(--el-border-color-lighter, #eef2f6);
  border-radius: 8px;
  padding: 8px 10px;
  overflow-x: auto;
  font-size: 12px;
  line-height: 1.6;
  margin: 8px 0;
}

.import-errors {
  margin: 6px 0 0 16px;
}

/* 浏览器抓取小书签 */
.clipper-intro {
  font-size: 13.5px;
  line-height: 1.6;
  color: var(--el-text-color-regular, #3d4a58);
  margin-bottom: 16px;
}

.clipper-drag-area {
  background: var(--el-fill-color-light, #f8fafc);
  border: 1px dashed var(--el-border-color, #cbd5e1);
  border-radius: 12px;
  padding: 16px 20px;
  text-align: center;
  margin-bottom: 18px;
}

.drag-title {
  font-weight: 600;
  font-size: 14px;
  color: var(--el-text-color-primary, #16202b);
  margin-bottom: 12px;
}

.drag-action-row {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 16px;
  margin-bottom: 12px;
}

.bookmarklet-btn {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 9px 18px;
  background: linear-gradient(135deg, #2563eb, #1d4ed8);
  color: #fff;
  border-radius: 8px;
  font-weight: 600;
  font-size: 14px;
  text-decoration: none;
  box-shadow: 0 4px 12px rgba(37, 99, 235, 0.25);
  cursor: grab;
  user-select: none;
  transition: transform 0.15s, box-shadow 0.15s;
}

.bookmarklet-btn:hover {
  transform: translateY(-1px);
  box-shadow: 0 6px 16px rgba(37, 99, 235, 0.35);
  color: #fff;
}

.bookmarklet-btn:active {
  cursor: grabbing;
}

.drag-hint kbd {
  background: var(--el-fill-color, #e2e8f0);
  border-radius: 4px;
  padding: 2px 6px;
  font-family: monospace;
  font-size: 11px;
}

.feature-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 12px;
  margin-top: 8px;
}

.feature-box {
  background: var(--el-fill-color-lighter, #fafafa);
  border: 1px solid var(--el-border-color-lighter, #f1f5f9);
  border-radius: 8px;
  padding: 12px;
}

.fb-title {
  font-size: 13px;
  font-weight: 600;
  color: var(--el-text-color-primary, #1e293b);
  margin-bottom: 4px;
}

.fb-desc {
  font-size: 12px;
  line-height: 1.5;
  color: var(--el-text-color-secondary, #64748b);
}
</style>
