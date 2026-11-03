<script setup>
// /search：全文检索（3.5 SQLite FTS5 trigram，<3 字符自动退化为 LIKE）。
// search.html 的 Vue 3 迁移。
// 注意：摘要 snippet 用 v-html 渲染是**契约**——后端 repository._snippet 已把正文与高亮
// token 整体 HTML 转义后再插入 <mark>（见该函数注释：防存储型 XSS）。此处不可改为纯文本。
import { onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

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
      <div>
        <div class="spa-page-title">全文检索</div>
        <div class="small muted">模块 3.5 · SQLite FTS5 全文检索（简历正文 + 版本快照）</div>
      </div>
    </div>

    <div class="spa-card">
      <form class="row" @submit.prevent="search">
        <input
          v-model="query"
          type="search"
          class="grow"
          placeholder="搜索技能、公司、项目关键词，如「分库分表」「Redis」「供应链」"
        />
        <select v-model="entity" style="width: auto">
          <option value="">全部</option>
          <option value="resume">简历</option>
          <option value="version">版本</option>
        </select>
        <button class="btn primary" type="submit" :disabled="loading">{{ loading ? '检索中…' : '检索' }}</button>
      </form>
      <p v-if="result" class="hint mt-1">
        检索引擎：{{ result.engine }}{{ engineHint() }}
      </p>
    </div>

    <div class="spa-card">
      <h2>结果 <span v-if="result" class="badge ghost">{{ result.total }}</span></h2>
      <div v-if="loading" class="small muted">检索中…</div>
      <template v-else-if="result && result.records && result.records.length">
        <div v-for="(item, i) in result.records" :key="i" class="bullet-item">
          <div>
            <span class="badge" :class="item.entity === 'resume' ? 'ok' : ''">
              {{ item.entity === 'resume' ? '简历' : '版本' }}
            </span>
            <router-link :to="toSpaRoute(item.link)"><strong>{{ item.title }}</strong></router-link>
          </div>
          <!-- eslint-disable-next-line vue/no-v-html -- 后端 _snippet 已整体转义（防存储型 XSS），这是契约 -->
          <div v-if="item.snippet" class="small spa-snippet" v-html="item.snippet"></div>
          <div class="small muted">{{ item.subtitle || '' }}</div>
        </div>
      </template>
      <div v-else-if="searched" class="empty">
        {{ query ? `没有匹配「${query}」的内容。` : '输入关键词开始检索。' }}
      </div>
      <div v-else class="small muted">输入关键词开始检索。</div>
    </div>

    <div class="spa-card">
      <h2>索引维护</h2>
      <div class="row">
        <button class="btn" type="button" @click="reindex">重建全文索引</button>
        <span class="small muted">修改简历/版本后会自动增量更新索引；如手动改过数据库可用此按钮全量重建。</span>
      </div>
    </div>
  </div>
</template>

<style scoped>
h2 {
  font-size: 15px;
  font-weight: 650;
  margin: 0 0 10px;
}

.spa-snippet {
  margin-top: 4px;
}

.spa-snippet :deep(mark) {
  background: #fff3c4;
  padding: 0 2px;
  border-radius: 3px;
}
</style>
