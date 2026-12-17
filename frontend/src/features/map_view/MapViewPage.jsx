import { useEffect, useState } from 'react'

import { useAuth } from '../../context/auth'

import TrackingMap from './TrackingMap'

import {
  getMapTrip,
  getMapTrips,
} from './mapViewApi'


// F14 moves the vehicles and F15 updates the delay
// flag every five seconds, so the map refreshes too.
const REFRESH_MS = 5000

const ETA_STATUS_LABELS = {
  not_started: 'Not started',
  waiting: 'Waiting (speed 0)',
  en_route: 'On the way',
  arrived: 'Arrived',
}

const GPS_STATUS_LABELS = {
  not_started: 'Not started',
  idle: 'Not started',
  running: 'Running',
  paused: 'Paused',
  finished: 'Finished',
  stopped: 'Stopped',
}


function errorMessage(error, fallback) {
  const detail = error.response?.data?.detail

  return typeof detail === 'string'
    ? detail
    : fallback
}


function shortId(id) {
  return id.slice(-8).toUpperCase()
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


function DelayBadge({ trip }) {
  if (trip.is_delayed) {
    return (
      <span className="eta-badge eta-badge-delayed">
        Delayed
      </span>
    )
  }

  return (
    <span className={`eta-badge eta-badge-${trip.eta_status}`}>
      {ETA_STATUS_LABELS[trip.eta_status] || trip.eta_status}
    </span>
  )
}


function MapStat({ label, value }) {
  return (
    <div className="gps-stat">
      <span>{label}</span>
      <strong>{value}</strong>
    </div>
  )
}


function MapLegend() {
  return (
    <div className="map-legend">
      <span>
        <i className="map-legend-line map-legend-on-time" />
        On-time route
      </span>

      <span>
        <i className="map-legend-line map-legend-delayed" />
        Delayed route
      </span>

      <span>
        <i className="map-legend-dot map-legend-on-time" />
        Vehicle
      </span>

      <span>
        <i className="map-legend-dot map-legend-delayed" />
        Delayed vehicle
      </span>

      <span>
        <i className="map-legend-stop map-stop-pickup" />
        Pickup stop
      </span>

      <span>
        <i className="map-legend-stop map-stop-delivery" />
        Delivery stop
      </span>
    </div>
  )
}


function TripDetails({ trip }) {
  const vehicle = trip.vehicle

  return (
    <section className="fleet-panel">
      <div className="fleet-panel-header">
        <div>
          <h2>
            Trip {shortId(trip.trip_id)}
          </h2>

          <p>
            {trip.route_optimized
              ? 'Optimized F13 stop order.'
              : 'F12 stop order.'}
            {' '}
            Route source: {trip.route_source}.
          </p>
        </div>

        <DelayBadge trip={trip} />
      </div>

      <div className="map-trip-stats">
        <MapStat
          label="Vehicle"
          value={trip.vehicle_registration}
        />
        <MapStat
          label="Driver"
          value={trip.driver_name}
        />
        <MapStat
          label="Simulated GPS"
          value={
            vehicle
              ? GPS_STATUS_LABELS[vehicle.gps_status]
                || vehicle.gps_status
              : '—'
          }
        />
        <MapStat
          label="Progress"
          value={vehicle ? `${vehicle.progress_percent}%` : '—'}
        />
        <MapStat
          label="Remaining"
          value={
            vehicle ? `${vehicle.remaining_route_km} km` : '—'
          }
        />
        <MapStat
          label="Route"
          value={
            `${trip.route_distance_km} km, `
            + `${trip.route_duration_min} min`
          }
        />
        <MapStat
          label="Planned arrival"
          value={formatTime(trip.planned_arrival_at)}
        />
        <MapStat
          label={
            trip.eta_status === 'arrived'
              ? 'Arrived'
              : 'ETA'
          }
          value={
            trip.eta_status === 'arrived'
              ? formatTime(trip.arrived_at)
              : formatTime(trip.eta_at)
          }
        />
        <MapStat
          label="Delay"
          value={formatDelay(trip.eta_delay_minutes)}
        />
      </div>

      <div className="fleet-table-container">
        <table className="fleet-table map-stop-table">
          <thead>
            <tr>
              <th>#</th>
              <th>Stop</th>
              <th>Address</th>
              <th>Order</th>
              <th>Order status</th>
            </tr>
          </thead>

          <tbody>
            {trip.stops.map((stop) => (
              <tr key={`${stop.sequence}-${stop.order_id}`}>
                <td>
                  <span className={`map-stop map-stop-${stop.kind}`}>
                    {stop.sequence}
                  </span>
                </td>
                <td>
                  {stop.kind === 'pickup'
                    ? 'Pickup'
                    : 'Delivery'}
                </td>
                <td>{stop.address}</td>
                <td>{stop.order_reference || '—'}</td>
                <td>
                  {stop.order_status
                    ? stop.order_status.replaceAll('_', ' ')
                    : '—'}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <p className="gps-information">
        The vehicle position comes from Simulated GPS
        (F14). A trip is highlighted in red when the ETA
        service (F15) flags it as more than
        {' '}{trip.delay_threshold_minutes} minutes late.
      </p>
    </section>
  )
}


function TripTable({ trips, selectedId, onSelect }) {
  if (trips.length === 0) {
    return (
      <p className="workspace-description">
        No trips to show. Dispatch a trip in F11 and
        calculate its route in F12.
      </p>
    )
  }

  return (
    <div className="fleet-table-container">
      <table className="fleet-table map-trip-table">
        <thead>
          <tr>
            <th>Trip</th>
            <th>Vehicle</th>
            <th>Driver</th>
            <th>Trip status</th>
            <th>GPS</th>
            <th>ETA status</th>
            <th>Delay</th>
            <th />
          </tr>
        </thead>

        <tbody>
          {trips.map((trip) => (
            <tr
              key={trip.trip_id}
              className={[
                trip.is_delayed ? 'eta-row-delayed' : '',
                trip.trip_id === selectedId
                  ? 'map-row-selected'
                  : '',
              ].join(' ')}
            >
              <td>
                <strong>{shortId(trip.trip_id)}</strong>
              </td>
              <td>{trip.vehicle_registration}</td>
              <td>{trip.driver_name}</td>
              <td>{trip.trip_status}</td>
              <td>
                {trip.vehicle
                  ? GPS_STATUS_LABELS[trip.vehicle.gps_status]
                    || trip.vehicle.gps_status
                  : 'No route'}
              </td>
              <td>
                <DelayBadge trip={trip} />
              </td>
              <td>{formatDelay(trip.eta_delay_minutes)}</td>
              <td>
                <button
                  type="button"
                  className="button button-outline"
                  disabled={!trip.route_available}
                  onClick={() => onSelect(trip.trip_id)}
                >
                  {trip.route_available
                    ? 'Show on map'
                    : 'No route'}
                </button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}


function MapViewPage() {
  const { user } = useAuth()

  // SRS R16 actors: Admin, Dispatcher, Driver.
  const canView = (
    user?.role === 'admin'
    || user?.role === 'dispatcher'
    || user?.role === 'driver'
  )

  const [showAll, setShowAll] = useState(false)
  const [trips, setTrips] = useState([])
  const [delayedCount, setDelayedCount] = useState(0)
  const [loadingTrips, setLoadingTrips] = useState(true)
  const [listError, setListError] = useState('')

  const [selectedId, setSelectedId] = useState('')
  const [selectedTrip, setSelectedTrip] = useState(null)
  const [detailError, setDetailError] = useState('')

  const [updatedAt, setUpdatedAt] = useState(null)


  // Trip list and all vehicle markers.
  useEffect(() => {
    if (!canView) return

    let active = true

    const controller = new AbortController()

    async function refresh() {
      try {
        const result = await getMapTrips(
          !showAll,
          controller.signal
        )

        if (active) {
          setTrips(result.items)
          setDelayedCount(result.delayed_count)
          setListError('')
          setUpdatedAt(new Date())
        }

      } catch (err) {
        if (active && !controller.signal.aborted) {
          setListError(
            errorMessage(err, 'Unable to load trips.')
          )
        }

      } finally {
        if (active) {
          setLoadingTrips(false)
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
  }, [canView, showAll])


  // Stops, route and vehicle of the selected trip.
  useEffect(() => {
    if (!canView || !selectedId) return

    let active = true

    const controller = new AbortController()

    async function refresh() {
      try {
        const result = await getMapTrip(
          selectedId,
          controller.signal
        )

        if (active) {
          setSelectedTrip(result)
          setDetailError('')
        }

      } catch (err) {
        if (active && !controller.signal.aborted) {
          setDetailError(
            errorMessage(
              err,
              'Unable to load this trip on the map.'
            )
          )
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
  }, [canView, selectedId])


  function selectTrip(tripId) {
    setSelectedId(tripId)
    setSelectedTrip(null)
    setDetailError('')
  }


  if (!canView) {
    return (
      <section className="workspace-welcome">
        <h1 className="workspace-heading">
          Access restricted
        </h1>

        <p className="workspace-description">
          Map view is available to Admin, Dispatcher
          and Driver accounts.
        </p>
      </section>
    )
  }


  return (
    <section className="map-page">
      <header>
        <p className="workspace-eyebrow">
          DELIVERY TRACKING
        </p>

        <h1 className="workspace-heading">
          Map View
        </h1>

        <p className="workspace-description">
          Stops, routes and simulated vehicle positions
          on a live map. Trips that the ETA service flags
          as delayed are shown in red.
        </p>
      </header>

      {listError && (
        <p
          className="notice notice-error"
          role="alert"
        >
          {listError}
        </p>
      )}

      <section className="fleet-panel">
        <div className="fleet-panel-header">
          <div>
            <h2>Tracking map</h2>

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

        <div className="map-toolbar">
          <label className="field">
            Trip on the map

            <select
              className="form-input"
              value={selectedId}
              disabled={loadingTrips}
              onChange={(event) => {
                selectTrip(event.target.value)
              }}
            >
              <option value="">
                {loadingTrips
                  ? 'Loading trips...'
                  : 'All vehicles (overview)'}
              </option>

              {trips
                .filter((trip) => trip.route_available)
                .map((trip) => (
                  <option
                    key={trip.trip_id}
                    value={trip.trip_id}
                  >
                    {shortId(trip.trip_id)}
                    {' — '}
                    {trip.vehicle_registration}
                    {' — '}
                    {trip.trip_status}
                    {trip.is_delayed ? ' — DELAYED' : ''}
                  </option>
                ))}
            </select>
          </label>

          <label className="map-checkbox">
            <input
              type="checkbox"
              checked={showAll}
              onChange={(event) => {
                setShowAll(event.target.checked)
              }}
            />
            Include completed and cancelled trips
          </label>
        </div>

        {detailError && (
          <p
            className="notice notice-error"
            role="alert"
          >
            {detailError}
          </p>
        )}

        <TrackingMap
          trips={trips}
          selectedTrip={
            selectedTrip?.trip_id === selectedId
              ? selectedTrip
              : null
          }
          onSelectTrip={selectTrip}
        />

        <MapLegend />
      </section>

      {selectedTrip && selectedTrip.trip_id === selectedId && (
        <TripDetails trip={selectedTrip} />
      )}

      <section className="fleet-panel">
        <div className="fleet-panel-header">
          <div>
            <h2>
              {user?.role === 'driver'
                ? 'My trips'
                : 'Trips'}
            </h2>

            <p>
              {showAll
                ? 'All trips.'
                : 'Dispatched trips only.'}
              {' '}Delayed trips are highlighted.
            </p>
          </div>
        </div>

        {loadingTrips ? (
          <p className="workspace-description">
            Loading trips...
          </p>
        ) : (
          <TripTable
            trips={trips}
            selectedId={selectedId}
            onSelect={selectTrip}
          />
        )}
      </section>
    </section>
  )
}


export default MapViewPage