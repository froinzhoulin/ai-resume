<script setup>
/* 全局快捷命令面板（Ctrl+K / Cmd+K）：Element Plus Dialog + Input + Scrollbar + Tag + 统一图标规范。 */
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import {
  Briefcase,
  ChatDotRound,
  DataAnalysis,
  Document,
  DocumentCopy,
  Files,
  HomeFilled,
  MagicStick,
  Microphone,
  Plus,
  Right,
  Search,
  Setting,
  Suitcase,
  Upload,
} from '@element-plus/icons-vue'

import { api } from '../api'

const props = defineProps({
  modelValue: { type: Boolean, default: false },
})
const emit = defineEmits(['update:modelValue'])

const router = useRouter()
const query = ref('')
const inputRef = ref(null)
const activeIdx = ref(0)
const resumes = ref([])
const remoteHits = ref([])
let loadedResumes = false
let searchTimer = null
let searchSeq = 0

function stripHtml(html) {
  return String(html || '').replace(/<[^>]+>/g, '').trim()
}

function linkToRoute(link) {
  if (!link) return '/'
  const [rawPath, rawQuery] = String(link).split('?')
  const qObj = {}
  if (rawQuery) {
    for (const [k, v] of new URLSearchParams(rawQuery).entries()) qObj[k] = v
  }
  if (rawPath.startsWith('/resumes/')) return { path: '/resumes/' + rawPath.split('/').pop(), query: qObj }
  if (rawPath.startsWith('/applications/')) return { path: '/applications/' + rawPath.split('/').pop(), query: qObj }
  if (rawPath === '/jobs' || rawPath.startsWith('/jobs/')) return { path: '/jobs', query: qObj }
  return '/'
}

watch(query, (val) => {
  if (searchTimer) clearTimeout(searchTimer)
  const q = String(val || '').trim()
  if (q.length < 2) {
    remoteHits.value = []
    return
  }
  const seq = ++searchSeq
  searchTimer = setTimeout(async () => {
    const res = await api('/api/search?limit=6&q=' + encodeURIComponent(q))
    if (seq !== searchSeq) return
    if (res.ok && res.data && Array.isArray(res.data.records)) {
      remoteHits.value = res.data.records
    }
  }, 200)
})

const NAV_COMMANDS = [
  { id: 'nav-home', group: '页面跳转', label: '工作台总览', hint: '简历健康度与投递漏斗', to: '/', icon: HomeFilled, kw: 'dashboard overview zonglan' },
  { id: 'nav-new', group: '快捷操作', label: '新建简历', hint: '打开结构化简历编辑器', to: '/resumes/new', icon: Plus, kw: 'create resume xinjian' },
  { id: 'nav-resumes', group: '页面跳转', label: '我的简历', hint: '管理简历与历史版本', to: '/resumes', icon: Files, kw: 'resumes list jianli' },
  { id: 'nav-templates', group: '页面跳转', label: '简历模板', hint: '版式切换、自定义配色与一页自适应', to: '/templates', icon: DocumentCopy, kw: 'template pdf word autofit moban' },
  { id: 'nav-import', group: '快捷操作', label: '导入简历（PDF / Word / MD）', hint: '多格式提取与 AI 结构化纠偏', to: '/import', icon: Upload, kw: 'pdf docx markdown json ocr import daoru' },
  { id: 'nav-analyze', group: 'AI 优化', label: '要点诊断', hint: '关键词覆盖、量化率与 ATS 检查', to: '/analyze', icon: DataAnalysis, kw: 'ats match score zhenduan' },
  { id: 'nav-ai', group: 'AI 优化', label: 'AI 简历分析', hint: '针对目标岗位的招聘官深度报告', to: '/ai-analyze', icon: MagicStick, kw: 'ai analyze report fenxi' },
  { id: 'nav-agent', group: 'AI 优化', label: 'AI 智能体对话', hint: '与智能体流式对话直接改简历', to: '/agent', icon: ChatDotRound, kw: 'agent chat stream duihua' },
  { id: 'nav-interview', group: 'AI 优化', label: 'AI 模拟面试官', hint: '多轮追问演练、STAR 评分与面经归档', to: '/interview', icon: Microphone, kw: 'mock interview star mianshi' },
  { id: 'nav-board', group: '求职管理', label: '投递看板', hint: '按阶段追踪求职进度', to: '/board', icon: Suitcase, kw: 'board kanban toudi' },
  { id: 'nav-jobs', group: '求职管理', label: '岗位库', hint: '管理 JD、按简历排序与小书签抓取', to: '/jobs', icon: Briefcase, kw: 'jobs jd bookmarklet gangwei' },
  { id: 'nav-search', group: '求职管理', label: '全文检索', hint: '检索简历与版本快照正文', to: '/search', icon: Search, kw: 'search fts5 jiansuo' },
  { id: 'nav-settings', group: '系统', label: '系统设置', hint: '配置 LLM、Embedding、OCR 与备份', to: '/settings', icon: Setting, kw: 'settings llm key backup shezhi' },
]

async function ensureResumes() {
  if (loadedResumes) return
  loadedResumes = true
  const res = await api('/api/resumes?limit=50')
  if (res.ok && Array.isArray(res.data)) resumes.value = res.data
}

const items = computed(() => {
  const q = query.value.trim().toLowerCase()
  const resumeCmds = resumes.value.map((r) => ({
    id: `res-${r.id}`,
    group: '我的简历',
    label: r.title || `简历 #${r.id}`,
    hint: `${r.owner_name || '未填姓名'} · 更新于 ${String(r.updated_at || '').slice(0, 10)}`,
    to: `/resumes/${r.id}`,
    icon: Document,
    kw: `${r.title || ''} ${r.owner_name || ''} ${(r.tags || []).join(' ')}`,
  }))

  const all = [...NAV_COMMANDS, ...resumeCmds]
  if (!q) return [...resumeCmds.slice(0, 3), ...NAV_COMMANDS].slice(0, 14)

  const hits = all.filter((it) =>
    `${it.label} ${it.hint} ${it.group} ${it.kw}`.toLowerCase().includes(q),
  )
  const entityMeta = {
    resume: { group: '检索 · 简历', icon: Document },
    version: { group: '检索 · 版本', icon: DocumentCopy },
    job: { group: '检索 · 岗位', icon: Briefcase },
    application: { group: '检索 · 投递', icon: Suitcase },
  }
  for (const r of remoteHits.value) {
    const meta = entityMeta[r.entity] || entityMeta.resume
    hits.push({
      id: `fts-${r.entity}-${r.ref_id}`,
      group: meta.group,
      label: r.title || `#${r.ref_id}`,
      hint: stripHtml(r.snippet) || r.subtitle || '',
      to: linkToRoute(r.link),
      icon: meta.icon,
      kw: '',
    })
  }
  hits.push({
    id: 'full-search',
    group: '全文检索',
    label: `全局检索「${query.value.trim()}」（简历 / 版本 / 岗位 / 投递）`,
    hint: '打开全文检索页查看全部高亮命中片段',
    to: { path: '/search', query: { q: query.value.trim() } },
    icon: Search,
    kw: '',
  })
  return hits.slice(0, 16)
})

watch(items, () => {
  activeIdx.value = 0
})

watch(
  () => props.modelValue,
  async (open) => {
    if (open) {
      query.value = ''
      activeIdx.value = 0
      ensureResumes()
      await nextTick()
      inputRef.value && inputRef.value.focus && inputRef.value.focus()
    }
  },
)

function close() {
  emit('update:modelValue', false)
}

function selectItem(item) {
  if (!item) return
  close()
  router.push(item.to)
}

function onInputKeydown(e) {
  const list = items.value
  if (!list.length) return
  if (e.key === 'ArrowDown') {
    e.preventDefault()
    activeIdx.value = (activeIdx.value + 1) % list.length
  } else if (e.key === 'ArrowUp') {
    e.preventDefault()
    activeIdx.value = (activeIdx.value - 1 + list.length) % list.length
  } else if (e.key === 'Enter') {
    e.preventDefault()
    selectItem(list[activeIdx.value])
  }
}

function onGlobalKey(e) {
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
    e.preventDefault()
    emit('update:modelValue', !props.modelValue)
  }
}

onMounted(() => window.addEventListener('keydown', onGlobalKey))
onUnmounted(() => window.removeEventListener('keydown', onGlobalKey))
</script>

<template>
  <el-dialog
    :model-value="modelValue"
    width="min(560px, 92vw)"
    :show-close="false"
    class="cmd-dialog"
    align-center
    append-to-body
    @update:model-value="emit('update:modelValue', $event)"
  >
    <div class="cmd-wrap">
      <div class="cmd-input-row">
        <el-input
          ref="inputRef"
          v-model="query"
          size="large"
          clearable
          :prefix-icon="Search"
          placeholder="搜索页面、简历名称，或输入关键词全文检索…"
          class="cmd-el-input"
          @keydown="onInputKeydown"
        />
        <el-button size="small" text bg class="cmd-esc-btn" @click="close">ESC</el-button>
      </div>

      <el-scrollbar max-height="360px">
        <el-empty v-if="items.length === 0" :image-size="56" description="没有匹配的功能或简历" />
        <div v-else class="cmd-list" role="listbox">
          <div
            v-for="(item, idx) in items"
            :key="item.id"
            role="option"
            :aria-selected="idx === activeIdx"
            class="cmd-item"
            :class="{ 'is-active': idx === activeIdx }"
            @mouseenter="activeIdx = idx"
            @click="selectItem(item)"
          >
            <span class="cmd-icon">
              <el-icon :size="15"><component :is="item.icon" /></el-icon>
            </span>
            <span class="cmd-copy">
              <span class="cmd-label">{{ item.label }}</span>
              <span class="cmd-hint">{{ item.hint }}</span>
            </span>
            <el-tag size="small" type="info" effect="plain" class="cmd-group">
              {{ item.group }}
            </el-tag>
            <el-icon v-show="idx === activeIdx" class="cmd-enter-icon"><Right /></el-icon>
          </div>
        </div>
      </el-scrollbar>

      <div class="cmd-foot">
        <span><kbd>↑</kbd><kbd>↓</kbd> 选择</span>
        <span><kbd>Enter</kbd> 打开</span>
        <span><kbd>Ctrl</kbd>+<kbd>K</kbd> 随时唤起</span>
      </div>
    </div>
  </el-dialog>
</template>

<style scoped>
.cmd-wrap {
  display: flex;
  flex-direction: column;
}

.cmd-input-row {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 10px 14px;
  border-bottom: 1px solid var(--c-line-soft);
}

.cmd-el-input :deep(.el-input__wrapper) {
  box-shadow: none !important;
  background: transparent;
  padding: 2px 6px;
}

.cmd-el-input :deep(.el-input__prefix-inner) {
  color: var(--c-brand);
  font-size: 16px;
}

.cmd-esc-btn {
  font-family: var(--font-mono);
  font-size: 11px;
  height: 26px;
  padding: 0 8px;
}

.cmd-list {
  padding: 8px;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.cmd-item {
  width: 100%;
  display: flex;
  align-items: center;
  gap: 11px;
  padding: 9px 11px;
  border-radius: 10px;
  text-align: left;
  cursor: pointer;
  transition: background 0.12s ease;
}

.cmd-item.is-active {
  background: var(--c-brand-soft);
}

.cmd-icon {
  width: 30px;
  height: 30px;
  flex: 0 0 30px;
  border-radius: 8px;
  display: grid;
  place-items: center;
  background: var(--c-surface-3);
  color: var(--c-ink-soft);
}

.cmd-item.is-active .cmd-icon {
  background: var(--bg-panel-solid);
  color: var(--accent-fg);
  box-shadow: var(--shadow-xs);
}

.cmd-copy {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 1px;
}

.cmd-label {
  font-size: 13.5px;
  font-weight: 600;
  color: var(--c-ink);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.cmd-hint {
  font-size: 11.5px;
  color: var(--c-ink-faint);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.cmd-group {
  flex: none;
}

.cmd-item.is-active .cmd-group {
  border-color: var(--c-brand-line);
  background: var(--bg-panel-solid);
  color: var(--accent-fg);
}

.cmd-enter-icon {
  color: var(--c-brand);
  font-size: 14px;
  flex: none;
}

.cmd-foot {
  display: flex;
  align-items: center;
  gap: 16px;
  padding: 9px 16px;
  border-top: 1px solid var(--c-line-soft);
  background: var(--c-surface-2);
  border-radius: 0 0 var(--radius-lg) var(--radius-lg);
  font-size: 11.5px;
  color: var(--c-ink-faint);
}

.cmd-foot kbd {
  font-family: var(--font-mono);
  font-size: 10px;
  padding: 1px 5px;
  margin-right: 3px;
  border-radius: 4px;
  background: var(--bg-panel-solid);
  border: 1px solid var(--border);
  color: var(--fg-secondary);
}
</style>

<style>
.cmd-dialog .el-dialog__header {
  display: none;
}

.cmd-dialog .el-dialog__body {
  padding: 0;
}
</style>
