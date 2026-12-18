import { useEffect, useState } from 'react'

import { useAuth } from '../../context/auth'

import OrderStatusBadge from '../order_lifecycle/OrderStatusBadge'

import {
  getNotifications,
  markAllNotificationsRead,
  markNotificationRead,
} from './notificationsApi'


const REFRESH_MS = 10000

const PAGE_SIZE = 10

// Tells the NotificationBell to refresh its count.
const READ_EVENT = 'fleetpulse:notifications-read'


function errorMessage(error, fallback) {
  const detail = error.response?.data?.detail

  return typeof detail === 'string'
    ? detail
    : fallback
}


function formatTime(value) {
  if (!value) return '—'

  return new Date(value).toLocaleString()
}


function NotificationsPage() {
  const { user } = useAuth()

  const [items, setItems] = useState([])
  const [total, setTotal] = useState(0)
  const [unreadCount, setUnreadCount] = useState(0)
  const [unreadOnly, setUnreadOnly] = useState(false)
  const [page, setPage] = useState(1)
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [reloadKey, setReloadKey] = useState(0)


  useEffect(() => {
    let active = true

    const controller = new AbortController()

    async function refresh() {
      try {
        const result = await getNotifications(
          {
            unread_only: unreadOnly,
            page,
            page_size: PAGE_SIZE,
          },
          controller.signal
        )

        if (active) {
          setItems(result.items)
          setTotal(result.total)
          setUnreadCount(result.unread_count)
          setError('')
        }

      } catch (err) {
        if (active && !controller.signal.aborted) {
          setError(
            errorMessage(
              err,
              'Unable to load notifications.'
            )
          )
        }

      } finally {
        if (active) {
          setLoading(false)
        }
      }
    }

    refresh()

    const interval = window.setInterval(
      refresh,
      REFRESH_MS
    )

    return () => {
      active = false
      controller.abort()
      window.clearInterval(interval)
    }
  }, [unreadOnly, page, reloadKey])


  function afterChange() {
    window.dispatchEvent(new Event(READ_EVENT))
    setReloadKey((old) => old + 1)
  }


  async function handleMarkRead(notificationId) {
    setBusy(true)

    try {
      await markNotificationRead(notificationId)
      afterChange()

    } catch (err) {
      setError(
        errorMessage(
          err,
          'Unable to mark the notification as read.'
        )
      )

    } finally {
      setBusy(false)
    }
  }


  async function handleMarkAllRead() {
    setBusy(true)

    try {
      await markAllNotificationsRead()
      setPage(1)
      afterChange()

    } catch (err) {
      setError(
        errorMessage(
          err,
          'Unable to mark notifications as read.'
        )
      )

    } finally {
      setBusy(false)
    }
  }


  const totalPages = Math.max(
    1,
    Math.ceil(total / PAGE_SIZE)
  )


  return (
    <section className="notifications-page">
      <header>
        <p className="workspace-eyebrow">
          ORDER UPDATES
        </p>

        <h1 className="workspace-heading">
          Notifications
        </h1>

        <p className="workspace-description">
          {user?.role === 'admin'
            ? 'Order status changes notify the customer, '
              + 'driver and dispatchers in the app and '
              + 'post a staff alert to the Discord channel. '
              + 'Admin accounts get no in-app order '
              + 'notifications.'
            : 'You are notified whenever the status of '
              + 'one of your orders changes.'}
        </p>
      </header>

      {error && (
        <p
          className="notice notice-error"
          role="alert"
        >
          {error}
        </p>
      )}

      <section className="fleet-panel">
        <div className="fleet-panel-header">
          <div>
            <h2>
              {unreadCount === 1
                ? '1 unread notification'
                : `${unreadCount} unread notifications`}
            </h2>

            <p>Updates every ten seconds.</p>
          </div>

          <div className="notification-actions">
            <button
              type="button"
              className="button button-outline"
              onClick={() => {
                setLoading(true)
                setPage(1)
                setUnreadOnly((old) => !old)
              }}
            >
              {unreadOnly ? 'Show all' : 'Show unread only'}
            </button>

            <button
              type="button"
              className="button button-primary"
              disabled={busy || unreadCount === 0}
              onClick={handleMarkAllRead}
            >
              Mark all as read
            </button>
          </div>
        </div>

        {loading ? (
          <p className="workspace-description">
            Loading notifications...
          </p>
        ) : items.length === 0 ? (
          <p className="workspace-description">
            {unreadOnly
              ? 'No unread notifications.'
              : 'No notifications yet. They appear here '
                + 'when an order status changes.'}
          </p>
        ) : (
          <ul className="notification-list">
            {items.map((item) => (
              <li
                key={item.id}
                className={
                  item.is_read
                    ? 'notification-item'
                    : 'notification-item is-unread'
                }
              >
                <div className="notification-item-body">
                  <div className="notification-item-title">
                    {!item.is_read && (
                      <span
                        className="notification-dot"
                        aria-label="Unread"
                      />
                    )}

                    <strong>{item.title}</strong>

                    <OrderStatusBadge
                      status={item.order_status}
                    />
                  </div>

                  <p>{item.message}</p>

                  <span className="notification-time">
                    {formatTime(item.created_at)}
                  </span>
                </div>

                {!item.is_read && (
                  <button
                    type="button"
                    className="button button-outline"
                    disabled={busy}
                    onClick={() => handleMarkRead(item.id)}
                  >
                    Mark as read
                  </button>
                )}
              </li>
            ))}
          </ul>
        )}

        <div className="fleet-pagination">
          <span>
            Page {page} of {totalPages}
          </span>

          <div className="fleet-pagination-buttons">
            <button
              type="button"
              className="button button-outline"
              disabled={loading || page <= 1}
              onClick={() => {
                setLoading(true)
                setPage((old) => old - 1)
              }}
            >
              Previous
            </button>

            <button
              type="button"
              className="button button-outline"
              disabled={loading || page >= totalPages}
              onClick={() => {
                setLoading(true)
                setPage((old) => old + 1)
              }}
            >
              Next
            </button>
          </div>
        </div>
      </section>
    </section>
  )
}


export default NotificationsPage