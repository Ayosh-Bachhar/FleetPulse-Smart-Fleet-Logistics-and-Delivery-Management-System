import apiClient from '../../api/apiClient'

const URL = '/api/v1/notifications'


async function getCsrfToken() {
  const response = await apiClient.get(
    '/api/v1/accounts/csrf'
  )

  return response.data.csrf_token
}


export async function getNotifications(
  params = {},
  signal
) {
  const response = await apiClient.get(URL, {
    params,
    signal,
  })

  return response.data
}


export async function getUnreadCount(signal) {
  const response = await apiClient.get(
    `${URL}/unread-count`,
    { signal }
  )

  return response.data
}


export async function markNotificationRead(notificationId) {
  const csrfToken = await getCsrfToken()

  const response = await apiClient.patch(
    `${URL}/${notificationId}/read`,
    null,
    {
      headers: {
        'X-CSRF-Token': csrfToken,
      },
    }
  )

  return response.data
}


export async function markAllNotificationsRead() {
  const csrfToken = await getCsrfToken()

  const response = await apiClient.patch(
    `${URL}/read-all`,
    null,
    {
      headers: {
        'X-CSRF-Token': csrfToken,
      },
    }
  )

  return response.data
}