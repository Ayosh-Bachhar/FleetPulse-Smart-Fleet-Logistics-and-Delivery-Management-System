import apiClient from '../../api/apiClient'

const ETA_URL = '/api/v1/eta'


// Dispatcher: all trips. Driver: own trips.
export async function getTripEtas(
  params = {},
  signal
) {
  const response = await apiClient.get(
    `${ETA_URL}/trips`,
    {
      params,
      signal,
    }
  )

  return response.data
}


export async function getTripEta(
  tripId,
  signal
) {
  const response = await apiClient.get(
    `${ETA_URL}/trips/${tripId}`,
    { signal }
  )

  return response.data
}


// Customer: own orders that are on a trip.
export async function getMyOrderEtas(signal) {
  const response = await apiClient.get(
    `${ETA_URL}/my-orders`,
    { signal }
  )

  return response.data
}