// 双轴主题：外观（light / dark）× 强调色（indigo / emerald / violet）
// 写入 <html data-theme data-accent>，持久化到 localStorage，并广播自定义事件。

const THEME_KEY = 'ai-resume-theme'
const ACCENT_KEY = 'ai-resume-accent'

export const THEME_OPTIONS = [
  { id: 'light', label: '浅色毛玻璃' },
  { id: 'dark', label: '深色微光' },
]

export const ACCENT_OPTIONS = [
  { id: 'indigo', label: '星云蓝紫', from: '#4f46e5', to: '#0ea5e9' },
  { id: 'emerald', label: '极光青翠', from: '#10b981', to: '#06b6d4' },
  { id: 'violet', label: '紫晶幻彩', from: '#9333ea', to: '#ec4899' },
]

const THEME_IDS = new Set(THEME_OPTIONS.map((t) => t.id))
const ACCENT_IDS = new Set(ACCENT_OPTIONS.map((a) => a.id))

function read(key, allowed, fallback) {
  try {
    const v = localStorage.getItem(key)
    return v && allowed.has(v) ? v : fallback
  } catch {
    return fallback
  }
}

function write(key, value) {
  try {
    localStorage.setItem(key, value)
  } catch {
    /* ignore */
  }
}

export function getTheme() {
  return read(THEME_KEY, THEME_IDS, 'light')
}

export function getAccent() {
  return read(ACCENT_KEY, ACCENT_IDS, 'indigo')
}

function apply(theme, accent) {
  const root = document.documentElement
  root.dataset.theme = theme
  root.dataset.accent = accent
}

export function setTheme(theme) {
  const next = THEME_IDS.has(theme) ? theme : 'light'
  write(THEME_KEY, next)
  apply(next, getAccent())
  window.dispatchEvent(new CustomEvent('app-theme-change', { detail: { theme: next } }))
  return next
}

export function setAccent(accent) {
  const next = ACCENT_IDS.has(accent) ? accent : 'indigo'
  write(ACCENT_KEY, next)
  apply(getTheme(), next)
  window.dispatchEvent(new CustomEvent('app-accent-change', { detail: { accent: next } }))
  return next
}

export function initTheme() {
  const theme = getTheme()
  const accent = getAccent()
  apply(theme, accent)
  return { theme, accent }
}
