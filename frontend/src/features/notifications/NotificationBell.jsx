import { useEffect, useState } from 'react'
import { NavLink, useLocation } from 'react-router-dom'

import { getUnreadCount } from './notificationsApi'


// The bell checks for new notifications this often.
const REFRESH_MS = 10000

// NotificationsPage sends this event after marking
// notifications as read, so the bell updates at once.
const READ_EVENT = 'fleetpulse:notifications-read'


function NotificationBell() {
  const location = useLocation()

  const [unreadCount, setUnreadCount] = useState(0)


  useEffect(() => {
    let active = true

    const controller = new AbortController()

    async function refresh() {
      try {
        const result = await getUnreadCount(
          controller.signal
        )

        if (active) {
          setUnreadCount(result.unread_count)
        }

      } catch {
        // Keep the last count. The next refresh
        // tries again.
      }
    }

    refresh()

    const interval = window.setInterval(
      refresh,
      REFRESH_MS
    )

    window.addEventListener(READ_EVENT, refresh)

    return () => {
      active = false
      controller.abort()
      window.clearInterval(interval)
      window.removeEventListener(READ_EVENT, refresh)
    }
  }, [location.pathname])


  const label = unreadCount === 1
    ? '1 unread notification'
    : `${unreadCount} unread notifications`

  return (
    <NavLink
      to="/notifications"
      className="notification-bell"
      aria-label={label}
      title={label}
    >
      <span
        className="notification-bell-icon"
        aria-hidden="true"
      >
        🔔
      </span>

      {unreadCount > 0 && (
        <span className="notification-bell-count">
          {unreadCount > 99 ? '99+' : unreadCount}
        </span>
      )}
    </NavLink>
  )
}


export default NotificationBell