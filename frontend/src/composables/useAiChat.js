/* 统一 AI 流式对话 composable：供 AgentAnalyzeView 与 AiAnalyzeView 复用，
 * 负责维护单时序 timeline（user / tool / assistant）、AbortController 停止生成、
 * 待确认修改与撤销。 */
import { onUnmounted, reactive, ref } from 'vue'

import { api, streamApi } from '../api'
import { toast } from '../stores/tasks'

let keySeq = 1
function nextKey(prefix = 'm') {
  keySeq += 1
  return `${prefix}-${Date.now()}-${keySeq}`
}

export function useAiChat(options = {}) {
  const timeline = ref([])
  const sending = ref(false)
  const chatError = ref('')
  const lastSnapshot = ref(null)
  const proposals = ref([])
  const proposalBusy = ref(null)
  let abortCtrl = null
  let sessionGeneration = 0

  function hydrateFromMessages(rawMessages, session = {}) {
    const out = []
    for (const m of rawMessages || []) {
      if (m.role === 'tool') {
        try {
          const parsed = typeof m.content === 'string' ? JSON.parse(m.content) : m.content
          if (parsed && typeof parsed === 'object') {
            out.push({
              _key: nextKey('tool'),
              role: 'tool',
              ...parsed,
              ok: parsed.ok !== undefined ? !!parsed.ok : !!(parsed.result && parsed.result.ok),
            })
          }
        } catch {
          /* 跳过截断或损坏的历史工具记录 */
        }
      } else if (m.role === 'user' || m.role === 'assistant') {
        out.push({
          _key: nextKey(m.role),
          id: m.id,
          role: m.role,
          content: m.content || '',
          streaming: false,
        })
      }
    }
    timeline.value = out
    proposals.value = session.proposals || []
    lastSnapshot.value = session.snapshot_version_id || null
  }

  function resetLocal() {
    sessionGeneration += 1
    stop()
    sending.value = false
    timeline.value = []
    chatError.value = ''
    lastSnapshot.value = null
    proposals.value = []
    proposalBusy.value = null
  }

  function stop() {
    if (abortCtrl) {
      abortCtrl.abort()
      abortCtrl = null
    }
  }

  async function resolveProposal(sessionId, proposalId, apply) {
    if (!sessionId || sending.value || proposalBusy.value) return false
    const generation = sessionGeneration
    proposalBusy.value = proposalId
    const url = `/api/ai/sessions/${encodeURIComponent(sessionId)}/proposals/${encodeURIComponent(proposalId)}`
    const result = await api(apply ? url + '/apply' : url, { method: apply ? 'POST' : 'DELETE' })
    if (generation !== sessionGeneration) return false
    proposalBusy.value = null
    if (!result.ok) {
      toast(result.error || '处理修改建议失败', 'err')
      return false
    }
    proposals.value = proposals.value.filter((proposal) => proposal.id !== proposalId)
    if (apply && result.data.snapshot_version_id) lastSnapshot.value = result.data.snapshot_version_id
    toast(apply ? '已应用修改建议' : '已放弃修改建议', 'ok')
    return true
  }

  async function sendMessage(sessionId, text, { onToolDone, onStreamFinished, onRestoreInput } = {}) {
    const content = (text || '').trim()
    if (!content || sending.value || !sessionId) return false

    sending.value = true
    chatError.value = ''

    const userItem = reactive({
      _key: nextKey('u'),
      role: 'user',
      content,
    })
    timeline.value.push(userItem)

    let assistantItem = null
    let hadToolsThisTurn = false
    const toolKeys = new Set()

    const generation = sessionGeneration
    abortCtrl = new AbortController()
    const res = await streamApi(
      `/api/ai/sessions/${sessionId}/messages/stream`,
      {
        body: { content, use_llm: true, stage_writes: true },
        signal: abortCtrl.signal,
      },
      (eventName, data) => {
        if (generation !== sessionGeneration) return
        if (eventName === 'tool' && data && data.tool) {
          hadToolsThisTurn = true
          const t = data.tool
          const key = nextKey('tool')
          toolKeys.add(key)
          timeline.value.push({
            _key: key,
            role: 'tool',
            ...t,
            ok: t.ok !== undefined ? !!t.ok : !!(t.result && t.result.ok),
          })
          if (onToolDone) onToolDone(t)
        } else if (eventName === 'chunk' && data && data.delta) {
          if (!assistantItem) {
            assistantItem = reactive({
              _key: nextKey('a'),
              role: 'assistant',
              content: '',
              streaming: true,
            })
            timeline.value.push(assistantItem)
          }
          assistantItem.content += data.delta
        } else if (eventName === 'done' && data) {
          if (!assistantItem) {
            assistantItem = reactive({
              _key: nextKey('a'),
              role: 'assistant',
              content: '',
              streaming: false,
            })
            timeline.value.push(assistantItem)
          }
          assistantItem.streaming = false
          if (!assistantItem.content && data.reply) {
            assistantItem.content = data.reply
          }
          // 保留上次可撤销快照，只在有新快照时更新
          if (data.snapshot_version_id) {
            lastSnapshot.value = data.snapshot_version_id
          }
          if (data.proposal) {
            proposals.value = [...proposals.value.filter((p) => p.id !== data.proposal.id), data.proposal]
          }
        }
      },
    )

    if (generation !== sessionGeneration) return false
    abortCtrl = null
    sending.value = false
    if (assistantItem) assistantItem.streaming = false

    if (!res.ok) {
      timeline.value = timeline.value.filter((item) => !toolKeys.has(item._key))
      if (res.aborted) {
        toast('已停止生成', 'info')
        if (!assistantItem?.content) {
          timeline.value = timeline.value.filter((x) => x !== userItem && x !== assistantItem)
          if (onRestoreInput) onRestoreInput(content)
        }
        return false
      }
      chatError.value = res.error || '发送失败'
      // 后端在无工具调用失败时会回滚 user 消息：前端同步清理避免重试重复气泡
      timeline.value = timeline.value.filter((x) => x !== userItem && x !== assistantItem)
      if (onRestoreInput) onRestoreInput(content)
      return false
    }

    if (onStreamFinished) onStreamFinished(res.data, hadToolsThisTurn)
    if (options.onFinished) options.onFinished(res.data, hadToolsThisTurn)
    return true
  }

  onUnmounted(() => stop())

  return {
    timeline,
    sending,
    chatError,
    lastSnapshot,
    proposals,
    proposalBusy,
    hydrateFromMessages,
    resetLocal,
    stop,
    sendMessage,
    resolveProposal,
  }
}
