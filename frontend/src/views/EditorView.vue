<script setup>
// 现代组件化简历编辑器：结构化编辑 + 自动同步 JSON 面板 + 脏状态保护（Ctrl+S / 路由离开拦截）
import { computed, nextTick, onMounted, onUnmounted, reactive, ref, watch } from 'vue'
import { onBeforeRouteLeave, onBeforeRouteUpdate, useRoute, useRouter } from 'vue-router'
import { ElMessageBox } from 'element-plus/es/components/message-box/index'
import {
  Check,
  DataAnalysis,
  Document,
  DocumentCopy,
  EditPen,
  Refresh,
  RefreshLeft,
  Switch,
  WarningFilled,
} from '@element-plus/icons-vue'

import { api } from '../api'
import PageHeader from '../components/PageHeader.vue'
import { clearResumeUpdatedHandler, setResumeUpdatedHandler, toast } from '../stores/tasks'
import EditorProfileForm from './editor/EditorProfileForm.vue'
import EditorSidebar from './editor/EditorSidebar.vue'
import EditorVersionsCard from './editor/EditorVersionsCard.vue'
import VersionDiffDialog from './editor/VersionDiffDialog.vue'

const route = useRoute()
const router = useRouter()

let uidSeed = 1
const nextUid = () => `u-${Date.now()}-${uidSeed++}`

const loading = ref(false)
const saving = ref(false)
const savingVersion = ref(false)
const analyzeDialog = ref(false)
const preparingAnalysis = ref(false)
const aiStaleVisible = ref(false)
const revisionConflict = ref(false)
const currentId = ref(null)
const loadedVersion = ref(null)
const resumeMeta = ref({})

const form = reactive({ title: '我的简历', lang: 'zh', tags: '' })
const mainTab = ref('form')
const activeTab = ref('basics')

const isDirty = ref(false)
const jsonUnapplied = ref(false)
const hasDraft = computed(() => isDirty.value || jsonUnapplied.value)
const hasMetaChanges = computed(() => {
  const original = resumeMeta.value
  return form.title !== original.title || form.lang !== original.lang || form.tags !== (original.tags || []).join('，')
})
let suppressDirty = false
let editSequence = 0
let loadSequence = 0
let versionLoadSequence = 0
let navigatingAfterSave = false

function emptyProfile() {
  return {
    basics: { name: '', headline: '', email: '', phone: '', city: '', links: [], photo: '', extra: [] },
    summary: '',
    experiences: [],
    projects: [],
    education: [],
    certificates: [],
    skills: [],
    awards: [],
    languages: [],
    custom: [],
  }
}

const profile = reactive(emptyProfile())

function ensureEntry(it, kind) {
  const e = { ...it, _uid: it._uid || nextUid() }
  for (const k of ['company', 'title', 'location', 'start', 'end', 'summary']) {
    e[k] = e[k] == null || typeof e[k] === 'object' ? (e[k] == null ? '' : String(JSON.stringify(e[k]))) : String(e[k])
  }
  if (kind === 'education') {
    for (const k of ['degree', 'gpa']) e[k] = e[k] == null ? '' : String(e[k])
    e.courses = Array.isArray(e.courses) ? e.courses.map((x) => (x == null ? '' : String(x))) : []
  }
  if (kind === 'projects') {
    e.role = e.role == null ? '' : String(e.role)
    e.link = e.link == null ? '' : String(e.link)
  }
  e.bullets = Array.isArray(e.bullets)
    ? e.bullets.map((x) =>
        typeof x === 'string' ? x : x && typeof x === 'object' ? String(x.text || x.content || '') : String(x ?? ''),
      )
    : []
  e.tags = Array.isArray(e.tags) ? e.tags.map((x) => (x == null ? '' : String(x))) : []
  return e
}

function ensureProfileShape(p) {
  const b = p.basics && typeof p.basics === 'object' && !Array.isArray(p.basics) ? p.basics : (p.basics = {})
  for (const k of ['name', 'headline', 'email', 'phone', 'city', 'photo']) {
    b[k] = b[k] == null || typeof b[k] === 'object' ? '' : String(b[k])
  }
  b.links = Array.isArray(b.links)
    ? b.links
        .filter((l) => l && typeof l === 'object')
        .map((l) => ({ _uid: l._uid || nextUid(), label: String(l.label ?? ''), url: String(l.url ?? '') }))
    : []
  b.extra = Array.isArray(b.extra) ? b.extra.map((x) => (x == null ? '' : String(x))) : []
  p.summary = p.summary == null || typeof p.summary === 'object' ? '' : String(p.summary)

  for (const kind of ['experiences', 'projects', 'education']) {
    p[kind] = Array.isArray(p[kind])
      ? p[kind].filter((it) => it && typeof it === 'object').map((it) => ensureEntry(it, kind))
      : []
  }
  for (const k of ['certificates', 'awards']) {
    p[k] = Array.isArray(p[k]) ? p[k].map((x) => (x == null ? '' : String(x))) : []
  }
  p.skills = Array.isArray(p.skills)
    ? p.skills
        .filter((g) => g && typeof g === 'object')
        .map((g) => ({
          _uid: g._uid || nextUid(),
          group: String(g.group ?? ''),
          items: Array.isArray(g.items) ? g.items.map((x) => (x == null ? '' : String(x))) : [],
        }))
    : []
  p.languages = Array.isArray(p.languages)
    ? p.languages
        .filter((l) => l && typeof l === 'object')
        .map((l) => ({ name: String(l.name ?? ''), level: String(l.level ?? '') }))
    : []
  p.custom = Array.isArray(p.custom)
    ? p.custom
        .filter((c) => c && typeof c === 'object')
        .map((c) => ({
          _uid: c._uid || nextUid(),
          heading: String(c.heading ?? ''),
          items: Array.isArray(c.items) ? c.items.map((x) => (x == null ? '' : String(x))) : [],
        }))
    : []
  return p
}

function splitLines(v) {
  return String(v || '')
    .split('\n')
    .map((s) => s.trim())
    .filter(Boolean)
}

function splitList(v) {
  return String(v || '')
    .split(/[，,、/]+/)
    .map((s) => s.trim())
    .filter(Boolean)
}

function joinLines(arr) {
  return (arr || []).join('\n')
}

function draftText(it, field, mode) {
  const draft = it['_draft_' + field]
  if (draft !== undefined) return draft
  const val = it[field]
  return mode === 'lines' ? joinLines(val) : (val || []).join('、')
}

function setDraftText(it, field, text) {
  it['_draft_' + field] = text
  if (!suppressDirty) isDirty.value = true
}

function commitDraftText(it, field, mode) {
  const key = '_draft_' + field
  if (it[key] === undefined) return
  const text = it[key]
  delete it[key]
  it[field] = mode === 'lines' ? splitLines(text) : splitList(text)
}

function commitAllDrafts() {
  for (const key of ['experiences', 'projects', 'education']) {
    for (const it of profile[key] || []) {
      commitDraftText(it, 'bullets', 'lines')
      commitDraftText(it, 'courses', 'list')
      commitDraftText(it, 'tags', 'list')
    }
  }
  for (const g of profile.skills || []) commitDraftText(g, 'items', 'list')
  for (const c of profile.custom || []) commitDraftText(c, 'items', 'lines')
}

function parseLanguagesText(raw) {
  return String(raw || '')
    .split('\n')
    .map((s) => s.trim())
    .filter(Boolean)
    .map((line) => {
      const m = line.match(/^(.+?)[（(](.+?)[)）]$/)
      return m ? { name: m[1].trim(), level: m[2].trim() } : { name: line, level: '' }
    })
}

function serializeProfilePayload() {
  const snap = JSON.parse(
    JSON.stringify(profile, (k, v) => (k.startsWith('_uid') || k.startsWith('_draft_') ? undefined : v)),
  )
  for (const key of ['experiences', 'projects', 'education']) {
    const srcList = profile[key] || []
    const dstList = snap[key] || []
    for (let i = 0; i < srcList.length && i < dstList.length; i++) {
      const src = srcList[i]
      if (src._draft_bullets !== undefined) dstList[i].bullets = splitLines(src._draft_bullets)
      if (src._draft_courses !== undefined) dstList[i].courses = splitList(src._draft_courses)
      if (src._draft_tags !== undefined) dstList[i].tags = splitList(src._draft_tags)
    }
  }
  for (let i = 0; i < (profile.skills || []).length && i < (snap.skills || []).length; i++) {
    if (profile.skills[i]._draft_items !== undefined) {
      snap.skills[i].items = splitList(profile.skills[i]._draft_items)
    }
  }
  for (let i = 0; i < (profile.custom || []).length && i < (snap.custom || []).length; i++) {
    if (profile.custom[i]._draft_items !== undefined) {
      snap.custom[i].items = splitLines(profile.custom[i]._draft_items)
    }
  }
  snap.certificates = splitLines(certsText.value)
  snap.awards = splitLines(awardsText.value)
  snap.languages = parseLanguagesText(langsText.value)
  return snap
}

function cleanProfilePayload() {
  const prevSuppress = suppressDirty
  suppressDirty = true
  try {
    commitAllDrafts()
    profile.certificates = splitLines(certsText.value)
    profile.awards = splitLines(awardsText.value)
    profile.languages = parseLanguagesText(langsText.value)
  } finally {
    suppressDirty = prevSuppress
  }
  return serializeProfilePayload()
}

const certsText = ref('')
const awardsText = ref('')
const langsText = ref('')
const jsonText = ref('')

function syncFormTexts() {
  certsText.value = joinLines(profile.certificates)
  awardsText.value = joinLines(profile.awards)
  langsText.value = (profile.languages || []).map((l) => (l.level ? `${l.name}（${l.level}）` : l.name)).join('\n')
  jsonText.value = JSON.stringify(serializeProfilePayload(), null, 2)
  jsonUnapplied.value = false
}

function applyProfile(next, { markDirty = false } = {}) {
  suppressDirty = true
  ensureProfileShape(next)
  for (const k of Object.keys(profile)) delete profile[k]
  Object.assign(profile, next)
  syncFormTexts()
  nextTick(() => {
    suppressDirty = false
    if (markDirty) {
      isDirty.value = true
      editSequence += 1
    }
  })
}

watch(
  [form, profile, certsText, awardsText, langsText],
  () => {
    if (!suppressDirty) {
      isDirty.value = true
      editSequence += 1
    }
  },
  { deep: true },
)

watch(mainTab, (tab) => {
  if (tab === 'json' && !jsonUnapplied.value) {
    jsonText.value = JSON.stringify(serializeProfilePayload(), null, 2)
  }
})

function applyJson() {
  let data
  try {
    data = JSON.parse(jsonText.value)
  } catch (e) {
    toast('JSON 解析失败：' + (e && e.message ? e.message : e), 'err')
    return
  }
  if (!data || typeof data !== 'object' || Array.isArray(data)) {
    toast('JSON 根节点必须是对象', 'err')
    return
  }
  applyProfile(data, { markDirty: true })
  toast('JSON 已应用（记得保存）', 'ok')
}

/* ---------------- 加载 / 保存 ---------------- */

const saveHint = ref('')
const stats = ref(null)
const events = ref([])
const versions = ref([])
const templates = ref([])

const versionName = ref('')
const verTemplate = ref('cn_pro')
const verLang = ref('zh')

const exporting = ref(false)
const exportResult = ref(null)
const expTemplate = ref('cn_pro')
const expLang = ref('zh')
const saveOnExport = ref(false)

const jdText = ref('')
const keepRatio = ref(0.7)
const tailorApply = ref(false)
const tailoring = ref(false)
const tailorResult = ref(null)

function splitTags(v) {
  return String(v || '')
    .split(/[，,]/)
    .map((s) => s.trim())
    .filter(Boolean)
}

function resetToNew() {
  loadSequence += 1
  loading.value = false
  revisionConflict.value = false
  aiStaleVisible.value = false
  suppressDirty = true
  currentId.value = null
  loadedVersion.value = null
  resumeMeta.value = {}
  form.title = '我的简历'
  form.lang = 'zh'
  form.tags = ''
  applyProfile(emptyProfile())
  stats.value = null
  events.value = []
  versions.value = []
  saveHint.value = ''
  exportResult.value = null
  tailorResult.value = null
  versionName.value = ''
  saveOnExport.value = false
  expTemplate.value = 'cn_pro'
  expLang.value = 'zh'
  isDirty.value = false
}

async function loadResume(id, { versionId = null } = {}) {
  const sequence = ++loadSequence
  analyzeDialog.value = false
  tailorResult.value = null
  exportResult.value = null
  saveHint.value = ''
  loading.value = true
  const res = await api('/api/resumes/' + encodeURIComponent(id))
  if (sequence !== loadSequence) return false
  if (!res.ok) {
    loading.value = false
    toast(res.error || '简历加载失败', 'err')
    return false
  }
  const item = res.data
  let version = null
  if (versionId) {
    const snapshot = await api('/api/versions/' + encodeURIComponent(versionId))
    if (sequence !== loadSequence) return false
    if (snapshot.ok && snapshot.data.resume_id === item.id) {
      version = snapshot.data
    } else {
      toast((snapshot.error || '该版本不属于当前简历') + '，已返回主简历', 'err')
      loading.value = false
      await router.replace({ query: { ...route.query, version: undefined } })
      return false
    }
  }
  loading.value = false
  suppressDirty = true
  currentId.value = item.id
  loadedVersion.value = version
  resumeMeta.value = item
  revisionConflict.value = false
  aiStaleVisible.value = false
  form.title = item.title || ''
  form.lang = item.lang || 'zh'
  form.tags = (item.tags || []).join('，')
  applyProfile(version?.profile || item.profile || {})
  stats.value = item.stats || null
  const vs = Array.isArray(item.versions) ? item.versions : null
  if (vs) {
    versions.value = vs
  } else {
    await loadVersions()
  }
  const def = version || versions.value.find((v) => v.is_default) || versions.value[0]
  expTemplate.value = def?.template || 'cn_pro'
  expLang.value = def?.lang || form.lang
  verTemplate.value = version?.template || 'cn_pro'
  verLang.value = version?.lang || form.lang
  loadEvents()
  isDirty.value = false

  return true
}

async function loadTemplates() {
  const res = await api('/api/templates')
  if (res.ok) templates.value = (res.data && res.data.templates) || []
}

async function loadVersions() {
  if (!currentId.value) return
  const res = await api('/api/resumes/' + currentId.value + '/versions')
  if (res.ok) versions.value = Array.isArray(res.data) ? res.data : []
}

async function loadEvents() {
  if (!currentId.value) return
  const res = await api('/api/timeline?resume_id=' + encodeURIComponent(currentId.value))
  if (res.ok) events.value = Array.isArray(res.data) ? res.data : []
}

function canUseDraft() {
  if (saving.value || savingVersion.value || loading.value) return false
  if (jsonUnapplied.value) {
    toast('请先将 JSON 修改应用到表单', 'err')
    return false
  }
  if (route.params.id && String(currentId.value) !== String(route.params.id)) {
    toast('当前简历尚未成功载入', 'err')
    return false
  }
  return true
}

async function save({ silent = false } = {}) {
  if (!canUseDraft()) return null
  versionLoadSequence += 1
  saving.value = true
  const payload = cleanProfilePayload()
  await nextTick()
  const body = {
    title: form.title.trim() || '未命名简历',
    lang: form.lang,
    tags: splitTags(form.tags),
    profile: payload,
  }
  const resumeId = currentId.value
  const sequence = editSequence
  if (resumeId) body.expected_revision = resumeMeta.value.revision
  const res = resumeId
    ? await api('/api/resumes/' + resumeId, { method: 'PUT', body })
    : await api('/api/resumes', { method: 'POST', body })
  saving.value = false
  if (!res.ok) {
    if (res.code === 'revision_conflict') revisionConflict.value = true
    toast(res.error || '保存失败', 'err')
    return null
  }
  const item = res.data
  resumeMeta.value = item
  revisionConflict.value = false
  aiStaleVisible.value = false
  loadedVersion.value = null
  if (sequence === editSequence) isDirty.value = false
  saveHint.value = '已保存 ' + new Date().toLocaleTimeString()
  if (item.stats) stats.value = item.stats
  if (!silent) toast('已保存', 'ok')
  if (!resumeId || (route.query.version && !hasDraft.value)) {
    currentId.value = item.id
    navigatingAfterSave = true
    try {
      if (!resumeId) await router.replace('/resumes/' + item.id)
      else await router.replace({ query: { ...route.query, version: undefined } })
    } finally {
      navigatingAfterSave = false
    }
  }
  loadVersions()
  loadEvents()
  return item
}

// 版本只保存正文和版式。主简历的名称、语言和标签仍需单独保存。
async function saveVersion({ conflict = false } = {}) {
  if (!currentId.value || !canUseDraft()) return null
  const id = currentId.value
  const sequence = editSequence
  versionLoadSequence += 1
  const body = {
    name: conflict ? '冲突草稿 ' + new Date().toLocaleString() : versionName.value.trim() || '版本 ' + new Date().toLocaleString(),
    template: verTemplate.value,
    lang: verLang.value,
    profile: serializeProfilePayload(),
    custom_style: verTemplate.value === 'custom' ? loadedVersion.value?.custom_style : undefined,
  }
  savingVersion.value = true
  const res = await api('/api/resumes/' + id + '/versions', { method: 'POST', body })
  savingVersion.value = false
  if (!res.ok) {
    toast(res.error || '版本保存失败', 'err')
    return null
  }
  if (!conflict) versionName.value = ''
  loadVersions()
  loadEvents()
  if (sequence !== editSequence || jsonUnapplied.value || id !== currentId.value) {
    toast('版本已保存，之后的修改仍在编辑器中，请核对后继续', 'info')
    return null
  }
  toast('已另存版本「' + res.data.name + '」，主简历未更改', 'ok')
  if (!conflict && !hasMetaChanges.value) {
    isDirty.value = false
    await selectVersion(res.data)
  }
  return res.data
}

// 冲突时把当前正文另存为草稿版本，不覆盖主简历。
async function keepDraftAsVersion() {
  await saveVersion({ conflict: true })
}

async function selectVersion(version) {
  loadedVersion.value = version
  expTemplate.value = verTemplate.value = version.template || 'cn_pro'
  expLang.value = verLang.value = version.lang || form.lang
  saveHint.value = ''
  exportResult.value = null
  tailorResult.value = null
  if (String(route.query.version) !== String(version.id)) {
    await router.replace({ query: { ...route.query, version: String(version.id) } })
  }
}

async function loadVersionById(vid) {
  if (loading.value || saving.value || savingVersion.value || preparingAnalysis.value) return
  if (hasDraft.value) {
    try {
      await ElMessageBox.confirm('当前编辑器有未保存修改，载入历史版本将覆盖当前表单内容，确定继续？', '载入版本', {
        type: 'warning',
        confirmButtonText: '继续载入',
        cancelButtonText: '取消',
      })
    } catch {
      return
    }
  }
  const loadedResumeId = currentId.value
  const sequence = loadSequence
  const draftSequence = editSequence
  const pendingJson = jsonUnapplied.value ? jsonText.value : null
  const versionSequence = ++versionLoadSequence
  const res = await api('/api/versions/' + vid)
  if (sequence !== loadSequence || loadedResumeId !== currentId.value || versionSequence !== versionLoadSequence) return
  if (draftSequence !== editSequence || pendingJson !== (jsonUnapplied.value ? jsonText.value : null)) {
    toast('草稿刚刚有变化，请重新确认是否载入历史版本', 'info')
    return
  }
  if (!res.ok) {
    toast(res.error || '版本加载失败', 'err')
    return
  }
  const v = res.data || {}
  if (v.resume_id !== loadedResumeId) {
    toast('该版本不属于当前简历', 'err')
    return
  }
  applyProfile(v.profile || {})
  form.title = resumeMeta.value.title || ''
  form.lang = resumeMeta.value.lang || 'zh'
  form.tags = (resumeMeta.value.tags || []).join('，')
  isDirty.value = false
  await selectVersion(v)
  toast(`已载入版本「${v.name || '#' + vid}」`, 'ok')
}

async function setDefaultVersion(v) {
  const res = await api('/api/versions/' + v.id, { method: 'PUT', body: { is_default: true } })
  if (!res.ok) {
    toast(res.error || '设置默认版本失败', 'err')
    return
  }
  toast('已设为默认版本', 'ok')
  loadVersions()
}

async function deleteVersion(v) {
  try {
    await ElMessageBox.confirm(`删除版本「${v.name || ''}」？`, '删除版本', {
      type: 'warning',
      confirmButtonText: '删除',
      cancelButtonText: '取消',
    })
  } catch {
    return
  }
  const res = await api('/api/versions/' + v.id, { method: 'DELETE' })
  if (!res.ok) {
    toast(res.error || '删除失败', 'err')
    return
  }
  toast('已删除版本', 'ok')
  loadVersions()
}

function exportVersionFile(v, fmt) {
  toast('正在生成 ' + fmt.toUpperCase() + '…')
  window.open('/api/versions/' + v.id + '/export?fmt=' + fmt, '_blank', 'noopener,noreferrer')
}

const diffOpen = ref(false)
const diffInitialLeft = ref('')
const diffDraftSnapshot = ref(null)
const translating = ref(false)

async function doTranslate(targetLang) {
  const saved = currentId.value ? null : await save({ silent: true })
  const id = currentId.value || (saved && saved.id)
  if (!id || translating.value) {
    if (!id) toast('请先保存简历后再执行互译', 'err')
    return
  }
  translating.value = true
  const res = await api(`/api/resumes/${id}/translate`, {
    method: 'POST',
    body: {
      target_lang: targetLang,
      profile: serializeProfilePayload(),
      save_version: true,
      use_llm: true,
    },
    timeout: 150000,
  })
  translating.value = false
  if (!res.ok) {
    toast(res.error || '互译失败', 'err')
    return
  }
  await loadVersions()
  loadEvents()
  const ver = res.data && res.data.version
  const warnText = (res.data && res.data.warnings && res.data.warnings[0]) || ''
  if (ver) {
    toast(`已生成${targetLang === 'en' ? '英文' : '中文'}版本「${ver.name}」${warnText ? '（' + warnText + '）' : ''}`, 'ok')
    await loadVersionById(ver.id)
  }
}

function openVersionDiff(ver) {
  diffDraftSnapshot.value = serializeProfilePayload()
  diffInitialLeft.value = ver && ver.id ? String(ver.id) : ''
  diffOpen.value = true
}

function onMergeDiffSection({ key, label, value, sourceLabel }) {
  const next = cleanProfilePayload()
  next[key] = JSON.parse(JSON.stringify(value ?? (Array.isArray(next[key]) ? [] : '')))
  applyProfile(next, { markDirty: true })
  diffDraftSnapshot.value = cleanProfilePayload()
  toast(`已将「${sourceLabel}」的「${label}」模块合并到编辑器草稿，保存后生效`, 'ok')
}

async function doExport(kind) {
  if (saveOnExport.value && !currentId.value) {
    toast('「同时保存命名版本」需要先保存简历', 'err')
    return
  }
  const body = {
    resume_id: currentId.value,
    profile: serializeProfilePayload(),
    template: expTemplate.value,
    lang: expLang.value,
    custom_style: expTemplate.value === 'custom' ? loadedVersion.value?.custom_style : undefined,
  }
  if (saveOnExport.value) {
    body.save_version = true
    body.version_name = versionName.value.trim() || '导出 ' + new Date().toLocaleString()
  }
  exporting.value = true
  exportResult.value = null
  const res = await api('/api/export/' + kind, { method: 'POST', body })
  exporting.value = false
  if (!res.ok) {
    toast(res.error || '导出失败', 'err')
    return
  }
  exportResult.value = res.data
  toast(kind.toUpperCase() + ' 导出完成', 'ok')
  if (res.data && res.data.version) loadVersions()
  loadEvents()
}

async function doTailor() {
  const jd = jdText.value.trim()
  if (!jd) {
    toast('请先粘贴岗位 JD', 'err')
    return
  }
  let id = currentId.value
  if (!id) {
    const saved = await save({ silent: true })
    id = saved && saved.id
  }
  if (!id) {
    toast('请先保存简历', 'err')
    return
  }
  if (!canUseDraft()) return
  const keep = Math.min(1, Math.max(0.3, Number(keepRatio.value) || 0.7))
  const sequence = editSequence
  tailoring.value = true
  tailorResult.value = null
  // 直接使用当前编辑器内容（含草稿 / 预览版本），不先覆盖主简历。
  const res = await api('/api/resumes/' + id + '/tailor', {
    method: 'POST',
    body: { jd_text: jd, keep_ratio: keep, profile: serializeProfilePayload() },
  })
  tailoring.value = false
  if (!res.ok) {
    toast(res.error || '裁剪失败', 'err')
    return
  }
  tailorResult.value = res.data
  toast(`匹配分 ${res.data.match_before} → ${res.data.match_after}`, 'ok')
  if (tailorApply.value) {
    if (sequence !== editSequence) {
      toast('裁剪期间草稿又有修改，请核对后再应用裁剪结果', 'info')
      return
    }
    applyProfile(res.data.profile || {}, { markDirty: true })
    toast('裁剪结果已回填到编辑器，保存后生效', 'ok')
  }
}

async function navigateToAnalyze(versionId = '') {
  if (jdText.value.trim()) sessionStorage.setItem('pendingJd', jdText.value.trim())
  const query = { resume_id: currentId.value }
  if (versionId) query.version_id = String(versionId)
  navigatingAfterSave = true
  try {
    await router.push({ path: '/analyze', query })
  } finally {
    navigatingAfterSave = false
  }
}

async function goAnalyze() {
  if (preparingAnalysis.value || saving.value) return
  if (!currentId.value) {
    const saved = await save({ silent: true })
    if (!saved) return
    if (jdText.value.trim()) sessionStorage.setItem('pendingJd', jdText.value.trim())
    router.push({ path: '/analyze', query: { resume_id: saved.id } })
    return
  }
  if (hasDraft.value) {
    // 有未保存修改时不直接覆盖主简历，让用户选择用哪份内容诊断。
    analyzeDialog.value = true
    return
  }
  await navigateToAnalyze(loadedVersion.value?.id || '')
}

async function analyzeWithDraftVersion() {
  if (preparingAnalysis.value || !currentId.value) return
  if (!canUseDraft()) return
  preparingAnalysis.value = true
  const body = {
    name: '诊断快照 ' + new Date().toLocaleString(),
    template: verTemplate.value,
    lang: verLang.value,
    profile: serializeProfilePayload(),
  }
  const style = verTemplate.value === 'custom' ? loadedVersion.value?.custom_style : undefined
  if (style) body.custom_style = style
  const res = await api('/api/resumes/' + currentId.value + '/versions', { method: 'POST', body })
  preparingAnalysis.value = false
  if (!res.ok) {
    toast(res.error || '保存诊断版本失败', 'err')
    return
  }
  analyzeDialog.value = false
  await loadVersions()
  loadEvents()
  toast('已将当前内容另存为版本，主简历未更改', 'ok')
  await navigateToAnalyze(res.data.id)
}

async function analyzeAfterSaveMain() {
  if (saving.value) return
  analyzeDialog.value = false
  const saved = await save({ silent: true })
  if (!saved) return
  if (jdText.value.trim()) sessionStorage.setItem('pendingJd', jdText.value.trim())
  router.push({ path: '/analyze', query: { resume_id: saved.id } })
}

/* ---------------- 快捷键 & 离开守卫 & AI 更新提醒 ---------------- */

function onKeydown(e) {
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 's') {
    e.preventDefault()
    if (!saving.value) save()
  }
}

function onBeforeUnload(e) {
  if (!hasDraft.value && !saving.value) return
  e.preventDefault()
  e.returnValue = ''
}

async function canReplaceDraft() {
  if (navigatingAfterSave) return true
  if (saving.value) {
    toast('简历正在保存，请稍候', 'info')
    return false
  }
  if (!hasDraft.value) return true
  try {
    await ElMessageBox.confirm('当前简历有尚未保存的改动，确定离开编辑器？', '未保存的修改', {
      type: 'warning',
      confirmButtonText: '放弃并离开',
      cancelButtonText: '留下继续编辑',
    })
    return true
  } catch {
    return false
  }
}

onBeforeRouteLeave(canReplaceDraft)
onBeforeRouteUpdate((to, from) => {
  if (to.params.id === from.params.id && to.query.version === from.query.version) return true
  return canReplaceDraft()
})

const onAiResumeUpdated = (msg) => {
  if (String(msg.resume_id) !== String(currentId.value)) return
  if (msg.source === 'ai_edit' || msg.source === 'ai_undo') aiStaleVisible.value = true
}

async function restoreMainResume() {
  if (!currentId.value) return
  if (route.query.version) {
    await router.replace({ query: { ...route.query, version: undefined } })
    return
  }
  if (await canReplaceDraft()) await loadResume(currentId.value)
}

watch(
  [() => route.params.id, () => route.query.version],
  ([id, version], [, previousVersion]) => {
    if (!id) resetToNew()
    else if (navigatingAfterSave && String(currentId.value) === String(id) && !version) return
    else if (String(currentId.value) !== String(id) || version !== previousVersion) {
      loadResume(id, { versionId: version })
    }
  },
)

onMounted(() => {
  setResumeUpdatedHandler(onAiResumeUpdated)
  window.addEventListener('keydown', onKeydown)
  window.addEventListener('beforeunload', onBeforeUnload)
  loadTemplates()
  const id = route.params.id
  if (id) loadResume(id, { versionId: route.query.version })
  else resetToNew()
})

onUnmounted(() => {
  loadSequence += 1
  clearResumeUpdatedHandler(onAiResumeUpdated)
  window.removeEventListener('keydown', onKeydown)
  window.removeEventListener('beforeunload', onBeforeUnload)
})

const headerSub = computed(() => {
  if (!currentId.value) return '填写结构化内容后保存，即可一键切换模板导出 PDF / Word'
  const parts = [`#${currentId.value}`]
  if (resumeMeta.value.updated_at) parts.push('最近更新 ' + String(resumeMeta.value.updated_at).replace('T', ' ').slice(0, 16))
  if (saveHint.value) parts.push(saveHint.value)
  return parts.join(' · ')
})
</script>

<template>
  <div class="spa-page editor-page">
    <PageHeader
      :title="currentId ? form.title || '未命名简历' : '新建简历'"
      :subtitle="headerSub"
      :icon="Document"
      :badge="hasDraft ? '有未保存修改' : ''"
      badge-type="warning"
    >
      <template #actions>
        <el-dropdown v-if="currentId" trigger="click" @command="doTranslate">
          <el-button :icon="Switch" :loading="translating">
            {{ translating ? '正在互译…' : '中英互译存版本' }}
          </el-button>
          <template #dropdown>
            <el-dropdown-menu>
              <el-dropdown-item command="en">翻译为地道英文版（存为 en_min 新版本）</el-dropdown-item>
              <el-dropdown-item command="zh">翻译为专业中文版（存为 cn_pro 新版本）</el-dropdown-item>
            </el-dropdown-menu>
          </template>
        </el-dropdown>
        <el-button :icon="DataAnalysis" @click="goAnalyze">要点诊断</el-button>
        <el-button type="primary" :icon="Check" :loading="saving" @click="save()">
          {{ saving ? '保存中…' : '保存简历' }}
        </el-button>
      </template>
    </PageHeader>

    <el-alert v-if="aiStaleVisible || revisionConflict" type="warning" show-icon :closable="false" class="mb-3">
      <template #title>
        <span v-if="revisionConflict">简历已在其他操作中更新。当前草稿已保留，请核对最新内容。</span>
        <span v-else>AI 智能体已更新这份简历。</span>
        <el-button size="small" type="primary" :icon="Refresh" class="ml-2" @click="restoreMainResume">
          载入最新内容
        </el-button>
        <el-button v-if="revisionConflict" size="small" :loading="savingVersion" @click="keepDraftAsVersion">
          另存正文为草稿版本
        </el-button>
        <el-button v-if="!revisionConflict" size="small" text @click="aiStaleVisible = false">忽略</el-button>
      </template>
    </el-alert>

    <el-alert v-if="loadedVersion" type="info" show-icon :closable="false" class="mb-3">
      <template #title>
        <span>当前预览的是历史版本快照「{{ loadedVersion.name }}」；点击「保存简历」将用该快照内容更新主简历。</span>
        <el-button size="small" text type="primary" :icon="RefreshLeft" class="ml-2" @click="restoreMainResume">
          恢复主简历内容
        </el-button>
      </template>
    </el-alert>

    <el-skeleton v-if="loading" :rows="10" animated />

    <el-row v-else :gutter="16" class="stack-row">
      <!-- 左侧主编辑区 -->
      <el-col :xs="24" :lg="16">
        <el-card shadow="never">
          <template #header>
            <div class="card-head">
              <el-icon><Document /></el-icon>
              <span>简历内容</span>
              <div class="head-spacer" />
              <span class="small muted">{{ profile.basics.name || '尚未填写姓名' }}</span>
            </div>
          </template>

          <el-form label-position="top">
            <el-row :gutter="12">
              <el-col :xs="24" :sm="10">
                <el-form-item label="简历名称">
                  <el-input v-model="form.title" placeholder="如：张三 · 高级后端工程师" />
                </el-form-item>
              </el-col>
              <el-col :xs="12" :sm="5">
                <el-form-item label="主要语言">
                  <el-select v-model="form.lang" style="width: 100%">
                    <el-option label="中文" value="zh" />
                    <el-option label="English" value="en" />
                  </el-select>
                </el-form-item>
              </el-col>
              <el-col :xs="12" :sm="9">
                <el-form-item label="分类标签（逗号分隔）">
                  <el-input v-model="form.tags" placeholder="后端, 架构, 校招" />
                </el-form-item>
              </el-col>
            </el-row>
          </el-form>

          <el-tabs v-model="mainTab" class="mt-1">
            <el-tab-pane name="form">
              <template #label>
                <span class="tab-label">
                  <el-icon><EditPen /></el-icon>
                  结构化编辑
                </span>
              </template>
              <EditorProfileForm
                v-model:active-tab="activeTab"
                v-model:certs-text="certsText"
                v-model:awards-text="awardsText"
                v-model:langs-text="langsText"
                :profile="profile"
                :next-uid="nextUid"
                :draft-text="draftText"
                :set-draft-text="setDraftText"
                :commit-draft-text="commitDraftText"
              />
            </el-tab-pane>

            <el-tab-pane name="json">
              <template #label>
                <span class="tab-label">
                  <el-icon><DocumentCopy /></el-icon>
                  JSON 源码
                </span>
              </template>
              <el-alert
                type="info"
                :closable="false"
                show-icon
                class="mb-3"
                title="切换到本页已自动同步最新表单内容；手动编辑后请点击「应用 JSON」再保存。"
              />
              <el-input v-model="jsonText" type="textarea" :rows="18" class="mono-input" @input="jsonUnapplied = true" />
              <div class="row mt-3">
                <el-button type="primary" plain :icon="Check" @click="applyJson">应用 JSON 到表单</el-button>
              </div>
            </el-tab-pane>
          </el-tabs>
        </el-card>
      </el-col>

      <!-- 右侧工具栏 -->
      <el-col :xs="24" :lg="8">
        <EditorSidebar
          v-model:exp-template="expTemplate"
          v-model:exp-lang="expLang"
          v-model:save-on-export="saveOnExport"
          v-model:jd-text="jdText"
          v-model:keep-ratio="keepRatio"
          v-model:tailor-apply="tailorApply"
          :stats="stats"
          :templates="templates"
          :exporting="exporting"
          :export-result="exportResult"
          :tailoring="tailoring"
          :tailor-result="tailorResult"
          :events="events"
          @export="doExport"
          @tailor="doTailor"
          @analyze="goAnalyze"
        />
      </el-col>
    </el-row>

    <!-- 底部版本管理 -->
    <div v-if="currentId" class="mt-4">
      <EditorVersionsCard
        v-model:version-name="versionName"
        v-model:ver-template="verTemplate"
        v-model:ver-lang="verLang"
        :versions="versions"
        :templates="templates"
        :saving-version="savingVersion"
        :active-version-id="loadedVersion && loadedVersion.id"
        @save-version="saveVersion"
        @load-version="(v) => loadVersionById(v.id)"
        @set-default="setDefaultVersion"
        @export-version="exportVersionFile"
        @delete-version="deleteVersion"
        @compare-version="openVersionDiff"
      />
    </div>

    <VersionDiffDialog
      v-if="currentId"
      v-model="diffOpen"
      :resume-id="currentId"
      :versions="versions"
      :draft-profile="diffDraftSnapshot"
      :initial-left="diffInitialLeft"
      @merge-section="onMergeDiffSection"
    />

    <el-dialog v-model="analyzeDialog" title="选择用于诊断的内容" width="min(500px, 94vw)" append-to-body>
      <p class="small">主简历不会被修改。</p>
      <p class="small muted mt-2">
        当前编辑器有{{ loadedVersion ? '预览中的历史版本「' + loadedVersion.name + '」' : '' }}{{ loadedVersion && hasDraft ? '和' : '' }}{{ hasDraft ? '未保存的修改' : '' }}。请选择诊断使用的内容：
      </p>
      <template #footer>
        <el-button @click="analyzeDialog = false">取消</el-button>
        <el-button :loading="preparingAnalysis" @click="analyzeWithDraftVersion">另存为版本并诊断</el-button>
        <el-button type="primary" :loading="saving" @click="analyzeAfterSaveMain">保存到主简历并诊断</el-button>
      </template>
    </el-dialog>

    <!-- 吸底保存操作栏 -->
    <div class="sticky-save-bar">
      <div class="bar-left">
        <el-tag v-if="hasDraft" type="warning" effect="light" round>
          <el-icon><WarningFilled /></el-icon>
          有未保存修改
        </el-tag>
        <span v-else class="small muted">{{ saveHint || '按 Ctrl+S 可随时快速保存' }}</span>
      </div>
      <div class="row">
        <el-button :icon="DataAnalysis" @click="goAnalyze">去诊断</el-button>
        <el-button type="primary" :icon="Check" :loading="saving" @click="save()">
          {{ saving ? '保存中…' : '保存简历' }}
        </el-button>
      </div>
    </div>
  </div>
</template>

<style scoped>
.tab-label {
  display: inline-flex;
  align-items: center;
  gap: 5px;
}

.mono-input :deep(textarea) {
  font-family: var(--font-mono);
  font-size: 12.5px;
}

.sticky-save-bar {
  position: sticky;
  bottom: 12px;
  z-index: 20;
  margin-top: 18px;
  padding: 12px 18px;
  border-radius: var(--radius-panel);
  background: color-mix(in srgb, var(--bg-canvas) 82%, transparent);
  backdrop-filter: blur(var(--blur-panel)) saturate(150%);
  -webkit-backdrop-filter: blur(var(--blur-panel)) saturate(150%);
  border: 1px solid var(--border);
  box-shadow: var(--inner-glow), var(--shadow);
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}
</style>
