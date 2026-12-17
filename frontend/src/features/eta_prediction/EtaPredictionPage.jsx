import { useEffect, useState } from 'react'

import { useAuth } from '../../context/auth'

import OrderStatusBadge from '../order_lifecycle/OrderStatusBadge'

import {
  getTripEtas,
  getMyOrderEtas,
} from './etaPredictionApi'


// The backend recalculates ETA every five seconds.
const REFRESH_MS = 5000

const ETA_STATUS_LABELS = {
  not_started: 'Not started',
  waiting: 'Waiting (speed 0)',
  en_route: 'On the way',
  arrived: 'Arrived',
}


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


function formatDelay(minutes) {
  if (minutes === null || minutes === undefined) {
    return '—'
  }

  const rounded = Math.round(Math.abs(minutes))

  if (rounded === 0) return 'On time'

  return minutes > 0
    ? `${rounded} min late`
    : `${rounded} min early`
}


function formatNumber(value, unit) {
  if (value === null || value === undefined) {
    return '—'
  }

  return `${value} ${unit}`
}


function EtaBadge({ status, delayed }) {
  if (delayed) {
    return (
      <span className="eta-badge eta-badge-delayed">
        Delayed
      </span>
    )
  }

  return (
    <span className={`eta-badge eta-badge-${status}`}>
      {ETA_STATUS_LABELS[status] || status}
    </span>
  )
}


function TripEtaTable({ items }) {
  if (items.length === 0) {
    return (
      <p className="workspace-description">
        No trips yet. Dispatch a trip in F11, calculate
        its route in F12 and start the F14 simulation.
      </p>
    )
  }

  return (
    <div className="fleet-table-container">
      <table className="fleet-table eta-table">
        <thead>
          <tr>
            <th>Trip</th>
            <th>Vehicle</th>
            <th>Driver</th>
            <th>Trip status</th>
            <th>ETA status</th>
            <th>Planned arrival</th>
            <th>ETA</th>
            <th>Delay</th>
            <th>Remaining</th>
            <th>Average speed</th>
          </tr>
        </thead>

        <tbody>
          {items.map((trip) => (
            <tr
              key={trip.trip_id}
              className={
                trip.is_delayed ? 'eta-row-delayed' : ''
              }
            >
              <td>
                <strong>
                  {trip.trip_id.slice(-8).toUpperCase()}
                </strong>
              </td>
              <td>{trip.vehicle_registration}</td>
              <td>{trip.driver_name}</td>
              <td>{trip.trip_status}</td>
              <td>
                <EtaBadge
                  status={trip.eta_status}
                  delayed={trip.is_delayed}
                />
              </td>
              <td>{formatTime(trip.planned_arrival_at)}</td>
              <td>
                {trip.eta_status === 'arrived'
                  ? `Arrived ${formatTime(trip.arrived_at)}`
                  : formatTime(trip.eta_at)}
              </td>
              <td>{formatDelay(trip.eta_delay_minutes)}</td>
              <td>
                {formatNumber(trip.eta_remaining_km, 'km')}
              </td>
              <td>
                {formatNumber(
                  trip.eta_average_speed_kmh,
                  'km/h'
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}


function OrderEtaTable({ items }) {
  if (items.length === 0) {
    return (
      <p className="workspace-description">
        None of your orders is on a delivery trip yet.
      </p>
    )
  }

  return (
    <div className="fleet-table-container">
      <table className="fleet-table eta-table">
        <thead>
          <tr>
            <th>Order</th>
            <th>Delivery address</th>
            <th>Order status</th>
            <th>Estimated arrival</th>
            <th>Planned arrival</th>
            <th>Delivery status</th>
          </tr>
        </thead>

        <tbody>
          {items.map((order) => (
            <tr
              key={order.order_id}
              className={
                order.is_delayed
                && order.order_status !== 'delivered'
                  ? 'eta-row-delayed'
                  : ''
              }
            >
              <td>
                <strong>{order.reference_code}</strong>
              </td>
              <td>{order.delivery_address}</td>
              <td>
                <OrderStatusBadge
                  status={order.order_status}
                />
              </td>
              <td>
                {order.order_status === 'delivered'
                  ? `Delivered ${formatTime(order.delivered_at)}`
                  : formatTime(order.eta_at)}
              </td>
              <td>{formatTime(order.planned_arrival_at)}</td>
              <td>
                <EtaBadge
                  status={order.eta_status}
                  delayed={
                    order.is_delayed
                    && order.order_status !== 'delivered'
                  }
                />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}


function EtaPredictionPage() {
  const { user } = useAuth()

  const isCustomer = user?.role === 'customer'

  const canView = (
    isCustomer
    || user?.role === 'dispatcher'
    || user?.role === 'driver'
  )

  const [items, setItems] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [updatedAt, setUpdatedAt] = useState(null)


  useEffect(() => {
    if (!canView) return

    let active = true

    const controller = new AbortController()

    async function refresh() {
      try {
        const result = isCustomer
          ? await getMyOrderEtas(controller.signal)
          : await getTripEtas(
            { page_size: 100 },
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
              'Unable to load ETA predictions.'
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
  }, [canView, isCustomer])


  if (!canView) {
    return (
      <section className="workspace-welcome">
        <h1 className="workspace-heading">
          Access restricted
        </h1>

        <p className="workspace-description">
          ETA prediction is available to Dispatcher,
          Driver and Customer accounts.
        </p>
      </section>
    )
  }

  const delayedCount = items.filter(
    (item) => item.is_delayed
      && item.order_status !== 'delivered'
  ).length

  const threshold = items[0]?.delay_threshold_minutes ?? 10


  return (
    <section className="eta-page">
      <header>
        <p className="workspace-eyebrow">
          DELIVERY TRACKING
        </p>

        <h1 className="workspace-heading">
          {isCustomer ? 'Delivery ETA' : 'ETA Prediction'}
        </h1>

        <p className="workspace-description">
          {isCustomer
            ? 'Estimated arrival of your orders that are '
              + 'on a delivery trip. The time shown is '
              + 'when the vehicle reaches its last stop, '
              + 'so your order arrives by then.'
            : 'ETA = now + remaining route distance ÷ '
              + 'average speed. A trip is flagged Delayed '
              + `when its ETA is more than ${threshold} `
              + 'minutes after its planned arrival '
              + '(simulation start + F12 travel time).'}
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
              {isCustomer ? 'My deliveries' : 'Trips'}
            </h2>

            <p>
              Updates every five seconds.
              {updatedAt
                && ` Last refreshed ${updatedAt.toLocaleTimeString()}.`}
            </p>
          </div>

          {delayedCount > 0 && (
            <span className="eta-badge eta-badge-delayed">
              {delayedCount} delayed
            </span>
          )}
        </div>

        {loading ? (
          <p className="workspace-description">
            Loading ETA predictions...
          </p>
        ) : isCustomer ? (
          <OrderEtaTable items={items} />
        ) : (
          <TripEtaTable items={items} />
        )}
      </section>
    </section>
  )
}


export default EtaPredictionPage