<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { Check, Close } from '@element-plus/icons-vue'

import { api } from '../../api'
import { STATUS_LABELS, STATUS_ORDER } from '../../constants'
import { toast } from '../../stores/tasks'

const props = defineProps({
  app: { type: Object, default: null },
})
const emit = defineEmits(['close', 'saved'])

const isEdit = computed(() => !!(props.app && props.app.id))

const visible = ref(true)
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
  const id = form.resume_id
  if (!id) return
  const res = await api('/api/resumes/' + id + '/versions')
  if (form.resume_id !== id) return
  if (!res.ok) {
    toast(res.error || '版本列表加载失败', 'err')
    return
  }
  versionOptions.value = res.data || []
}

async function onResumeChange() {
  form.version_id = ''
  await loadVersions()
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
  form.auto_match = a.id ? Boolean(a.auto_match) : true

  const [r1, r2] = await Promise.all([api('/api/resumes?limit=200'), api('/api/jobs?limit=200')])
  if (!r1.ok) toast(r1.error || '简历列表加载失败', 'err')
  else resumes.value = r1.data || []
  if (!r2.ok) toast(r2.error || '岗位列表加载失败', 'err')
  else jobs.value = r2.data || []
  if (form.resume_id) await loadVersions()
})

// 从诊断页带来的临时 JD 只随这条投递保存。另选岗位时由服务端读取该岗位的正文。
const draftJd = computed(() => !isEdit.value && !form.jd_id ? props.app?.jd_snapshot : '')

async function save() {
  if (saving.value) return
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
    ...(draftJd.value ? { jd_snapshot: draftJd.value } : {}),
    auto_match: form.auto_match,
  }
  if (!body.company && !body.role) {
    toast('公司与岗位至少填写一项', 'err')
    return
  }
  saving.value = true
  const res = isEdit.value
    ? await api('/api/applications/' + props.app.id, { method: 'PUT', body })
    : await api('/api/applications', { method: 'POST', body })
  saving.value = false
  if (!res.ok) {
    toast(res.error || '保存失败', 'err')
    return
  }
  toast('已保存', 'ok')
  emit('saved')
}

function onClosed() {
  emit('close')
}
</script>

<template>
  <el-drawer
    v-model="visible"
    class="board-form-drawer"
    direction="rtl"
    size="min(540px, 94vw)"
    :title="isEdit ? '编辑投递记录 #' + app.id : '新建投递记录'"
    @close="onClosed"
  >
    <el-form :model="form" label-position="top" @submit.prevent="save">
      <el-row :gutter="12">
        <el-col :xs="24" :sm="12">
          <el-form-item label="公司名称">
            <el-input v-model="form.company" placeholder="公司名称（与岗位至少填一项）" />
          </el-form-item>
        </el-col>
        <el-col :xs="24" :sm="12">
          <el-form-item label="岗位名称">
            <el-input v-model="form.role" placeholder="岗位名称" />
          </el-form-item>
        </el-col>

        <el-col :xs="24" :sm="8">
          <el-form-item label="当前阶段">
            <el-select v-model="form.status" style="width: 100%">
              <el-option v-for="s in STATUS_ORDER" :key="s" :label="STATUS_LABELS[s]" :value="s" />
            </el-select>
          </el-form-item>
        </el-col>
        <el-col :xs="12" :sm="8">
          <el-form-item label="城市">
            <el-input v-model="form.city" placeholder="城市" />
          </el-form-item>
        </el-col>
        <el-col :xs="12" :sm="8">
          <el-form-item label="薪资">
            <el-input v-model="form.salary" placeholder="如 30-50K" />
          </el-form-item>
        </el-col>

        <el-col :xs="24" :sm="8">
          <el-form-item label="投递渠道">
            <el-input v-model="form.channel" placeholder="官网 / Boss / 内推" />
          </el-form-item>
        </el-col>
        <el-col :xs="24" :sm="16">
          <el-form-item label="联系人 / 方式">
            <el-input v-model="form.contact" placeholder="HR 姓名 / 邮箱 / 微信" />
          </el-form-item>
        </el-col>

        <el-col :xs="24" :sm="12">
          <el-form-item label="关联简历">
            <el-select v-model="form.resume_id" clearable placeholder="不关联" style="width: 100%" @change="onResumeChange">
              <el-option v-for="r in resumes" :key="r.id" :label="r.title" :value="String(r.id)" />
            </el-select>
          </el-form-item>
        </el-col>
        <el-col :xs="24" :sm="12">
          <el-form-item label="关联版本">
            <el-select
              v-model="form.version_id"
              clearable
              :placeholder="form.resume_id ? '主简历（当前内容）' : '不关联'"
              :disabled="!form.resume_id"
              style="width: 100%"
            >
              <el-option
                v-for="v in versionOptions"
                :key="v.id"
                :label="v.name + (v.is_default ? '（默认）' : '')"
                :value="String(v.id)"
              />
            </el-select>
          </el-form-item>
        </el-col>

        <el-col :span="24">
          <el-form-item label="关联岗位库 JD">
            <el-select v-model="form.jd_id" filterable clearable placeholder="不关联" style="width: 100%">
              <el-option
                v-for="j in jobs"
                :key="j.id"
                :label="[j.company, j.title].filter(Boolean).join(' · ') + (j.city ? '（' + j.city + '）' : '')"
                :value="String(j.id)"
              />
            </el-select>
          </el-form-item>
          <p v-if="draftJd" class="small muted" role="status">本次诊断的 JD 将随投递记录保存。选择库中岗位可改用该岗位的 JD。</p>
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
              placeholder="选择日期"
              style="width: 100%"
            />
          </el-form-item>
        </el-col>

        <el-col :span="24">
          <el-form-item label="备注">
            <el-input v-model="form.note" type="textarea" :rows="3" placeholder="补充记录" />
          </el-form-item>
        </el-col>

        <el-col :span="24">
          <el-form-item label="匹配度计算">
            <el-checkbox v-model="form.auto_match">用关联的简历与 JD 自动计算匹配分</el-checkbox>
          </el-form-item>
        </el-col>
        <el-col v-if="form.status !== 'todo' && !app?.applied_at" :span="24">
          <p class="small muted">首次登记投递时会留存当前选择的简历内容和 JD。</p>
        </el-col>
      </el-row>
    </el-form>

    <template #footer>
      <div class="form-actions">
        <el-button :icon="Close" @click="visible = false">取消</el-button>
        <el-button type="primary" :icon="Check" :loading="saving" @click="save">
          {{ saving ? '保存中…' : '保存记录' }}
        </el-button>
      </div>
    </template>
  </el-drawer>
</template>

<style scoped>
.board-form-drawer :deep(.el-drawer__body) {
  padding-top: 8px;
}

.form-actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
}
</style>
