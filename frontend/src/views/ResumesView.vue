<script setup>
// 我的简历库：列表管理 + 独立全量简历导出选择（不受搜索过滤干扰）。
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import {
  ArrowRight,
  Box,
  CopyDocument,
  Delete,
  Document,
  Download,
  Edit,
  Files,
  MagicStick,
  Plus,
  Refresh,
  RefreshLeft,
  Search,
  Upload,
} from '@element-plus/icons-vue'

import { api } from '../api'
import PageHeader from '../components/PageHeader.vue'
import { toast } from '../stores/tasks'

const router = useRouter()

const q = ref('')
const includeArchived = ref(false)
const list = ref([])
const allResumes = ref([])
const loading = ref(true)
const loadError = ref('')
const busyId = ref(null)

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
  return String(s || '').replace('T', ' ').slice(0, 16)
}

function langLabel(l) {
  return LANG_LABELS[l] || l || '-'
}

function progressColor(v) {
  const n = Number(v || 0)
  if (n >= 75) return '#15803d'
  if (n >= 45) return '#b45309'
  return '#be123c'
}

async function loadAllForExport() {
  const res = await api('/api/resumes?limit=200')
  if (!res.ok) return
  allResumes.value = res.data || []
  const stillValid = allResumes.value.some((r) => r.id === expResumeId.value)
  if (!stillValid) {
    expResumeId.value = allResumes.value.length ? allResumes.value[0].id : ''
  }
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
  }
}

async function onDuplicate(r) {
  if (busyId.value) return
  busyId.value = r.id
  const res = await api('/api/resumes/' + r.id + '/duplicate', { method: 'POST' })
  busyId.value = null
  if (res.ok) {
    toast('已创建副本', 'ok')
    await Promise.all([reload(), loadAllForExport()])
  } else {
    toast('创建副本失败：' + (res.error || '未知错误'), 'err')
  }
}

async function onArchive(r) {
  if (busyId.value) return
  busyId.value = r.id
  const res = await api('/api/resumes/' + r.id, {
    method: 'PUT',
    body: { is_archived: !r.is_archived },
  })
  busyId.value = null
  if (res.ok) {
    toast(r.is_archived ? '已恢复' : '已归档', 'ok')
    await Promise.all([reload(), loadAllForExport()])
  } else {
    toast((r.is_archived ? '恢复失败：' : '归档失败：') + (res.error || '未知错误'), 'err')
  }
}

async function onDelete(r) {
  if (busyId.value) return
  busyId.value = r.id
  const res = await api('/api/resumes/' + r.id, { method: 'DELETE' })
  busyId.value = null
  if (res.ok) {
    toast('已删除', 'ok')
    await Promise.all([reload(), loadAllForExport()])
  } else {
    toast('删除失败：' + (res.error || '未知错误'), 'err')
  }
}

async function doExport(kind) {
  const resumeId = Number(expResumeId.value)
  if (!resumeId) {
    toast('请先选择一份简历', 'err')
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
  loadAllForExport()
  loadTemplates()
})
</script>

<template>
  <div class="spa-page resumes-page">
    <PageHeader
      title="我的简历"
      subtitle="统一管理主简历、历史版本快照与一键多模板导出"
      :icon="Files"
      :badge="`共 ${allResumes.length} 份`"
    >
      <template #actions>
        <el-button :icon="Upload" @click="router.push('/import')">导入简历</el-button>
        <el-button type="primary" :icon="Plus" @click="router.push('/resumes/new')">新建简历</el-button>
      </template>
    </PageHeader>

    <!-- 搜索筛选栏 -->
    <el-card shadow="never" class="mb-4">
      <div class="filter-bar">
        <el-input
          v-model="q"
          clearable
          placeholder="按名称 / 姓名 / 内容筛选简历…"
          :prefix-icon="Search"
          style="flex: 1; min-width: 220px"
          @keydown.enter="reload"
          @clear="reload"
        />
        <el-switch v-model="includeArchived" active-text="含已归档" @change="reload" />
        <el-button :icon="Refresh" :loading="loading" @click="reload">刷新</el-button>
      </div>
    </el-card>

    <!-- 简历列表 -->
    <el-card shadow="never" class="mb-4">
      <template #header>
        <div class="card-head">
          <el-icon><Document /></el-icon>
          <span>简历列表</span>
          <el-tag size="small" effect="light" type="info">{{ list.length }}</el-tag>
        </div>
      </template>

      <el-alert v-if="loadError" type="error" show-icon :closable="false" :title="loadError" class="mb-3" />

      <el-skeleton v-else-if="loading && !list.length" :rows="5" animated />

      <el-empty v-else-if="!list.length" description="还没有简历，新建或导入一份开始吧" :image-size="72">
        <el-button type="primary" :icon="Plus" @click="router.push('/resumes/new')">手动新建</el-button>
        <el-button :icon="Upload" @click="router.push('/import')">从文件导入</el-button>
      </el-empty>

      <el-table v-else :data="list" stripe row-key="id">
        <el-table-column label="简历名称" min-width="210">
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
        <el-table-column label="标签" min-width="120">
          <template #default="{ row }">
            <el-tag v-for="t in row.tags || []" :key="t" size="small" effect="light" type="primary">
              {{ t }}
            </el-tag>
            <span v-if="!(row.tags || []).length" class="muted small">-</span>
          </template>
        </el-table-column>
        <el-table-column label="完整度" width="120">
          <template #default="{ row }">
            <el-progress
              :percentage="Number(row.stats?.completeness ?? 0)"
              :color="progressColor(row.stats?.completeness)"
              :stroke-width="6"
              :show-text="false"
            />
            <div class="small muted num">{{ row.stats?.completeness ?? 0 }}%</div>
          </template>
        </el-table-column>
        <el-table-column label="结构概览" width="144">
          <template #default="{ row }">
            <span class="small num">{{ row.stats?.bullet_count ?? 0 }} 条要点 · {{ row.stats?.experience_count ?? 0 }} 段经历</span>
          </template>
        </el-table-column>
        <el-table-column label="版本" width="68" align="center">
          <template #default="{ row }">
            <span class="num">{{ row.version_count }}</span>
          </template>
        </el-table-column>
        <el-table-column label="状态" width="84">
          <template #default="{ row }">
            <el-tag v-if="row.is_archived" size="small" effect="plain" type="info">已归档</el-tag>
            <el-tag v-else size="small" effect="light" type="success">在用</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="操作" min-width="256" align="right">
          <template #default="{ row }">
            <div class="row end">
              <el-button link type="primary" size="small" :icon="Edit" @click="router.push('/resumes/' + row.id)">
                编辑
              </el-button>
              <el-button
                link
                type="primary"
                size="small"
                :icon="MagicStick"
                @click="router.push({ path: '/analyze', query: { resume_id: String(row.id) } })"
              >
                诊断
              </el-button>
              <el-button link type="primary" size="small" :icon="CopyDocument" :disabled="busyId === row.id" @click="onDuplicate(row)">
                副本
              </el-button>
              <el-button
                link
                type="primary"
                size="small"
                :icon="row.is_archived ? RefreshLeft : Box"
                :disabled="busyId === row.id"
                @click="onArchive(row)"
              >
                {{ row.is_archived ? '恢复' : '归档' }}
              </el-button>
              <el-popconfirm
                title="删除后不可恢复（含所有版本），确认删除？"
                width="240"
                confirm-button-text="删除"
                cancel-button-text="取消"
                confirm-button-type="danger"
                @confirm="onDelete(row)"
              >
                <template #reference>
                  <el-button link type="danger" size="small" :icon="Delete" :disabled="busyId === row.id">
                    删除
                  </el-button>
                </template>
              </el-popconfirm>
            </div>
          </template>
        </el-table-column>
      </el-table>
    </el-card>

    <!-- 快速导出 -->
    <el-card shadow="never">
      <template #header>
        <div class="card-head">
          <el-icon><Download /></el-icon>
          <span>快速导出 PDF / Word</span>
          <div class="head-spacer" />
          <el-button
            link
            type="primary"
            @click="router.push({ path: '/templates', query: expResumeId ? { resume_id: String(expResumeId) } : {} })"
          >
            浏览模板库与预览
            <el-icon class="el-icon--right"><ArrowRight /></el-icon>
          </el-button>
        </div>
      </template>

      <el-alert v-if="templatesError" type="error" show-icon :closable="false" :title="templatesError" />

      <template v-else>
        <div class="export-bar">
          <el-select v-model="expResumeId" placeholder="选择简历" style="flex: 1.4; min-width: 200px">
            <el-option v-for="r in allResumes" :key="r.id" :label="r.title" :value="r.id" />
          </el-select>
          <el-select v-model="expTemplateId" placeholder="选择模板" style="flex: 1; min-width: 170px">
            <el-option v-for="t in templates" :key="t.id" :label="t.label || t.id" :value="t.id" />
          </el-select>
          <el-select v-model="expLang" style="width: 105px">
            <el-option label="中文" value="zh" />
            <el-option label="English" value="en" />
          </el-select>
          <el-button
            type="primary"
            :icon="Download"
            :disabled="!!exportLoading"
            :loading="exportLoading === 'pdf'"
            @click="doExport('pdf')"
          >
            导出 PDF
          </el-button>
          <el-button
            :icon="Document"
            :disabled="!!exportLoading"
            :loading="exportLoading === 'docx'"
            @click="doExport('docx')"
          >
            导出 Word
          </el-button>
        </div>

        <el-alert v-if="exportResult" type="success" show-icon :closable="false" class="mt-3">
          <template #title>
            <div class="row">
              <span>{{ (exportResult.kind || 'export').toUpperCase() }} 已生成</span>
              <el-link
                :href="exportResult.url"
                target="_blank"
                rel="noopener noreferrer"
                type="primary"
                :icon="Download"
              >
                下载文件
              </el-link>
              <span class="small muted">{{ exportMeta }}</span>
            </div>
          </template>
        </el-alert>
      </template>
    </el-card>
  </div>
</template>

<style scoped>
.filter-bar,
.export-bar {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}

.row-title {
  color: var(--c-brand);
  font-weight: 600;
  text-decoration: none;
}

.row-title:hover {
  text-decoration: underline;
}
</style>
