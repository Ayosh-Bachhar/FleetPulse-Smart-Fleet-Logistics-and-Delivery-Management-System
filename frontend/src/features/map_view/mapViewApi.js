import apiClient from '../../api/apiClient'

const MAP_URL = '/api/v1/map/trips'


// Admin and Dispatcher: all trips. Driver: own trips.
// activeOnly = true shows dispatched trips only.
export async function getMapTrips(
  activeOnly = true,
  signal
) {
  const response = await apiClient.get(
    MAP_URL,
    {
      params: {
        active_only: activeOnly,
        page_size: 100,
      },
      signal,
    }
  )

  return response.data
}


// Stops, route line and vehicle position of one trip.
export async function getMapTrip(
  tripId,
  signal
) {
  const response = await apiClient.get(
    `${MAP_URL}/${tripId}`,
    { signal }
  )

  return response.data
}