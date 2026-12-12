import apiClient from '../../api/apiClient'

const FUEL_URL = '/api/v1/fuel-logs'

async function getCsrfToken() {
  const response = await apiClient.get(
    '/api/v1/accounts/csrf'
  )

  return response.data.csrf_token
}


export async function getFuelLogs(params = {}, signal) {
  const response = await apiClient.get(FUEL_URL, {
    params,
    signal,
  })

  return response.data
}


export async function getFuelLog(logId) {
  const response = await apiClient.get(
    `${FUEL_URL}/${logId}`
  )

  return response.data
}


export async function getFuelSummary(params = {}, signal) {
  const response = await apiClient.get(
    `${FUEL_URL}/summary`,
    {
      params,
      signal,
    }
  )

  return response.data
}


export async function getFuelLimits(signal) {
  const response = await apiClient.get(
    `${FUEL_URL}/limits`,
    { signal }
  )

  return response.data
}


export async function getEligibleTrips(signal) {
  const response = await apiClient.get(
    `${FUEL_URL}/eligible-trips`,
    { signal }
  )

  return response.data
}


export async function createFuelLog(logData) {
  const csrfToken = await getCsrfToken()

  const response = await apiClient.post(
    FUEL_URL,
    logData,
    {
      headers: {
        'X-CSRF-Token': csrfToken,
      },
    }
  )

  return response.data
}