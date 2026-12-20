/* 生成标准 RFC 5545 (.ics) 日历事件并触发浏览器下载，支持导入系统日历 / Outlook / Apple / Google Calendar。 */

function escapeIcsText(value) {
  return String(value || '')
    .replace(/\\/g, '\\\\')
    .replace(/;/g, '\\;')
    .replace(/,/g, '\\,')
    .replace(/\r?\n/g, '\\n')
}

function toUtcStamp(date = new Date()) {
  return date.toISOString().replace(/[-:]/g, '').replace(/\.\d{3}Z$/, 'Z')
}

function parseActionDate(raw) {
  const s = String(raw || '').trim()
  const m = s.match(/^(\d{4}-\d{2}-\d{2})(?:[T ]([01]\d|2[0-3]):[0-5]\d(?::[0-5]\d(?:\.\d+)?)?(?:Z|[+-]\d{2}:?\d{2})?)?$/)
  if (!m) return null
  const day = new Date(m[1])
  // 避免无效日期（如 2 月 30 日）被自动推到下一月。
  if (Number.isNaN(day.getTime()) || day.toISOString().slice(0, 10) !== m[1]) return null
  if (m[2]) {
    const start = new Date(s.replace(' ', 'T'))
    if (Number.isNaN(start.getTime())) return null
    const end = new Date(start.getTime() + 60 * 60 * 1000)
    return {
      allDay: false,
      dtStart: toUtcStamp(start),
      dtEnd: toUtcStamp(end),
    }
  }
  day.setUTCDate(day.getUTCDate() + 1)
  return {
    allDay: true,
    dateCompact: m[1].replace(/-/g, ''),
    nextDayCompact: day.toISOString().slice(0, 10).replace(/-/g, ''),
  }
}

export function downloadFollowupIcs(item) {
  const parsed = parseActionDate(item.next_action_at)
  if (!parsed) return false
  const company = item.company || '目标公司'
  const role = item.role || '目标岗位'
  const action = item.next_action || '跟进求职进展'
  const summary = `[求职跟进] ${company} · ${role} - ${action}`
  const descParts = [
    `公司：${company}`,
    `岗位：${role}`,
    `事项：${action}`,
  ]
  if (item.city) descParts.push(`城市：${item.city}`)
  if (item.contact) descParts.push(`联系人：${item.contact}`)
  if (item.url) descParts.push(`链接：${item.url}`)
  if (item.note) descParts.push(`备注：${item.note}`)

  const lines = [
    'BEGIN:VCALENDAR',
    'VERSION:2.0',
    'PRODID:-//AI Resume Workbench//Followup Reminder//CN',
    'CALSCALE:GREGORIAN',
    'METHOD:PUBLISH',
    'BEGIN:VEVENT',
    `UID:ai-resume-app-${item.id || Date.now()}-${Date.now()}@local`,
    `DTSTAMP:${toUtcStamp()}`,
  ]
  if (parsed.allDay) {
    lines.push(`DTSTART;VALUE=DATE:${parsed.dateCompact}`)
    lines.push(`DTEND;VALUE=DATE:${parsed.nextDayCompact}`)
  } else {
    lines.push(`DTSTART:${parsed.dtStart}`)
    lines.push(`DTEND:${parsed.dtEnd}`)
  }
  lines.push(`SUMMARY:${escapeIcsText(summary)}`)
  lines.push(`DESCRIPTION:${escapeIcsText(descParts.join('\n'))}`)
  if (item.city) lines.push(`LOCATION:${escapeIcsText(item.city)}`)
  lines.push('BEGIN:VALARM')
  lines.push('TRIGGER:-PT30M')
  lines.push('ACTION:DISPLAY')
  lines.push(`DESCRIPTION:${escapeIcsText(summary)}`)
  lines.push('END:VALARM')
  lines.push('END:VEVENT')
  lines.push('END:VCALENDAR')

  const blob = new Blob([lines.join('\r\n')], { type: 'text/calendar;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  const safeName = `${company}-${action}`.replace(/[\\/:*?"<>|\s]+/g, '_').slice(0, 48)
  a.href = url
  a.download = `${safeName || '求职提醒'}.ics`
  document.body.appendChild(a)
  a.click()
  document.body.removeChild(a)
  setTimeout(() => URL.revokeObjectURL(url), 1000)
  return true
}
