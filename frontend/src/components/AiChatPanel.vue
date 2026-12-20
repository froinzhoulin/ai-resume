<script setup>
/* 统一 AI 智能体流式对话面板（Element Plus Alert + Avatar + Card + Button + Input）：
 * - 统一时序渲染用户气泡、内联工具执行卡片与安全 Markdown 助手气泡
 * - 支持停止生成（Abort）、Ctrl+Enter / Cmd+Enter、修改前快照撤销与快捷指令 */
import { computed, nextTick, ref, watch } from 'vue'
import {
  ArrowRight,
  ChatDotRound,
  CircleCheck,
  CircleClose,
  Delete,
  MagicStick,
  Promotion,
  RefreshRight,
  Service,
  Tools,
  UserFilled,
  VideoPause,
} from '@element-plus/icons-vue'

import AiUndoBar from './AiUndoBar.vue'
import { renderMarkdown } from '../utils/markdown'

const props = defineProps({
  timeline: { type: Array, default: () => [] },
  sending: { type: Boolean, default: false },
  disabled: { type: Boolean, default: false },
  canEditResume: { type: Boolean, default: false },
  resumeId: { type: [Number, String], default: null },
  snapshotVersionId: { type: [Number, String], default: null },
  proposals: { type: Array, default: () => [] },
  proposalBusy: { type: String, default: null },
  chatError: { type: String, default: '' },
  quickPrompts: { type: Array, default: () => [] },
  emptyTitle: { type: String, default: '告诉我你想怎么改' },
  emptyHint: { type: String, default: '' },
  placeholder: { type: String, default: '输入指令，如：把第一段经历的第一条要点量化一下…' },
  resetLabel: { type: String, default: '新会话' },
  fillHeight: { type: Boolean, default: true },
})

const emit = defineEmits(['send', 'stop', 'reset', 'undone', 'apply-proposal', 'discard-proposal'])

const inputText = ref('')
const listEl = ref(null)

const showThinkingBubble = computed(() => {
  if (!props.sending) return false
  const last = props.timeline[props.timeline.length - 1]
  if (last && last.role === 'assistant' && last.streaming && last.content) return false
  return true
})

function scrollToBottom() {
  nextTick(() => {
    if (listEl.value) listEl.value.scrollTop = listEl.value.scrollHeight
  })
}

watch(
  () => [props.timeline.length, props.timeline[props.timeline.length - 1]?.content, props.sending, props.proposals.length],
  () => scrollToBottom(),
)

function handleSend(override) {
  const text = (typeof override === 'string' ? override : inputText.value).trim()
  if (!text || props.sending || props.disabled) return
  if (typeof override !== 'string') inputText.value = ''
  emit('send', text)
}

function onKeydown(e) {
  if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) {
    e.preventDefault()
    handleSend()
  }
}

const TOOL_LABELS = {
  get_resume_snapshot: '读取简历结构',
  update_bullet: '改写经历要点',
  add_bullet: '新增经历要点',
  remove_bullet: '删除经历要点',
  update_basics: '更新基本信息',
  update_summary: '更新个人总结',
  update_skills: '更新技能清单',
  reorder_bullets: '重排要点顺序',
  add_project: '新增项目经历',
  save_version: '保存命名版本',
}

function toolTitle(item) {
  const name = item.label || TOOL_LABELS[item.name] || item.name || '工具调用'
  const r = item.result || {}
  if (r.project && r.project.company) return `${name}「${r.project.company}」`
  if (r.path) return `${name} · ${r.path}`
  if (r.field) return `${name} · ${r.field}`
  if (r.name) return `${name}「${r.name}」`
  return name
}

function restoreInput(text) {
  if (text && !inputText.value) inputText.value = text
}

defineExpose({ scrollToBottom, restoreInput })
</script>

<template>
  <div class="chat-panel" :class="{ 'fill-height': fillHeight }">
    <!-- 顶部状态提示条 -->
    <el-alert
      v-if="!canEditResume"
      type="info"
      show-icon
      :closable="false"
      title="当前会话未绑定可写简历，智能体将以只读顾问模式回答建议（不会改动简历库）。"
    />

    <!-- 消息时间线 -->
    <div ref="listEl" class="chat-stream">
      <div v-if="!timeline.length && !sending" class="chat-empty">
        <div class="empty-badge">
          <el-icon :size="22"><ChatDotRound /></el-icon>
        </div>
        <div class="empty-title">{{ emptyTitle }}</div>
        <div v-if="emptyHint" class="empty-hint">{{ emptyHint }}</div>
        <div v-if="quickPrompts.length" class="quick-prompts">
          <el-button
            v-for="q in quickPrompts"
            :key="q"
            plain
            class="quick-prompt-btn"
            :disabled="disabled || sending"
            @click="handleSend(q)"
          >
            <el-icon class="qp-icon"><MagicStick /></el-icon>
            <span class="qp-text">{{ q }}</span>
            <el-icon class="qp-arrow"><ArrowRight /></el-icon>
          </el-button>
        </div>
      </div>

      <template v-for="item in timeline" :key="item._key">
        <!-- 工具执行卡片 -->
        <el-card
          v-if="item.role === 'tool'"
          shadow="never"
          class="tool-card"
          :class="item.ok ? 'ok' : 'fail'"
        >
          <div class="tool-head">
            <span class="tool-icon">
              <el-icon v-if="item.ok"><CircleCheck /></el-icon>
              <el-icon v-else><CircleClose /></el-icon>
            </span>
            <span class="tool-name">{{ toolTitle(item) }}</span>
            <el-tag size="small" :type="item.ok ? 'success' : 'danger'" effect="light">
              {{ !item.ok ? '失败' : item.result?.staged ? '建议' : '已执行' }}
            </el-tag>
          </div>

          <div v-if="item.result && item.result.old && item.result.new" class="tool-diff">
            <div class="diff-old">- {{ item.result.old }}</div>
            <div class="diff-new">+ {{ item.result.new }}</div>
          </div>
          <div v-else-if="item.result && item.result.new" class="tool-diff">
            <div class="diff-new">+ {{ item.result.new }}</div>
          </div>
          <div v-else-if="item.result && item.result.removed" class="tool-diff">
            <div class="diff-old">- {{ item.result.removed }}</div>
          </div>
          <div v-else-if="item.result && Array.isArray(item.result.skills)" class="tool-diff">
            <div class="diff-new">
              + {{ item.result.skills.map((g) => `${g.group || '技能'}（${(g.items || []).length}项）`).join(' · ') }}
            </div>
          </div>
          <div v-else-if="item.result && Array.isArray(item.result.order)" class="tool-diff">
            <div class="diff-new">↻ 新顺序：[{{ item.result.order.join(', ') }}]</div>
          </div>
          <div v-else-if="item.result && item.result.project" class="tool-diff">
            <div class="diff-new">
              + {{ item.result.project.company }}（{{ (item.result.project.bullets || []).length }} 条要点）
            </div>
          </div>
          <div v-else-if="item.result && item.result.error" class="tool-err">
            {{ item.result.error }}
          </div>
        </el-card>

        <!-- 用户消息气泡 -->
        <div v-else-if="item.role === 'user'" class="msg user">
          <div class="bubble user-bubble">{{ item.content }}</div>
          <el-avatar :size="28" :icon="UserFilled" class="msg-avatar user-avatar" />
        </div>

        <!-- 助手消息气泡 -->
        <div
          v-else-if="item.role === 'assistant' && (item.content || !item.streaming)"
          class="msg assistant"
        >
          <el-avatar :size="28" :icon="Service" class="msg-avatar ai-avatar" />
          <div class="bubble assistant-bubble">
            <!-- eslint-disable-next-line vue/no-v-html -- renderMarkdown 已全量转义 HTML 并校验 URL 协议 -->
            <div class="md-prose" v-html="renderMarkdown(item.content)" />
            <span v-if="item.streaming" class="stream-cursor" aria-hidden="true" />
          </div>
        </div>
      </template>

      <el-card v-for="proposal in proposals" :key="proposal.id" shadow="never" class="tool-card">
        <div class="tool-head">
          <span class="tool-name">待确认的简历修改</span>
        </div>
        <details v-if="proposal.diff.length">
          <summary>查看修改前后差异</summary>
          <pre class="proposal-diff"><span
            v-for="(line, index) in proposal.diff"
            :key="index"
            :class="line.startsWith('+') ? 'diff-new' : line.startsWith('-') ? 'diff-old' : ''"
          >{{ line }}{{ '\n' }}</span></pre>
        </details>
        <p v-if="proposal.versions.length">将保存版本 {{ proposal.versions.join('、') }}</p>
        <div class="proposal-actions">
          <el-button text size="small" :disabled="sending || !!proposalBusy" @click="emit('discard-proposal', proposal.id)">
            放弃建议
          </el-button>
          <el-button
            type="primary"
            size="small"
            :loading="proposalBusy === proposal.id"
            :disabled="sending || !!proposalBusy"
            @click="emit('apply-proposal', proposal.id)"
          >
            确认应用
          </el-button>
        </div>
      </el-card>

      <!-- 等待首字响应时的思考指示 -->
      <div v-if="showThinkingBubble" class="msg assistant">
        <el-avatar :size="28" :icon="Service" class="msg-avatar ai-avatar" />
        <div class="bubble assistant-bubble typing">
          <el-icon class="is-loading"><Tools /></el-icon>
          <span>思考与分析中</span>
          <span class="dots"><i /><i /><i /></span>
        </div>
      </div>
    </div>

    <!-- 底部：撤销条 / 错误提示 / 输入区 -->
    <div class="chat-foot">
      <AiUndoBar
        v-if="snapshotVersionId && resumeId"
        :resume-id="resumeId"
        :version-id="snapshotVersionId"
        class="mb-2"
        @undone="emit('undone')"
      />

      <el-alert
        v-if="chatError"
        :title="chatError"
        type="error"
        show-icon
        :closable="false"
        class="mb-2"
      />

      <div class="composer">
        <el-input
          v-model="inputText"
          type="textarea"
          :rows="2"
          :autosize="{ minRows: 2, maxRows: 5 }"
          :placeholder="placeholder"
          :disabled="disabled || sending"
          @keydown="onKeydown"
        />
        <div class="composer-bar">
          <div class="composer-left">
            <el-button
              v-if="timeline.length"
              text
              size="small"
              :icon="resetLabel === '清空对话' ? Delete : RefreshRight"
              :disabled="sending"
              @click="emit('reset')"
            >
              {{ resetLabel }}
            </el-button>
            <span class="composer-hint">
              <kbd>Ctrl</kbd>+<kbd>Enter</kbd> 发送
            </span>
          </div>
          <div class="composer-right">
            <el-button
              v-if="sending"
              type="danger"
              plain
              size="small"
              :icon="VideoPause"
              @click="emit('stop')"
            >
              停止生成
            </el-button>
            <el-button
              v-else
              type="primary"
              size="small"
              :icon="Promotion"
              :disabled="disabled || !inputText.trim()"
              @click="handleSend()"
            >
              发送
            </el-button>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.chat-panel {
  display: flex;
  flex-direction: column;
  min-height: 0;
  gap: 10px;
}

.chat-panel.fill-height {
  flex: 1;
  height: 100%;
}

.chat-stream {
  flex: 1;
  min-height: 180px;
  overflow-y: auto;
  padding: 6px 4px;
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.chat-empty {
  margin: auto 0;
  padding: 24px 14px;
  display: flex;
  flex-direction: column;
  align-items: center;
  text-align: center;
  gap: 8px;
}

.empty-badge {
  width: 46px;
  height: 46px;
  border-radius: 14px;
  display: grid;
  place-items: center;
  background: var(--c-brand-soft);
  color: var(--c-brand);
}

.empty-title {
  font-size: 14.5px;
  font-weight: 600;
  color: var(--c-ink);
}

.empty-hint {
  font-size: 12.5px;
  color: var(--c-ink-faint);
  max-width: 360px;
  line-height: 1.55;
}

.quick-prompts {
  display: flex;
  flex-direction: column;
  gap: 6px;
  width: 100%;
  max-width: 420px;
  margin-top: 6px;
}

.quick-prompt-btn {
  width: 100%;
  height: auto;
  padding: 9px 13px;
  margin-left: 0 !important;
  justify-content: flex-start;
  text-align: left;
  border-color: var(--c-line);
  color: var(--c-ink-2);
  font-size: 12.5px;
}

.quick-prompt-btn :deep(> span) {
  width: 100%;
  display: flex;
  align-items: center;
  gap: 8px;
}

.qp-icon {
  color: var(--c-brand);
  flex: none;
}

.qp-text {
  flex: 1;
  white-space: normal;
  line-height: 1.45;
}

.qp-arrow {
  color: var(--c-ink-faint);
  flex: none;
}

.tool-card {
  background: var(--c-surface-2);
  border-left: 3px solid var(--c-ok);
  font-size: 12.5px;
}

.tool-card :deep(.el-card__body) {
  padding: 9px 12px;
}

.tool-card.fail {
  border-left-color: var(--c-danger);
  background: var(--c-danger-soft);
}

.tool-head {
  display: flex;
  align-items: center;
  gap: 7px;
}

.tool-icon {
  display: inline-flex;
  color: var(--c-ok);
}

.tool-card.fail .tool-icon {
  color: var(--c-danger);
}

.tool-name {
  flex: 1;
  min-width: 0;
  font-weight: 600;
  color: var(--c-ink);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.tool-diff {
  margin-top: 7px;
  padding-top: 7px;
  border-top: 1px dashed var(--c-line);
  display: flex;
  flex-direction: column;
  gap: 3px;
  font-size: 12px;
  line-height: 1.55;
}

.proposal-diff {
  max-height: 230px;
  overflow: auto;
  white-space: pre;
  font-size: 12px;
}

.proposal-actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
  margin-top: 8px;
}

.diff-old {
  color: var(--c-danger);
  text-decoration: line-through;
  opacity: 0.85;
}

.diff-new {
  color: var(--c-ok);
  font-weight: 500;
}

.tool-err {
  margin-top: 6px;
  color: var(--c-danger);
  font-size: 12px;
}

.msg {
  display: flex;
  align-items: flex-start;
  gap: 8px;
}

.msg.user {
  justify-content: flex-end;
}

.msg.assistant {
  justify-content: flex-start;
}

.msg-avatar {
  flex: 0 0 28px;
  margin-top: 2px;
}

.ai-avatar {
  background: var(--c-brand-soft);
  color: var(--c-brand);
}

.user-avatar {
  background: var(--accent-weak);
  color: var(--accent-fg);
}

.bubble {
  max-width: 85%;
  padding: 10px 14px;
  border-radius: 14px;
  font-size: 13.5px;
  line-height: 1.65;
  word-break: break-word;
}

.user-bubble {
  background: linear-gradient(135deg, var(--accent), color-mix(in srgb, var(--accent) 76%, var(--accent-2)));
  color: #ffffff;
  border-top-right-radius: 4px;
  white-space: pre-wrap;
  box-shadow: 0 4px 14px var(--glow-1);
}

.assistant-bubble {
  background: var(--c-surface-2);
  color: var(--c-ink);
  border: 1px solid var(--c-line-soft);
  border-top-left-radius: 4px;
}

.stream-cursor {
  display: inline-block;
  width: 7px;
  height: 14px;
  margin-left: 3px;
  vertical-align: -2px;
  border-radius: 2px;
  background: var(--c-brand);
  animation: blink 0.9s steps(2, start) infinite;
}

@keyframes blink {
  0%, 100% { opacity: 1; }
  50% { opacity: 0.15; }
}

.typing {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  color: var(--c-ink-soft);
  font-size: 13px;
}

.dots {
  display: inline-flex;
  gap: 3px;
}

.dots i {
  width: 5px;
  height: 5px;
  border-radius: 50%;
  background: var(--c-brand);
  opacity: 0.35;
  animation: pulseDot 1.2s infinite ease-in-out;
}

.dots i:nth-child(2) { animation-delay: 0.2s; }
.dots i:nth-child(3) { animation-delay: 0.4s; }

@keyframes pulseDot {
  0%, 80%, 100% { opacity: 0.25; transform: scale(0.85); }
  40% { opacity: 1; transform: scale(1.1); }
}

.chat-foot {
  flex: none;
  padding-top: 10px;
  border-top: 1px solid var(--c-line-soft);
}

.composer {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.composer-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.composer-left,
.composer-right {
  display: flex;
  align-items: center;
  gap: 8px;
}

.composer-hint {
  font-size: 11.5px;
  color: var(--c-ink-faint);
}

@media (max-width: 640px) {
  .composer-hint {
    display: none;
  }
}
</style>
