import { useEffect, useState } from 'react'
import { AuthContext } from './auth'

import { SESSION_EXPIRED_EVENT } from '../api/apiClient'

import {
  loginUser,
  getCurrentUser,
} from '../features/accounts/loginApi'

import { logoutUser } from '../features/accounts/logoutApi'


export function AuthProvider({ children }) {
  const [user, setUser] = useState(null)
  const [authLoading, setAuthLoading] = useState(true)
  const [sessionExpired, setSessionExpired] = useState(false)

  useEffect(() => {
    const controller = new AbortController()

    async function restoreSession() {
      try {
        const currentUser = await getCurrentUser(
          controller.signal
        )

        if (!controller.signal.aborted) {
          setUser(currentUser)
        }
      } catch {
        if (!controller.signal.aborted) {
          setUser(null)
        }
      } finally {
        if (!controller.signal.aborted) {
          setAuthLoading(false)
        }
      }
    }

    restoreSession()

    return () => controller.abort()
  }, [])

  // Listen only while someone is logged in, so a wrong
  // password is never reported as an expired session.
  useEffect(() => {
    if (!user) return

    function handleSessionExpired() {
      setUser(null)
      setSessionExpired(true)
    }

    window.addEventListener(
      SESSION_EXPIRED_EVENT,
      handleSessionExpired
    )

    return () => {
      window.removeEventListener(
        SESSION_EXPIRED_EVENT,
        handleSessionExpired
      )
    }
  }, [user])

  async function login(credentials) {
    const loggedInUser = await loginUser(credentials)

    setUser(loggedInUser)
    setSessionExpired(false)
    setAuthLoading(false)

    return loggedInUser
  }

  async function logout() {
    await logoutUser()
    setUser(null)
  }

  return (
    <AuthContext.Provider
      value={{
        user,
        authLoading,
        sessionExpired,
        login,
        logout,
      }}
    >
      {children}
    </AuthContext.Provider>
  )
}