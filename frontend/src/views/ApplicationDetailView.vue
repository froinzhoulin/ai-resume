<script setup>
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import {
  ArrowLeft,
  ChatDotRound,
  Check,
  Delete,
  Document,
  Edit,
  EditPen,
  Files,
  Plus,
  Right,
} from '@element-plus/icons-vue'

import { api } from '../api'
import { toast } from '../stores/tasks'

/* 状态枚举：硬编码自后端 app/lexicon.py 的 STATUS_ORDER / STATUS_LABELS（无现成端点）。 */
const STATUS_ORDER = ['todo', 'applied', 'read', 'interview', 'offer', 'rejected']
const STATUS_LABELS = {
  todo: '待投',
  applied: '已投',
  read: '已读',
  interview: '面试',
  offer: 'Offer',
  rejected: '已拒',
}

/* 阶段色：与 element-theme.css 里已对齐项目令牌的 EP 语义色对应 */
const STATUS_TAG = {
  todo: 'info',
  applied: 'primary',
  read: 'primary',
  interview: 'warning',
  offer: 'success',
  rejected: 'danger',
}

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

/* 匹配分明细的字段名 → 中文标签（原始 key 仍然保留展示，不丢信息） */
const BREAKDOWN_LABELS = {
  keyword_coverage: '关键词覆盖',
  skill_coverage: '技能覆盖',
  semantic_similarity: '语义相似度',
  quantification: '量化程度',
}

const route = useRoute()
const router = useRouter()

const loading = ref(true)
const loadError = ref('')
const app = ref(null)
const events = ref([])
const versions = ref([])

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
  jd_id: '',
  note: '',
})
const eventForm = reactive({ msg: '' }) // 添加时间线记录的表单模型
const saving = ref(false)
const deleting = ref(false)
const adding = ref(false)
const linkingId = ref(0)
const nextDialog = ref(false) // 「编辑下一步」弹窗

const hasScore = computed(
  () => !!(app.value && app.value.match_score !== null && app.value.match_score !== undefined),
)
const breakdownEntries = computed(() =>
  Object.entries((app.value && app.value.match_detail && app.value.match_detail.breakdown) || {}),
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
  form.jd_id = a.jd_id ? String(a.jd_id) : ''
  form.note = a.note || ''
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
  if (!app.value) return false
  const jdNum = Number(form.jd_id)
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
      applied_at: form.applied_at.trim() || null,
      next_action: form.next_action.trim(), // 下一步行动编辑入口
      next_action_at: form.next_action_at.trim() || null,
      url: form.url.trim(),
      jd_id: form.jd_id && !Number.isNaN(jdNum) ? jdNum : null,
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

function breakdownLabel(k) {
  return BREAKDOWN_LABELS[k] || k
}

/* 明细条的颜色：>=75 好 / >=45 中 / 其余差（沿用旧版 .bar.ok/.warn/.danger 的分档） */
function breakdownColor(v) {
  return v >= 75 ? 'var(--c-ok)' : v >= 45 ? 'var(--c-warn)' : 'var(--c-danger)'
}

/* 匹配分配色：沿用 app.css 既有的 .score-good/.score-mid/.score-bad 三档 */
function scoreClass(score) {
  return score >= 75 ? 'score-good' : score >= 50 ? 'score-mid' : 'score-bad'
}

/* 只把真正的 http(s) 链接渲染成可点链接，避免相对路径把 SPA 导航带走 */
function isHttp(u) {
  return /^https?:\/\//i.test(String(u || ''))
}

watch(() => route.params.id, load)
onMounted(load)
</script>

<template>
  <div class="spa-page detail-page">
    <div class="spa-page-head">
      <div>
        <div class="spa-page-title">
          {{ app ? (app.company || '(未填公司)') + ' · ' + (app.role || '(未填岗位)') : '投递详情' }}
        </div>
        <div v-if="app" class="small muted">创建于 {{ fmtTime(app.created_at) }}</div>
      </div>
      <el-button :icon="ArrowLeft" @click="router.push('/board')">返回看板</el-button>
    </div>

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
          <el-button size="small" type="danger" plain @click="load">重试</el-button>
        </div>
      </template>
    </el-alert>

    <div v-else class="split">
      <!-- 左栏：记录信息编辑 + 时间线 -->
      <div class="detail-col">
        <el-card shadow="never">
          <template #header>记录信息</template>
          <el-form :model="form" label-position="top" @submit.prevent>
            <el-row :gutter="12">
              <el-col :span="12">
                <el-form-item label="公司">
                  <el-input v-model="form.company" placeholder="公司名称" />
                </el-form-item>
              </el-col>
              <el-col :span="12">
                <el-form-item label="岗位">
                  <el-input v-model="form.role" placeholder="岗位名称" />
                </el-form-item>
              </el-col>
              <el-col :span="12">
                <el-form-item label="状态">
                  <el-select v-model="form.status" style="width: 100%">
                    <el-option v-for="s in STATUS_ORDER" :key="s" :label="STATUS_LABELS[s]" :value="s" />
                  </el-select>
                </el-form-item>
              </el-col>
              <el-col :span="12">
                <el-form-item label="投递渠道">
                  <el-input v-model="form.channel" placeholder="官网 / Boss / 内推" />
                </el-form-item>
              </el-col>
              <el-col :span="12">
                <el-form-item label="城市">
                  <el-input v-model="form.city" placeholder="城市" />
                </el-form-item>
              </el-col>
              <el-col :span="12">
                <el-form-item label="薪资">
                  <el-input v-model="form.salary" placeholder="薪资区间" />
                </el-form-item>
              </el-col>
              <el-col :span="12">
                <el-form-item label="联系方式">
                  <el-input v-model="form.contact" placeholder="HR / 邮箱 / 微信" />
                </el-form-item>
              </el-col>
              <el-col :span="12">
                <el-form-item label="投递日期">
                  <el-input v-model="form.applied_at" placeholder="2026-01-01" />
                </el-form-item>
              </el-col>
              <el-col :span="12">
                <el-form-item label="下一步动作">
                  <el-input v-model="form.next_action" placeholder="如：跟进 HR、准备二面" />
                </el-form-item>
              </el-col>
              <el-col :span="12">
                <el-form-item label="下一步时间">
                  <el-input v-model="form.next_action_at" placeholder="2026-01-01 10:00" />
                </el-form-item>
              </el-col>
              <el-col :span="12">
                <el-form-item label="职位链接">
                  <el-input v-model="form.url" placeholder="https://" />
                </el-form-item>
              </el-col>
              <el-col :span="12">
                <el-form-item label="关联岗位库 JD">
                  <el-input v-model="form.jd_id" placeholder="岗位库 ID" />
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
          <template #header>时间线</template>

          <el-form :model="eventForm" @submit.prevent="addEvent">
            <el-form-item class="event-form-item">
              <div class="event-row">
                <el-input
                  v-model="eventForm.msg"
                  placeholder="记录一次沟通 / 面试安排 / 结果反馈…"
                  @keydown.enter="addEvent"
                />
                <el-button type="primary" :icon="Plus" :loading="adding" @click="addEvent">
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
      <div class="detail-col">
        <el-card shadow="never">
          <template #header>记录概览</template>
          <el-descriptions :column="2" border size="small">
            <el-descriptions-item label="公司">{{ app.company || '-' }}</el-descriptions-item>
            <el-descriptions-item label="职位">{{ app.role || '-' }}</el-descriptions-item>
            <el-descriptions-item label="渠道">{{ app.channel || '-' }}</el-descriptions-item>
            <el-descriptions-item label="状态">
              <el-tag :type="statusTagType(app.status)" size="small" effect="light">
                {{ labelOf(app.status) }}
              </el-tag>
            </el-descriptions-item>
            <el-descriptions-item label="城市">{{ app.city || '-' }}</el-descriptions-item>
            <el-descriptions-item label="薪资">{{ app.salary || '-' }}</el-descriptions-item>
            <el-descriptions-item label="投递日期">
              {{ app.applied_at ? fmtTime(app.applied_at) : '-' }}
            </el-descriptions-item>
            <el-descriptions-item label="联系方式">{{ app.contact || '-' }}</el-descriptions-item>
            <el-descriptions-item label="职位链接" :span="2">
              <a v-if="isHttp(app.url)" :href="app.url" target="_blank" rel="noopener noreferrer">
                {{ app.url }}
              </a>
              <span v-else>{{ app.url || '-' }}</span>
            </el-descriptions-item>
            <el-descriptions-item label="关联岗位库 JD" :span="2">
              {{ app.jd_id ? '#' + app.jd_id : '-' }}
            </el-descriptions-item>
            <el-descriptions-item label="JD 快照" :span="2">
              <span v-if="app.jd_snapshot">已留存 {{ app.jd_snapshot.length }} 字原文</span>
              <span v-else>无快照</span>
            </el-descriptions-item>
            <el-descriptions-item label="使用的简历版本" :span="2">
              <template v-if="app.resume">
                <router-link :to="'/resumes/' + app.resume.id">{{ app.resume.title }}</router-link>
                <template v-if="app.version">
                  <span class="ver-sep">·</span>
                  {{ app.version.name }}
                  <el-tag size="small" type="info" effect="plain">
                    {{ app.version.template }} / {{ app.version.lang }}
                  </el-tag>
                </template>
                <template v-else>
                  <span class="ver-sep">·</span>未指定版本
                </template>
              </template>
              <span v-else>未关联简历</span>
            </el-descriptions-item>
          </el-descriptions>
        </el-card>

        <el-card shadow="never">
          <template #header>匹配情况</template>
          <template v-if="hasScore">
            <div class="score-head" :class="scoreClass(app.match_score)">
              <el-statistic title="匹配分" :value="app.match_score" />
              <div class="score-verdict">{{ (app.match_detail && app.match_detail.verdict) || '' }}</div>
            </div>
            <el-descriptions v-if="breakdownEntries.length" :column="1" border size="small" class="mt-3">
              <el-descriptions-item
                v-for="[k, v] in breakdownEntries"
                :key="k"
                :label="breakdownLabel(k)"
              >
                <div class="breakdown-row">
                  <el-progress
                    :percentage="Math.min(Math.round(v), 100)"
                    :color="breakdownColor(v)"
                    :stroke-width="8"
                    :show-text="false"
                  />
                  <span class="breakdown-value">{{ v }}</span>
                </div>
              </el-descriptions-item>
            </el-descriptions>
          </template>
          <el-alert
            v-else
            type="info"
            show-icon
            :closable="false"
            title="未计算匹配分"
            description="可在看板编辑记录并勾选「自动计算匹配分」，或在诊断页分析后保存。"
          />
        </el-card>

        <el-card shadow="never">
          <template #header>
            <div class="card-head">
              <span>下一步</span>
              <el-button link type="primary" size="small" :icon="Edit" @click="nextDialog = true">
                编辑
              </el-button>
            </div>
          </template>
          <div v-if="app.next_action" class="next-action">
            <el-icon><ChatDotRound /></el-icon>
            <span>{{ app.next_action }}</span>
          </div>
          <div v-else class="small muted">还没有安排下一步。</div>
          <div v-if="app.next_action_at" class="small muted next-at">
            {{ fmtTime(app.next_action_at) }}
          </div>
        </el-card>

        <el-card shadow="never">
          <template #header>使用的简历版本</template>
          <template v-if="app.resume">
            <el-descriptions :column="1" border size="small">
              <el-descriptions-item label="简历">
                <router-link :to="'/resumes/' + app.resume.id">{{ app.resume.title }}</router-link>
              </el-descriptions-item>
              <el-descriptions-item label="版本">
                <template v-if="app.version">
                  {{ app.version.name }}
                  <el-tag size="small" type="info" effect="plain">
                    {{ app.version.template }} / {{ app.version.lang }}
                  </el-tag>
                </template>
                <template v-else>-</template>
              </el-descriptions-item>
            </el-descriptions>
            <div v-if="app.version" class="row version-actions">
              <el-button
                tag="a"
                size="small"
                :icon="Document"
                :href="'/api/versions/' + app.version.id + '/export?fmt=pdf'"
                target="_blank"
              >
                导出该版本 PDF
              </el-button>
              <el-button
                tag="a"
                size="small"
                :icon="Files"
                :href="'/api/versions/' + app.version.id + '/export?fmt=docx'"
                target="_blank"
              >
                导出 Word
              </el-button>
              <el-button
                size="small"
                :icon="EditPen"
                @click="router.push({ path: '/resumes/' + app.resume.id, query: { version: app.version.id } })"
              >
                打开编辑器
              </el-button>
            </div>
          </template>
          <div v-else class="small muted">
            未关联简历。编辑记录后选择「关联简历 / 版本」，即可追溯"哪个版本投了哪家"。
          </div>
        </el-card>

        <el-card shadow="never">
          <template #header>可切换版本</template>
          <el-table :data="versions" size="small" class="version-table">
            <el-table-column label="版本" min-width="130">
              <template #default="{ row }">
                <span>{{ row.name }}</span>
                <el-tag v-if="row.is_default" size="small" type="success" effect="light">默认</el-tag>
              </template>
            </el-table-column>
            <el-table-column label="模板" min-width="110">
              <template #default="{ row }">
                <span class="small muted">{{ row.template }} / {{ row.lang }}</span>
              </template>
            </el-table-column>
            <el-table-column label="操作" width="84" align="right">
              <template #default="{ row }">
                <el-button
                  link
                  type="primary"
                  size="small"
                  :loading="linkingId === row.id"
                  @click="linkVersion(row)"
                >
                  {{ linkingId === row.id ? '关联中…' : '关联' }}
                </el-button>
              </template>
            </el-table-column>
            <template #empty>
              <el-empty description="该简历暂无版本" :image-size="72" />
            </template>
          </el-table>
        </el-card>

        <el-card shadow="never">
          <template #header>当时的 JD 原文（快照）</template>
          <template v-if="app.jd_snapshot">
            <p class="hint mt-0">
              投递时保存的快照。岗位库里的 JD 即使被删除或改写，这里仍可复盘当初投的是什么。
            </p>
            <details open>
              <summary>展开 / 收起 JD 全文（{{ app.jd_snapshot.length }} 字）</summary>
              <!-- 纯文本插值渲染，不用 v-html，避免用户输入注入 -->
              <pre class="raw">{{ app.jd_snapshot }}</pre>
            </details>
          </template>
          <div v-else class="small muted">
            这条记录没有 JD 快照。新建投递记录时选择「关联岗位库 JD」即可自动留存；在诊断页分析后点「生成投递记录」也会带上当时粘贴的 JD。
          </div>
        </el-card>
      </div>
    </div>

    <!-- 编辑下一步 -->
    <el-dialog v-model="nextDialog" title="编辑下一步" width="440px">
      <el-form :model="form" label-width="90px" @submit.prevent>
        <el-form-item label="下一步动作">
          <el-input v-model="form.next_action" placeholder="如：跟进 HR、准备二面" />
        </el-form-item>
        <el-form-item label="下一步时间">
          <el-input v-model="form.next_action_at" placeholder="2026-01-01 10:00" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="nextDialog = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="saveNext">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped>
/* 详情页：左栏可编辑 + 右栏档案摘要，排版靠 EP 的 descriptions / timeline 标准件 */
.detail-page {
  max-width: 1280px;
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

/* ---- 匹配情况 ---- */
.score-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: var(--sp-4);
}

.score-head :deep(.el-statistic__content) {
  font-size: 30px;
  font-weight: 750;
  font-variant-numeric: tabular-nums;
}

.score-head.score-good :deep(.el-statistic__content) {
  color: var(--c-ok);
}

.score-head.score-mid :deep(.el-statistic__content) {
  color: var(--c-warn);
}

.score-head.score-bad :deep(.el-statistic__content) {
  color: var(--c-danger);
}

.score-verdict {
  font-size: var(--fs-xs);
  color: var(--c-ink-soft);
}

.breakdown-row {
  display: flex;
  align-items: center;
  gap: var(--sp-3);
}

.breakdown-row .el-progress {
  flex: 1;
}

.breakdown-value {
  min-width: 34px;
  text-align: right;
  font-size: var(--fs-xs);
  font-variant-numeric: tabular-nums;
  color: var(--c-ink-soft);
}

/* ---- 概览 / 版本 ---- */
.ver-sep {
  margin: 0 4px;
  color: var(--c-ink-faint);
}

.version-actions {
  margin-top: var(--sp-3);
}

.version-table :deep(.el-table__cell) {
  padding: 6px 0;
}

.next-action {
  display: flex;
  align-items: flex-start;
  gap: 6px;
  font-size: var(--fs-sm);
  color: var(--c-ink);
  line-height: 1.6;
}

.next-action :deep(.el-icon) {
  margin-top: 3px;
  color: var(--c-brand);
}

.next-at {
  margin-top: 4px;
}
</style>
