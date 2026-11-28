/* 统一 AI 流式对话 composable：供 AgentAnalyzeView 与 AiAnalyzeView 复用，
 * 负责维护单时序 timeline（user / tool / assistant）、AbortController 停止生成、
 * 工具调用后快照保留与错误回滚。 */
import { onUnmounted, reactive, ref } from 'vue'

import { streamApi } from '../api'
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
  let abortCtrl = null

  function hydrateFromMessages(rawMessages) {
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
  }

  function resetLocal() {
    stop()
    timeline.value = []
    chatError.value = ''
    lastSnapshot.value = null
  }

  function stop() {
    if (abortCtrl) {
      abortCtrl.abort()
      abortCtrl = null
    }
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

    abortCtrl = new AbortController()
    const res = await streamApi(
      `/api/ai/sessions/${sessionId}/messages/stream`,
      {
        body: { content, use_llm: true },
        signal: abortCtrl.signal,
      },
      (eventName, data) => {
        if (eventName === 'tool' && data && data.tool) {
          hadToolsThisTurn = true
          const t = data.tool
          timeline.value.push({
            _key: nextKey('tool'),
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
        }
      },
    )

    abortCtrl = null
    sending.value = false
    if (assistantItem) assistantItem.streaming = false

    if (!res.ok) {
      if (res.aborted) {
        toast('已停止生成', 'info')
        if (assistantItem && !assistantItem.content) {
          timeline.value = timeline.value.filter((x) => x !== assistantItem)
        }
        return false
      }
      chatError.value = res.error || '发送失败'
      // 后端在无工具调用失败时会回滚 user 消息：前端同步清理避免重试重复气泡
      if (!hadToolsThisTurn) {
        timeline.value = timeline.value.filter((x) => x !== userItem && x !== assistantItem)
        if (onRestoreInput) onRestoreInput(content)
      }
      return false
    }

    if (hadToolsThisTurn) {
      toast('智能体已修改简历并保存修改前快照', 'ok')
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
    hydrateFromMessages,
    resetLocal,
    stop,
    sendMessage,
  }
}
