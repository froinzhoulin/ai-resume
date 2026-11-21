/* 任务中心：WebSocket 进度推送 + 指数退避重连。
 * 加固逻辑与旧版 app.js TaskCenter 等价移植：连接失败/断开均按 1s→2s→…→30s 退避，
 * 连接成功重置；任务完成/失败经 toastHandler 弹提示（由 Element Plus 的 ElMessage 承载）。 */
import { readonly, reactive } from 'vue'

import { api } from '../api'

const state = reactive({
  tasks: {}, // id -> task
  connected: false,
  backoff: 1000,
})

let socket = null
let toastHandler = null
let resumeUpdatedHandler = null

export function setToastHandler(fn) {
  toastHandler = fn
}

export function setResumeUpdatedHandler(fn) {
  resumeUpdatedHandler = fn
}

// 只清理自己注册的处理器：组件卸载时调用，避免全局槽位持有已卸载组件的闭包，
// 也不会误清掉后挂载组件刚注册的新处理器。
export function clearResumeUpdatedHandler(fn) {
  if (resumeUpdatedHandler === fn) resumeUpdatedHandler = null
}

export function toast(message, kind = '') {
  if (toastHandler) toastHandler(message, kind)
}

function scheduleReconnect() {
  setTimeout(connect, state.backoff)
  state.backoff = Math.min(state.backoff * 2, 30000)
}

function connect() {
  const proto = location.protocol === 'https:' ? 'wss:' : 'ws:'
  try {
    socket = new WebSocket(proto + '//' + location.host + '/ws')
  } catch {
    // 同步构造失败也走退避重连，不能静默断掉
    scheduleReconnect()
    return
  }
  socket.onopen = () => {
    state.connected = true
    state.backoff = 1000
  }
  socket.onclose = () => {
    state.connected = false
    scheduleReconnect()
  }
  socket.onmessage = (ev) => {
    let msg = null
    try {
      msg = JSON.parse(ev.data)
    } catch {
      return
    }
    if (msg.type === 'snapshot' && Array.isArray(msg.tasks)) {
      for (const t of msg.tasks) state.tasks[t.id] = t
    } else if (msg.type === 'resume_updated') {
      // AI 智能体改写了简历：编辑页若开着同一份，提示用户刷新避免覆盖
      if (resumeUpdatedHandler) resumeUpdatedHandler(msg)
    } else if (msg.task) {
      state.tasks[msg.task.id] = msg.task
      if (msg.type === 'task.done') toast('任务完成：' + (msg.task.message || msg.task.kind), 'ok')
      if (msg.type === 'task.failed') toast('任务失败：' + (msg.task.error || msg.task.kind), 'err')
    }
  }
}

export function startTaskCenter() {
  if (!socket) connect()
}

export const taskState = readonly(state)

export function runningCount() {
  return Object.values(state.tasks).filter((t) => t.status === 'running' || t.status === 'queued').length
}

export function sortedTasks() {
  return Object.values(state.tasks).sort((a, b) =>
    String(b.created_at || '').localeCompare(String(a.created_at || '')),
  )
}

/* 轮询任务直到 done/failed（异步导入等场景）；超时返回最后已知状态。 */
export async function pollTask(taskId, { interval = 800, timeout = 180000 } = {}) {
  const deadline = Date.now() + timeout
  while (Date.now() < deadline) {
    const res = await api('/api/tasks/' + encodeURIComponent(taskId))
    if (res.ok && res.data) {
      if (res.data.status === 'done' || res.data.status === 'failed') return res.data
      if (res.data.progress !== undefined) state.tasks[taskId] = res.data
    }
    await new Promise((r) => setTimeout(r, interval))
  }
  return state.tasks[taskId] || null
}
