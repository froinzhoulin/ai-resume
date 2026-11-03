<script setup>
// 解析结果预览卡：同步 / 异步导入共用。纯展示，创建动作由父组件处理。
// 所有后端数据一律插值渲染，不用 v-html。
import { computed } from 'vue'
import { useRouter } from 'vue-router'

const props = defineProps({
  data: { type: Object, default: null },
})

const emit = defineEmits(['create'])

const router = useRouter()

const profile = computed(() => (props.data && props.data.profile) || {})
const basics = computed(() => profile.value.basics || {})
const warnings = computed(() => (props.data && props.data.warnings) || [])
const unmatched = computed(() => (props.data && props.data.unmatched) || [])
const ats = computed(() => (props.data && props.data.ats) || null)
const stats = computed(() => (props.data && props.data.stats) || null)
const profileJson = computed(() => JSON.stringify(profile.value, null, 2))
const confidence = computed(() => (props.data ? props.data.confidence : null))

function openResume() {
  if (props.data && props.data.resume) router.push('/resumes/' + props.data.resume.id)
}
</script>

<template>
  <div v-if="!data" class="empty">还没有解析结果。</div>
  <div v-else>
    <div class="row">
      <span class="badge" :class="confidence >= 70 ? 'ok' : 'warn'">解析置信度 {{ confidence }}%</span>
      <span v-if="data.source === 'ocr'" class="badge warn">已使用 OCR</span>
      <button v-if="data.resume" class="btn small primary" type="button" @click="openResume">打开简历 #{{ data.resume.id }}</button>
    </div>

    <ul v-if="warnings.length" class="small warn-list">
      <li v-for="(w, i) in warnings" :key="i">{{ w }}</li>
    </ul>

    <div class="kv mt-3">
      <div class="k">姓名</div><div>{{ basics.name || '（未识别）' }}</div>
      <div class="k">定位</div><div>{{ basics.headline || '-' }}</div>
      <div class="k">手机/邮箱</div><div>{{ (basics.phone || '-') }} / {{ (basics.email || '-') }}</div>
      <div class="k">工作经历</div><div>{{ (profile.experiences || []).length }} 段</div>
      <div class="k">项目</div><div>{{ (profile.projects || []).length }} 个</div>
      <div class="k">技能分组</div><div>{{ (profile.skills || []).length }} 组</div>
      <div class="k">要点</div><div>{{ stats ? stats.bullet_count : '-' }} 条</div>
    </div>

    <template v-if="ats">
      <h3>ATS 启发式检查（2.8）</h3>
      <div class="row">
        <span class="badge" :class="ats.score >= 75 ? 'ok' : 'warn'">{{ ats.score }} 分</span>
      </div>
      <ul v-if="ats.risks && ats.risks.length" class="small ats-risks">
        <li v-for="(r, i) in ats.risks" :key="i">{{ r.message }}</li>
      </ul>
      <div v-else class="small muted">未发现明显 ATS 风险。</div>
    </template>

    <div v-if="!data.resume" class="row mt-3">
      <button class="btn primary" type="button" @click="emit('create')">确认创建为简历</button>
      <span class="small muted">解析结果没问题再创建，避免产生半成品简历。</span>
    </div>

    <details class="mt-3">
      <summary>查看解析出的 JSON（可直接粘贴到编辑器）</summary>
      <pre class="raw">{{ profileJson }}</pre>
    </details>
    <details v-if="data.raw_text" class="mt-1">
      <summary>查看提取到的原文</summary>
      <pre class="raw">{{ data.raw_text }}</pre>
    </details>
    <details v-if="unmatched.length" class="mt-1">
      <summary>未识别片段（{{ unmatched.length }} 行，建议手动补录）</summary>
      <pre class="raw">{{ unmatched.join('\n') }}</pre>
    </details>
  </div>
</template>

<style scoped>
h3 {
  font-size: var(--fs-xs, 12px);
  margin: 14px 0 6px;
  font-weight: 620;
  color: var(--c-ink-soft, #6b7280);
}

.warn-list {
  margin: 8px 0 0 16px;
  color: #a8620a;
}

.ats-risks {
  margin: 6px 0 0 16px;
}

pre.raw {
  background: var(--c-surface-3, #f2f4f7);
  border: 1px solid var(--c-line, #e5e7eb);
  border-radius: 8px;
  padding: 8px 10px;
  overflow: auto;
  max-height: 320px;
  font-size: var(--fs-xs, 12px);
  line-height: 1.6;
  margin: 8px 0;
}
</style>
