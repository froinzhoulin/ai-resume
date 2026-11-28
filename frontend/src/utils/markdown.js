/* 零依赖、XSS 安全的轻量 Markdown 渲染器（专用于 AI 对话气泡）。
 * 安全原则：先对全部原始文本做 HTML 实体转义，再仅把白名单 Markdown 语法转为受控标签，
 * 绝不透传任何原始 HTML 标签或 javascript: 协议链接。 */

import { esc } from '../api'

function renderInline(escapedText) {
  const codeSlots = []
  let out = escapedText.replace(/`([^`\n]+)`/g, (_, code) => {
    const idx = codeSlots.length
    codeSlots.push(`<code>${code}</code>`)
    return `\u0000CODE${idx}\u0000`
  })

  // 安全外链：[文案](https://...)
  out = out.replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g, (_, label, url) => {
    return `<a href="${url}" target="_blank" rel="noopener noreferrer">${label}</a>`
  })

  // 粗体 / 斜体 / 删除线
  out = out.replace(/\*\*([^*\n]+)\*\*/g, '<strong>$1</strong>')
  out = out.replace(/__([^_\n]+)__/g, '<strong>$1</strong>')
  out = out.replace(/(^|[\s(（])\*([^*\n]+)\*(?=[\s.,!?;:）)]|$)/g, '$1<em>$2</em>')
  out = out.replace(/~~([^~\n]+)~~/g, '<del>$1</del>')

  // 还原行内代码
  out = out.replace(/\u0000CODE(\d+)\u0000/g, (_, idx) => codeSlots[Number(idx)] || '')
  return out
}

export function renderMarkdown(raw) {
  const text = String(raw || '').replace(/\r\n/g, '\n')
  if (!text.trim()) return ''

  // 先提取围栏代码块，避免内部被列表/标题解析
  const fenceSlots = []
  const withPlaceholders = text.replace(/```([\w-]*)\n([\s\S]*?)```/g, (_, lang, code) => {
    const idx = fenceSlots.length
    const cls = lang ? ` class="lang-${esc(lang)}"` : ''
    fenceSlots.push(`<pre><code${cls}>${esc(code.replace(/\n$/, ''))}</code></pre>`)
    return `\n\u0000FENCE${idx}\u0000\n`
  })

  const lines = withPlaceholders.split('\n')
  const html = []
  let inUl = false
  let inOl = false
  let inQuote = false
  let para = []

  const flushPara = () => {
    if (!para.length) return
    html.push(`<p>${para.map((l) => renderInline(esc(l))).join('<br />')}</p>`)
    para = []
  }

  const closeLists = () => {
    if (inUl) {
      html.push('</ul>')
      inUl = false
    }
    if (inOl) {
      html.push('</ol>')
      inOl = false
    }
    if (inQuote) {
      html.push('</blockquote>')
      inQuote = false
    }
  }

  for (const rawLine of lines) {
    const trimmed = rawLine.trim()

    if (!trimmed) {
      flushPara()
      closeLists()
      continue
    }

    const fenceMatch = trimmed.match(/^\u0000FENCE(\d+)\u0000$/)
    if (fenceMatch) {
      flushPara()
      closeLists()
      html.push(fenceSlots[Number(fenceMatch[1])] || '')
      continue
    }

    if (/^(-{3,}|\*{3,}|_{3,})$/.test(trimmed)) {
      flushPara()
      closeLists()
      html.push('<hr />')
      continue
    }

    const headingMatch = trimmed.match(/^(#{1,4})\s+(.+)$/)
    if (headingMatch) {
      flushPara()
      closeLists()
      const level = headingMatch[1].length
      html.push(`<h${level}>${renderInline(esc(headingMatch[2]))}</h${level}>`)
      continue
    }

    const quoteMatch = trimmed.match(/^>\s?(.*)$/)
    if (quoteMatch) {
      flushPara()
      if (inUl) {
        html.push('</ul>')
        inUl = false
      }
      if (inOl) {
        html.push('</ol>')
        inOl = false
      }
      if (!inQuote) {
        html.push('<blockquote>')
        inQuote = true
      }
      html.push(`<p>${renderInline(esc(quoteMatch[1]))}</p>`)
      continue
    }

    const ulMatch = rawLine.match(/^\s*[-*+•]\s+(.+)$/)
    if (ulMatch) {
      flushPara()
      if (inOl) {
        html.push('</ol>')
        inOl = false
      }
      if (inQuote) {
        html.push('</blockquote>')
        inQuote = false
      }
      if (!inUl) {
        html.push('<ul>')
        inUl = true
      }
      html.push(`<li>${renderInline(esc(ulMatch[1]))}</li>`)
      continue
    }

    const olMatch = rawLine.match(/^\s*\d+[.)、]\s+(.+)$/)
    if (olMatch) {
      flushPara()
      if (inUl) {
        html.push('</ul>')
        inUl = false
      }
      if (inQuote) {
        html.push('</blockquote>')
        inQuote = false
      }
      if (!inOl) {
        html.push('<ol>')
        inOl = true
      }
      html.push(`<li>${renderInline(esc(olMatch[1]))}</li>`)
      continue
    }

    closeLists()
    para.push(rawLine)
  }

  flushPara()
  closeLists()
  return html.join('\n')
}
