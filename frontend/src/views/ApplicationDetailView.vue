<script setup>
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import {
  ArrowLeft,
  Check,
  Clock,
  Delete,
  Document,
  EditPen,
  Microphone,
  Plus,
  Promotion,
  Refresh,
  Right,
} from '@element-plus/icons-vue'

import { api } from '../api'
import PageHeader from '../components/PageHeader.vue'
import PitchDialog from '../components/PitchDialog.vue'
import { STATUS_LABELS, STATUS_ORDER, STATUS_TAG } from '../constants'
import { toast } from '../stores/tasks'
import { downloadFollowupIcs } from '../utils/ics'
import ApplicationSidePanel from './parts/ApplicationSidePanel.vue'

/* 时间线事件类型 → el-timeline-item 的 type（颜色即语义）：
 * create=开始投递(绿)、status=状态流转(蓝)、note=人工备注(灰)、version=版本关联(琥珀) */
const EVENT_TYPE = {
  create: 'success',
  status: 'primary',
  note: 'info',
  tip: 'info',
  version: 'warning',
  system: 'info',
  export: 'info',
  import: 'info',
  rewrite: 'warning',
}

const route = useRoute()
const router = useRouter()

const loading = ref(true)
const loadError = ref('')
const app = ref(null)
const events = ref([])
const versions = ref([])
const resumes = ref([])
const jobs = ref([])

const form = reactive({
  company: '',
  role: '',
  status: 'todo',
  channel: '',
  city: '',
  salary: '',
  contact: '',
  applied_at: '',
  next_action: '',
  next_action_at: '',
  url: '',
  resume_id: '',
  jd_id: '',
  note: '',
})
const eventForm = reactive({ msg: '' }) // 添加时间线记录的表单模型
const saving = ref(false)
const deleting = ref(false)
const adding = ref(false)
const linkingId = ref(0)
const nextDialog = ref(false) // 「编辑下一步」弹窗
const pitchOpen = ref(false)
const unlinkVersion = computed(() =>
  app.value?.version_id && String(form.resume_id || '') !== String(app.value.resume_id || ''),
)

/* 一次请求同时拿详情与时间线（GET /api/applications/{id}/timeline 返回 {application, events}） */
async function load() {
  loading.value = true
  loadError.value = ''
  const res = await api('/api/applications/' + route.params.id + '/timeline')
  if (!res.ok) {
    loadError.value = res.error || '加载失败'
    app.value = null
    events.value = []
    loading.value = false
    toast(loadError.value, 'err')
    return
  }
  app.value = res.data.application
  events.value = res.data.events || []
  fillForm(app.value)
  loading.value = false
  loadVersions()
}

function fillForm(a) {
  form.company = a.company || ''
  form.role = a.role || ''
  form.status = a.status || 'todo'
  form.channel = a.channel || ''
  form.city = a.city || ''
  form.salary = a.salary || ''
  form.contact = a.contact || ''
  form.applied_at = a.applied_at || ''
  form.next_action = a.next_action || ''
  form.next_action_at = a.next_action_at || ''
  form.url = a.url || ''
  form.resume_id = a.resume_id ? String(a.resume_id) : ''
  form.jd_id = a.jd_id ? String(a.jd_id) : ''
  form.note = a.note || ''
}

async function loadOptions() {
  const [r1, r2] = await Promise.all([api('/api/resumes?limit=200'), api('/api/jobs?limit=200')])
  if (r1.ok) resumes.value = Array.isArray(r1.data) ? r1.data : []
  if (r2.ok) jobs.value = Array.isArray(r2.data) ? r2.data : []
}

/* 可切换版本：来自当前关联简历的版本列表 */
async function loadVersions() {
  versions.value = []
  if (!app.value || !app.value.resume_id) return
  const res = await api('/api/resumes/' + app.value.resume_id + '/versions')
  if (!res.ok) {
    toast(res.error || '版本列表加载失败', 'err')
    return
  }
  versions.value = res.data || []
}

async function save() {
  if (!app.value || saving.value) return false
  const jdStr = String(form.jd_id || '').trim()
  const jdNum = jdStr ? Number(jdStr) : null
  const resumeStr = String(form.resume_id || '').trim()
  const resumeNum = resumeStr ? Number(resumeStr) : null
  saving.value = true
  const res = await api('/api/applications/' + app.value.id, {
    method: 'PUT',
    body: {
      company: form.company.trim(),
      role: form.role.trim(),
      status: form.status,
      channel: form.channel.trim(),
      city: form.city.trim(),
      salary: form.salary.trim(),
      contact: form.contact.trim(),
      applied_at: String(form.applied_at || '').trim() || null,
      next_action: form.next_action.trim(),
      next_action_at: String(form.next_action_at || '').trim() || null,
      url: form.url.trim(),
      resume_id: Number.isInteger(resumeNum) && resumeNum > 0 ? resumeNum : null,
      ...(unlinkVersion.value ? { version_id: null } : {}),
      jd_id: Number.isInteger(jdNum) && jdNum > 0 ? jdNum : null,
      note: form.note,
    },
  })
  saving.value = false
  if (!res.ok) {
    toast(res.error || '保存失败', 'err')
    return false
  }
  toast('已保存', 'ok')
  // 状态变更会在后端追加时间线事件，重拉一次保证列表同步（旧版等价于整页刷新）
  await load()
  return true
}

/* 「编辑下一步」弹窗的确认：走与保存按钮完全相同的写入路径（整单 PUT） */
async function saveNext() {
  const ok = await save()
  if (ok) nextDialog.value = false
}

async function remove() {
  if (!app.value) return
  deleting.value = true
  const res = await api('/api/applications/' + app.value.id, { method: 'DELETE' })
  deleting.value = false
  if (!res.ok) {
    toast(res.error || '删除失败', 'err')
    return
  }
  toast('已删除', 'ok')
  router.push('/board') // 路由 base 为 /app/，实际落在 /app/board
}

async function addEvent() {
  if (adding.value) return
  const msg = eventForm.msg.trim()
  if (!msg) {
    toast('请填写内容', 'err')
    return
  }
  adding.value = true
  const res = await api('/api/applications/' + app.value.id + '/events', {
    method: 'POST',
    body: { message: msg },
  })
  adding.value = false
  if (!res.ok) {
    toast(res.error || '添加失败', 'err')
    return
  }
  toast('已记录', 'ok')
  eventForm.msg = ''
  await load()
}

async function linkVersion(v) {
  if (!app.value) return
  linkingId.value = v.id
  const res = await api('/api/applications/' + app.value.id, {
    method: 'PUT',
    body: { version_id: v.id },
  })
  linkingId.value = 0
  if (!res.ok) {
    toast(res.error || '关联版本失败', 'err')
    return
  }
  toast('已关联版本', 'ok')
  await load()
}

function fmtTime(s) {
  return String(s || '').replace('T', ' ').slice(0, 16)
}

function labelOf(s) {
  return STATUS_LABELS[s] || s
}

function statusTagType(status) {
  return STATUS_TAG[status] || 'info'
}

function eventType(kind) {
  return EVENT_TYPE[kind] || 'primary'
}

function exportCalendarIcs() {
  if (!app.value) return
  if ((form.next_action_at || '') !== (app.value.next_action_at || '') || !downloadFollowupIcs(app.value)) {
    toast('请先填写并保存有效的「下一步时间」，再加入日历', 'warn')
    return
  }
  toast('已下载日历提醒 (.ics)，可导入系统日历或 Outlook', 'ok')
}

watch(() => route.params.id, load)
onMounted(() => {
  load()
  loadOptions()
})
</script>

<template>
  <div class="spa-page detail-page">
    <PageHeader
      :title="app ? `${app.company || '(未填公司)'} · ${app.role || '(未填岗位)'}` : '投递详情'"
      :subtitle="app ? `创建于 ${fmtTime(app.created_at)}` : '查看投递记录、时间线与关联简历版本'"
      :icon="Document"
      :badge="app ? labelOf(app.status) : ''"
      :badge-type="app ? statusTagType(app.status) : 'info'"
    >
      <template #actions>
        <el-button v-if="app" :icon="Promotion" @click="pitchOpen = true">
          生成打招呼 / 求职信
        </el-button>
        <el-button
          v-if="app"
          type="primary"
          plain
          :icon="Microphone"
          @click="router.push({ path: '/interview', query: { application_id: app.id } })"
        >
          AI 模拟面试
        </el-button>
        <el-button :icon="ArrowLeft" @click="router.push('/board')">返回看板</el-button>
      </template>
    </PageHeader>

    <el-card v-if="loading" shadow="never" class="detail-loading">
      <el-skeleton :rows="5" animated />
    </el-card>

    <el-alert
      v-else-if="loadError"
      type="error"
      show-icon
      :title="loadError"
      class="detail-error"
    >
      <template #default>
        <div class="error-body">
          <span>这条记录没能加载出来，检查后端服务或网络后重试。</span>
          <el-button size="small" type="danger" plain :icon="Refresh" @click="load">重试</el-button>
        </div>
      </template>
    </el-alert>

    <div v-else class="split">
      <!-- 左栏：记录信息编辑 + 时间线 -->
      <div class="detail-col">
        <el-card shadow="never">
          <template #header>
            <span class="card-head-title">
              <el-icon><EditPen /></el-icon>
              记录信息
            </span>
          </template>
          <el-form :model="form" label-position="top" @submit.prevent>
            <el-row :gutter="12">
              <el-col :xs="24" :sm="12">
                <el-form-item label="公司">
                  <el-input v-model="form.company" placeholder="公司名称" />
                </el-form-item>
              </el-col>
              <el-col :xs="24" :sm="12">
                <el-form-item label="岗位">
                  <el-input v-model="form.role" placeholder="岗位名称" />
                </el-form-item>
              </el-col>
              <el-col :xs="24" :sm="12">
                <el-form-item label="状态">
                  <el-select v-model="form.status" style="width: 100%">
                    <el-option v-for="s in STATUS_ORDER" :key="s" :label="STATUS_LABELS[s]" :value="s" />
                  </el-select>
                </el-form-item>
              </el-col>
              <el-col :xs="24" :sm="12">
                <el-form-item label="投递渠道">
                  <el-input v-model="form.channel" placeholder="官网 / Boss / 内推" />
                </el-form-item>
              </el-col>
              <el-col :xs="24" :sm="12">
                <el-form-item label="城市">
                  <el-input v-model="form.city" placeholder="城市" />
                </el-form-item>
              </el-col>
              <el-col :xs="24" :sm="12">
                <el-form-item label="薪资">
                  <el-input v-model="form.salary" placeholder="薪资区间" />
                </el-form-item>
              </el-col>
              <el-col :xs="24" :sm="12">
                <el-form-item label="联系方式">
                  <el-input v-model="form.contact" placeholder="HR / 邮箱 / 微信" />
                </el-form-item>
              </el-col>
              <el-col :xs="24" :sm="12">
                <el-form-item label="投递日期">
                  <el-date-picker
                    v-model="form.applied_at"
                    type="date"
                    value-format="YYYY-MM-DD"
                    placeholder="选择投递日期"
                    style="width: 100%"
                  />
                </el-form-item>
              </el-col>
              <el-col :xs="24" :sm="12">
                <el-form-item label="下一步动作">
                  <el-input v-model="form.next_action" placeholder="如：跟进 HR、准备二面" />
                </el-form-item>
              </el-col>
              <el-col :xs="24" :sm="12">
                <el-form-item label="下一步时间">
                  <el-date-picker
                    v-model="form.next_action_at"
                    type="date"
                    value-format="YYYY-MM-DD"
                    placeholder="选择提醒日期"
                    style="width: 100%"
                  />
                </el-form-item>
              </el-col>
              <el-col :xs="24" :sm="12">
                <el-form-item label="职位链接">
                  <el-input v-model="form.url" placeholder="https://" />
                </el-form-item>
              </el-col>
              <el-col :xs="24" :sm="12">
                <el-form-item label="关联简历">
                  <el-select v-model="form.resume_id" clearable filterable placeholder="不关联" style="width: 100%">
                    <el-option v-for="r in resumes" :key="r.id" :label="r.title" :value="String(r.id)" />
                  </el-select>
                  <span v-if="unlinkVersion" role="status" class="small muted">保存后将解除原版本关联，保留历史投递快照。</span>
                </el-form-item>
              </el-col>
              <el-col :xs="24" :sm="12">
                <el-form-item label="关联岗位库 JD">
                  <el-select v-model="form.jd_id" clearable filterable placeholder="不关联" style="width: 100%">
                    <el-option
                      v-for="j in jobs"
                      :key="j.id"
                      :label="`${j.company} · ${j.title}${j.city ? '（' + j.city + '）' : ''}`"
                      :value="String(j.id)"
                    />
                  </el-select>
                </el-form-item>
              </el-col>
              <el-col :span="24">
                <el-form-item label="备注">
                  <el-input v-model="form.note" type="textarea" :rows="4" placeholder="补充说明" />
                </el-form-item>
              </el-col>
            </el-row>
          </el-form>

          <div class="row end form-actions">
            <el-popconfirm
              title="删除这条投递记录及其时间线？"
              confirm-button-text="删除"
              cancel-button-text="取消"
              confirm-button-type="danger"
              :width="240"
              @confirm="remove"
            >
              <template #reference>
                <el-button type="danger" plain :icon="Delete" :loading="deleting">删除记录</el-button>
              </template>
            </el-popconfirm>
            <el-button type="primary" :icon="Check" :loading="saving" @click="save">
              {{ saving ? '保存中…' : '保存' }}
            </el-button>
          </div>
        </el-card>

        <el-card shadow="never" class="detail-timeline">
          <template #header>
            <span class="card-head-title">
              <el-icon><Clock /></el-icon>
              时间线
            </span>
          </template>

          <el-form :model="eventForm" @submit.prevent="addEvent">
            <el-form-item class="event-form-item">
              <div class="event-row">
                <el-input
                  v-model="eventForm.msg"
                  placeholder="记录一次沟通 / 面试安排 / 结果反馈…"
                />
                <el-button type="primary" :icon="Plus" :loading="adding" native-type="submit">
                  添加记录
                </el-button>
              </div>
            </el-form-item>
          </el-form>

          <el-timeline v-if="events.length" class="event-timeline">
            <el-timeline-item
              v-for="e in events"
              :key="e.id"
              :type="eventType(e.kind)"
              :timestamp="fmtTime(e.created_at)"
              placement="top"
            >
              <div class="event-msg">{{ e.message }}</div>
              <div class="event-meta">
                <el-tag size="small" type="info" effect="plain">{{ e.kind }}</el-tag>
                <span v-if="e.from_status" class="event-status">
                  <el-tag size="small" type="info" effect="plain">{{ labelOf(e.from_status) }}</el-tag>
                  <el-icon><Right /></el-icon>
                  <el-tag size="small" :type="statusTagType(e.to_status)" effect="light">
                    {{ labelOf(e.to_status) }}
                  </el-tag>
                </span>
              </div>
            </el-timeline-item>
          </el-timeline>
          <el-empty v-else description="暂无记录" :image-size="72" />
        </el-card>
      </div>

      <!-- 右栏：档案摘要 / 匹配 / 下一步 / 版本 / JD 快照 -->
      <ApplicationSidePanel
        :app="app"
        :versions="versions"
        :linking-id="linkingId"
        :status-labels="STATUS_LABELS"
        :status-tag="STATUS_TAG"
        @export-ics="exportCalendarIcs"
        @edit-next="nextDialog = true"
        @link-version="linkVersion"
      />
    </div>

    <!-- 编辑下一步 -->
    <el-dialog v-model="nextDialog" title="编辑下一步" width="min(440px, 92vw)">
      <el-form :model="form" label-width="90px" @submit.prevent>
        <el-form-item label="下一步动作">
          <el-input v-model="form.next_action" placeholder="如：跟进 HR、准备二面" />
        </el-form-item>
        <el-form-item label="下一步时间">
          <el-date-picker
            v-model="form.next_action_at"
            type="date"
            value-format="YYYY-MM-DD"
            placeholder="选择提醒日期"
            style="width: 100%"
          />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="nextDialog = false">取消</el-button>
        <el-button type="primary" :icon="Check" :loading="saving" @click="saveNext">保存</el-button>
      </template>
    </el-dialog>

    <PitchDialog
      v-if="app"
      v-model="pitchOpen"
      :application-id="app.id"
      :resume-id="app.resume_id || ''"
      :version-id="app.version_id || ''"
      :job-id="app.jd_id || ''"
      :jd-text="app.jd_snapshot || ''"
      :company="app.company || ''"
      :job-title="app.role || ''"
    />
  </div>
</template>

<style scoped>
/* 详情页：左栏可编辑 + 右栏档案摘要，排版靠 EP 的 descriptions / timeline 标准件 */
.detail-page {
  max-width: 1280px;
}

.split {
  display: grid;
  grid-template-columns: minmax(0, 1.15fr) minmax(0, 0.85fr);
  gap: var(--sp-5);
  align-items: start;
}

@media (max-width: 960px) {
  .split {
    grid-template-columns: minmax(0, 1fr);
  }
}

.detail-loading :deep(.el-card__body) {
  padding: 20px;
}

.detail-error {
  margin-bottom: var(--sp-4);
}

.error-body {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--sp-4);
  font-size: var(--fs-xs);
  line-height: 1.6;
}

.detail-col > .el-card + .el-card {
  margin-top: var(--sp-4);
}

.detail-col :deep(.el-card__header) {
  font-weight: 650;
}

.card-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--sp-3);
}

.form-actions {
  padding-top: var(--sp-2);
  border-top: 1px solid var(--c-line-soft);
  margin-top: var(--sp-2);
}

/* ---- 时间线 ---- */
.event-form-item {
  margin-bottom: var(--sp-4);
}

.event-row {
  display: flex;
  gap: var(--sp-3);
  width: 100%;
}

.event-row .el-input {
  flex: 1;
}

.event-timeline {
  padding-left: 2px;
}

.event-timeline :deep(.el-timeline-item__timestamp) {
  font-size: var(--fs-xxs);
  color: var(--c-ink-faint);
}

.event-msg {
  font-size: var(--fs-sm);
  color: var(--c-ink);
  line-height: 1.6;
}

.event-meta {
  display: flex;
  align-items: center;
  gap: var(--sp-2);
  margin-top: 5px;
}

.event-status {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-size: var(--fs-xxs);
  color: var(--c-ink-faint);
}
</style>
