import apiClient from '../../api/apiClient'

const PROOF_URL = '/api/v1/delivery-proofs'

// Same limits as the backend (F10).
export const PROOF_PHOTO_TYPES = [
  'image/jpeg',
  'image/png',
  'image/webp',
]

export const MAX_PROOF_PHOTO_BYTES = 5 * 1024 * 1024


// Turns an API error into a readable message.
export function getProofError(error, fallback) {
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
    return 'The upload took too long. Please try again.'
  }

  return fallback
}


async function getCsrfToken() {
  const response = await apiClient.get(
    '/api/v1/accounts/csrf'
  )

  return response.data.csrf_token
}


// Driver: orders that are Out for Delivery on my trips.
export async function getPendingDeliveries(signal) {
  const response = await apiClient.get(
    `${PROOF_URL}/pending-orders`,
    { signal }
  )

  return response.data
}


// Driver: upload the photo. The backend marks the
// order Delivered when the photo is accepted.
export async function uploadDeliveryProof(orderId, photo) {
  const csrfToken = await getCsrfToken()

  const formData = new FormData()
  formData.append('photo', photo)

  const response = await apiClient.post(
    `${PROOF_URL}/orders/${orderId}`,
    formData,
    {
      headers: {
        'X-CSRF-Token': csrfToken,
        // Overrides the JSON default. The browser
        // adds the multipart boundary itself.
        'Content-Type': 'multipart/form-data',
      },
      // Phone photos on slow connections.
      timeout: 60000,
    }
  )

  return response.data
}


// Proofs the current user may see (by role).
export async function getDeliveryProofs(params = {}, signal) {
  const response = await apiClient.get(PROOF_URL, {
    params,
    signal,
  })

  return response.data
}


// The proof of one order (404 if it has none).
export async function getOrderDeliveryProof(orderId) {
  const response = await apiClient.get(
    `${PROOF_URL}/orders/${orderId}`
  )

  return response.data
}


// The photo is protected by the login cookie, so it is
// downloaded as a blob instead of a plain <img src>.
export async function getProofPhoto(proofId, signal) {
  const response = await apiClient.get(
    `${PROOF_URL}/${proofId}/photo`,
    {
      responseType: 'blob',
      signal,
      timeout: 30000,
    }
  )

  return response.data
}