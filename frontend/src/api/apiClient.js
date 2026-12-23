import axios from 'axios'

// AuthContext listens for this event.
export const SESSION_EXPIRED_EVENT = 'fleetpulse:session-expired'

const apiClient = axios.create({
  baseURL: import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000',
  withCredentials: true,
  timeout: 10000,
  headers: {
    'Content-Type': 'application/json',
  },
})

// 401 means the login is missing or has expired.
// The error still reaches the page that sent the request.
apiClient.interceptors.response.use(
  (response) => response,
  (error) => {
    if (error.response?.status === 401) {
      window.dispatchEvent(new Event(SESSION_EXPIRED_EVENT))
    }

    return Promise.reject(error)
  }
)

export default apiClient