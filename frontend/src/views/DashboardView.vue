<script setup>
import { computed, onMounted, ref } from 'vue'

import { api } from '../api'
import { toast } from '../stores/tasks'

const stats = ref(null) // /api/stats -> {counts, board:{interview_rate,offer_count}, recent}
const recentResumes = ref([]) // 最近 6 份简历（对齐旧版 dashboard）
const board = ref(null) // /api/applications/board -> {columns, stats}
const fonts = ref(null) // /api/health -> fonts

const statsError = ref('')
const resumesError = ref('')
const boardError = ref('')
const loading = ref(true)

const counts = computed(() => (stats.value && stats.value.counts) || {})
// 优先用看板端点自己的 stats；看板失败时退回 /api/stats 里带的那份
const boardStats = computed(
  () => (board.value && board.value.stats) || (stats.value && stats.value.board) || {},
)
const isEmpty = computed(
  () =>
    !!stats.value && !counts.value.resumes && !counts.value.applications && !counts.value.jobs,
)

// 照旧模板：看板每列取前 6 条，按列顺序展平成「最近投递」表
const recentApps = computed(() => {
  if (!board.value) return []
  const out = []
  for (const col of board.value.columns || []) {
    for (const item of (col.records || []).slice(0, 6)) {
      out.push({ ...item, statusLabel: col.label })
    }
  }
  return out
})

const boardColumns = computed(() => (board.value && board.value.columns) || [])

function fmtTime(s) {
  return String(s || '')
    .replace('T', ' ')
    .slice(0, 16)
}

function barClass(v) {
  return v >= 75 ? 'ok' : v >= 45 ? 'warn' : 'danger'
}

function colBadgeClass(col) {
  return col.status === 'offer' ? 'ok' : col.count === 0 ? 'ghost' : ''
}

async function load() {
  loading.value = true
  const [s, r, b, f] = await Promise.all([
    api('/api/stats'),
    api('/api/resumes?limit=6'),
    api('/api/applications/board'),
    api('/api/health'),
  ])
  if (s.ok) {
    stats.value = s.data
    statsError.value = ''
  } else {
    statsError.value = s.error || '加载失败'
    toast('统计数据加载失败：' + statsError.value, 'err')
  }
  if (r.ok) {
    recentResumes.value = r.data || []
    resumesError.value = ''
  } else {
    recentResumes.value = []
    resumesError.value = r.error || '加载失败'
    toast('最近简历加载失败：' + resumesError.value, 'err')
  }
  if (b.ok) {
    board.value = b.data
    boardError.value = ''
  } else {
    board.value = null
    boardError.value = b.error || '加载失败'
    toast('投递概览加载失败：' + boardError.value, 'err')
  }
  if (f.ok) {
    fonts.value = (f.data && f.data.fonts) || null
  } else {
    fonts.value = null
    toast('渲染字体信息加载失败：' + (f.error || '加载失败'), 'err')
  }
  loading.value = false
}

onMounted(load)
</script>

<template>
  <div class="spa-page">
    <div class="spa-page-head">
      <div>
        <div class="spa-page-title">总览</div>
        <div class="small muted">简历、投递与岗位的整体情况</div>
      </div>
      <div class="row">
        <router-link class="btn primary" to="/resumes/new">+ 新建简历</router-link>
        <router-link class="btn" to="/analyze">JD 匹配分析</router-link>
      </div>
    </div>

    <!-- 主数据（/api/stats）失败：整页错误态 -->
    <div v-if="statsError" class="card">
      <div class="empty">
        加载失败：{{ statsError }}
        <div class="mt-3"><button class="btn" :disabled="loading" @click="load">重试</button></div>
      </div>
    </div>

    <div v-else-if="loading" class="card"><div class="empty">加载中…</div></div>

    <template v-else>
      <!-- 快速入口 -->
      <div class="card">
        <h2>快速入口</h2>
        <div class="row">
          <router-link class="btn primary" to="/resumes/new">+ 新建简历</router-link>
          <router-link class="btn" to="/import">导入 PDF 简历</router-link>
          <router-link class="btn" to="/analyze">粘贴 JD 做匹配分析</router-link>
          <router-link class="btn" to="/board">打开投递看板</router-link>
          <router-link class="btn" to="/jobs">岗位库排序</router-link>
        </div>
        <p v-if="fonts" class="hint mt-3 mb-0">
          渲染字体：{{ fonts.regular }}
          <template v-if="fonts.has_cjk">（已注册本机中文字体，PDF 跨设备显示一致）</template>
          <template v-else>（CID 字体，建议安装微软雅黑或思源黑体）</template>
        </p>
      </div>

      <!-- 空库引导 -->
      <div v-if="isEmpty" class="card guide-card">
        <h2>开始使用</h2>
        <p class="mb-0">
          库里还没有数据：先
          <router-link to="/resumes/new">新建一份简历</router-link>
          或
          <router-link to="/import">导入 PDF 简历</router-link>
          ，之后可以在 <router-link to="/analyze">JD 匹配分析</router-link> 里做诊断，
          投递后到 <router-link to="/board">看板</router-link> 跟踪进度。
        </p>
      </div>

      <!-- 统计卡 -->
      <div class="grid c4">
        <router-link class="card stat stat-card" to="/resumes">
          <div class="num num">{{ counts.resumes ?? 0 }}</div>
          <div class="lbl">简历</div>
        </router-link>
        <router-link class="card stat stat-card" to="/resumes">
          <div class="num num">{{ counts.versions ?? 0 }}</div>
          <div class="lbl">版本快照</div>
        </router-link>
        <router-link class="card stat stat-card" to="/board">
          <div class="num num">{{ counts.applications ?? 0 }}</div>
          <div class="lbl">投递记录</div>
        </router-link>
        <router-link class="card stat stat-card" to="/jobs">
          <div class="num num">{{ counts.jobs ?? 0 }}</div>
          <div class="lbl">岗位库</div>
        </router-link>
      </div>

      <div class="split mt-4">
        <div>
          <!-- 最近简历 -->
          <div class="card">
            <h2>
              最近简历
              <router-link class="small" to="/resumes">全部 →</router-link>
            </h2>
            <div v-if="resumesError" class="empty">
              加载失败：{{ resumesError }}
              <div class="mt-3"><button class="btn small" :disabled="loading" @click="load">重试</button></div>
            </div>
            <table v-else-if="recentResumes.length">
              <thead>
                <tr>
                  <th>名称</th>
                  <th>完整度</th>
                  <th>要点</th>
                  <th>版本</th>
                  <th>更新时间</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="r in recentResumes" :key="r.id">
                  <td>
                    <router-link :to="'/resumes/' + r.id">{{ r.title }}</router-link>
                    <div class="small muted">{{ r.owner_name || '-' }}</div>
                  </td>
                  <td style="width: 120px">
                    <div class="bar" :class="barClass(r.stats.completeness)">
                      <span :style="{ width: r.stats.completeness + '%' }"></span>
                    </div>
                    <div class="small muted">{{ r.stats.completeness }}%</div>
                  </td>
                  <td>{{ r.stats.bullet_count }}</td>
                  <td>
                    {{ r.version_count }}
                    <span v-if="r.default_version" class="badge ghost">{{ r.default_version.name.slice(0, 14) }}</span>
                  </td>
                  <td class="small muted">{{ fmtTime(r.updated_at) }}</td>
                </tr>
              </tbody>
            </table>
            <div v-else class="empty">
              还没有简历，先 <router-link to="/resumes/new">新建一份</router-link> 或
              <router-link to="/import">导入 PDF</router-link>。
            </div>
          </div>

          <!-- 投递概览 -->
          <div class="card">
            <h2>
              投递概览
              <router-link class="small" to="/board">看板 →</router-link>
            </h2>
            <div v-if="boardError" class="empty">
              加载失败：{{ boardError }}
              <div class="mt-3"><button class="btn small" :disabled="loading" @click="load">重试</button></div>
            </div>
            <template v-else>
              <div class="row">
                <span v-for="col in boardColumns" :key="col.status" class="badge" :class="colBadgeClass(col)">
                  {{ col.label }} {{ col.count }}
                </span>
              </div>
              <p class="hint mt-3">
                进入面试比例 {{ boardStats.interview_rate ?? 0 }}% · 已拿 Offer {{ boardStats.offer_count ?? 0 }} 个
              </p>
              <table v-if="recentApps.length" class="mt-3">
                <thead>
                  <tr>
                    <th>公司</th>
                    <th>岗位</th>
                    <th>状态</th>
                    <th>匹配分</th>
                    <th>下一步</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="item in recentApps" :key="item.id">
                    <td><router-link :to="'/applications/' + item.id">{{ item.company }}</router-link></td>
                    <td>{{ item.role }}</td>
                    <td><span class="badge">{{ item.statusLabel }}</span></td>
                    <td>
                      <strong v-if="item.match_score !== null && item.match_score !== undefined">{{ item.match_score }}</strong>
                      <template v-else>-</template>
                    </td>
                    <td class="small muted">{{ item.next_action || '-' }}</td>
                  </tr>
                </tbody>
              </table>
              <div v-else class="small muted mt-3">还没有投递记录，去 <router-link to="/board">看板</router-link> 新建一条。</div>
            </template>
          </div>
        </div>

        <div>
          <!-- 操作时间线 -->
          <div class="card">
            <h2>操作时间线</h2>
            <ul v-if="stats.recent && stats.recent.length" class="timeline">
              <li v-for="e in stats.recent" :key="e.id">
                <div>{{ e.message }}</div>
                <div class="ts">{{ fmtTime(e.created_at) }} · {{ e.kind }}</div>
              </li>
            </ul>
            <div v-else class="empty">暂无操作记录。</div>
          </div>

          <!-- MVP 范围说明（照搬旧版文案） -->
          <div class="card">
            <h2>MVP 范围说明</h2>
            <p class="small muted mb-0">
              已实现：模块 1（结构化录入 / 多模板 PDF / Word / 中英双语 / JD 裁剪 / PDF 反向解析）、
              模块 2（文本提取 / 关键词覆盖率 / 语义相似度 / 量化检测 / 空泛词诊断 / ATS 启发式 / 改写建议 / HR 追问）、
              模块 3（多版本、版本-投递关联、状态看板、时间线、FTS5 全文检索）、
              模块 4 仅匹配打分与去重归一化（适配器可插拔，平台抓取与自动投递按需求文档列入待做）、
              模块 5（SQLite、任务队列 + WebSocket、LLM 接入、备份）。
            </p>
          </div>
        </div>
      </div>
    </template>
  </div>
</template>

<style scoped>
/* 空库引导卡：轻微品牌底色，跟普通卡片区分 */
.guide-card {
  background: var(--c-brand-soft);
  border-color: var(--c-brand-line);
}
</style>
