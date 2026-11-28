<script setup>
// 解析结果预览卡（全 Element Plus 组件化）：同步 / 异步导入共用，纯插值渲染无 v-html。
import { computed } from 'vue'
import { useRouter } from 'vue-router'
import {
  Check,
  CircleCheckFilled,
  Document,
  DocumentCopy,
  Tickets,
  WarningFilled,
} from '@element-plus/icons-vue'

const props = defineProps({
  data: { type: Object, default: null },
  creating: { type: Boolean, default: false },
})

const emit = defineEmits(['create'])
const router = useRouter()

const profile = computed(() => (props.data && props.data.profile) || {})
const basics = computed(() => profile.value.basics || {})
const unmatched = computed(() => (props.data && props.data.unmatched) || [])
const ats = computed(() => (props.data && props.data.ats) || null)
const stats = computed(() => (props.data && props.data.stats) || null)
const profileJson = computed(() => JSON.stringify(profile.value, null, 2))

function openResume() {
  if (props.data && props.data.resume) router.push('/resumes/' + props.data.resume.id)
}
</script>

<template>
  <el-empty v-if="!data" description="还没有解析结果" :image-size="60" />
  <div v-else class="preview-wrap">
    <div v-if="data.resume" class="mb-3">
      <el-button type="primary" size="small" :icon="Document" @click="openResume">
        在编辑器打开简历 #{{ data.resume.id }}
      </el-button>
    </div>

    <el-descriptions :column="2" border size="small">
      <el-descriptions-item label="姓名">{{ basics.name || '（未识别）' }}</el-descriptions-item>
      <el-descriptions-item label="职业定位">{{ basics.headline || '-' }}</el-descriptions-item>
      <el-descriptions-item label="联系方式" :span="2">
        {{ basics.phone || '-' }} / {{ basics.email || '-' }}
      </el-descriptions-item>
      <el-descriptions-item label="工作经历">{{ (profile.experiences || []).length }} 段</el-descriptions-item>
      <el-descriptions-item label="项目经历">{{ (profile.projects || []).length }} 个</el-descriptions-item>
      <el-descriptions-item label="技能分组">{{ (profile.skills || []).length }} 组</el-descriptions-item>
      <el-descriptions-item label="经历要点">{{ stats ? stats.bullet_count : '-' }} 条</el-descriptions-item>
    </el-descriptions>

    <el-card v-if="ats" shadow="never" class="ats-card mt-3">
      <div class="spread">
        <span class="ats-title">
          <el-icon :class="ats.score >= 75 ? 'is-ok' : 'is-warn'">
            <component :is="ats.score >= 75 ? CircleCheckFilled : WarningFilled" />
          </el-icon>
          ATS 版面启发式检查
        </span>
        <el-tag :type="ats.score >= 75 ? 'success' : 'warning'" size="small" effect="light">
          {{ ats.score }} 分
        </el-tag>
      </div>
      <ul v-if="ats.risks && ats.risks.length" class="ats-list small muted">
        <li v-for="(r, i) in ats.risks" :key="i">{{ r.message }}</li>
      </ul>
      <div v-else class="small muted mt-1">未发现明显 ATS 版面风险。</div>
    </el-card>

    <div v-if="!data.resume" class="confirm-row mt-3">
      <el-button type="primary" :icon="Check" :loading="creating" @click="emit('create')">
        {{ creating ? '创建中…' : '确认创建为简历' }}
      </el-button>
      <span class="small muted">核对信息无误后再保存入库</span>
    </div>

    <el-collapse class="mt-3">
      <el-collapse-item name="json">
        <template #title>
          <span class="collapse-title">
            <el-icon><DocumentCopy /></el-icon>
            查看解析出的结构化 JSON
          </span>
        </template>
        <pre class="raw-code">{{ profileJson }}</pre>
      </el-collapse-item>
      <el-collapse-item v-if="data.raw_text" name="raw">
        <template #title>
          <span class="collapse-title">
            <el-icon><Tickets /></el-icon>
            查看提取到的原文
          </span>
        </template>
        <pre class="raw-code">{{ data.raw_text }}</pre>
      </el-collapse-item>
      <el-collapse-item v-if="unmatched.length" name="unmatched">
        <template #title>
          <span class="collapse-title">
            <el-icon class="is-warn"><WarningFilled /></el-icon>
            未识别片段（{{ unmatched.length }} 行，建议手动补录）
          </span>
        </template>
        <pre class="raw-code">{{ unmatched.join('\n') }}</pre>
      </el-collapse-item>
    </el-collapse>
  </div>
</template>

<style scoped>
.ats-card {
  background: var(--c-surface-2);
}

.ats-card :deep(.el-card__body) {
  padding: 11px 14px;
}

.ats-title {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 13px;
  font-weight: 600;
  color: var(--c-ink);
}

.is-ok {
  color: var(--c-ok);
}

.is-warn {
  color: var(--c-warn);
}

.ats-list {
  margin: 6px 0 0 18px;
  padding: 0;
}

.confirm-row {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}

.collapse-title {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.collapse-title .el-icon {
  color: var(--c-brand);
}

.collapse-title .el-icon.is-warn {
  color: var(--c-warn);
}

.raw-code {
  margin: 0;
  padding: 10px 12px;
  border-radius: 10px;
  background: var(--c-surface-2);
  border: 1px solid var(--c-line-soft);
  font-family: var(--font-mono);
  font-size: 12px;
  line-height: 1.6;
  max-height: 280px;
  overflow: auto;
  white-space: pre-wrap;
  word-break: break-word;
}
</style>
