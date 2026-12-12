import apiClient from '../../api/apiClient'

const PRICING_URL = '/api/v1/pricing'


// Turns an API error into a readable message.
export function getPricingError(error, fallback) {
  const detail = error.response?.data?.detail

  if (typeof detail === 'string') {
    return detail
  }

  if (Array.isArray(detail)) {
    return detail
      .map((item) => item.msg)
      .filter(Boolean)
      .join(' ')
  }

  if (error.code === 'ECONNABORTED') {
    return 'The pricing request took too long. Please try again.'
  }

  return fallback
}


async function getCsrfToken() {
  const response = await apiClient.get(
    '/api/v1/accounts/csrf'
  )

  return response.data.csrf_token
}


// Current rates and the SRS formula.
export async function getPricingRules(signal) {
  const response = await apiClient.get(
    `${PRICING_URL}/rules`,
    { signal }
  )

  return response.data
}


// Price a delivery before placing it. Nothing is saved.
// data: { pickup_address, delivery_address, weight_kg, is_rush }
export async function getPriceQuote(data) {
  const csrfToken = await getCsrfToken()

  const response = await apiClient.post(
    `${PRICING_URL}/quote`,
    data,
    {
      headers: {
        'X-CSRF-Token': csrfToken,
      },
      // Geocoding, routing and weather can take a while.
      timeout: 30000,
    }
  )

  return response.data
}


// The price stored on an order.
export async function getOrderPrice(orderId) {
  const response = await apiClient.get(
    `${PRICING_URL}/orders/${orderId}`
  )

  return response.data
}


// Calculate the price of an order that has none yet.
export async function calculateOrderPrice(orderId) {
  const csrfToken = await getCsrfToken()

  const response = await apiClient.post(
    `${PRICING_URL}/orders/${orderId}`,
    null,
    {
      headers: {
        'X-CSRF-Token': csrfToken,
      },
      timeout: 30000,
    }
  )

  return response.data
}