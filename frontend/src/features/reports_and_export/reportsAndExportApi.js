import apiClient from '../../api/apiClient'


// reportName is "delays" or "fuel-costs".
// period is { date_from, date_to } as "YYYY-MM-DD".

export async function getReport(reportName, period, signal) {
  const response = await apiClient.get(
    `/api/v1/reports/${reportName}`,
    { params: period, signal }
  )

  return response.data
}


// The login cookie must be sent, so the CSV is loaded
// as a blob and then saved by the browser.
export async function downloadReportCsv(reportName, period) {
  const response = await apiClient.get(
    `/api/v1/reports/${reportName}/csv`,
    { params: period, responseType: 'blob' }
  )

  const url = URL.createObjectURL(response.data)
  const link = document.createElement('a')

  link.href = url
  link.download =
    `fleetpulse-${reportName}-`
    + `${period.date_from}-to-${period.date_to}.csv`

  document.body.appendChild(link)
  link.click()
  link.remove()

  // Give the browser time to start the download.
  window.setTimeout(() => URL.revokeObjectURL(url), 1000)
}