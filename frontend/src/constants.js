// 前后端共享业务常量单一事实源（Single Source of Truth）：
// 统一收口投递阶段枚举、上传大小上限与支持的文件类型，消除多组件重复硬编码。

export const STATUS_ORDER = ['todo', 'applied', 'read', 'interview', 'offer', 'rejected']

export const STATUS_LABELS = {
  todo: '待投',
  applied: '已投',
  read: '已读',
  interview: '面试',
  offer: 'Offer',
  rejected: '已拒',
}

export const STATUS_TAG = {
  todo: 'info',
  applied: 'primary',
  read: 'primary',
  interview: 'warning',
  offer: 'success',
  rejected: 'danger',
}

export const MAX_UPLOAD_MB = 12
export const MAX_UPLOAD_BYTES = MAX_UPLOAD_MB * 1024 * 1024

export const SUPPORTED_RESUME_ACCEPT = '.pdf,.docx,.md,.markdown,.txt,.json,application/pdf'
export const SUPPORTED_RESUME_EXT_RE = /\.(pdf|docx|md|markdown|txt|json)$/i
