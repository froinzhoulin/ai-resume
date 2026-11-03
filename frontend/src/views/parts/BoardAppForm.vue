<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { api } from '../../api'
import { toast } from '../../stores/tasks'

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

const props = defineProps({
  app: { type: Object, default: null },
})
const emit = defineEmits(['close', 'saved'])

const isEdit = computed(() => !!(props.app && props.app.id))

const form = reactive({
  company: '',
  role: '',
  status: 'todo',
  city: '',
  salary: '',
  channel: '',
  contact: '',
  note: '',
  next_action: '',
  next_action_at: '',
  resume_id: '',
  version_id: '',
  jd_id: '',
  auto_match: true,
})

const resumes = ref([])
const jobs = ref([])
const versionOptions = ref([])
const saving = ref(false)

async function loadVersions() {
  versionOptions.value = []
  if (!form.resume_id) return
  const res = await api('/api/resumes/' + form.resume_id + '/versions')
  if (!res.ok) {
    toast(res.error || '版本列表加载失败', 'err')
    return
  }
  versionOptions.value = res.data || []
}

onMounted(async () => {
  const a = props.app || {}
  form.company = a.company || ''
  form.role = a.role || ''
  form.status = a.status || 'todo'
  form.city = a.city || ''
  form.salary = a.salary || ''
  form.channel = a.channel || ''
  form.contact = a.contact || ''
  form.note = a.note || ''
  form.next_action = a.next_action || ''
  form.next_action_at = String(a.next_action_at || '').slice(0, 10)
  form.resume_id = a.resume_id ? String(a.resume_id) : ''
  form.version_id = a.version_id ? String(a.version_id) : ''
  form.jd_id = a.jd_id ? String(a.jd_id) : ''

  const [r1, r2] = await Promise.all([api('/api/resumes?limit=100'), api('/api/jobs?limit=100')])
  if (!r1.ok) toast(r1.error || '简历列表加载失败', 'err')
  else resumes.value = r1.data || []
  if (!r2.ok) toast(r2.error || '岗位列表加载失败', 'err')
  else jobs.value = r2.data || []
  // 编辑态：先备好版本下拉再回填 version_id（时序与旧 board.js 的 loadVersions().then 一致）
  if (form.resume_id) await loadVersions()
})

async function save() {
  const body = {
    company: form.company.trim(),
    role: form.role.trim(),
    status: form.status,
    city: form.city.trim(),
    salary: form.salary.trim(),
    channel: form.channel.trim(),
    contact: form.contact.trim(),
    note: form.note.trim(),
    next_action: form.next_action.trim(),
    next_action_at: form.next_action_at || null,
    resume_id: form.resume_id ? Number(form.resume_id) : null,
    version_id: form.version_id ? Number(form.version_id) : null,
    jd_id: form.jd_id ? Number(form.jd_id) : null,
  }
  if (!body.company && !body.role) {
    toast('公司与岗位至少填一个', 'err')
    return
  }
  saving.value = true
  // auto_match 仅创建时有意义（后端 UpdateApplicationRequest 不消费该字段）
  const res = isEdit.value
    ? await api('/api/applications/' + props.app.id, { method: 'PUT', body })
    : await api('/api/applications', { method: 'POST', body: { ...body, auto_match: form.auto_match } })
  saving.value = false
  if (!res.ok) {
    toast(res.error || '保存失败', 'err')
    return
  }
  toast('已保存', 'ok')
  emit('saved')
}
</script>

<template>
  <div class="card">
    <h2>{{ isEdit ? '编辑投递记录 #' + app.id : '新建投递记录' }}</h2>
    <div class="grid c3">
      <div><label>公司 *</label><input v-model="form.company" type="text"></div>
      <div><label>岗位 *</label><input v-model="form.role" type="text"></div>
      <div>
        <label>状态</label>
        <select v-model="form.status">
          <option v-for="s in STATUS_ORDER" :key="s" :value="s">{{ STATUS_LABELS[s] }}</option>
        </select>
      </div>
      <div><label>城市</label><input v-model="form.city" type="text"></div>
      <div><label>薪资</label><input v-model="form.salary" type="text"></div>
      <div><label>投递渠道</label><input v-model="form.channel" type="text" placeholder="官网 / Boss / 内推"></div>
      <div>
        <label>关联简历</label>
        <select v-model="form.resume_id" @change="loadVersions">
          <option value="">-</option>
          <option v-for="r in resumes" :key="r.id" :value="String(r.id)">{{ r.title }}</option>
        </select>
      </div>
      <div>
        <label>关联版本</label>
        <select v-model="form.version_id">
          <option value="">-</option>
          <option v-for="v in versionOptions" :key="v.id" :value="String(v.id)">{{ v.name }}{{ v.is_default ? '（默认）' : '' }}</option>
        </select>
      </div>
      <div>
        <label>关联岗位库 JD</label>
        <select v-model="form.jd_id">
          <option value="">-</option>
          <option v-for="j in jobs" :key="j.id" :value="String(j.id)">{{ j.company }} · {{ j.title }}</option>
        </select>
      </div>
      <div><label>联系方式</label><input v-model="form.contact" type="text"></div>
      <div><label>下一步动作</label><input v-model="form.next_action" type="text"></div>
      <div><label>下一步时间</label><input v-model="form.next_action_at" type="date"></div>
    </div>
    <div class="mt-3"><label>备注</label><textarea v-model="form.note" rows="3"></textarea></div>
    <div class="row mt-3">
      <label class="row small" style="margin: 0"><input v-model="form.auto_match" type="checkbox" class="w-auto"> 自动计算匹配分（需关联 JD）</label>
    </div>
    <div class="row end mt-4">
      <button class="btn" @click="emit('close')">取消</button>
      <button class="btn primary" :disabled="saving" @click="save">{{ saving ? '保存中…' : '保存' }}</button>
    </div>
  </div>
</template>
