/* API 调用封装：JSON 信封解析 + 网络异常兜底 + 超时。
 * 加固逻辑与旧 app.js 的 api() 等价移植（见提交 d790d56）：
 * fetch 与 resp.text() 都兜网络异常，绝不向调用方抛裸异常。
 * 超时（默认 120s）：LLM/OCR/同步导出挂住时提前失败，避免 loading 永远转圈。 */

const DEFAULT_TIMEOUT_MS = 120000

export async function api(path, options = {}) {
  const { timeout = DEFAULT_TIMEOUT_MS, ...rest } = options
  const opts = { headers: {}, ...rest }
  if (opts.body !== undefined && !(opts.body instanceof FormData)) {
    opts.headers['Content-Type'] = 'application/json'
    opts.body = JSON.stringify(opts.body)
  }
  const ctrl = new AbortController()
  const timer = setTimeout(() => ctrl.abort(), timeout)
  let resp
  try {
    resp = await fetch(path, { ...opts, signal: ctrl.signal })
  } catch (e) {
    clearTimeout(timer)
    if (e && e.name === 'AbortError') {
      return { ok: false, error: `请求超时（${Math.round(timeout / 1000)} 秒），请稍后重试` }
    }
    return { ok: false, error: '网络错误：' + (e && e.message ? e.message : String(e)) }
  }
  let text = ''
  try {
    text = await resp.text()
  } catch (e) {
    clearTimeout(timer)
    return { ok: false, error: '网络错误：' + (e && e.message ? e.message : String(e)) }
  }
  clearTimeout(timer)
  let data = null
  try {
    data = text ? JSON.parse(text) : null
  } catch {
    data = { ok: false, error: text || '响应解析失败' }
  }
  if (!resp.ok && data && data.ok === undefined) data.ok = false
  if (!data) data = { ok: false, error: '空响应' }
  // FastAPI 的 422 校验错误是 {detail: [...]}，转成可读文案
  if (data.ok === false && !data.error && data.detail) {
    data.error = typeof data.detail === 'string' ? data.detail : '请求参数不合法'
  }
  return data
}

export async function streamApi(path, options = {}, onEvent) {
  const { timeout = 300000, body, ...rest } = options
  const opts = {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    ...rest,
    body: typeof body === 'object' ? JSON.stringify(body) : body,
  }
  const ctrl = new AbortController()
  const timer = setTimeout(() => ctrl.abort(), timeout)
  let resp
  try {
    resp = await fetch(path, { ...opts, signal: ctrl.signal })
  } catch (e) {
    clearTimeout(timer)
    if (e && e.name === 'AbortError') {
      return { ok: false, error: `请求超时（${Math.round(timeout / 1000)} 秒）` }
    }
    return { ok: false, error: '网络错误：' + (e && e.message ? e.message : String(e)) }
  }

  if (!resp.ok) {
    clearTimeout(timer)
    const errText = await resp.text().catch(() => '')
    return { ok: false, error: errText || `HTTP ${resp.status}` }
  }

  const reader = resp.body.getReader()
  const decoder = new TextDecoder('utf-8')
  let buffer = ''
  let finalResult = null

  try {
    while (true) {
      const { done, value } = await reader.read()
      if (done) break
      buffer += decoder.decode(value, { stream: true })
      const lines = buffer.split('\n\n')
      buffer = lines.pop()
      for (const block of lines) {
        if (!block.trim()) continue
        const eventMatch = block.match(/^event:\s*(.+)$/m)
        const dataMatch = block.match(/^data:\s*(.+)$/m)
        const eventName = eventMatch ? eventMatch[1].trim() : 'message'
        let payload = null
        if (dataMatch) {
          try {
            payload = JSON.parse(dataMatch[1].trim())
          } catch {
            payload = dataMatch[1].trim()
          }
        }
        if (eventName === 'done') {
          finalResult = payload
        }
        if (onEvent) {
          onEvent(eventName, payload)
        }
      }
    }
  } catch (e) {
    clearTimeout(timer)
    return { ok: false, error: '读取流失败：' + (e && e.message ? e.message : String(e)) }
  } finally {
    clearTimeout(timer)
  }

  return { ok: true, data: finalResult }
}

/* 仅在把后端片段以 v-html 渲染时使用（如搜索高亮摘要——后端 _snippet 已整体转义）。 */
export function esc(s) {
  return String(s === undefined || s === null ? '' : s)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;')
}
