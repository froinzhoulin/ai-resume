<script setup>
/* 简历编辑器（SPA 版）：结构化录入 + 版本 / 导出 / JD 裁剪。
 * 功能等价移植自旧 app/templates/editor.html + app/static/editor.js，
 * 差异：新建保存后 router.replace 跳转（不再整页 reload）；所有失败分支 toast。 */
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { api } from '../api'
import { toast } from '../stores/tasks'

const route = useRoute()
const router = useRouter()

const loading = ref(false)
const saving = ref(false)
const currentId = ref(null)
const resumeMeta = ref({})

const form = reactive({ title: '我的简历', lang: 'zh', tags: '' })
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
function removeEntry(kind, i) {
  if (!confirm('删除这条记录？')) return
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

onMounted(() => {
  loadTemplates()
  const id = route.params.id
  if (id) loadResume(id)
  else resetToNew()
})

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
  if (!confirm('删除该版本「' + (v.name || '') + '」？')) return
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

const tabs = [
  { id: 'basics', label: '基本信息' },
  { id: 'exp', label: '工作经历' },
  { id: 'proj', label: '项目经历' },
  { id: 'edu', label: '教育 / 证书' },
  { id: 'skills', label: '技能 / 其他' },
  { id: 'json', label: 'JSON 源码' },
]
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
        <button v-if="currentId" class="btn" type="button" @click="goAnalyze">诊断这份简历</button>
        <button class="btn primary" type="button" :disabled="saving" @click="save()">保存简历</button>
      </div>
    </div>

    <div v-if="loading" class="spa-card small muted">加载中…</div>

    <div class="split">
      <div class="spa-card">
        <div class="row top">
          <div class="grow">
            <label>简历名称</label>
            <input v-model="form.title" type="text" />
          </div>
          <div class="w-lang">
            <label>语言</label>
            <select v-model="form.lang">
              <option value="zh">中文</option>
              <option value="en">English</option>
            </select>
          </div>
          <div class="w-tags">
            <label>标签（逗号分隔）</label>
            <input v-model="form.tags" type="text" />
          </div>
        </div>

        <div class="tabs mt-4">
          <button
            v-for="t in tabs"
            :key="t.id"
            type="button"
            :class="{ active: activeTab === t.id }"
            @click="activeTab = t.id"
          >
            {{ t.label }}
          </button>
        </div>

        <!-- 基本信息 -->
        <div v-show="activeTab === 'basics'">
          <div class="grid c2">
            <div><label>姓名</label><input v-model="profile.basics.name" type="text" /></div>
            <div>
              <label>一句话定位</label>
              <input v-model="profile.basics.headline" type="text" placeholder="5 年后端 · 高并发与分布式" />
            </div>
            <div><label>手机</label><input v-model="profile.basics.phone" type="text" /></div>
            <div><label>邮箱</label><input v-model="profile.basics.email" type="text" /></div>
            <div><label>城市</label><input v-model="profile.basics.city" type="text" /></div>
          </div>

          <h3>其他（动态行，如 求职状态）</h3>
          <div v-for="(_, i) in profile.basics.extra" :key="i" class="bullet-row">
            <input v-model="profile.basics.extra[i]" type="text" />
            <button class="btn small danger" type="button" @click="removeExtra(i)">删除</button>
          </div>
          <button class="btn small" type="button" @click="addExtra">+ 添加一行</button>

          <h3>链接</h3>
          <div v-for="(l, i) in profile.basics.links" :key="i" class="bullet-row">
            <input v-model="l.label" type="text" placeholder="名称（GitHub / 博客）" class="w-label" />
            <input v-model="l.url" type="text" placeholder="链接" class="grow" />
            <button class="btn small danger" type="button" @click="removeLink(i)">删除</button>
          </div>
          <div v-if="!profile.basics.links.length" class="small muted">暂无链接</div>
          <button class="btn small" type="button" @click="addLink">+ 添加链接</button>

          <h3>照片（可选）</h3>
          <div class="row top" style="gap: 14px">
            <div class="photo-preview" :class="{ 'has-photo': profile.basics.photo }" :style="photoStyle" title="点击可更换" @click="pickPhoto">
              <span class="photo-empty">未设置</span>
            </div>
            <div>
              <div class="row">
                <button class="btn small" type="button" @click="pickPhoto">上传照片</button>
                <button class="btn small danger" type="button" @click="removePhoto">移除</button>
              </div>
              <p class="hint" style="margin: 6px 0 0">
                留空即不使用照片。上传后会裁成方形并压缩（约 40KB），随简历一起本地保存、导出时嵌入 PDF；
                也可以直接在「JSON 源码」里填一个图片 URL。
              </p>
              <input ref="photoFile" type="file" accept="image/*" style="display: none" @change="onPhotoChange" />
            </div>
          </div>

          <h3>个人简介</h3>
          <textarea v-model="profile.summary" rows="4" placeholder="2-3 行：几年经验 + 方向 + 最强成果（含数字）"></textarea>
        </div>

        <!-- 工作经历 -->
        <div v-show="activeTab === 'exp'">
          <div v-for="(it, i) in profile.experiences" :key="i" class="repeat-item">
            <div class="head">
              <span class="idx">#{{ i + 1 }} {{ it.company }}</span>
              <div class="row">
                <button class="btn small" type="button" :disabled="i === 0" @click="moveEntry('experiences', i, -1)">↑</button>
                <button class="btn small" type="button" :disabled="i === profile.experiences.length - 1" @click="moveEntry('experiences', i, 1)">↓</button>
                <button class="btn small danger" type="button" @click="removeEntry('experiences', i)">删除</button>
              </div>
            </div>
            <div class="grid c3">
              <div v-for="f in ENTRY_FIELDS.experiences" :key="f.k">
                <label>{{ f.l }}</label>
                <input v-model="it[f.k]" type="text" />
              </div>
            </div>
            <label>概述（可选）</label>
            <textarea v-model="it.summary" rows="2"></textarea>
            <label>要点 bullet（每行一条，建议含数字）</label>
            <textarea :value="joinLines(it.bullets)" rows="5" @input="it.bullets = splitLines($event.target.value)"></textarea>
            <label>技术栈 / 标签（顿号或逗号分隔）</label>
            <input :value="(it.tags || []).join('、')" type="text" @input="it.tags = splitList($event.target.value)" />
          </div>
          <div v-if="!profile.experiences.length" class="small muted">暂无记录</div>
          <button class="btn small" type="button" @click="addEntry('experiences')">+ 添加工作经历</button>
        </div>

        <!-- 项目经历 -->
        <div v-show="activeTab === 'proj'">
          <div v-for="(it, i) in profile.projects" :key="i" class="repeat-item">
            <div class="head">
              <span class="idx">#{{ i + 1 }} {{ it.company }}</span>
              <div class="row">
                <button class="btn small" type="button" :disabled="i === 0" @click="moveEntry('projects', i, -1)">↑</button>
                <button class="btn small" type="button" :disabled="i === profile.projects.length - 1" @click="moveEntry('projects', i, 1)">↓</button>
                <button class="btn small danger" type="button" @click="removeEntry('projects', i)">删除</button>
              </div>
            </div>
            <div class="grid c3">
              <div v-for="f in ENTRY_FIELDS.projects" :key="f.k">
                <label>{{ f.l }}</label>
                <input v-model="it[f.k]" type="text" />
              </div>
            </div>
            <label>概述（可选）</label>
            <textarea v-model="it.summary" rows="2"></textarea>
            <label>要点 bullet（每行一条，建议含数字）</label>
            <textarea :value="joinLines(it.bullets)" rows="5" @input="it.bullets = splitLines($event.target.value)"></textarea>
            <label>技术栈 / 标签（顿号或逗号分隔）</label>
            <input :value="(it.tags || []).join('、')" type="text" @input="it.tags = splitList($event.target.value)" />
          </div>
          <div v-if="!profile.projects.length" class="small muted">暂无记录</div>
          <button class="btn small" type="button" @click="addEntry('projects')">+ 添加项目经历</button>
        </div>

        <!-- 教育 / 证书 -->
        <div v-show="activeTab === 'edu'">
          <div v-for="(it, i) in profile.education" :key="i" class="repeat-item">
            <div class="head">
              <span class="idx">#{{ i + 1 }} {{ it.company }}</span>
              <div class="row">
                <button class="btn small" type="button" :disabled="i === 0" @click="moveEntry('education', i, -1)">↑</button>
                <button class="btn small" type="button" :disabled="i === profile.education.length - 1" @click="moveEntry('education', i, 1)">↓</button>
                <button class="btn small danger" type="button" @click="removeEntry('education', i)">删除</button>
              </div>
            </div>
            <div class="grid c3">
              <div v-for="f in ENTRY_FIELDS.education" :key="f.k">
                <label>{{ f.l }}</label>
                <input v-model="it[f.k]" type="text" />
              </div>
            </div>
            <label>概述（可选）</label>
            <textarea v-model="it.summary" rows="2"></textarea>
            <label>要点 bullet（每行一条，建议含数字）</label>
            <textarea :value="joinLines(it.bullets)" rows="5" @input="it.bullets = splitLines($event.target.value)"></textarea>
            <label>主修课程（逗号分隔）</label>
            <input :value="(it.courses || []).join('，')" type="text" @input="it.courses = splitList($event.target.value)" />
          </div>
          <div v-if="!profile.education.length" class="small muted">暂无记录</div>
          <button class="btn small" type="button" @click="addEntry('education')">+ 添加教育经历</button>

          <h3>证书 / 资质（每行一条）</h3>
          <textarea v-model="certsText" rows="3"></textarea>

          <h3>荣誉奖项（每行一条）</h3>
          <textarea v-model="awardsText" rows="3"></textarea>
        </div>

        <!-- 技能 / 其他 -->
        <div v-show="activeTab === 'skills'">
          <div v-for="(g, i) in profile.skills" :key="i" class="repeat-item">
            <div class="head">
              <span class="idx">#{{ i + 1 }}</span>
              <button class="btn small danger" type="button" @click="removeSkill(i)">删除</button>
            </div>
            <label>分组名称（如 编程语言）</label>
            <input v-model="g.group" type="text" />
            <label>技能项（顿号 / 逗号分隔）</label>
            <input :value="(g.items || []).join('、')" type="text" @input="g.items = splitList($event.target.value)" />
          </div>
          <div v-if="!profile.skills.length" class="small muted">暂无技能分组</div>
          <button class="btn small" type="button" @click="addSkill">+ 添加技能分组</button>

          <h3>语言能力（每行「语言（等级）」）</h3>
          <textarea v-model="langsText" rows="2"></textarea>

          <h3>自定义板块</h3>
          <div v-for="(b, i) in profile.custom" :key="i" class="repeat-item">
            <div class="head">
              <span class="idx">#{{ i + 1 }}</span>
              <button class="btn small danger" type="button" @click="removeCustom(i)">删除</button>
            </div>
            <label>板块标题</label>
            <input v-model="b.heading" type="text" />
            <label>条目（每行一条）</label>
            <textarea :value="joinLines(b.items)" rows="3" @input="b.items = splitLines($event.target.value)"></textarea>
          </div>
          <button class="btn small" type="button" @click="addCustom">+ 添加自定义板块</button>
        </div>

        <!-- JSON 源码 -->
        <div v-show="activeTab === 'json'">
          <p class="hint">结构化 JSON（模块 1.1）。可直接编辑后点「应用 JSON」，适合从别处粘贴或批量修改。</p>
          <textarea v-model="jsonText" rows="22" class="mono"></textarea>
          <div class="row" style="margin-top: 8px">
            <button class="btn" type="button" @click="applyJson">应用 JSON</button>
            <button class="btn" type="button" @click="refreshJson">用当前表单内容刷新</button>
          </div>
        </div>

        <div class="sticky-actions">
          <span class="small muted grow">{{ saveHint }}</span>
          <button class="btn" type="button" @click="goAnalyze">诊断</button>
          <button class="btn primary" type="button" :disabled="saving" @click="save()">保存简历</button>
        </div>
      </div>

      <div>
        <!-- 结构体检 -->
        <div class="spa-card">
          <h2>结构体检</h2>
          <div v-if="!stats" class="small muted">保存后显示统计。</div>
          <div v-else class="kv">
            <div class="k">完整度</div>
            <div>
              <div class="bar" :class="stats.completeness >= 75 ? 'ok' : stats.completeness >= 45 ? 'warn' : 'danger'">
                <span :style="{ width: stats.completeness + '%' }"></span>
              </div>
              <span class="small muted">{{ stats.completeness }}%</span>
            </div>
            <div class="k">经历</div>
            <div>{{ stats.experience_count }} 段工作 · {{ stats.project_count }} 个项目</div>
            <div class="k">要点</div>
            <div>{{ stats.bullet_count }} 条</div>
            <div class="k">技能</div>
            <div>{{ stats.skill_count }} 项</div>
            <div class="k">字数</div>
            <div>{{ stats.char_count }}</div>
          </div>
        </div>

        <!-- 版本管理 -->
        <div class="spa-card">
          <h2>版本管理（3.1 / 3.2）</h2>
          <template v-if="currentId">
            <div class="row">
              <input v-model="versionName" type="text" class="grow" placeholder="版本名，如 2024-05 电商后端版" />
              <select v-model="verTemplate" class="w-auto">
                <option v-for="t in templates" :key="t.id" :value="t.id">{{ t.label }}</option>
              </select>
              <select v-model="verLang" class="w-auto">
                <option value="zh">中文</option>
                <option value="en">EN</option>
              </select>
              <button class="btn" type="button" @click="saveVersion">存为新版本</button>
            </div>
            <div style="margin-top: 10px">
              <table v-if="versions.length">
                <thead>
                  <tr><th>版本</th><th>模板</th><th>操作</th></tr>
                </thead>
                <tbody>
                  <tr v-for="v in versions" :key="v.id">
                    <td>
                      {{ v.name }}
                      <span v-if="v.is_default" class="badge ok">默认</span>
                      <div class="small muted">{{ versionTime(v) }} · {{ v.note || '' }}</div>
                    </td>
                    <td class="small">{{ v.template }} / {{ v.lang }}</td>
                    <td>
                      <div class="row">
                        <button class="btn small" type="button" @click="loadVersion(v)">载入</button>
                        <button class="btn small" type="button" @click="exportVersionFile(v, 'pdf')">PDF</button>
                        <button class="btn small" type="button" @click="exportVersionFile(v, 'docx')">Word</button>
                        <button class="btn small" type="button" @click="setDefaultVersion(v)">设默认</button>
                        <button class="btn small danger" type="button" @click="deleteVersion(v)">删除</button>
                      </div>
                    </td>
                  </tr>
                </tbody>
              </table>
              <div v-else class="small muted">暂无版本</div>
            </div>
          </template>
          <p v-else class="hint">先保存简历，系统会自动创建「默认版本」。</p>
        </div>

        <!-- 导出 -->
        <div class="spa-card">
          <h2>导出（1.2 / 1.4 / 1.5）</h2>
          <div class="row">
            <select v-model="expTemplate" class="grow">
              <option v-for="t in templates" :key="t.id" :value="t.id">{{ t.label }}</option>
            </select>
            <select v-model="expLang" class="w-auto">
              <option value="zh">中文</option>
              <option value="en">EN</option>
            </select>
          </div>
          <div class="row" style="margin-top: 8px">
            <button class="btn primary" type="button" :disabled="exporting" @click="doExport('pdf')">导出 PDF</button>
            <button class="btn" type="button" :disabled="exporting" @click="doExport('docx')">导出 Word</button>
            <label class="row small" style="margin: 0">
              <input v-model="saveOnExport" type="checkbox" />
              同时存新版本
            </label>
          </div>
          <div style="margin-top: 10px">
            <div v-if="exporting" class="small muted">正在渲染…</div>
            <div v-else-if="exportResult" class="row">
              <span class="badge ok">导出完成</span>
              <a class="btn small primary" :href="exportResult.url" target="_blank">打开 / 下载</a>
              <span class="small muted">
                {{ exportResult.display_name || '' }}{{ exportResult.pages ? ' · ' + exportResult.pages + ' 页' : '' }}
              </span>
            </div>
          </div>
        </div>

        <!-- JD 裁剪 -->
        <div class="spa-card">
          <h2>JD 动态裁剪（1.3）</h2>
          <textarea v-model="jdText" rows="6" placeholder="粘贴目标岗位 JD，系统按相关性保留 / 重排 bullet points"></textarea>
          <div class="row" style="margin-top: 8px">
            <label class="small" style="margin: 0">保留比例</label>
            <input v-model.number="keepRatio" type="number" step="0.1" min="0.3" max="1" class="w-ratio" />
            <button class="btn primary" type="button" :disabled="tailoring" @click="doTailor">生成裁剪版</button>
            <label class="row small" style="margin: 0">
              <input v-model="tailorApply" type="checkbox" />
              直接应用到编辑器
            </label>
          </div>
          <div style="margin-top: 10px">
            <div v-if="tailoring" class="small muted">计算中…</div>
            <template v-else-if="tailorResult">
              <div class="row">
                <span class="badge ok">匹配分 {{ tailorResult.match_before }} → {{ tailorResult.match_after }}</span>
                <span class="small muted">要点 {{ tailorResult.before.bullet_count }} → {{ tailorResult.after.bullet_count }} 条</span>
              </div>
              <div class="small muted" style="margin-top: 6px">{{ tailorResult.note }}</div>
              <details v-if="tailorResult.changes && tailorResult.changes.length" style="margin-top: 6px">
                <summary>查看 {{ tailorResult.changes.length }} 处调整</summary>
                <pre class="raw">{{ JSON.stringify(tailorResult.changes, null, 1) }}</pre>
              </details>
            </template>
          </div>
        </div>

        <!-- 操作日志 -->
        <div v-if="events.length" class="spa-card">
          <h2>操作日志（3.4）</h2>
          <ul class="timeline">
            <li v-for="e in events" :key="e.id">
              <div class="small">{{ e.message }}</div>
              <div class="ts">{{ String(e.created_at || '').replace('T', ' ').slice(0, 16) }} · {{ e.kind }}</div>
            </li>
          </ul>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.editor-page {
  max-width: 1240px;
}
.w-lang {
  width: 120px;
}
.w-tags {
  width: 200px;
}
.w-label {
  max-width: 150px;
}
.w-ratio {
  width: 74px;
}
</style>
