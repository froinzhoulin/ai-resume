/* API 调用封装：JSON 信封解析 + 401 口令拦截 + 超时/手动取消 + SSE 流式读取。 */

const DEFAULT_TIMEOUT_MS = 120000

let authRequiredHandler = null

export function setAuthRequiredHandler(fn) {
  authRequiredHandler = fn
}

function notifyAuthRequired(resp, data) {
  if (resp && resp.status === 401 && data && data.need_auth && authRequiredHandler) {
    authRequiredHandler()
  }
}

function formatDetail(detail) {
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail) && detail.length) {
    const first = detail[0]
    if (first && typeof first === 'object') {
      const loc = Array.isArray(first.loc) ? first.loc.filter((x) => x !== 'body').join('.') : ''
      return loc ? `${loc}: ${first.msg || '参数不合法'}` : first.msg || '请求参数不合法'
    }
  }
  return '请求参数不合法'
}

function createAbortLink(externalSignal, timeoutMs) {
  const ctrl = new AbortController()
  let timedOut = false
  const timer = setTimeout(() => {
    timedOut = true
    ctrl.abort()
  }, timeoutMs)

  const onExternalAbort = () => ctrl.abort()
  if (externalSignal) {
    if (externalSignal.aborted) {
      ctrl.abort()
    } else {
      externalSignal.addEventListener('abort', onExternalAbort, { once: true })
    }
  }

  return {
    signal: ctrl.signal,
    isTimedOut: () => timedOut,
    isExternalAbort: () => !!(externalSignal && externalSignal.aborted),
    cleanup() {
      clearTimeout(timer)
      if (externalSignal) externalSignal.removeEventListener('abort', onExternalAbort)
    },
  }
}

export async function api(path, options = {}) {
  const { timeout = DEFAULT_TIMEOUT_MS, signal: externalSignal, headers: rawHeaders, ...rest } = options
  const headers = { ...(rawHeaders || {}) }
  const opts = { ...rest, headers }
  if (opts.body !== undefined && !(opts.body instanceof FormData)) {
    headers['Content-Type'] = headers['Content-Type'] || 'application/json'
    opts.body = typeof opts.body === 'string' ? opts.body : JSON.stringify(opts.body)
  }

  const link = createAbortLink(externalSignal, timeout)
  let resp
  try {
    resp = await fetch(path, { ...opts, signal: link.signal })
  } catch (e) {
    link.cleanup()
    if (e && e.name === 'AbortError') {
      if (link.isExternalAbort()) return { ok: false, aborted: true, error: '请求已取消' }
      return { ok: false, error: `请求超时（${Math.round(timeout / 1000)} 秒），请稍后重试` }
    }
    return { ok: false, error: '网络错误：' + (e && e.message ? e.message : String(e)) }
  }

  let text = ''
  try {
    text = await resp.text()
  } catch (e) {
    link.cleanup()
    if (e && e.name === 'AbortError') {
      if (link.isExternalAbort()) return { ok: false, aborted: true, error: '请求已取消' }
      return { ok: false, error: `请求超时（${Math.round(timeout / 1000)} 秒），请稍后重试` }
    }
    return { ok: false, error: '网络错误：' + (e && e.message ? e.message : String(e)) }
  }
  link.cleanup()

  let data = null
  try {
    data = text ? JSON.parse(text) : null
  } catch {
    data = { ok: false, error: text || '响应解析失败' }
  }
  if (!resp.ok && data && data.ok === undefined) data.ok = false
  if (!data) data = { ok: false, error: '空响应' }
  if (data.ok === false && !data.error && data.detail) {
    data.error = formatDetail(data.detail)
  }
  notifyAuthRequired(resp, data)
  return data
}

export async function streamApi(path, options = {}, onEvent) {
  const { timeout = 300000, signal: externalSignal, headers: rawHeaders, body, ...rest } = options
  const headers = { 'Content-Type': 'application/json', ...(rawHeaders || {}) }
  const opts = {
    method: 'POST',
    ...rest,
    headers,
    body: typeof body === 'object' && body !== null ? JSON.stringify(body) : body,
  }

  const link = createAbortLink(externalSignal, timeout)
  let resp
  try {
    resp = await fetch(path, { ...opts, signal: link.signal })
  } catch (e) {
    link.cleanup()
    if (e && e.name === 'AbortError') {
      if (link.isExternalAbort()) return { ok: false, aborted: true, error: '已停止生成' }
      return { ok: false, error: `请求超时（${Math.round(timeout / 1000)} 秒）` }
    }
    return { ok: false, error: '网络错误：' + (e && e.message ? e.message : String(e)) }
  }

  if (!resp.ok) {
    link.cleanup()
    const errText = await resp.text().catch(() => '')
    let parsed = null
    try {
      parsed = errText ? JSON.parse(errText) : null
    } catch {
      parsed = null
    }
    notifyAuthRequired(resp, parsed)
    const msg =
      (parsed && (parsed.error || (parsed.detail && formatDetail(parsed.detail)))) ||
      errText ||
      `HTTP ${resp.status}`
    return { ok: false, error: msg }
  }

  if (!resp.body) {
    link.cleanup()
    return { ok: false, error: '浏览器不支持流式响应读取' }
  }

  const reader = resp.body.getReader()
  const decoder = new TextDecoder('utf-8')
  let buffer = ''
  let finalResult = null
  let receivedDone = false
  let streamError = null

  const dispatchBlock = (block) => {
    if (!block.trim()) return
    const eventMatch = block.match(/^event:\s*(.+)$/m)
    const dataLines = [...block.matchAll(/^data:\s?(.*)$/gm)].map((m) => m[1])
    const eventName = eventMatch ? eventMatch[1].trim() : 'message'
    let payload = null
    if (dataLines.length) {
      const rawData = dataLines.join('\n').trim()
      try {
        payload = JSON.parse(rawData)
      } catch {
        payload = rawData
      }
    }
    if (eventName === 'done') {
      receivedDone = true
      finalResult = payload
    } else if (eventName === 'error') {
      streamError = (payload && payload.error) || (typeof payload === 'string' && payload) || '流式响应出错'
    }
    if (onEvent) {
      onEvent(eventName, payload)
    }
  }

  try {
    while (true) {
      const { done, value } = await reader.read()
      if (done) break
      buffer += decoder.decode(value, { stream: true })
      buffer = buffer.replace(/\r\n/g, '\n')
      const blocks = buffer.split('\n\n')
      buffer = blocks.pop()
      for (const block of blocks) {
        dispatchBlock(block)
      }
    }
    buffer = (buffer + decoder.decode()).replace(/\r\n/g, '\n')
    if (buffer.trim()) {
      dispatchBlock(buffer)
    }
  } catch (e) {
    if (e && e.name === 'AbortError') {
      if (link.isExternalAbort()) return { ok: false, aborted: true, error: '已停止生成' }
      return { ok: false, error: `流式响应超时（${Math.round(timeout / 1000)} 秒）` }
    }
    return { ok: false, error: '读取流失败：' + (e && e.message ? e.message : String(e)) }
  } finally {
    link.cleanup()
  }

  if (streamError) {
    return { ok: false, error: streamError }
  }
  if (!receivedDone) {
    return { ok: false, error: '连接提前中断，生成未完成，请重试' }
  }
  return { ok: true, data: finalResult }
}

/* 仅在需要把纯文本安全转义为 HTML 时使用。 */
export function esc(s) {
  return String(s === undefined || s === null ? '' : s)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;')
}
