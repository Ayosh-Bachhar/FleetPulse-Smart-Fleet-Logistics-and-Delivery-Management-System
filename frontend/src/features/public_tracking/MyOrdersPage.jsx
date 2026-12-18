import { useEffect, useState } from 'react'

import { useAuth } from '../../context/auth'

import OrderStatusBadge from '../order_lifecycle/OrderStatusBadge'
import PublicTrackingInfo from './PublicTrackingInfo'
import { etaSummary } from './trackingFormat'
import {
  getMyOrderTracking,
  trackingPageUrl,
} from './publicTrackingApi'


// The backend recalculates ETA every five seconds.
const REFRESH_MS = 5000


function errorMessage(error, fallback) {
  const detail = error.response?.data?.detail

  return typeof detail === 'string'
    ? detail
    : fallback
}


function MyOrdersPage() {
  const { user } = useAuth()

  const isCustomer = user?.role === 'customer'

  const [items, setItems] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [selectedId, setSelectedId] = useState(null)
  const [copiedId, setCopiedId] = useState(null)
  const [updatedAt, setUpdatedAt] = useState(null)


  useEffect(() => {
    if (!isCustomer) return

    let active = true

    const controller = new AbortController()

    async function refresh() {
      try {
        const result = await getMyOrderTracking(
          controller.signal
        )

        if (active) {
          setItems(result.items)
          setError('')
          setUpdatedAt(new Date())
        }

      } catch (err) {
        if (active && !controller.signal.aborted) {
          setError(
            errorMessage(
              err,
              'Unable to load your orders.'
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
  }, [isCustomer])


  async function handleCopy(order) {
    const link = trackingPageUrl(
      order.public_tracking_uuid
    )

    try {
      await navigator.clipboard.writeText(link)
      setCopiedId(order.order_id)

      window.setTimeout(() => {
        setCopiedId(null)
      }, 2000)

    } catch {
      // Clipboard blocked: show the link so it
      // can be copied by hand.
      window.prompt('Copy this tracking link:', link)
    }
  }


  if (!isCustomer) {
    return (
      <section className="workspace-welcome">
        <h1 className="workspace-heading">
          Access restricted
        </h1>

        <p className="workspace-description">
          Order tracking in the account is available to
          Customer accounts. Anyone can open a public
          tracking link without logging in.
        </p>
      </section>
    )
  }

  const selected = items.find(
    (item) => item.order_id === selectedId
  )


  return (
    <section className="tracking-page">
      <header>
        <p className="workspace-eyebrow">
          DELIVERY TRACKING
        </p>

        <h1 className="workspace-heading">
          Order Tracking
        </h1>

        <p className="workspace-description">
          The status and estimated arrival of all your
          orders. Each order has its own tracking link.
          Anyone with the link can follow the order
          without logging in, so share it only with
          people you trust.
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
            <h2>My orders</h2>

            <p>
              Updates every five seconds.
              {updatedAt
                && ` Last refreshed ${updatedAt.toLocaleTimeString()}.`}
            </p>
          </div>
        </div>

        {loading ? (
          <p className="workspace-description">
            Loading your orders...
          </p>
        ) : items.length === 0 ? (
          <p className="workspace-description">
            You have no orders yet. Place one in
            My Orders.
          </p>
        ) : (
          <div className="fleet-table-container">
            <table className="fleet-table tracking-table">
              <thead>
                <tr>
                  <th>Order</th>
                  <th>Delivery address</th>
                  <th>Status</th>
                  <th>Estimated arrival</th>
                  <th>Tracking link</th>
                </tr>
              </thead>

              <tbody>
                {items.map((order) => (
                  <tr
                    key={order.order_id}
                    className={[
                      order.is_delayed ? 'eta-row-delayed' : '',
                      order.order_id === selectedId
                        ? 'tracking-row-selected'
                        : '',
                    ].join(' ')}
                  >
                    <td>
                      <button
                        type="button"
                        className="tracking-row-button"
                        onClick={() => setSelectedId(
                          order.order_id === selectedId
                            ? null
                            : order.order_id
                        )}
                      >
                        {order.reference_code}
                      </button>
                    </td>

                    <td>{order.delivery_address}</td>

                    <td>
                      <OrderStatusBadge
                        status={order.order_status}
                      />
                    </td>

                    <td className="tracking-eta-cell">
                      {etaSummary(order)}

                      {order.is_delayed && (
                        <span className="eta-badge eta-badge-delayed">
                          Delayed
                        </span>
                      )}
                    </td>

                    <td>
                      <div className="tracking-actions">
                        <a
                          className="button button-outline tracking-small-button"
                          href={trackingPageUrl(
                            order.public_tracking_uuid
                          )}
                          target="_blank"
                          rel="noreferrer"
                        >
                          Open
                        </a>

                        <button
                          type="button"
                          className="button button-outline tracking-small-button"
                          onClick={() => handleCopy(order)}
                        >
                          {copiedId === order.order_id
                            ? 'Copied'
                            : 'Copy link'}
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {selected && (
        <section className="fleet-panel">
          <div className="fleet-panel-header">
            <div>
              <h2>Order details</h2>

              <p>
                Pickup: {selected.pickup_address}
                <br />
                Delivery: {selected.delivery_address}
              </p>
            </div>

            <button
              type="button"
              className="button button-outline"
              onClick={() => setSelectedId(null)}
            >
              Close
            </button>
          </div>

          <PublicTrackingInfo tracking={selected} />
        </section>
      )}
    </section>
  )
}


export default MyOrdersPage