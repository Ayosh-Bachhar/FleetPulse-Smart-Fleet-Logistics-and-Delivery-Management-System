import apiClient from '../../api/apiClient'

const CAPACITY_URL = '/api/v1/capacity-checks'


async function getCsrfToken() {
  const response = await apiClient.get(
    '/api/v1/accounts/csrf'
  )

  return response.data.csrf_token
}


// Check a planned load: { vehicle_id, order_ids }.
// The answer says "accepted" or "rejected" with reasons.
export async function checkCapacity(data, signal) {
  const csrfToken = await getCsrfToken()

  const response = await apiClient.post(
    CAPACITY_URL,
    data,
    {
      headers: {
        'X-CSRF-Token': csrfToken,
      },
      signal,
    }
  )

  return response.data
}


// Re-check the orders already assigned to an F11 trip.
export async function getTripCapacity(tripId, signal) {
  const response = await apiClient.get(
    `${CAPACITY_URL}/trips/${tripId}`,
    { signal }
  )

  return response.data
}