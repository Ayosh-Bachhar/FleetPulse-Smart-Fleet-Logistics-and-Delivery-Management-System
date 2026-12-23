import apiClient from '../../api/apiClient'


// The backend decides which dashboard to return from
// the logged-in account. No role is sent.
export async function getRoleDashboard(signal) {
  const response = await apiClient.get(
    '/api/v1/dashboard',
    { signal }
  )

  return response.data
}