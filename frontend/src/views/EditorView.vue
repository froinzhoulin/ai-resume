<script setup>
/* 简历编辑器（SPA 版）：结构化录入 + 版本 / 导出 / JD 裁剪。
 * 功能等价移植自旧 app/templates/editor.html + app/static/editor.js，
 * 差异：新建保存后 router.replace 跳转（不再整页 reload）；所有失败分支 toast。
 *
 * 本轮改造：视图层整体换成 Element Plus 组件（el-form / el-tabs / el-card /
 * el-table / el-collapse / el-progress / el-descriptions / el-popconfirm …），
 * 脚本逻辑、字段名与所有加固分支一字未改——含「应用 JSON」的类型守卫。 */
import { computed, onMounted, onUnmounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessageBox } from 'element-plus'
import {
  ArrowDown,
  ArrowUp,
  Check,
  Clock,
  DataAnalysis,
  Delete,
  Document,
  Download,
  Files,
  Finished,
  Histogram,
  MagicStick,
  Plus,
  Refresh,
  Star,
  Upload,
} from '@element-plus/icons-vue'

import { api } from '../api'
import { clearResumeUpdatedHandler, setResumeUpdatedHandler, toast } from '../stores/tasks'

const route = useRoute()
const router = useRouter()

const loading = ref(false)
const saving = ref(false)
const aiStaleVisible = ref(false)
const currentId = ref(null)
const resumeMeta = ref({})

const form = reactive({ title: '我的简历', lang: 'zh', tags: '' })
/* 外层页签：结构化 / JSON */
const mainTab = ref('form')
/* 内层分区：基本信息 / 经历 / 项目 / 教育 / 技能 */
const activeTab = ref('basics')

/* 照片：与旧版一致，方形裁剪 + 压成 JPEG data URL 存进 basics.photo */
const PHOTO_MAX = 400
const PHOTO_QUALITY = 0.92

/* ---------------- profile 结构 ---------------- */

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
  const e = { ...it }
  for (const k of ['company', 'title', 'location', 'start', 'end', 'summary']) {
    e[k] = e[k] == null || typeof e[k] === 'object' ? (e[k] == null ? '' : String(JSON.stringify(e[k]))) : String(e[k])
  }
  if (kind === 'education') {
    for (const k of ['degree', 'gpa']) e[k] = e[k] == null ? '' : String(e[k])
    if (!Array.isArray(e.courses)) e.courses = []
    e.courses = e.courses.map((x) => (x == null ? '' : String(x)))
  }
  if (kind === 'projects') {
    e.role = e.role == null ? '' : String(e.role)
    e.link = e.link == null ? '' : String(e.link)
  }
  if (!Array.isArray(e.bullets)) e.bullets = []
  e.bullets = e.bullets.map((x) =>
    typeof x === 'string' ? x : x && typeof x === 'object' ? String(x.text || x.content || '') : String(x == null ? '' : x),
  )
  if (!Array.isArray(e.tags)) e.tags = []
  e.tags = e.tags.map((x) => (x == null ? '' : String(x)))
  return e
}

/* 把任意来源（后端 / JSON 面板）的 profile 收敛成表单可安全绑定的形状 */
function ensureProfileShape(p) {
  const b = p.basics && typeof p.basics === 'object' && !Array.isArray(p.basics) ? p.basics : (p.basics = {})
  for (const k of ['name', 'headline', 'email', 'phone', 'city', 'photo']) {
    b[k] = b[k] == null || typeof b[k] === 'object' ? '' : String(b[k])
  }
  if (!Array.isArray(b.links)) b.links = []
  b.links = b.links
    .filter((l) => l && typeof l === 'object')
    .map((l) => ({ label: l.label == null ? '' : String(l.label), url: l.url == null ? '' : String(l.url) }))
  if (!Array.isArray(b.extra)) b.extra = []
  b.extra = b.extra.map((x) => (x == null ? '' : String(x)))
  p.summary = p.summary == null || typeof p.summary === 'object' ? '' : String(p.summary)
  for (const kind of ['experiences', 'projects', 'education']) {
    if (!Array.isArray(p[kind])) p[kind] = []
    p[kind] = p[kind].filter((it) => it && typeof it === 'object').map((it) => ensureEntry(it, kind))
  }
  for (const k of ['certificates', 'awards']) {
    if (!Array.isArray(p[k])) p[k] = []
    p[k] = p[k].map((x) => (x == null ? '' : String(x)))
  }
  if (!Array.isArray(p.skills)) p.skills = []
  p.skills = p.skills
    .filter((g) => g && typeof g === 'object')
    .map((g) => ({
      group: g.group == null ? '' : String(g.group),
      items: Array.isArray(g.items) ? g.items.map((x) => (x == null ? '' : String(x))) : [],
    }))
  if (!Array.isArray(p.languages)) p.languages = []
  p.languages = p.languages
    .filter((l) => l && typeof l === 'object')
    .map((l) => ({ name: l.name == null ? '' : String(l.name), level: l.level == null ? '' : String(l.level) }))
  if (!Array.isArray(p.custom)) p.custom = []
  p.custom = p.custom
    .filter((c) => c && typeof c === 'object')
    .map((c) => ({
      heading: c.heading == null ? '' : String(c.heading),
      items: Array.isArray(c.items) ? c.items.map((x) => (x == null ? '' : String(x))) : [],
    }))
  return p
}

/* 每行一条的文本域 <-> 数组 */
function splitLines(v) {
  return String(v || '')
    .split('\n')
    .map((s) => s.trim())
    .filter(Boolean)
}
/* 顿号 / 逗号 / 斜杠分隔的列表 */
function splitList(v) {
  return String(v || '')
    .split(/[，,、/]+/)
    .map((s) => s.trim())
    .filter(Boolean)
}
function joinLines(arr) {
  return (arr || []).join('\n')
}

/* 要点 / 课程 / 技术栈的文本域：不能「每次 input 就 split 再 join 回 model-value」——
 * splitLines 会 trim 掉行尾换行，el-input 又把 model-value 写回 DOM，
 * 结果用户每敲一个回车就被吃掉，第二条要点根本打不出来（核心录入不可用）。
 * 改为：输入时只更新本地草稿，失焦或保存时才解析成数组。 */
function entryText(it, field, sep) {
  const draft = it['_draft_' + field]
  if (draft !== undefined) return draft
  const val = it[field]
  return field === 'bullets' ? joinLines(val) : (val || []).join(sep)
}

function setEntryText(it, field, text) {
  it['_draft_' + field] = text
}

function commitEntryText(it, field) {
  const key = '_draft_' + field
  if (it[key] === undefined) return
  const text = it[key]
  delete it[key]
  it[field] = field === 'bullets' ? splitLines(text) : splitList(text)
}

function commitAllEntryTexts() {
  for (const key of ['experiences', 'projects', 'education']) {
    for (const it of profile[key] || []) {
      commitEntryText(it, 'bullets')
      commitEntryText(it, 'courses')
      commitEntryText(it, 'tags')
    }
  }
}

/* certificates / awards / languages 在表单里以多行文本编辑，保存时写回 profile */
const certsText = ref('')
const awardsText = ref('')
const langsText = ref('')
const jsonText = ref('')

function syncFormTexts() {
  certsText.value = joinLines(profile.certificates)
  awardsText.value = joinLines(profile.awards)
  langsText.value = (profile.languages || []).map((l) => (l.level ? l.name + '（' + l.level + '）' : l.name)).join('\n')
  jsonText.value = JSON.stringify(profile, null, 2)
}

function applyProfile(next) {
  ensureProfileShape(next)
  for (const k of Object.keys(profile)) delete profile[k]
  Object.assign(profile, next)
  syncFormTexts()
}

function collectAll() {
  // 先把各段的文本草稿解析成数组（覆盖「还没失焦就点保存」的情况）
  commitAllEntryTexts()
  profile.certificates = splitLines(certsText.value)
  profile.awards = splitLines(awardsText.value)
  profile.languages = String(langsText.value || '')
    .split('\n')
    .map((s) => s.trim())
    .filter(Boolean)
    .map((line) => {
      const m = line.match(/^(.+?)[（(](.+?)[)）]$/)
      return m ? { name: m[1].trim(), level: m[2].trim() } : { name: line, level: '' }
    })
  return profile
}

/* ---------------- 动态区块的增删 / 排序 ---------------- */

const ENTRY_FIELDS = {
  experiences: [
    { k: 'company', l: '公司 / 组织' },
    { k: 'title', l: '职位' },
    { k: 'location', l: '城市' },
    { k: 'start', l: '开始（2022.03）' },
    { k: 'end', l: '结束（空 = 至今）' },
  ],
  projects: [
    { k: 'company', l: '项目名称' },
    { k: 'role', l: '担任角色' },
    { k: 'link', l: '项目链接' },
    { k: 'start', l: '开始' },
    { k: 'end', l: '结束' },
  ],
  education: [
    { k: 'company', l: '学校' },
    { k: 'title', l: '专业' },
    { k: 'degree', l: '学历' },
    { k: 'start', l: '开始' },
    { k: 'end', l: '结束' },
    { k: 'gpa', l: 'GPA' },
  ],
}

/* 三类可重复条目共用一套渲染（经历 / 项目 / 教育），差异只体现在字段表上 */
const ENTRY_SECTIONS = [
  { id: 'exp', kind: 'experiences', add: '添加工作经历', empty: '还没有工作经历' },
  { id: 'proj', kind: 'projects', add: '添加项目经历', empty: '还没有项目经历' },
  { id: 'edu', kind: 'education', add: '添加教育经历', empty: '还没有教育经历' },
]

function addLink() {
  profile.basics.links.push({ label: '', url: '' })
}
function removeLink(i) {
  profile.basics.links.splice(i, 1)
}
function addExtra() {
  profile.basics.extra.push('')
}
function removeExtra(i) {
  profile.basics.extra.splice(i, 1)
}
function blankEntry(kind) {
  if (kind === 'education') return { company: '', title: '', degree: '', start: '', end: '', bullets: [], tags: [], courses: [] }
  if (kind === 'projects') return { company: '', role: '', start: '', end: '', bullets: [], tags: [] }
  return { company: '', title: '', start: '', end: '', bullets: [], tags: [] }
}
function addEntry(kind) {
  profile[kind].push(blankEntry(kind))
}
/* 删除确认由模板里的 el-popconfirm 负责（旧版是原生 confirm） */
function removeEntry(kind, i) {
  profile[kind].splice(i, 1)
}
function moveEntry(kind, i, delta) {
  const list = profile[kind]
  const to = i + delta
  if (to < 0 || to >= list.length) return
  const [it] = list.splice(i, 1)
  list.splice(to, 0, it)
}
function addSkill() {
  profile.skills.push({ group: '', items: [] })
}
function removeSkill(i) {
  profile.skills.splice(i, 1)
}
function addCustom() {
  profile.custom.push({ heading: '', items: [] })
}
function removeCustom(i) {
  profile.custom.splice(i, 1)
}

/* ---------------- 照片 ---------------- */

const photoFile = ref(null)
const photoStyle = computed(() => {
  const src = profile.basics.photo || ''
  if (!src) return {}
  // 与旧版同款转义，防止 url() 引号被内容截断
  return { backgroundImage: 'url("' + src.replace(/\\/g, '%5C').replace(/"/g, '%22') + '")' }
})

function pickPhoto() {
  if (photoFile.value) photoFile.value.click()
}

function cropToSquareDataUrl(img) {
  // 方形裁剪：横向居中、纵向从顶部 12% 处起（证件照的头通常在上方）
  const side = Math.min(img.naturalWidth, img.naturalHeight)
  const sx = Math.round((img.naturalWidth - side) / 2)
  const sy = Math.round((img.naturalHeight - side) * 0.12)
  const out = Math.min(PHOTO_MAX, side)
  const canvas = document.createElement('canvas')
  canvas.width = out
  canvas.height = out
  const ctx = canvas.getContext('2d')
  // JPEG 无透明通道，先铺白底，避免 PNG 透明区变黑
  ctx.fillStyle = '#ffffff'
  ctx.fillRect(0, 0, out, out)
  ctx.drawImage(img, sx, sy, side, side, 0, 0, out, out)
  return canvas.toDataURL('image/jpeg', PHOTO_QUALITY)
}

function onPhotoChange(ev) {
  const file = ev.target.files && ev.target.files[0]
  ev.target.value = '' // 允许重复选择同一个文件
  if (!file) return
  if (!/^image\//.test(file.type)) {
    toast('请选择图片文件', 'err')
    return
  }
  if (file.size > 12 * 1024 * 1024) {
    toast('图片过大（上限 12MB）', 'err')
    return
  }
  const reader = new FileReader()
  reader.onload = () => {
    const img = new Image()
    img.onload = () => {
      try {
        profile.basics.photo = cropToSquareDataUrl(img)
        toast('照片已就绪，保存后生效（约 ' + Math.round(profile.basics.photo.length / 1024) + 'KB）', 'ok')
      } catch (e) {
        toast('处理图片失败：' + (e && e.message ? e.message : e), 'err')
      }
    }
    img.onerror = () => toast('无法读取该图片', 'err')
    img.src = reader.result
  }
  reader.onerror = () => toast('读取文件失败', 'err')
  reader.readAsDataURL(file)
}

function removePhoto() {
  if (!profile.basics.photo) return
  profile.basics.photo = ''
  toast('已移除照片（记得保存）', 'ok')
}

/* ---------------- JSON 面板 ---------------- */

function refreshJson() {
  collectAll()
  jsonText.value = JSON.stringify(profile, null, 2)
}

function applyJson() {
  let data
  try {
    data = JSON.parse(jsonText.value)
  } catch (e) {
    toast('JSON 解析失败：' + (e && e.message ? e.message : e), 'err')
    return
  }
  // 类型守卫：非对象 / 数组直接报错中止，不清空表单
  if (!data || typeof data !== 'object' || Array.isArray(data)) {
    toast('JSON 根节点必须是对象', 'err')
    return
  }
  applyProfile(data)
  toast('JSON 已应用（记得保存）', 'ok')
}

/* ---------------- 加载 / 保存 ---------------- */

const saveHint = ref('')
const stats = ref(null)
const events = ref([])

function splitTags(v) {
  return String(v || '')
    .split(/[，,]/)
    .map((s) => s.trim())
    .filter(Boolean)
}

function resetToNew() {
  currentId.value = null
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
}

async function loadResume(id) {
  loading.value = true
  const res = await api('/api/resumes/' + encodeURIComponent(id))
  loading.value = false
  if (!res.ok) {
    toast(res.error || '简历加载失败', 'err')
    return
  }
  const item = res.data
  currentId.value = item.id
  resumeMeta.value = item
  form.title = item.title || ''
  form.lang = item.lang || 'zh'
  form.tags = (item.tags || []).join('，')
  applyProfile(item.profile || {})
  stats.value = item.stats || null
  const vs = Array.isArray(item.versions) ? item.versions : null
  if (vs) {
    versions.value = vs
    // 导出面板默认选默认版本的模板 / 语言（旧版由服务端预选）
    const def = vs.find((v) => v.is_default) || vs[0]
    if (def) {
      expTemplate.value = def.template || 'cn_pro'
      expLang.value = def.lang || form.lang
    }
  } else {
    loadVersions()
  }
  loadEvents()
}

async function loadEvents() {
  if (!currentId.value) return
  const res = await api('/api/timeline?resume_id=' + encodeURIComponent(currentId.value))
  if (!res.ok) {
    toast(res.error || '操作日志加载失败', 'err')
    events.value = []
    return
  }
  events.value = Array.isArray(res.data) ? res.data : []
}

async function save({ silent = false } = {}) {
  collectAll()
  const body = {
    title: form.title.trim() || '未命名简历',
    lang: form.lang,
    tags: splitTags(form.tags),
    profile,
  }
  saving.value = true
  const res = currentId.value
    ? await api('/api/resumes/' + currentId.value, { method: 'PUT', body })
    : await api('/api/resumes', { method: 'POST', body })
  saving.value = false
  if (!res.ok) {
    toast(res.error || '保存失败', 'err')
    return null
  }
  const item = res.data
  saveHint.value = '已保存 ' + new Date().toLocaleTimeString()
  if (item.stats) stats.value = item.stats
  if (!silent) toast('已保存', 'ok')
  if (!currentId.value) {
    // 新建：原地跳到编辑路由（SPA 内 replace，不整页 reload）
    currentId.value = item.id
    await router.replace('/resumes/' + item.id)
  }
  loadVersions()
  return item
}

async function goAnalyze() {
  const saved = await save({ silent: true })
  const id = currentId.value || (saved && saved.id)
  if (!id) {
    toast('请先保存简历', 'err')
    return
  }
  if (jdText.value.trim()) sessionStorage.setItem('pendingJd', jdText.value.trim())
  router.push({ path: '/analyze', query: { resume_id: id } })
}

/* 路由复用同一组件实例：new <-> :id 切换靠监听参数 */
watch(
  () => route.params.id,
  (v) => {
    if (v === undefined || v === null || v === '') resetToNew()
    else if (String(currentId.value) !== String(v)) loadResume(v)
  },
)

// AI 智能体改写简历时后端会广播 resume_updated；编辑页若开着同一份简历，
// 提示用户刷新，避免随后点「保存」用编辑器里的旧内容覆盖 AI 的修改。
const onAiResumeUpdated = (msg) => {
  if (String(msg.resume_id) !== String(currentId.value)) return
  // ai_edit：智能体改写；ai_undo：一键撤销恢复——两者都让编辑器内容过期
  if (msg.source === 'ai_edit' || msg.source === 'ai_undo') aiStaleVisible.value = true
}
onMounted(() => {
  setResumeUpdatedHandler(onAiResumeUpdated)
  loadTemplates()
  const id = route.params.id
  if (id) loadResume(id)
  else resetToNew()
})
// 卸载时注销处理器，不让全局槽位持有已卸载组件的闭包。
// 回到编辑页时 onMounted 会重新载入最新内容（已含 AI 修改），无需补发过期提示。
onUnmounted(() => clearResumeUpdatedHandler(onAiResumeUpdated))

async function reloadAfterAiEdit() {
  aiStaleVisible.value = false
  if (!currentId.value) return
  await loadResume(currentId.value)
  toast('已载入 AI 修改后的最新内容', 'ok')
}

function ignoreAiEdit() {
  aiStaleVisible.value = false
}

/* ---------------- 版本 ---------------- */

const versions = ref([])
const templates = ref([])
const versionName = ref('')
const verTemplate = ref('cn_pro')
const verLang = ref('zh')

async function loadTemplates() {
  const res = await api('/api/templates')
  if (!res.ok) {
    toast(res.error || '模板列表加载失败', 'err')
    return
  }
  templates.value = (res.data && res.data.templates) || []
}

async function loadVersions() {
  if (!currentId.value) return
  const res = await api('/api/resumes/' + currentId.value + '/versions')
  if (!res.ok) {
    toast(res.error || '版本列表加载失败', 'err')
    return
  }
  versions.value = Array.isArray(res.data) ? res.data : []
}

async function saveVersion() {
  const saved = await save({ silent: true })
  const id = currentId.value || (saved && saved.id)
  if (!id) {
    toast('请先保存简历', 'err')
    return
  }
  const body = {
    name: versionName.value.trim() || '版本 ' + new Date().toLocaleString(),
    template: verTemplate.value,
    lang: verLang.value,
    profile: collectAll(),
  }
  const res = await api('/api/resumes/' + id + '/versions', { method: 'POST', body })
  if (!res.ok) {
    toast(res.error || '版本保存失败', 'err')
    return
  }
  toast('版本已保存', 'ok')
  loadVersions()
}

async function loadVersion(v) {
  const res = await api('/api/versions/' + v.id)
  if (!res.ok) {
    toast(res.error || '版本加载失败', 'err')
    return
  }
  applyProfile((res.data && res.data.profile) || {})
  toast('已载入版本「' + (v.name || '') + '」，保存后生效', 'ok')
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
  // 删除的是已保存的产物，用弹窗二次确认（旧版是原生 confirm）
  try {
    await ElMessageBox.confirm('删除该版本「' + (v.name || '') + '」？', '删除版本', {
      type: 'warning',
      confirmButtonText: '删除',
      cancelButtonText: '取消',
    })
  } catch {
    return // 用户取消
  }
  const res = await api('/api/versions/' + v.id, { method: 'DELETE' })
  if (!res.ok) {
    toast(res.error || '删除失败', 'err')
    return
  }
  toast('已删除', 'ok')
  loadVersions()
}

function exportVersionFile(v, fmt) {
  toast('正在生成 ' + fmt.toUpperCase() + '…')
  window.open('/api/versions/' + v.id + '/export?fmt=' + fmt, '_blank')
}

function versionTime(v) {
  return String(v.created_at || '').replace('T', ' ').slice(0, 16)
}

/* ---------------- 导出 ---------------- */

const exporting = ref(false)
const exportResult = ref(null)
const expTemplate = ref('cn_pro')
const expLang = ref('zh')
const saveOnExport = ref(false)

async function doExport(kind) {
  if (saveOnExport.value && !currentId.value) {
    toast('「同时存新版本」需要先保存简历', 'err')
    return
  }
  collectAll()
  const body = { resume_id: currentId.value, profile, template: expTemplate.value, lang: expLang.value }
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
}

/* ---------------- JD 裁剪 ---------------- */

const jdText = ref('')
const keepRatio = ref(0.7)
const tailorApply = ref(false)
const tailoring = ref(false)
const tailorResult = ref(null)

async function doTailor() {
  const jd = jdText.value.trim()
  if (!jd) {
    toast('请先粘贴 JD', 'err')
    return
  }
  // 旧加固逻辑：先保存再请求，拿不到 id 就中止
  const saved = await save({ silent: true })
  const id = currentId.value || (saved && saved.id)
  if (!id) {
    toast('请先保存简历', 'err')
    return
  }
  let keep = Number(keepRatio.value)
  if (!Number.isFinite(keep)) keep = 0.7
  keep = Math.min(1, Math.max(0, keep))
  tailoring.value = true
  tailorResult.value = null
  const res = await api('/api/resumes/' + id + '/tailor', {
    method: 'POST',
    body: { jd_text: jd, keep_ratio: keep, profile: collectAll() },
  })
  tailoring.value = false
  if (!res.ok) {
    toast(res.error || '裁剪失败', 'err')
    return
  }
  tailorResult.value = res.data
  toast('匹配分 ' + res.data.match_before + ' → ' + res.data.match_after, 'ok')
  if (tailorApply.value) {
    applyProfile(res.data.profile || {})
    toast('裁剪结果已填入编辑器，保存后生效', 'ok')
  }
}

/* ---------------- 视图辅助 ---------------- */

/* 内层分区切换（结构化页签下） */
const SECTIONS = [
  { id: 'basics', label: '基本信息' },
  { id: 'exp', label: '工作经历' },
  { id: 'proj', label: '项目经历' },
  { id: 'edu', label: '教育 / 证书' },
  { id: 'skills', label: '技能 / 其他' },
]

/* 完整度进度条分档：与旧版 .bar.ok/.warn/.danger 阈值一致 */
const completenessColor = computed(() => {
  const v = (stats.value && stats.value.completeness) || 0
  return v >= 75 ? 'var(--c-ok, #1c7c54)' : v >= 45 ? 'var(--c-warn, #a8620a)' : 'var(--c-danger, #b3261e)'
})
</script>

<template>
  <div class="spa-page editor-page">
    <div class="spa-page-head">
      <div>
        <div class="spa-page-title">{{ currentId ? '编辑简历' : '新简历' }}</div>
        <div class="small muted">
          <template v-if="currentId">
            <span class="mono">#{{ currentId }}</span> · 更新于
            {{ String(resumeMeta.updated_at || '').replace('T', ' ').slice(0, 16) }}
          </template>
          <template v-else>新简历：填写后保存即生成默认版本</template>
        </div>
      </div>
      <div class="row">
        <el-button v-if="currentId" type="primary" plain :icon="DataAnalysis" @click="goAnalyze">
          诊断这份简历
        </el-button>
        <el-button type="primary" :icon="Finished" :loading="saving" @click="save()">保存简历</el-button>
      </div>
    </div>

    <el-alert v-if="loading" class="mb-3" type="info" :closable="false" show-icon title="正在加载简历…" />

    <el-alert v-if="aiStaleVisible" class="mb-3" type="warning" show-icon :closable="false">
      <template #title>
        AI 智能体刚刚修改了这份简历（改写或撤销）。继续编辑会以当前内容为准并覆盖 AI 的修改。
        <el-button link type="primary" @click="reloadAfterAiEdit">载入最新内容</el-button>
        <el-button link @click="ignoreAiEdit">继续用我的版本</el-button>
      </template>
    </el-alert>

    <el-row :gutter="16">
      <!-- 左：内容编辑 -->
      <el-col :xs="24" :lg="16">
        <el-card shadow="never" class="panel">
          <template #header>
            <div class="panel-head">
              <span class="panel-title">
                <el-icon><Document /></el-icon>
                简历内容
              </span>
              <span class="small muted">{{ profile.basics.name || '还没填姓名' }}</span>
            </div>
          </template>

          <!-- 文档级元信息 -->
          <el-form label-position="top">
            <el-row :gutter="12">
              <el-col :xs="24" :sm="12">
                <el-form-item label="简历名称">
                  <el-input v-model="form.title" placeholder="我的简历" />
                </el-form-item>
              </el-col>
              <el-col :xs="12" :sm="4">
                <el-form-item label="语言">
                  <el-select v-model="form.lang" class="w-100">
                    <el-option label="中文" value="zh" />
                    <el-option label="English" value="en" />
                  </el-select>
                </el-form-item>
              </el-col>
              <el-col :xs="12" :sm="8">
                <el-form-item label="标签（逗号分隔）">
                  <el-input v-model="form.tags" placeholder="后端, 校招" />
                </el-form-item>
              </el-col>
            </el-row>
          </el-form>

          <el-tabs v-model="mainTab" class="editor-tabs">
            <!-- 结构化 -->
            <el-tab-pane label="结构化" name="form">
              <el-radio-group v-model="activeTab" size="small" class="section-switch">
                <el-radio-button v-for="s in SECTIONS" :key="s.id" :value="s.id" :label="s.label" />
              </el-radio-group>

              <!-- 基本信息 -->
              <div v-show="activeTab === 'basics'">
                <el-form label-position="top">
                  <el-row :gutter="12">
                    <el-col :xs="24" :sm="12">
                      <el-form-item label="姓名">
                        <el-input v-model="profile.basics.name" />
                      </el-form-item>
                    </el-col>
                    <el-col :xs="24" :sm="12">
                      <el-form-item label="一句话定位">
                        <el-input v-model="profile.basics.headline" placeholder="5 年后端 · 高并发与分布式" />
                      </el-form-item>
                    </el-col>
                    <el-col :xs="24" :sm="12">
                      <el-form-item label="手机">
                        <el-input v-model="profile.basics.phone" />
                      </el-form-item>
                    </el-col>
                    <el-col :xs="24" :sm="12">
                      <el-form-item label="邮箱">
                        <el-input v-model="profile.basics.email" />
                      </el-form-item>
                    </el-col>
                    <el-col :xs="24" :sm="12">
                      <el-form-item label="城市">
                        <el-input v-model="profile.basics.city" />
                      </el-form-item>
                    </el-col>
                  </el-row>
                </el-form>

                <div class="block">
                  <div class="block-title">其他（动态行，如 求职状态）</div>
                  <el-row v-for="(_, i) in profile.basics.extra" :key="i" :gutter="8" class="mb-1">
                    <el-col :span="20">
                      <el-input v-model="profile.basics.extra[i]" />
                    </el-col>
                    <el-col :span="4">
                      <el-popconfirm title="删除这一行？" width="180" @confirm="removeExtra(i)">
                        <template #reference>
                          <el-button class="w-100" type="danger" plain size="small" :icon="Delete">删除</el-button>
                        </template>
                      </el-popconfirm>
                    </el-col>
                  </el-row>
                  <el-button size="small" :icon="Plus" @click="addExtra">添加一行</el-button>
                </div>

                <div class="block">
                  <div class="block-title">链接</div>
                  <el-row v-for="(l, i) in profile.basics.links" :key="i" :gutter="8" class="mb-1">
                    <el-col :xs="24" :sm="7">
                      <el-input v-model="l.label" placeholder="名称（GitHub / 博客）" />
                    </el-col>
                    <el-col :xs="18" :sm="13">
                      <el-input v-model="l.url" placeholder="链接" />
                    </el-col>
                    <el-col :xs="6" :sm="4">
                      <el-popconfirm title="删除这个链接？" width="180" @confirm="removeLink(i)">
                        <template #reference>
                          <el-button class="w-100" type="danger" plain size="small" :icon="Delete">删除</el-button>
                        </template>
                      </el-popconfirm>
                    </el-col>
                  </el-row>
                  <el-empty v-if="!profile.basics.links.length" description="暂无链接" :image-size="48" />
                  <el-button size="small" :icon="Plus" @click="addLink">添加链接</el-button>
                </div>

                <div class="block">
                  <div class="block-title">照片（可选）</div>
                  <div class="photo-row">
                    <div
                      class="photo-preview"
                      :class="{ 'has-photo': profile.basics.photo }"
                      :style="photoStyle"
                      title="点击可更换"
                      @click="pickPhoto"
                    >
                      <span class="photo-empty">未设置</span>
                    </div>
                    <div class="grow">
                      <div class="row">
                        <el-button size="small" :icon="Upload" @click="pickPhoto">上传照片</el-button>
                        <el-button size="small" type="danger" plain :icon="Delete" @click="removePhoto">移除</el-button>
                      </div>
                      <p class="hint mt-1">
                        留空即不使用照片。上传后会裁成方形并压缩（约 40KB），随简历一起本地保存、导出时嵌入 PDF；
                        也可以直接在「JSON」页签里填一个图片 URL。
                      </p>
                      <input ref="photoFile" type="file" accept="image/*" style="display: none" @change="onPhotoChange" />
                    </div>
                  </div>
                </div>

                <div class="block">
                  <div class="block-title">个人简介</div>
                  <el-input
                    v-model="profile.summary"
                    type="textarea"
                    :rows="4"
                    placeholder="2-3 行：几年经验 + 方向 + 最强成果（含数字）"
                  />
                </div>
              </div>

              <!-- 经历 / 项目 / 教育（三类条目共用同一套结构） -->
              <template v-for="sec in ENTRY_SECTIONS" :key="sec.kind">
                <div v-show="activeTab === sec.id">
                  <el-card
                    v-for="(it, i) in profile[sec.kind]"
                    :key="i"
                    shadow="never"
                    class="entry-card"
                  >
                    <template #header>
                      <div class="panel-head">
                        <span class="entry-title">
                          <span class="entry-idx">{{ i + 1 }}</span>
                          {{ it.company || '（未命名）' }}
                        </span>
                        <div class="row">
                          <el-tooltip content="上移" placement="top">
                            <el-button
                              size="small"
                              :icon="ArrowUp"
                              :disabled="i === 0"
                              @click="moveEntry(sec.kind, i, -1)"
                            />
                          </el-tooltip>
                          <el-tooltip content="下移" placement="top">
                            <el-button
                              size="small"
                              :icon="ArrowDown"
                              :disabled="i === profile[sec.kind].length - 1"
                              @click="moveEntry(sec.kind, i, 1)"
                            />
                          </el-tooltip>
                          <el-popconfirm title="删除这条记录？" width="180" @confirm="removeEntry(sec.kind, i)">
                            <template #reference>
                              <el-button size="small" type="danger" plain :icon="Delete">删除</el-button>
                            </template>
                          </el-popconfirm>
                        </div>
                      </div>
                    </template>

                    <el-form label-position="top">
                      <el-row :gutter="12">
                        <el-col v-for="f in ENTRY_FIELDS[sec.kind]" :key="f.k" :xs="24" :sm="12" :md="8">
                          <el-form-item :label="f.l">
                            <el-input v-model="it[f.k]" />
                          </el-form-item>
                        </el-col>
                      </el-row>
                      <el-form-item label="概述（可选）">
                        <el-input v-model="it.summary" type="textarea" :rows="2" />
                      </el-form-item>
                      <el-form-item label="要点 bullet（每行一条，建议含数字）">
                        <el-input
                          :model-value="entryText(it, 'bullets', '\n')"
                          type="textarea"
                          :rows="5"
                          @update:model-value="setEntryText(it, 'bullets', $event)"
                          @blur="commitEntryText(it, 'bullets')"
                        />
                      </el-form-item>
                      <el-form-item v-if="sec.kind === 'education'" label="主修课程（逗号分隔）">
                        <el-input
                          :model-value="entryText(it, 'courses', '，')"
                          @update:model-value="setEntryText(it, 'courses', $event)"
                          @blur="commitEntryText(it, 'courses')"
                        />
                      </el-form-item>
                      <el-form-item v-else label="技术栈 / 标签（顿号或逗号分隔）">
                        <el-input
                          :model-value="entryText(it, 'tags', '、')"
                          @update:model-value="setEntryText(it, 'tags', $event)"
                          @blur="commitEntryText(it, 'tags')"
                        />
                      </el-form-item>
                    </el-form>
                  </el-card>

                  <el-empty v-if="!profile[sec.kind].length" :description="sec.empty" :image-size="72" />
                  <el-button size="small" :icon="Plus" @click="addEntry(sec.kind)">{{ sec.add }}</el-button>
                </div>
              </template>

              <!-- 教育分区追加：证书 / 荣誉 -->
              <div v-show="activeTab === 'edu'">
                <div class="block">
                  <div class="block-title">证书 / 资质（每行一条）</div>
                  <el-input v-model="certsText" type="textarea" :rows="3" />
                </div>
                <div class="block">
                  <div class="block-title">荣誉奖项（每行一条）</div>
                  <el-input v-model="awardsText" type="textarea" :rows="3" />
                </div>
              </div>

              <!-- 技能 / 其他 -->
              <div v-show="activeTab === 'skills'">
                <el-card v-for="(g, i) in profile.skills" :key="i" shadow="never" class="entry-card">
                  <template #header>
                    <div class="panel-head">
                      <span class="entry-title">
                        <span class="entry-idx">{{ i + 1 }}</span>
                        {{ g.group || '技能分组' }}
                      </span>
                      <el-popconfirm title="删除这个技能分组？" width="180" @confirm="removeSkill(i)">
                        <template #reference>
                          <el-button size="small" type="danger" plain :icon="Delete">删除</el-button>
                        </template>
                      </el-popconfirm>
                    </div>
                  </template>
                  <el-form label-position="top">
                    <el-row :gutter="12">
                      <el-col :xs="24" :sm="8">
                        <el-form-item label="分组名称（如 编程语言）">
                          <el-input v-model="g.group" />
                        </el-form-item>
                      </el-col>
                      <el-col :xs="24" :sm="16">
                        <el-form-item label="技能项（顿号 / 逗号分隔）">
                          <el-input
                            :model-value="(g.items || []).join('、')"
                            @input="g.items = splitList($event)"
                          />
                        </el-form-item>
                      </el-col>
                    </el-row>
                  </el-form>
                </el-card>
                <el-empty v-if="!profile.skills.length" description="暂无技能分组" :image-size="72" />
                <el-button size="small" :icon="Plus" @click="addSkill">添加技能分组</el-button>

                <div class="block">
                  <div class="block-title">语言能力（每行「语言（等级）」）</div>
                  <el-input v-model="langsText" type="textarea" :rows="3" />
                </div>

                <div class="block">
                  <div class="block-title">自定义板块</div>
                  <el-card v-for="(b, i) in profile.custom" :key="i" shadow="never" class="entry-card">
                    <template #header>
                      <div class="panel-head">
                        <span class="entry-title">
                          <span class="entry-idx">{{ i + 1 }}</span>
                          {{ b.heading || '自定义板块' }}
                        </span>
                        <el-popconfirm title="删除这个板块？" width="180" @confirm="removeCustom(i)">
                          <template #reference>
                            <el-button size="small" type="danger" plain :icon="Delete">删除</el-button>
                          </template>
                        </el-popconfirm>
                      </div>
                    </template>
                    <el-form label-position="top">
                      <el-form-item label="板块标题">
                        <el-input v-model="b.heading" />
                      </el-form-item>
                      <el-form-item label="条目（每行一条）">
                        <el-input
                          :model-value="joinLines(b.items)"
                          type="textarea"
                          :rows="3"
                          @input="b.items = splitLines($event)"
                        />
                      </el-form-item>
                    </el-form>
                  </el-card>
                  <el-button size="small" :icon="Plus" @click="addCustom">添加自定义板块</el-button>
                </div>
              </div>
            </el-tab-pane>

            <!-- JSON 源码 -->
            <el-tab-pane label="JSON" name="json">
              <el-alert type="info" :closable="false" show-icon class="mb-3">
                <template #title>
                  结构化 JSON（模块 1.1）。可直接编辑后点「应用 JSON」，适合从别处粘贴或批量修改。
                </template>
              </el-alert>
              <el-input v-model="jsonText" type="textarea" :rows="22" class="json-box" />
              <div class="row mt-2">
                <el-button type="primary" :icon="Check" @click="applyJson">应用 JSON</el-button>
                <el-button :icon="Refresh" @click="refreshJson">用当前表单内容刷新</el-button>
              </div>
            </el-tab-pane>
          </el-tabs>
        </el-card>
      </el-col>

      <!-- 右：辅助面板 -->
      <el-col :xs="24" :lg="8">
        <!-- 结构体检 -->
        <el-card shadow="never" class="rail-card">
          <template #header>
            <span class="panel-title">
              <el-icon><Histogram /></el-icon>
              结构体检
            </span>
          </template>
          <el-empty v-if="!stats" description="保存后显示统计" :image-size="64" />
          <template v-else>
            <div class="kv-row">
              <span class="small muted">完整度</span>
              <span class="small num">{{ stats.completeness }}%</span>
            </div>
            <el-progress
              :percentage="Math.min(100, Math.max(0, stats.completeness || 0))"
              :color="completenessColor"
              :stroke-width="10"
              :show-text="false"
            />
            <el-descriptions :column="1" border size="small" class="mt-3">
              <el-descriptions-item label="经历">
                {{ stats.experience_count }} 段工作 · {{ stats.project_count }} 个项目
              </el-descriptions-item>
              <el-descriptions-item label="要点">{{ stats.bullet_count }} 条</el-descriptions-item>
              <el-descriptions-item label="技能">{{ stats.skill_count }} 项</el-descriptions-item>
              <el-descriptions-item label="字数">{{ stats.char_count }}</el-descriptions-item>
            </el-descriptions>
          </template>
        </el-card>

        <!-- 导出 -->
        <el-card shadow="never" class="rail-card">
          <template #header>
            <span class="panel-title">
              <el-icon><Download /></el-icon>
              导出（1.2 / 1.4 / 1.5）
            </span>
          </template>
          <el-form label-position="top">
            <el-row :gutter="10">
              <el-col :span="16">
                <el-form-item label="模板">
                  <el-select v-model="expTemplate" class="w-100">
                    <el-option v-for="t in templates" :key="t.id" :label="t.label" :value="t.id" />
                  </el-select>
                </el-form-item>
              </el-col>
              <el-col :span="8">
                <el-form-item label="语言">
                  <el-select v-model="expLang" class="w-100">
                    <el-option label="中文" value="zh" />
                    <el-option label="EN" value="en" />
                  </el-select>
                </el-form-item>
              </el-col>
            </el-row>
          </el-form>
          <div class="row">
            <el-button type="primary" :icon="Download" :loading="exporting" @click="doExport('pdf')">
              导出 PDF
            </el-button>
            <el-button :icon="Document" :loading="exporting" @click="doExport('docx')">导出 Word</el-button>
          </div>
          <el-checkbox v-model="saveOnExport" class="mt-2">同时存新版本</el-checkbox>
          <div class="mt-2">
            <div v-if="exporting" class="small muted">正在渲染…</div>
            <div v-else-if="exportResult" class="row">
              <el-tag type="success" effect="light">导出完成</el-tag>
              <el-button
                tag="a"
                size="small"
                type="primary"
                plain
                :icon="Download"
                :href="exportResult.url"
                target="_blank"
                rel="noopener"
              >
                打开 / 下载
              </el-button>
              <span class="small muted">
                {{ exportResult.display_name || '' }}{{ exportResult.pages ? ' · ' + exportResult.pages + ' 页' : '' }}
              </span>
            </div>
            <el-empty v-else description="还没有导出记录" :image-size="56" />
          </div>
        </el-card>

        <!-- JD 裁剪 -->
        <el-card shadow="never" class="rail-card">
          <template #header>
            <span class="panel-title">
              <el-icon><MagicStick /></el-icon>
              JD 动态裁剪（1.3）
            </span>
          </template>
          <el-form label-position="top">
            <el-form-item label="目标岗位 JD">
              <el-input
                v-model="jdText"
                type="textarea"
                :rows="6"
                placeholder="粘贴目标岗位 JD，系统按相关性保留 / 重排 bullet points"
              />
            </el-form-item>
            <el-form-item label="保留比例">
              <el-slider v-model="keepRatio" :min="0.3" :max="1" :step="0.1" show-input />
            </el-form-item>
          </el-form>
          <el-checkbox v-model="tailorApply">直接应用到编辑器</el-checkbox>
          <div class="mt-2">
            <el-button type="primary" :icon="MagicStick" :loading="tailoring" @click="doTailor">
              生成裁剪版
            </el-button>
          </div>
          <div class="mt-2">
            <div v-if="tailoring" class="small muted">计算中…</div>
            <template v-else-if="tailorResult">
              <div class="row">
                <el-tag type="success" effect="light">
                  匹配分 {{ tailorResult.match_before }} → {{ tailorResult.match_after }}
                </el-tag>
                <el-tag type="info" effect="plain">
                  要点 {{ tailorResult.before.bullet_count }} → {{ tailorResult.after.bullet_count }} 条
                </el-tag>
              </div>
              <p class="small muted mt-1">{{ tailorResult.note }}</p>
              <el-collapse v-if="tailorResult.changes && tailorResult.changes.length" class="mt-1">
                <el-collapse-item :title="'查看 ' + tailorResult.changes.length + ' 处调整'" name="changes">
                  <pre class="raw">{{ JSON.stringify(tailorResult.changes, null, 1) }}</pre>
                </el-collapse-item>
              </el-collapse>
            </template>
          </div>
        </el-card>

        <!-- 操作日志 -->
        <el-card v-if="events.length" shadow="never" class="rail-card">
          <template #header>
            <span class="panel-title">
              <el-icon><Clock /></el-icon>
              操作日志（3.4）
            </span>
          </template>
          <el-timeline class="log-timeline">
            <el-timeline-item
              v-for="e in events"
              :key="e.id"
              :timestamp="String(e.created_at || '').replace('T', ' ').slice(0, 16)"
              placement="top"
            >
              <div class="small">{{ e.message }}</div>
              <div class="small muted mono">{{ e.kind }}</div>
            </el-timeline-item>
          </el-timeline>
        </el-card>
      </el-col>
    </el-row>

    <!-- 版本管理：表格需要整行宽度，单独占一整块 -->
    <el-card shadow="never" class="panel mt-3">
      <template #header>
        <div class="panel-head">
          <span class="panel-title">
            <el-icon><Files /></el-icon>
            版本管理（3.1 / 3.2）
          </span>
          <span class="small muted">保存后可存新版本、导出、设默认</span>
        </div>
      </template>

      <template v-if="currentId">
        <el-row :gutter="10" class="mb-3">
          <el-col :xs="24" :sm="12">
            <el-input v-model="versionName" placeholder="版本名，如 2024-05 电商后端版" />
          </el-col>
          <el-col :xs="12" :sm="5">
            <el-select v-model="verTemplate" class="w-100">
              <el-option v-for="t in templates" :key="t.id" :label="t.label" :value="t.id" />
            </el-select>
          </el-col>
          <el-col :xs="12" :sm="3">
            <el-select v-model="verLang" class="w-100">
              <el-option label="中文" value="zh" />
              <el-option label="EN" value="en" />
            </el-select>
          </el-col>
          <el-col :xs="24" :sm="4">
            <el-button class="w-100" type="primary" :icon="Plus" @click="saveVersion">存为新版本</el-button>
          </el-col>
        </el-row>

        <el-table :data="versions" size="small">
          <el-table-column label="版本" min-width="240">
            <template #default="{ row }">
              <div class="ver-name">
                {{ row.name }}
                <el-tag v-if="row.is_default" type="success" size="small" effect="light">默认</el-tag>
              </div>
              <div class="small muted">
                {{ versionTime(row) }}<span v-if="row.note"> · {{ row.note }}</span>
              </div>
            </template>
          </el-table-column>
          <el-table-column label="模板 / 语言" width="150">
            <template #default="{ row }">
              <span class="small mono">{{ row.template }} / {{ row.lang }}</span>
            </template>
          </el-table-column>
          <el-table-column label="操作" width="440">
            <template #default="{ row }">
              <div class="row">
                <el-button size="small" :icon="Upload" @click="loadVersion(row)">载入</el-button>
                <el-button size="small" :icon="Download" @click="exportVersionFile(row, 'pdf')">PDF</el-button>
                <el-button size="small" :icon="Document" @click="exportVersionFile(row, 'docx')">Word</el-button>
                <el-button size="small" :icon="Star" @click="setDefaultVersion(row)">设默认</el-button>
                <el-button size="small" type="danger" plain :icon="Delete" @click="deleteVersion(row)">删除</el-button>
              </div>
            </template>
          </el-table-column>
          <template #empty>
            <el-empty description="暂无版本" :image-size="72" />
          </template>
        </el-table>
      </template>
      <el-alert v-else type="info" :closable="false" show-icon title="先保存简历，系统会自动创建「默认版本」。" />
    </el-card>

    <!-- 吸底操作条 -->
    <div class="action-bar">
      <span class="small muted grow">{{ saveHint }}</span>
      <el-button :icon="DataAnalysis" @click="goAnalyze">诊断</el-button>
      <el-button type="primary" :icon="Finished" :loading="saving" @click="save()">保存简历</el-button>
    </div>
  </div>
</template>

<style scoped>
.editor-page {
  max-width: 1320px;
}

/* 面板标题：图标 + 文字，语义图标代替装饰性前缀 */
.panel-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.panel-title {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-weight: 650;
  font-size: 14px;
  color: var(--c-ink, #16202b);
}

.panel-title .el-icon {
  color: var(--c-brand, #1f4e79);
}

/* 主卡片与辅助卡片：靠底色区分层次，而不是靠更多描边 */
.rail-card {
  --el-card-bg-color: var(--c-surface-2, #fafbfd);
  margin-bottom: 12px;
}

.rail-card :deep(.el-card__body) {
  padding: 12px 14px;
}

.panel :deep(.el-card__body) {
  padding: 14px 16px 18px;
}

.panel :deep(.el-card__header) {
  padding: 10px 16px;
}

/* 内层分区切换 */
.section-switch {
  margin-bottom: 16px;
}

.section-switch :deep(.el-radio-button__inner) {
  padding: 6px 14px;
  font-weight: 500;
}

/* 小节标题 */
.block {
  margin-top: 18px;
}

.block-title {
  font-size: 13px;
  font-weight: 650;
  color: var(--c-ink-2, #3d4a58);
  margin-bottom: 8px;
}

/* 条目卡：左侧品牌色竖条，像简历里的时间轴条目 */
.entry-card {
  margin-bottom: 10px;
  border-left: 3px solid var(--c-brand, #1f4e79);
}

.entry-card :deep(.el-card__header) {
  padding: 8px 14px;
  background: var(--c-surface-3, #f2f5f8);
}

.entry-card :deep(.el-card__body) {
  padding: 12px 14px 2px;
}

.entry-title {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  font-weight: 600;
  font-size: 13px;
  color: var(--c-ink-2, #3d4a58);
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.entry-idx {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 20px;
  height: 20px;
  padding: 0 6px;
  border-radius: 6px;
  background: var(--c-brand, #1f4e79);
  color: #fff;
  font-size: 11px;
  font-weight: 600;
}

.ver-name {
  display: flex;
  align-items: center;
  gap: 8px;
  font-weight: 600;
}

/* 键值行 */
.kv-row {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  margin-bottom: 4px;
}

/* 照片行 */
.photo-row {
  display: flex;
  gap: 14px;
  align-items: flex-start;
}

.photo-preview {
  width: 104px;
  height: 104px;
  flex: 0 0 104px;
  border-radius: var(--radius, 10px);
  border: 1px dashed #c3d2e0;
  background: var(--c-surface-2, #fafbfd) center/cover no-repeat;
  display: flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  overflow: hidden;
}

.photo-preview.has-photo {
  border-style: solid;
  border-color: var(--c-line, #dde3ea);
}

.photo-preview .photo-empty {
  font-size: 12px;
  color: var(--c-ink-soft, #5b6875);
}

.photo-preview.has-photo .photo-empty {
  display: none;
}

/* JSON 文本域用等宽字体 */
.json-box :deep(.el-textarea__inner) {
  font-family: var(--font-mono, Consolas, monospace);
  font-size: 12px;
  line-height: 1.6;
}

/* 日志时间线 */
.log-timeline {
  padding-left: 2px;
}

.log-timeline :deep(.el-timeline-item__timestamp) {
  font-size: 11px;
}

/* 吸底操作条 */
.action-bar {
  position: sticky;
  bottom: 0;
  z-index: 10;
  display: flex;
  align-items: center;
  gap: 12px;
  margin-top: 14px;
  padding: 10px 14px;
  background: rgba(255, 255, 255, 0.93);
  backdrop-filter: blur(6px);
  border: 1px solid var(--c-line, #dde3ea);
  border-radius: var(--radius-lg, 14px);
  box-shadow: var(--shadow, 0 1px 2px rgba(16, 32, 48, 0.06), 0 6px 18px rgba(16, 32, 48, 0.06));
}

/* 空态收紧：默认 el-empty 上下留白太大，在侧栏里会撑出一大片空白 */
:deep(.el-empty) {
  padding: 12px 0;
}

:deep(.el-empty__description) {
  margin-top: 6px;
}

:deep(.el-empty__description p) {
  font-size: 12.5px;
}
</style>
