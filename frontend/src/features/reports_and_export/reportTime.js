// Reports always use Bangladesh time, like the CSV files,
// even when the browser is in another timezone.
const TIMEZONE = 'Asia/Dhaka'


export function formatReportTime(value) {
  if (!value) return '—'

  return new Date(value).toLocaleString([], {
    dateStyle: 'medium',
    timeStyle: 'short',
    timeZone: TIMEZONE,
  })
}


// "YYYY-MM-DD" of today, or of some days ago.
export function bangladeshDay(daysAgo = 0) {
  const day = new Date(
    Date.now() - daysAgo * 24 * 60 * 60 * 1000
  )

  // The en-CA format is YYYY-MM-DD.
  return day.toLocaleDateString('en-CA', {
    timeZone: TIMEZONE,
  })
}