<script setup>
// 投递详情右侧档案面板：记录概览、匹配情况、下一步与日历提醒、关联/切换版本及 JD 快照。
import { computed } from 'vue'
import { useRouter } from 'vue-router'
import {
  Bell,
  Calendar,
  ChatDotRound,
  DataAnalysis,
  Document,
  DocumentCopy,
  Edit,
  EditPen,
  Files,
  Link,
  Tickets,
} from '@element-plus/icons-vue'

const props = defineProps({
  app: { type: Object, required: true },
  versions: { type: Array, default: () => [] },
  linkingId: { type: Number, default: 0 },
  statusLabels: { type: Object, required: true },
  statusTag: { type: Object, required: true },
})

const emit = defineEmits(['export-ics', 'edit-next', 'link-version'])
const router = useRouter()
const submission = computed(() => props.app.submission_snapshot)
const submittedJd = computed(() => submission.value ? submission.value.jd_text : props.app.jd_snapshot)

const BREAKDOWN_LABELS = {
  keyword_coverage: '关键词覆盖',
  skill_coverage: '技能覆盖',
  semantic_similarity: '语义相似度',
  quantification: '量化程度',
}

const hasScore = computed(
  () => !!(props.app && props.app.match_score !== null && props.app.match_score !== undefined),
)
const breakdownEntries = computed(() =>
  Object.entries((props.app && props.app.match_detail && props.app.match_detail.breakdown) || {}),
)

function fmtTime(s) {
  return String(s || '').replace('T', ' ').slice(0, 16)
}
function labelOf(s) {
  return props.statusLabels[s] || s
}
function statusTagType(status) {
  return props.statusTag[status] || 'info'
}
function breakdownLabel(k) {
  return BREAKDOWN_LABELS[k] || k
}
function breakdownColor(v) {
  return v >= 75 ? 'var(--c-ok)' : v >= 45 ? 'var(--c-warn)' : 'var(--c-danger)'
}
function scoreClass(score) {
  return score >= 75 ? 'score-good' : score >= 50 ? 'score-mid' : 'score-bad'
}
function isHttp(u) {
  return /^https?:\/\//i.test(String(u || ''))
}
</script>

<template>
  <div class="side-col">
    <el-card shadow="never">
      <template #header>
        <span class="card-head-title">
          <el-icon><Tickets /></el-icon>
          记录概览
        </span>
      </template>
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
          <el-link
            v-if="isHttp(app.url)"
            :href="app.url"
            target="_blank"
            rel="noopener noreferrer"
            type="primary"
            :icon="Link"
          >
            {{ app.url }}
          </el-link>
          <span v-else>{{ app.url || '-' }}</span>
        </el-descriptions-item>
        <el-descriptions-item label="关联岗位库 JD" :span="2">
          {{ app.jd_id ? '#' + app.jd_id : '-' }}
        </el-descriptions-item>
        <el-descriptions-item label="JD 快照" :span="2">
          <span v-if="app.jd_snapshot">已留存 {{ app.jd_snapshot.length }} 字原文</span>
          <span v-else>无快照</span>
        </el-descriptions-item>
        <el-descriptions-item label="当前关联简历" :span="2">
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

    <el-card v-if="submission || app.applied_at" shadow="never">
      <template #header>
        <span class="card-head-title"><el-icon><Files /></el-icon>投递材料快照</span>
      </template>
      <template v-if="submission">
        <p v-if="submission.resume" class="mt-0">
          {{ submission.resume.title }} · {{ submission.resume.name }}
          <span class="muted">（{{ submission.resume.template }} / {{ submission.resume.lang }}）</span>
        </p>
        <p v-else class="muted mt-0">登记投递时没有关联简历。</p>
        <p v-if="submission.match?.score != null">
          当时匹配分 {{ submission.match.score }}
          <span v-if="submission.match.source" class="muted">（{{ submission.match.source.model || submission.match.source.semantic_mode }}）</span>
        </p>
        <div v-if="submission.resume" class="row">
          <el-link type="primary" :href="`/api/applications/${app.id}/submission/export?fmt=pdf`">重新导出 PDF</el-link>
          <el-link type="primary" :href="`/api/applications/${app.id}/submission/export?fmt=docx`">重新导出 Word</el-link>
        </div>
      </template>
      <p v-else class="muted mt-0">这条历史投递没有留存当时的简历材料。</p>
    </el-card>

    <el-card shadow="never">
      <template #header>
        <span class="card-head-title">
          <el-icon><DataAnalysis /></el-icon>
          匹配情况
        </span>
      </template>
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
          <span class="card-head-title">
            <el-icon><Bell /></el-icon>
            下一步
          </span>
          <div class="row">
            <el-button
              v-if="app.next_action || app.next_action_at"
              link
              type="primary"
              size="small"
              :icon="Calendar"
              @click="emit('export-ics')"
            >
              加入日历 (.ics)
            </el-button>
            <el-button link type="primary" size="small" :icon="Edit" @click="emit('edit-next')">
              编辑
            </el-button>
          </div>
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
      <template #header>
        <span class="card-head-title">
          <el-icon><Document /></el-icon>
          使用的简历版本
        </span>
      </template>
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
      <template #header>
        <span class="card-head-title">
          <el-icon><Files /></el-icon>
          可切换版本
        </span>
      </template>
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
              @click="emit('link-version', row)"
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
      <template #header>
        <span class="card-head-title">
          <el-icon><DocumentCopy /></el-icon>
          当时的 JD 原文（快照）
        </span>
      </template>
      <template v-if="submittedJd">
        <el-collapse :model-value="['jd']">
          <el-collapse-item name="jd" :title="`展开 / 收起 JD 全文（${submittedJd.length} 字）`">
            <pre class="raw">{{ submittedJd }}</pre>
          </el-collapse-item>
        </el-collapse>
      </template>
      <div v-else class="small muted">
        这条记录没有 JD 快照。新建投递记录时选择「关联岗位库 JD」即可自动留存；在诊断页分析后点「生成投递记录」也会带上当时粘贴的 JD。
      </div>
    </el-card>
  </div>
</template>

<style scoped>
.side-col > .el-card + .el-card {
  margin-top: var(--sp-4);
}

.side-col :deep(.el-card__header) {
  font-weight: 650;
}

.card-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--sp-3);
}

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

.raw {
  margin: 0;
  white-space: pre-wrap;
  word-break: break-word;
  font-family: inherit;
  font-size: var(--fs-xs);
  line-height: 1.65;
  color: var(--c-ink-2);
}
</style>
