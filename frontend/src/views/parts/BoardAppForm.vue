<script setup>
import { computed, onMounted, reactive, ref } from 'vue'

import { Check, Close } from '@element-plus/icons-vue'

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

const visible = ref(true) // 抽屉开合；关闭后由 @close 通知父组件卸载本组件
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

/* 抽屉关闭（右上角关闭按钮 / 点击遮罩 / 取消按钮）→ 通知父组件清空 formTarget */
function onClosed() {
  emit('close')
}
</script>

<template>
  <el-drawer
    v-model="visible"
    class="board-form-drawer"
    direction="rtl"
    size="540px"
    :title="isEdit ? '编辑投递记录 #' + app.id : '新建投递记录'"
    @close="onClosed"
  >
    <el-form :model="form" label-width="92px" label-position="top" @submit.prevent>
      <el-row :gutter="12">
        <el-col :span="12">
          <el-form-item label="公司" required>
            <el-input v-model="form.company" placeholder="公司名称" />
          </el-form-item>
        </el-col>
        <el-col :span="12">
          <el-form-item label="岗位" required>
            <el-input v-model="form.role" placeholder="岗位名称" />
          </el-form-item>
        </el-col>

        <el-col :span="8">
          <el-form-item label="状态">
            <el-select v-model="form.status" style="width: 100%">
              <el-option v-for="s in STATUS_ORDER" :key="s" :label="STATUS_LABELS[s]" :value="s" />
            </el-select>
          </el-form-item>
        </el-col>
        <el-col :span="8">
          <el-form-item label="城市">
            <el-input v-model="form.city" placeholder="城市" />
          </el-form-item>
        </el-col>
        <el-col :span="8">
          <el-form-item label="薪资">
            <el-input v-model="form.salary" placeholder="薪资区间" />
          </el-form-item>
        </el-col>

        <el-col :span="8">
          <el-form-item label="投递渠道">
            <el-input v-model="form.channel" placeholder="官网 / Boss / 内推" />
          </el-form-item>
        </el-col>
        <el-col :span="16">
          <el-form-item label="联系方式">
            <el-input v-model="form.contact" placeholder="HR / 邮箱 / 微信" />
          </el-form-item>
        </el-col>

        <el-col :span="12">
          <el-form-item label="关联简历">
            <el-select v-model="form.resume_id" placeholder="不关联" style="width: 100%" @change="loadVersions">
              <el-option label="-" value="" />
              <el-option v-for="r in resumes" :key="r.id" :label="r.title" :value="String(r.id)" />
            </el-select>
          </el-form-item>
        </el-col>
        <el-col :span="12">
          <el-form-item label="关联版本">
            <el-select v-model="form.version_id" placeholder="不关联" style="width: 100%">
              <el-option label="-" value="" />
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
            <el-select v-model="form.jd_id" placeholder="不关联" style="width: 100%">
              <el-option label="-" value="" />
              <el-option
                v-for="j in jobs"
                :key="j.id"
                :label="j.company + ' · ' + j.title"
                :value="String(j.id)"
              />
            </el-select>
          </el-form-item>
        </el-col>

        <el-col :span="12">
          <el-form-item label="下一步动作">
            <el-input v-model="form.next_action" placeholder="如：跟进 HR、准备二面" />
          </el-form-item>
        </el-col>
        <el-col :span="12">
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
            <el-input v-model="form.note" type="textarea" :rows="3" placeholder="补充说明" />
          </el-form-item>
        </el-col>

        <el-col :span="24">
          <el-form-item label="匹配分">
            <el-checkbox v-model="form.auto_match">自动计算匹配分（需关联 JD）</el-checkbox>
          </el-form-item>
        </el-col>
      </el-row>
    </el-form>

    <template #footer>
      <div class="form-actions">
        <el-button :icon="Close" @click="visible = false">取消</el-button>
        <el-button type="primary" :icon="Check" :loading="saving" @click="save">
          {{ saving ? '保存中…' : '保存' }}
        </el-button>
      </div>
    </template>
  </el-drawer>
</template>

<style scoped>
/* 抽屉表单：标签在上、控件满宽，窄栏里更好读 */
.board-form-drawer :deep(.el-drawer__body) {
  padding-top: 6px;
}

.board-form-drawer :deep(.el-form-item__label) {
  padding-bottom: 2px;
  color: var(--c-ink-soft);
}

.form-actions {
  display: flex;
  justify-content: flex-end;
  gap: var(--sp-3);
}
</style>
