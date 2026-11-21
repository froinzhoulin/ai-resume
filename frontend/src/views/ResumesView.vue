<script setup>
// 简历库：Element Plus 组件化改版。
// 接口、字段、筛选语义、导出流程与旧版 1:1；仅把原生控件换成组件，
// 删除二次确认由 el-popconfirm 承担（替代原生 confirm()）。
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import {
  Box,
  CopyDocument,
  Delete,
  Document,
  Download,
  Edit,
  MagicStick,
  Plus,
  Refresh,
  RefreshLeft,
  Search,
  Upload,
} from '@element-plus/icons-vue'

import { api } from '../api'
import { toast } from '../stores/tasks'

const router = useRouter()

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

// 旧 barClass：>=75 绿 / >=45 橙 / 否则红 → el-progress 的 status
function progressStatus(v) {
  const n = Number(v || 0)
  if (n >= 75) return 'success'
  if (n >= 45) return 'warning'
  return 'exception'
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

// 删除二次确认交给 el-popconfirm（见模板），这里只负责真正的删除请求
async function onDelete(r) {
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

function openEditor(r) {
  router.push('/resumes/' + r.id)
}

function openAnalyze(r) {
  router.push({ path: '/analyze', query: { resume_id: String(r.id) } })
}

onMounted(() => {
  reload()
  loadTemplates()
})
</script>

<template>
  <div class="spa-page">
    <div class="spa-page-head">
      <div class="head-text">
        <div class="spa-page-title">
          <el-icon class="page-icon"><Document /></el-icon>简历库
        </div>
        <div class="small muted">共 {{ list.length }} 份简历</div>
      </div>
      <div class="head-actions">
        <el-button type="primary" @click="router.push('/resumes/new')">
          <el-icon><Plus /></el-icon>新建简历
        </el-button>
      </div>
    </div>

    <!-- 筛选（照搬旧版：服务端 LIKE + 含已归档） -->
    <el-card class="block-card" shadow="never">
      <el-row :gutter="10" align="middle">
        <el-col :xs="24" :md="13">
          <el-input
            v-model="q"
            type="search"
            clearable
            placeholder="按名称 / 姓名 / 内容搜索（服务端 LIKE，检索历史简历请用全文检索页）"
            :prefix-icon="Search"
            @keydown.enter="reload"
            @clear="reload"
          />
        </el-col>
        <el-col :xs="12" :md="6">
          <el-switch v-model="includeArchived" active-text="含已归档" @change="reload" />
        </el-col>
        <el-col :xs="12" :md="5">
          <div class="filter-actions">
            <el-button :loading="loading" @click="reload">
              <el-icon><Refresh /></el-icon>刷新
            </el-button>
          </div>
        </el-col>
      </el-row>
    </el-card>

    <!-- 列表 -->
    <el-card class="block-card" shadow="never">
      <template #header>
        <div class="card-head">
          <el-icon class="card-head-icon"><Document /></el-icon>
          <span>简历列表</span>
          <el-tag size="small" effect="plain" type="info">{{ list.length }}</el-tag>
        </div>
      </template>

      <el-alert
        v-if="loadError"
        type="error"
        show-icon
        :closable="false"
        title="简历列表加载失败"
      >
        <div class="alert-body">
          <span>{{ loadError }}</span>
          <el-button size="small" type="danger" plain :loading="loading" @click="reload">
            <el-icon><Refresh /></el-icon>重试
          </el-button>
        </div>
      </el-alert>

      <el-skeleton v-else-if="loading && !list.length" :rows="5" animated />

      <el-empty
        v-else-if="!list.length"
        description="没有简历。可以手动新建，或从 PDF 导入。"
      >
        <el-button type="primary" size="small" @click="router.push('/resumes/new')">
          <el-icon><Plus /></el-icon>手动新建
        </el-button>
        <el-button size="small" @click="router.push('/import')">
          <el-icon><Upload /></el-icon>从 PDF 导入
        </el-button>
      </el-empty>

      <el-table v-else :data="list" border stripe size="small" row-key="id">
        <el-table-column label="名称" min-width="200">
          <template #default="{ row }">
            <router-link class="row-title" :to="'/resumes/' + row.id">{{ row.title }}</router-link>
            <div class="small muted">{{ row.owner_name || '-' }} · 更新 {{ fmtTime(row.updated_at) }}</div>
          </template>
        </el-table-column>
        <el-table-column label="语言" width="84">
          <template #default="{ row }">
            <el-tag size="small" effect="plain" type="info">{{ langLabel(row.lang) }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="标签" min-width="130">
          <template #default="{ row }">
            <el-tag
              v-for="t in row.tags || []"
              :key="t"
              size="small"
              effect="plain"
              type="primary"
              class="tag-item"
            >
              {{ t }}
            </el-tag>
            <template v-if="!(row.tags || []).length">-</template>
          </template>
        </el-table-column>
        <el-table-column label="完整度" width="128">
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
        <el-table-column label="要点/量化" width="136">
          <template #default="{ row }">
            {{ row.stats?.bullet_count ?? 0 }} 条 / {{ row.stats?.experience_count ?? 0 }} 段经历
          </template>
        </el-table-column>
        <el-table-column label="版本" width="76" align="center">
          <template #default="{ row }">{{ row.version_count }}</template>
        </el-table-column>
        <el-table-column label="状态" width="92">
          <template #default="{ row }">
            <el-tag v-if="row.is_archived" size="small" effect="plain" type="info">已归档</el-tag>
            <el-tag v-else size="small" effect="light" type="success">在用</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="268" fixed="right">
          <template #default="{ row }">
            <div class="ops">
              <el-button link type="primary" size="small" @click="openEditor(row)">
                <el-icon><Edit /></el-icon>编辑
              </el-button>
              <el-button link type="primary" size="small" @click="openAnalyze(row)">
                <el-icon><MagicStick /></el-icon>诊断
              </el-button>
              <el-button link type="primary" size="small" @click="onDuplicate(row)">
                <el-icon><CopyDocument /></el-icon>副本
              </el-button>
              <el-button link type="primary" size="small" @click="onArchive(row)">
                <el-icon>
                  <RefreshLeft v-if="row.is_archived" />
                  <Box v-else />
                </el-icon>{{ row.is_archived ? '恢复' : '归档' }}
              </el-button>
              <el-popconfirm
                title="删除后不可恢复（含其所有版本），确认删除？"
                width="240"
                confirm-button-text="删除"
                cancel-button-text="取消"
                confirm-button-type="danger"
                @confirm="onDelete(row)"
              >
                <template #reference>
                  <el-button link type="danger" size="small">
                    <el-icon><Delete /></el-icon>删除
                  </el-button>
                </template>
              </el-popconfirm>
            </div>
          </template>
        </el-table-column>
      </el-table>
    </el-card>

    <!-- 导出（照搬旧版） -->
    <el-card class="block-card" shadow="never">
      <template #header>
        <div class="card-head">
          <el-icon class="card-head-icon"><Download /></el-icon>
          <span>导出为 PDF / Word</span>
          <el-button
            link
            type="primary"
            class="template-library-link"
            @click="router.push({ path: '/templates', query: expResumeId ? { resume_id: String(expResumeId) } : {} })"
          >
            浏览简历模板
          </el-button>
        </div>
      </template>

      <el-alert
        v-if="templatesError"
        type="error"
        show-icon
        :closable="false"
        title="模板列表加载失败"
      >
        <div class="alert-body">
          <span>{{ templatesError }}</span>
          <el-button size="small" type="danger" plain @click="loadTemplates">
            <el-icon><Refresh /></el-icon>重试
          </el-button>
        </div>
      </el-alert>

      <template v-else>
        <el-row :gutter="10" align="middle">
          <el-col :xs="24" :md="7">
            <el-select v-model="expResumeId" placeholder="选择简历" class="w-full">
              <el-option v-for="r in list" :key="r.id" :label="r.title" :value="r.id" />
            </el-select>
          </el-col>
          <el-col :xs="24" :md="5">
            <el-select v-model="expTemplateId" placeholder="选择模板" class="w-full">
              <el-option v-for="t in templates" :key="t.id" :label="t.label" :value="t.id" />
            </el-select>
          </el-col>
          <el-col :xs="12" :md="3">
            <el-select v-model="expLang" class="w-full">
              <el-option label="中文" value="zh" />
              <el-option label="English" value="en" />
            </el-select>
          </el-col>
          <el-col :xs="12" :md="9">
            <div class="export-actions">
              <el-button
                type="primary"
                :disabled="!!exportLoading"
                :loading="exportLoading === 'pdf'"
                @click="doExport('pdf')"
              >
                <el-icon><Download /></el-icon>导出 PDF
              </el-button>
              <el-button
                :disabled="!!exportLoading"
                :loading="exportLoading === 'docx'"
                @click="doExport('docx')"
              >
                <el-icon><Document /></el-icon>导出 Word
              </el-button>
            </div>
          </el-col>
        </el-row>

        <p class="hint mt-3 mb-0">
          导出会按「简历当前内容」渲染；若要以某个历史版本导出，请进入简历详情页选择版本。
        </p>

        <el-alert
          v-if="exportLoading"
          type="info"
          show-icon
          :closable="false"
          :title="'正在渲染 ' + (exportLoading === 'pdf' ? 'PDF' : 'Word') + '…'"
          class="mt-3"
        />

        <el-alert
          v-else-if="exportResult"
          type="success"
          show-icon
          :closable="false"
          class="mt-3"
        >
          <template #title>
            <span>{{ (exportResult.kind || 'export').toUpperCase() }} 已生成</span>
          </template>
          <div class="export-result">
            <el-link :href="exportResult.url" target="_blank" type="primary">
              <el-icon><Download /></el-icon>打开 / 下载
            </el-link>
            <span class="small muted">{{ exportMeta }}</span>
          </div>
        </el-alert>
      </template>
    </el-card>
  </div>
</template>

<style scoped>
/* 页头 */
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

.template-library-link {
  margin-left: auto;
}

/* 错误条：文案与重试按钮同排 */
.alert-body {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}

/* 筛选行：刷新按钮靠右 */
.filter-actions {
  display: flex;
  justify-content: flex-end;
  margin-top: 8px;
}

/* 表格内 */
.row-title {
  color: var(--el-color-primary, #1f4e79);
  text-decoration: none;
}

.row-title:hover {
  text-decoration: underline;
}

.tag-item {
  margin-right: 4px;
}

.ops {
  display: flex;
  flex-wrap: nowrap;
  align-items: center;
  gap: 2px;
}

/* 导出区 */
.w-full {
  width: 100%;
}

.export-actions {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}

.export-result {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}
</style>
