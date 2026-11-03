<script setup>
import { computed, onMounted, ref } from 'vue'

import { api } from '../api'
import { toast } from '../stores/tasks'

const q = ref('')
const includeArchived = ref(false)
const list = ref([])
const loading = ref(true)
const loadError = ref('')

// 导出卡（照搬旧版）：模板列表来自 /api/templates
const templates = ref([])
const templatesError = ref('')
const expResumeId = ref('')
const expTemplateId = ref('')
const expLang = ref('zh')
const exportLoading = ref('')
const exportResult = ref(null)

const LANG_LABELS = { zh: '中文', en: 'English' }

const exportMeta = computed(() => {
  const r = exportResult.value
  if (!r) return ''
  const parts = [r.display_name || r.filename]
  if (r.kind === 'pdf') parts.push((r.pages ?? '-') + ' 页')
  parts.push(Math.round((r.size || 0) / 1024) + ' KB')
  return parts.join(' · ')
})

function fmtTime(s) {
  return String(s || '')
    .replace('T', ' ')
    .slice(0, 16)
}

function langLabel(l) {
  return LANG_LABELS[l] || l || '-'
}

function barClass(v) {
  return v >= 75 ? 'ok' : v >= 45 ? 'warn' : 'danger'
}

async function reload() {
  loading.value = true
  const res = await api(
    '/api/resumes?q=' + encodeURIComponent(q.value) + '&include_archived=' + includeArchived.value,
  )
  loading.value = false
  if (res.ok) {
    list.value = res.data || []
    loadError.value = ''
    if (!expResumeId.value && list.value.length) expResumeId.value = list.value[0].id
  } else {
    loadError.value = res.error || '加载失败'
    toast('简历列表加载失败：' + loadError.value, 'err')
  }
}

async function loadTemplates() {
  const res = await api('/api/templates')
  if (res.ok) {
    templates.value = (res.data && res.data.templates) || []
    templatesError.value = ''
    if (!expTemplateId.value && templates.value.length) expTemplateId.value = templates.value[0].id
  } else {
    templates.value = []
    templatesError.value = res.error || '加载失败'
    toast('导出模板列表加载失败：' + templatesError.value, 'err')
  }
}

async function onDuplicate(r) {
  const res = await api('/api/resumes/' + r.id + '/duplicate', { method: 'POST' })
  if (res.ok) {
    toast('已创建副本', 'ok')
    reload()
  } else {
    toast('创建副本失败：' + (res.error || '未知错误'), 'err')
  }
}

async function onArchive(r) {
  const res = await api('/api/resumes/' + r.id, {
    method: 'PUT',
    body: { is_archived: !r.is_archived },
  })
  if (res.ok) {
    toast(r.is_archived ? '已恢复' : '已归档', 'ok')
    reload()
  } else {
    toast((r.is_archived ? '恢复失败：' : '归档失败：') + (res.error || '未知错误'), 'err')
  }
}

async function onDelete(r) {
  if (!confirm('删除后不可恢复（含其所有版本），确认删除？')) return
  const res = await api('/api/resumes/' + r.id, { method: 'DELETE' })
  if (res.ok) {
    toast('已删除', 'ok')
    reload()
  } else {
    toast('删除失败：' + (res.error || '未知错误'), 'err')
  }
}

async function doExport(kind) {
  const resumeId = Number(expResumeId.value)
  if (!resumeId) {
    toast('请先创建或导入一份简历', 'err')
    return
  }
  exportLoading.value = kind
  exportResult.value = null
  const res = await api('/api/export/' + kind, {
    method: 'POST',
    body: { resume_id: resumeId, template: expTemplateId.value, lang: expLang.value },
  })
  exportLoading.value = ''
  if (!res.ok) {
    toast('导出失败：' + (res.error || '未知错误'), 'err')
    return
  }
  exportResult.value = res.data
  toast('导出完成', 'ok')
}

onMounted(() => {
  reload()
  loadTemplates()
})
</script>

<template>
  <div class="spa-page">
    <div class="spa-page-head">
      <div>
        <div class="spa-page-title">简历库</div>
        <div class="small muted">共 {{ list.length }} 份简历</div>
      </div>
      <router-link class="btn primary" to="/resumes/new">+ 新建简历</router-link>
    </div>

    <!-- 筛选（照搬旧版：服务端 LIKE + 含已归档） -->
    <div class="card">
      <div class="row">
        <input
          v-model="q"
          type="text"
          class="grow"
          placeholder="按名称 / 姓名 / 内容搜索（服务端 LIKE，检索历史简历请用全文检索页）"
          @keydown.enter="reload"
        />
        <label class="filter-label">
          <input v-model="includeArchived" type="checkbox" @change="reload" />
          含已归档
        </label>
        <button class="btn" :disabled="loading" @click="reload">刷新</button>
      </div>
    </div>

    <!-- 列表 -->
    <div class="card">
      <h2>简历列表 <span class="badge ghost">{{ list.length }}</span></h2>
      <div v-if="loadError" class="empty">
        加载失败：{{ loadError }}
        <div class="mt-3"><button class="btn small" :disabled="loading" @click="reload">重试</button></div>
      </div>
      <div v-else-if="loading && !list.length" class="empty">加载中…</div>
      <div v-else-if="!list.length" class="empty">
        没有简历。可以 <router-link to="/resumes/new">手动新建</router-link>，或
        <router-link to="/import">从 PDF 导入</router-link>。
      </div>
      <table v-else>
        <thead>
          <tr>
            <th>名称</th>
            <th>语言</th>
            <th>标签</th>
            <th>完整度</th>
            <th>要点/量化</th>
            <th>版本</th>
            <th>状态</th>
            <th>操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="r in list" :key="r.id">
            <td>
              <router-link :to="'/resumes/' + r.id">{{ r.title }}</router-link>
              <div class="small muted">{{ r.owner_name || '-' }} · 更新 {{ fmtTime(r.updated_at) }}</div>
            </td>
            <td><span class="badge ghost">{{ langLabel(r.lang) }}</span></td>
            <td>
              <span v-for="t in r.tags || []" :key="t" class="chip">{{ t }}</span>
              <template v-if="!(r.tags || []).length">-</template>
            </td>
            <td class="completeness-cell">
              <div class="bar" :class="barClass(r.stats.completeness)">
                <span :style="{ width: r.stats.completeness + '%' }"></span>
              </div>
              <div class="small muted">{{ r.stats.completeness }}%</div>
            </td>
            <td>{{ r.stats.bullet_count }} 条 / {{ r.stats.experience_count }} 段经历</td>
            <td>{{ r.version_count }}</td>
            <td>
              <span v-if="r.is_archived" class="badge ghost">已归档</span>
              <span v-else class="badge ok">在用</span>
            </td>
            <td>
              <div class="row nowrap">
                <router-link class="btn small" :to="'/resumes/' + r.id">编辑</router-link>
                <router-link
                  class="btn small"
                  :to="{ path: '/analyze', query: { resume_id: String(r.id) } }"
                >诊断</router-link>
                <button class="btn small" @click="onDuplicate(r)">副本</button>
                <button class="btn small" @click="onArchive(r)">{{ r.is_archived ? '恢复' : '归档' }}</button>
                <button class="btn small danger" @click="onDelete(r)">删除</button>
              </div>
            </td>
          </tr>
        </tbody>
      </table>
    </div>

    <!-- 导出（照搬旧版） -->
    <div class="card">
      <h2>导出为 PDF / Word</h2>
      <div v-if="templatesError" class="empty">
        模板列表加载失败：{{ templatesError }}
        <div class="mt-3"><button class="btn small" @click="loadTemplates">重试</button></div>
      </div>
      <template v-else>
        <div class="row">
          <select v-model="expResumeId" class="grow">
            <option v-for="r in list" :key="r.id" :value="r.id">{{ r.title }}</option>
          </select>
          <select v-model="expTemplateId" class="w-auto">
            <option v-for="t in templates" :key="t.id" :value="t.id">{{ t.label }}</option>
          </select>
          <select v-model="expLang" class="w-auto">
            <option value="zh">中文</option>
            <option value="en">English</option>
          </select>
          <button class="btn primary" :disabled="!!exportLoading" @click="doExport('pdf')">导出 PDF</button>
          <button class="btn" :disabled="!!exportLoading" @click="doExport('docx')">导出 Word</button>
        </div>
        <p class="hint mt-3 mb-0">
          导出会按「简历当前内容」渲染；若要以某个历史版本导出，请进入简历详情页选择版本。
        </p>
        <div v-if="exportLoading" class="mt-3">
          <span class="muted small">正在渲染…</span>
        </div>
        <div v-else-if="exportResult" class="row mt-3">
          <span class="badge ok">{{ (exportResult.kind || 'export').toUpperCase() }} 已生成</span>
          <a class="btn small primary" :href="exportResult.url" target="_blank">打开 / 下载</a>
          <span class="small muted">{{ exportMeta }}</span>
        </div>
      </template>
    </div>
  </div>
</template>

<style scoped>
/* 勾选「含已归档」的标签：压掉全局 label 的块级/小字样式，跟输入框同排 */
.filter-label {
  display: flex;
  align-items: center;
  gap: 6px;
  margin: 0;
  color: var(--c-ink);
  font-size: var(--fs-sm);
  white-space: nowrap;
}

.completeness-cell {
  width: 110px;
}

/* 行操作按钮保持一行；窄屏放不下时自然换行 */
@media (max-width: 900px) {
  .completeness-cell {
    width: auto;
  }
}
</style>
