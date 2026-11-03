<script setup>
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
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
const eventMsg = ref('')
const saving = ref(false)
const deleting = ref(false)
const adding = ref(false)
const linkingId = ref(0)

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
  if (!app.value) return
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
    return
  }
  toast('已保存', 'ok')
  // 状态变更会在后端追加时间线事件，重拉一次保证列表同步（旧版等价于整页刷新）
  await load()
}

async function remove() {
  if (!app.value) return
  if (!confirm('删除这条投递记录及其时间线？')) return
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
  const msg = eventMsg.value.trim()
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
  eventMsg.value = ''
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

function scoreClass(score) {
  return score >= 75 ? 'score-good' : score >= 50 ? 'score-mid' : 'score-bad'
}

watch(() => route.params.id, load)
onMounted(load)
</script>

<template>
  <div class="spa-page">
    <div class="spa-page-head">
      <div>
        <div class="spa-page-title">{{ app ? (app.company || '(未填公司)') + ' · ' + (app.role || '(未填岗位)') : '投递详情' }}</div>
        <div v-if="app" class="small muted">创建于 {{ fmtTime(app.created_at) }}</div>
      </div>
      <router-link class="btn" to="/board">← 返回看板</router-link>
    </div>

    <div v-if="loading" class="card"><span class="small muted">加载中…</span></div>
    <div v-else-if="loadError" class="card"><span class="small muted">{{ loadError }}</span></div>

    <div v-else class="split">
      <div>
        <div class="card">
          <h2>记录信息</h2>
          <div class="grid c2">
            <div><label>公司</label><input v-model="form.company" type="text"></div>
            <div><label>岗位</label><input v-model="form.role" type="text"></div>
            <div>
              <label>状态</label>
              <select v-model="form.status">
                <option v-for="s in STATUS_ORDER" :key="s" :value="s">{{ STATUS_LABELS[s] }}</option>
              </select>
            </div>
            <div><label>投递渠道</label><input v-model="form.channel" type="text"></div>
            <div><label>城市</label><input v-model="form.city" type="text"></div>
            <div><label>薪资</label><input v-model="form.salary" type="text"></div>
            <div><label>联系方式</label><input v-model="form.contact" type="text"></div>
            <div><label>投递日期</label><input v-model="form.applied_at" type="text"></div>
            <div><label>下一步动作</label><input v-model="form.next_action" type="text"></div>
            <div><label>下一步时间</label><input v-model="form.next_action_at" type="text"></div>
            <div><label>职位链接</label><input v-model="form.url" type="text"></div>
            <div><label>关联岗位库 JD</label><input v-model="form.jd_id" type="text" placeholder="岗位库 ID"></div>
          </div>
          <div class="mt-3"><label>备注</label><textarea v-model="form.note" rows="4"></textarea></div>
          <div class="row end mt-4">
            <button class="btn danger" :disabled="deleting" @click="remove">{{ deleting ? '删除中…' : '删除记录' }}</button>
            <button class="btn primary" :disabled="saving" @click="save">{{ saving ? '保存中…' : '保存' }}</button>
          </div>
        </div>

        <div class="card">
          <h2>时间线</h2>
          <div class="row">
            <input
              v-model="eventMsg"
              type="text"
              class="grow"
              placeholder="记录一次沟通 / 面试安排 / 结果反馈…"
              @keydown.enter="addEvent"
            >
            <button class="btn" :disabled="adding" @click="addEvent">{{ adding ? '添加中…' : '添加记录' }}</button>
          </div>
          <ul class="timeline mt-4">
            <li v-for="e in events" :key="e.id">
              <div>{{ e.message }}</div>
              <div class="ts">
                {{ fmtTime(e.created_at) }} · {{ e.kind }}<template v-if="e.from_status"> · {{ labelOf(e.from_status) }} → {{ labelOf(e.to_status) }}</template>
              </div>
            </li>
            <li v-if="!events.length" class="muted small">暂无记录</li>
          </ul>
        </div>
      </div>

      <div>
        <div class="card">
          <h2>匹配情况</h2>
          <template v-if="hasScore">
            <div class="score-ring">
              <div class="score-num" :class="scoreClass(app.match_score)">{{ app.match_score }}</div>
              <div class="small muted">{{ (app.match_detail && app.match_detail.verdict) || '' }}</div>
            </div>
            <div v-if="breakdownEntries.length" class="small mt-3">
              <template v-for="[k, v] in breakdownEntries" :key="k">
                <div class="spread"><span>{{ k }}</span><span>{{ v }}</span></div>
                <div class="bar" :class="v >= 75 ? 'ok' : v >= 45 ? 'warn' : 'danger'">
                  <span :style="{ width: Math.min(v, 100) + '%' }"></span>
                </div>
              </template>
            </div>
          </template>
          <div v-else class="small muted">未计算匹配分。可在看板编辑记录并勾选「自动计算匹配分」，或在诊断页分析后保存。</div>
        </div>

        <div class="card">
          <h2>使用的简历版本</h2>
          <template v-if="app.resume">
            <div class="kv">
              <div class="k">简历</div>
              <div><router-link :to="'/resumes/' + app.resume.id">{{ app.resume.title }}</router-link></div>
              <div class="k">版本</div>
              <div>
                <template v-if="app.version">{{ app.version.name }} <span class="badge ghost">{{ app.version.template }} / {{ app.version.lang }}</span></template>
                <template v-else>-</template>
              </div>
            </div>
            <div v-if="app.version" class="row mt-3">
              <a class="btn small" :href="'/api/versions/' + app.version.id + '/export?fmt=pdf'" target="_blank">导出该版本 PDF</a>
              <a class="btn small" :href="'/api/versions/' + app.version.id + '/export?fmt=docx'" target="_blank">导出 Word</a>
              <router-link class="btn small" :to="{ path: '/resumes/' + app.resume.id, query: { version: app.version.id } }">打开编辑器</router-link>
            </div>
          </template>
          <div v-else class="small muted">未关联简历。编辑记录后选择「关联简历 / 版本」，即可追溯"哪个版本投了哪家"。</div>
        </div>

        <div class="card">
          <h2>可切换版本</h2>
          <table v-if="versions.length">
            <thead><tr><th>版本</th><th>模板</th><th></th></tr></thead>
            <tbody>
              <tr v-for="v in versions" :key="v.id">
                <td>{{ v.name }} <span v-if="v.is_default" class="badge ok">默认</span></td>
                <td class="small">{{ v.template }} / {{ v.lang }}</td>
                <td>
                  <button class="btn small" :disabled="linkingId === v.id" @click="linkVersion(v)">
                    {{ linkingId === v.id ? '关联中…' : '关联' }}
                  </button>
                </td>
              </tr>
            </tbody>
          </table>
          <div v-else class="small muted">该简历暂无版本。</div>
        </div>

        <div class="card">
          <h2>当时的 JD 原文（快照）</h2>
          <template v-if="app.jd_snapshot">
            <p class="hint mt-0">投递时保存的快照。岗位库里的 JD 即使被删除或改写，这里仍可复盘当初投的是什么。</p>
            <details open>
              <summary>展开 / 收起 JD 全文（{{ app.jd_snapshot.length }} 字）</summary>
              <!-- 纯文本插值渲染，不用 v-html，避免用户输入注入 -->
              <pre class="raw">{{ app.jd_snapshot }}</pre>
            </details>
          </template>
          <div v-else class="small muted">这条记录没有 JD 快照。新建投递记录时选择「关联岗位库 JD」即可自动留存；在诊断页分析后点「生成投递记录」也会带上当时粘贴的 JD。</div>
        </div>
      </div>
    </div>
  </div>
</template>
