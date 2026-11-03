<script setup>
// /search：全文检索（3.5 SQLite FTS5 trigram，<3 字符自动退化为 LIKE）。
// Element Plus 组件化改版：接口、字段名、行为与改版前 1:1 对应，只换皮。
// 注意：摘要 snippet 用 v-html 渲染是**契约**——后端 repository._snippet 已把正文与高亮
// token 整体 HTML 转义后再插入 <mark>（见该函数注释：防存储型 XSS）。此处不可改为纯文本。
import { onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Refresh, Search } from '@element-plus/icons-vue'

import { api } from '../api'
import { toast } from '../stores/tasks'

const route = useRoute()
const router = useRouter()

const query = ref(String(route.query.q || ''))
const entity = ref(String(route.query.entity || ''))
const result = ref(null)
const loading = ref(false)
const searched = ref(false)

async function search() {
  const q = query.value.trim()
  loading.value = true
  const res = await api('/api/search?limit=40&q=' + encodeURIComponent(q) + (entity.value ? '&entity=' + encodeURIComponent(entity.value) : ''))
  loading.value = false
  if (!res.ok) {
    toast(res.error || '检索失败', 'err')
    return
  }
  result.value = res.data
  searched.value = true
  // 同步到地址栏，方便分享/刷新
  router.replace({ query: q ? { q, ...(entity.value ? { entity: entity.value } : {}) } : {} })
}

async function reindex() {
  const res = await api('/api/search/reindex', { method: 'POST' })
  if (!res.ok) {
    toast(res.error || '重建索引失败', 'err')
    return
  }
  toast(`已重建：${res.data.resumes} 份简历 / ${res.data.versions} 个版本`, 'ok')
  search()
}

const engineHint = () => {
  if (!result.value) return ''
  if (result.value.engine === 'fts5') return '（FTS5 trigram 分词，支持中文词组如「分库分表」）'
  if (result.value.engine === 'like') return '（查询串少于 3 字符，已改用 LIKE 匹配）'
  return '（FTS5 未命中，已用 LIKE 兜底）'
}

// 结果里的 link 是后端生成的站内路径（/resumes/1、/applications/2 等），转成 SPA 路由
function toSpaRoute(link) {
  if (!link) return { path: '/' }
  const path = String(link).split('?')[0]
  if (path.startsWith('/resumes/')) return { path: '/resumes/' + path.split('/').pop() }
  if (path.startsWith('/applications/')) return { path: '/applications/' + path.split('/').pop() }
  return { path: '/' }
}

watch(entity, () => {
  if (searched.value) search()
})

onMounted(() => {
  if (query.value) search()
})
</script>

<template>
  <div class="spa-page">
    <div class="spa-page-head">
      <div class="head-text">
        <div class="spa-page-title">
          <el-icon class="page-icon"><Search /></el-icon>全文检索
        </div>
        <div class="small muted">模块 3.5 · SQLite FTS5 全文检索（简历正文 + 版本快照）</div>
      </div>
    </div>

    <!-- 搜索条件 -->
    <el-card class="block-card" shadow="never">
      <template #header>
        <div class="card-head">
          <el-icon class="card-head-icon"><Search /></el-icon>
          <span>检索条件</span>
        </div>
      </template>

      <el-form :inline="true" label-position="left" class="search-form" @submit.prevent="search">
        <el-form-item class="search-item">
          <el-input
            v-model="query"
            clearable
            :prefix-icon="Search"
            placeholder="搜索技能、公司、项目关键词，如「分库分表」「Redis」「供应链」"
          />
        </el-form-item>
        <el-form-item label="范围">
          <el-select v-model="entity" class="entity-select">
            <el-option value="" label="全部" />
            <el-option value="resume" label="简历" />
            <el-option value="version" label="版本" />
          </el-select>
        </el-form-item>
        <el-form-item>
          <el-button type="primary" :loading="loading" @click="search">
            <el-icon><Search /></el-icon>{{ loading ? '检索中…' : '检索' }}
          </el-button>
        </el-form-item>
      </el-form>

      <p v-if="result" class="hint mt-1">
        检索引擎：{{ result.engine }}{{ engineHint() }}
      </p>
    </el-card>

    <!-- 结果 -->
    <el-card class="block-card" shadow="never">
      <template #header>
        <div class="card-head">
          <el-icon class="card-head-icon"><Search /></el-icon>
          <span>结果</span>
          <el-tag v-if="result" size="small" effect="plain" type="info">{{ result.total }}</el-tag>
        </div>
      </template>

      <div v-if="loading" class="small muted">检索中…</div>
      <template v-else-if="result && result.records && result.records.length">
        <div v-for="(item, i) in result.records" :key="i" class="hit-item">
          <div class="hit-head">
            <el-tag size="small" effect="light" :type="item.entity === 'resume' ? 'success' : 'primary'">
              {{ item.entity === 'resume' ? '简历' : '版本' }}
            </el-tag>
            <router-link class="hit-title" :to="toSpaRoute(item.link)">{{ item.title }}</router-link>
          </div>
          <!-- eslint-disable-next-line vue/no-v-html -- 后端 _snippet 已整体转义（防存储型 XSS），这是契约 -->
          <div v-if="item.snippet" class="small spa-snippet" v-html="item.snippet"></div>
          <div class="small muted">{{ item.subtitle || '' }}</div>
        </div>
      </template>
      <el-empty
        v-else-if="searched"
        :description="query ? `没有匹配「${query}」的内容。` : '输入关键词开始检索。'"
        :image-size="72"
      />
      <div v-else class="small muted">输入关键词开始检索。</div>
    </el-card>

    <!-- 索引维护 -->
    <el-card class="block-card" shadow="never">
      <template #header>
        <div class="card-head">
          <el-icon class="card-head-icon"><Refresh /></el-icon>
          <span>索引维护</span>
        </div>
      </template>

      <div class="maintain-row">
        <el-button @click="reindex">
          <el-icon><Refresh /></el-icon>重建全文索引
        </el-button>
        <span class="small muted">
          修改简历/版本后会自动增量更新索引；如手动改过数据库可用此按钮全量重建。
        </span>
      </div>
    </el-card>
  </div>
</template>

<style scoped>
/* 页头 */
.head-text {
  min-width: 0;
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

/* 搜索条：输入框占满剩余宽度 */
.search-form {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}

.search-form :deep(.el-form-item) {
  margin-right: 0;
}

.search-item {
  flex: 1 1 320px;
}

.search-item :deep(.el-form-item__content) {
  width: 100%;
}

.entity-select {
  width: 120px;
}

/* 结果条目 */
.hit-item {
  padding: 10px 12px;
  border: 1px solid var(--el-border-color-lighter, #eef2f6);
  border-radius: 10px;
  background: var(--el-fill-color-blank, #fff);
}

.hit-item + .hit-item {
  margin-top: 8px;
}

.hit-item:hover {
  border-color: var(--el-color-primary-light-7, #aac5d9);
  background: var(--el-fill-color-lighter, #fbfcfd);
}

.hit-head {
  display: flex;
  align-items: center;
  gap: 8px;
}

.hit-title {
  color: var(--el-color-primary, #1f4e79);
  font-weight: 600;
  text-decoration: none;
}

.hit-title:hover {
  text-decoration: underline;
}

/* 摘要高亮（后端已转义，这里只做样式） */
.spa-snippet {
  margin-top: 4px;
}

.spa-snippet :deep(mark) {
  background: #fff3c4;
  padding: 0 2px;
  border-radius: 3px;
}

/* 索引维护 */
.maintain-row {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
}
</style>
