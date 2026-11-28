/* 任务中心：WebSocket 进度推送 + 指数退避重连 + 1008 未授权暂停。 */
import { readonly, reactive } from 'vue'

import { api } from '../api'

const state = reactive({
  tasks: {}, // id -> task
  connected: false,
  backoff: 1000,
})

let socket = null
let reconnectTimer = null
let authPaused = false
let toastHandler = null
let resumeUpdatedHandler = null
let taskAuthHandler = null

export function setToastHandler(fn) {
  toastHandler = fn
}

export function setTaskAuthHandler(fn) {
  taskAuthHandler = fn
}

export function setResumeUpdatedHandler(fn) {
  resumeUpdatedHandler = fn
}

export function clearResumeUpdatedHandler(fn) {
  if (resumeUpdatedHandler === fn) resumeUpdatedHandler = null
}

export function toast(message, kind = '') {
  if (toastHandler) toastHandler(message, kind)
}

function clearReconnectTimer() {
  if (reconnectTimer) {
    clearTimeout(reconnectTimer)
    reconnectTimer = null
  }
}

function scheduleReconnect() {
  if (authPaused) return
  clearReconnectTimer()
  reconnectTimer = setTimeout(() => {
    reconnectTimer = null
    connect()
  }, state.backoff)
  state.backoff = Math.min(state.backoff * 2, 30000)
}

function connect() {
  if (authPaused) return
  const proto = location.protocol === 'https:' ? 'wss:' : 'ws:'
  try {
    socket = new WebSocket(proto + '//' + location.host + '/ws')
  } catch {
    scheduleReconnect()
    return
  }
  socket.onopen = () => {
    state.connected = true
    state.backoff = 1000
  }
  socket.onclose = (ev) => {
    state.connected = false
    socket = null
    // 1008 = 未通过访问口令鉴权，暂停重连并触发登录框，避免无限空转
    if (ev && ev.code === 1008) {
      authPaused = true
      if (taskAuthHandler) taskAuthHandler()
      return
    }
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
      if (resumeUpdatedHandler) resumeUpdatedHandler(msg)
    } else if (msg.task) {
      state.tasks[msg.task.id] = msg.task
      if (msg.type === 'task.done') toast('任务完成：' + (msg.task.message || msg.task.kind), 'ok')
      if (msg.type === 'task.failed') toast('任务失败：' + (msg.task.error || msg.task.kind), 'err')
    }
  }
}

export function startTaskCenter() {
  authPaused = false
  if (!socket) connect()
}

export function reconnectTaskCenter() {
  authPaused = false
  clearReconnectTimer()
  state.backoff = 1000
  if (socket) {
    try {
      socket.close()
    } catch {
      /* ignore */
    }
    socket = null
  }
  connect()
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

/* 轮询任务直到 done/failed（异步导入/批量匹配等）；支持取消与错误快速退出。 */
export async function pollTask(taskId, { interval = 800, timeout = 180000, signal } = {}) {
  const deadline = Date.now() + timeout
  let consecutiveErrs = 0
  while (Date.now() < deadline) {
    if (signal && signal.aborted) return null
    const res = await api('/api/tasks/' + encodeURIComponent(taskId), { signal })
    if (res.aborted) return null
    if (res.ok && res.data) {
      consecutiveErrs = 0
      state.tasks[taskId] = res.data
      if (res.data.status === 'done' || res.data.status === 'failed') return res.data
    } else {
      if (res.need_auth) return null
      consecutiveErrs += 1
      if (consecutiveErrs >= 5) return state.tasks[taskId] || { status: 'failed', error: res.error || '查询任务失败' }
    }
    await new Promise((r) => setTimeout(r, interval))
  }
  return state.tasks[taskId] || null
}
