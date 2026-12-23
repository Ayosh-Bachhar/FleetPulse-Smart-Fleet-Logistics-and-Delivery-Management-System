// Text helpers shared by the dashboards.

export function formatNumber(value, digits = 0) {
  if (value === null || value === undefined) return '—'

  return Number(value).toLocaleString(undefined, {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  })
}


export function formatPercent(value) {
  if (value === null || value === undefined) return '—'

  return `${formatNumber(value, value % 1 === 0 ? 0 : 1)}%`
}


export function formatDateTime(value) {
  if (!value) return '—'

  return new Date(value).toLocaleString([], {
    dateStyle: 'medium',
    timeStyle: 'short',
  })
}


// "2030-01-10" -> "Thu 10". The day is already the
// Bangladesh day, so it must not shift with the
// browser's timezone.
export function formatDay(value) {
  const day = new Date(`${value}T00:00:00Z`)

  const weekday = day.toLocaleDateString('en-GB', {
    weekday: 'short',
    timeZone: 'UTC',
  })

  return `${weekday} ${day.getUTCDate()}`
}