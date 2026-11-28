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
  const m = s.match(/^(\d{4})-(\d{2})-(\d{2})(?:[T\s](\d{2}):(\d{2}))?/)
  if (!m) {
    const tomorrow = new Date(Date.now() + 86400000)
    const pad = (n) => String(n).padStart(2, '0')
    return {
      allDay: true,
      dateCompact: `${tomorrow.getFullYear()}${pad(tomorrow.getMonth() + 1)}${pad(tomorrow.getDate())}`,
      nextDayCompact: (() => {
        const d2 = new Date(tomorrow.getTime() + 86400000)
        return `${d2.getFullYear()}${pad(d2.getMonth() + 1)}${pad(d2.getDate())}`
      })(),
    }
  }
  const [, y, mo, d, hh, mm] = m
  if (hh !== undefined && mm !== undefined) {
    const start = new Date(Number(y), Number(mo) - 1, Number(d), Number(hh), Number(mm), 0)
    const end = new Date(start.getTime() + 60 * 60 * 1000)
    return {
      allDay: false,
      dtStart: toUtcStamp(start),
      dtEnd: toUtcStamp(end),
    }
  }
  const startDay = new Date(Number(y), Number(mo) - 1, Number(d))
  const nextDay = new Date(startDay.getTime() + 86400000)
  const pad = (n) => String(n).padStart(2, '0')
  return {
    allDay: true,
    dateCompact: `${y}${mo}${d}`,
    nextDayCompact: `${nextDay.getFullYear()}${pad(nextDay.getMonth() + 1)}${pad(nextDay.getDate())}`,
  }
}

export function downloadFollowupIcs(item) {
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

  const parsed = parseActionDate(item.next_action_at)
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
}
