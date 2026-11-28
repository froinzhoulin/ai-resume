<script setup>
// 全文检索：覆盖简历正文、历史版本快照、岗位库 JD 与投递记录。
import { onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  ArrowRight,
  Briefcase,
  Clock,
  Document,
  Refresh,
  Search,
  Suitcase,
} from '@element-plus/icons-vue'

import { api } from '../api'
import PageHeader from '../components/PageHeader.vue'
import { toast } from '../stores/tasks'

const route = useRoute()
const router = useRouter()

const query = ref(String(route.query.q || ''))
const entity = ref(String(route.query.entity || ''))
const result = ref(null)
const loading = ref(false)
const reindexing = ref(false)
const searched = ref(false)
let reqSeq = 0

async function search() {
  const q = query.value.trim()
  if (!q) {
    result.value = null
    searched.value = false
    router.replace({ query: {} })
    return
  }
  const seq = ++reqSeq
  loading.value = true
  const res = await api(
    '/api/search?limit=40&q=' +
      encodeURIComponent(q) +
      (entity.value ? '&entity=' + encodeURIComponent(entity.value) : ''),
  )
  if (seq !== reqSeq) return
  loading.value = false
  if (!res.ok) {
    toast(res.error || '检索失败', 'err')
    return
  }
  result.value = res.data
  searched.value = true
  router.replace({ query: { q, ...(entity.value ? { entity: entity.value } : {}) } })
}

function onClear() {
  result.value = null
  searched.value = false
  router.replace({ query: {} })
}

async function reindex() {
  reindexing.value = true
  const res = await api('/api/search/reindex', { method: 'POST' })
  reindexing.value = false
  if (!res.ok) {
    toast(res.error || '重建索引失败', 'err')
    return
  }
  const d = res.data || {}
  toast(
    `已重建索引：${d.resumes || 0} 份简历 / ${d.versions || 0} 个版本 / ${d.jobs || 0} 个岗位 / ${d.applications || 0} 条投递`,
    'ok',
  )
  if (query.value.trim()) search()
}

function engineHint() {
  if (!result.value) return ''
  if (result.value.engine === 'fts5') return 'FTS5 全文索引匹配'
  if (result.value.engine === 'like') return '短关键词自动切换 LIKE 匹配'
  return '已用 LIKE 兜底匹配'
}

const ENTITY_META = {
  resume: { label: '简历', type: 'success', icon: Document },
  version: { label: '版本快照', type: 'primary', icon: Clock },
  job: { label: '岗位 JD', type: 'warning', icon: Briefcase },
  application: { label: '投递记录', type: 'info', icon: Suitcase },
}

function entityMeta(kind) {
  return ENTITY_META[kind] || ENTITY_META.resume
}

function toSpaRoute(link) {
  if (!link) return { path: '/' }
  const [rawPath, rawQuery] = String(link).split('?')
  const qObj = {}
  if (rawQuery) {
    for (const [k, v] of new URLSearchParams(rawQuery).entries()) qObj[k] = v
  }
  if (rawPath.startsWith('/resumes/')) return { path: '/resumes/' + rawPath.split('/').pop(), query: qObj }
  if (rawPath.startsWith('/applications/')) return { path: '/applications/' + rawPath.split('/').pop(), query: qObj }
  if (rawPath === '/jobs' || rawPath.startsWith('/jobs/')) return { path: '/jobs', query: qObj }
  return { path: '/' }
}

watch(entity, () => {
  if (query.value.trim()) search()
})

onMounted(() => {
  if (query.value.trim()) search()
})
</script>

<template>
  <div class="spa-page search-page">
    <PageHeader
      title="全文检索"
      subtitle="跨简历正文、历史版本快照、岗位库 JD 与投递面经备注进行全局秒级检索"
      :icon="Search"
    >
      <template #actions>
        <el-button :icon="Refresh" :loading="reindexing" @click="reindex">重建全文索引</el-button>
      </template>
    </PageHeader>

    <el-card shadow="never" class="mb-4">
      <el-form class="search-bar" @submit.prevent="search">
        <el-input
          v-model="query"
          size="large"
          clearable
          :prefix-icon="Search"
          placeholder="搜索技能、公司、岗位要求或面经备注，如「分库分表」「字节」「一面」…"
          style="flex: 1"
          @clear="onClear"
        />
        <el-segmented
          v-model="entity"
          :options="[
            { label: '全部', value: '' },
            { label: '简历', value: 'resume' },
            { label: '版本', value: 'version' },
            { label: '岗位', value: 'job' },
            { label: '投递', value: 'application' },
          ]"
        />
        <el-button type="primary" size="large" :icon="Search" :loading="loading" native-type="submit">
          检索
        </el-button>
      </el-form>
      <div v-if="result" class="small muted mt-2">
        共找到 <strong>{{ result.total }}</strong> 条匹配 · {{ engineHint() }}
      </div>
    </el-card>

    <el-card shadow="never">
      <el-skeleton v-if="loading" :rows="5" animated />

      <div v-else-if="result && result.records && result.records.length" class="hit-list">
        <router-link
          v-for="(item, i) in result.records"
          :key="i"
          class="hit-link"
          :to="toSpaRoute(item.link)"
        >
          <el-card shadow="hover" class="hit-card">
            <div class="hit-top">
              <el-tag size="small" effect="light" :type="entityMeta(item.entity).type">
                <el-icon><component :is="entityMeta(item.entity).icon" /></el-icon>
                {{ entityMeta(item.entity).label }}
              </el-tag>
              <span class="hit-title">{{ item.title }}</span>
              <el-icon class="hit-arrow"><ArrowRight /></el-icon>
            </div>
            <!-- eslint-disable-next-line vue/no-v-html -- 后端 _snippet 已整体转义后再加 <mark> -->
            <div v-if="item.snippet" class="search-snippet small" v-html="item.snippet" />
            <div v-if="item.subtitle" class="small muted mt-1">{{ item.subtitle }}</div>
          </el-card>
        </router-link>
      </div>

      <el-empty
        v-else-if="searched"
        :description="`没有匹配「${query}」的内容，试试更短的关键词或切换范围`"
        :image-size="72"
      />

      <el-empty v-else description="在上方输入技能、公司或项目关键词开始检索" :image-size="72" />
    </el-card>
  </div>
</template>

<style scoped>
.search-bar {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}

.hit-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.hit-link {
  display: block;
  text-decoration: none;
  color: inherit;
}

.hit-card :deep(.el-card__body) {
  padding: 13px 15px;
}

.hit-top {
  display: flex;
  align-items: center;
  gap: 8px;
}

.hit-title {
  font-size: 14.5px;
  font-weight: 600;
  color: var(--c-brand);
  flex: 1;
}

.hit-arrow {
  color: var(--c-ink-faint);
  transition: transform 0.16s ease, color 0.16s ease;
}

.hit-link:hover .hit-arrow {
  color: var(--c-brand);
  transform: translateX(2px);
}

.search-snippet {
  margin-top: 6px;
  color: var(--c-ink-2);
  line-height: 1.65;
}
</style>
