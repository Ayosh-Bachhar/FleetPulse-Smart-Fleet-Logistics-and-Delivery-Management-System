import apiClient from '../../api/apiClient'

const TRACKING_URL = '/api/v1/tracking'


// Public: works without logging in.
export async function getPublicTracking(
  trackingId,
  signal
) {
  const response = await apiClient.get(
    `${TRACKING_URL}/${encodeURIComponent(trackingId)}`,
    { signal }
  )

  return response.data
}


// Customer: own orders with status, ETA and link.
export async function getMyOrderTracking(signal) {
  const response = await apiClient.get(
    `${TRACKING_URL}/my-orders`,
    { signal }
  )

  return response.data
}


// The page a customer shares, for example
// http://localhost:5173/track/3f2b8c4e-....
export function trackingPageUrl(trackingId) {
  return `${window.location.origin}/track/${trackingId}`
}