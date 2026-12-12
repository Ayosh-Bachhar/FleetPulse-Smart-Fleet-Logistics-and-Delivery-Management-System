import { useEffect, useState } from 'react'

import { useAuth } from '../../context/auth'

import { getVehicles } from '../fleet_management/fleetManagementApi'
import {
  getEligibleOrders,
  getTrips,
} from '../dispatch_planning/dispatchPlanningApi'

import CapacityCheckPanel from './CapacityCheckPanel'
import {
  checkCapacity,
  getTripCapacity,
} from './capacityCheckApi'


const MAX_ORDERS = 20


function errorMessage(err, fallback) {
  const detail = err.response?.data?.detail

  if (typeof detail === 'string') return detail

  if (Array.isArray(detail) && detail[0]?.msg) {
    return detail[0].msg
  }

  return fallback
}


function CapacityCheckPage() {
  const { user } = useAuth()

  const canCheck = user?.role === 'dispatcher'

  const [mode, setMode] = useState('plan')

  const [vehicles, setVehicles] = useState([])
  const [orders, setOrders] = useState([])
  const [trips, setTrips] = useState([])

  const [vehicleId, setVehicleId] = useState('')
  const [orderIds, setOrderIds] = useState([])
  const [tripId, setTripId] = useState('')

  const [result, setResult] = useState(null)
  const [loading, setLoading] = useState(true)
  const [checking, setChecking] = useState(false)
  const [error, setError] = useState('')
  const [checkError, setCheckError] = useState('')

  const [reloadKey, setReloadKey] = useState(0)


  useEffect(() => {
    if (!canCheck) return

    const controller = new AbortController()

    async function loadOptions() {
      setLoading(true)
      setError('')

      try {
        const [vehicleData, orderData, tripData] =
          await Promise.all([
            getVehicles(
              { page_size: 100 },
              controller.signal
            ),
            getEligibleOrders(
              { page_size: 100 },
              controller.signal
            ),
            getTrips(
              {
                status: 'dispatched',
                page_size: 100,
              },
              controller.signal
            ),
          ])

        if (!controller.signal.aborted) {
          setVehicles(vehicleData.items)
          setOrders(orderData.items)
          setTrips(tripData.items)
        }
      } catch {
        if (!controller.signal.aborted) {
          setError(
            'Unable to load vehicles, orders or trips.'
          )
        }
      } finally {
        if (!controller.signal.aborted) {
          setLoading(false)
        }
      }
    }

    loadOptions()

    return () => controller.abort()
  }, [canCheck, reloadKey])


  function resetResult() {
    setResult(null)
    setCheckError('')
  }


  function changeMode(nextMode) {
    setMode(nextMode)
    resetResult()
  }


  function toggleOrder(orderId) {
    setOrderIds((previous) => (
      previous.includes(orderId)
        ? previous.filter((id) => id !== orderId)
        : [...previous, orderId]
    ))

    resetResult()
  }


  async function handlePlanCheck(event) {
    event.preventDefault()
    resetResult()

    if (!vehicleId) {
      setCheckError('Select a vehicle.')
      return
    }

    if (orderIds.length === 0) {
      setCheckError('Select at least one order.')
      return
    }

    setChecking(true)

    try {
      const data = await checkCapacity({
        vehicle_id: vehicleId,
        order_ids: orderIds,
      })

      setResult(data)
    } catch (err) {
      setCheckError(
        errorMessage(err, 'Unable to check capacity.')
      )
    } finally {
      setChecking(false)
    }
  }


  async function handleTripCheck(event) {
    event.preventDefault()
    resetResult()

    if (!tripId) {
      setCheckError('Select a dispatched trip.')
      return
    }

    setChecking(true)

    try {
      const data = await getTripCapacity(tripId)
      setResult(data)
    } catch (err) {
      setCheckError(
        errorMessage(err, 'Unable to check this trip.')
      )
    } finally {
      setChecking(false)
    }
  }


  if (!canCheck) {
    return (
      <section className="workspace-welcome">
        <h1 className="workspace-heading">
          Access restricted
        </h1>

        <p className="workspace-description">
          Capacity Check is available to Dispatcher accounts.
        </p>
      </section>
    )
  }


  const selectedVehicle = vehicles.find(
    (vehicle) => vehicle.id === vehicleId
  )


  return (
    <section className="fleet-page capacity-page">
      <div className="fleet-header">
        <div>
          <p className="workspace-eyebrow">
            CAPACITY CHECK
          </p>

          <h1 className="workspace-heading">
            Capacity Check
          </h1>

          <p className="workspace-description">
            Add up the weight and volume of the orders for a
            vehicle. A load is rejected if either total is
            over the vehicle&apos;s limit. Dispatch runs the
            same check before every trip.
          </p>
        </div>

        <button
          className="button button-outline"
          type="button"
          onClick={() => {
            resetResult()
            setReloadKey((value) => value + 1)
          }}
          disabled={loading}
        >
          Refresh
        </button>
      </div>

      {error && (
        <p className="notice notice-error" role="alert">
          {error}
        </p>
      )}

      <div className="capacity-tabs" role="tablist">
        <button
          type="button"
          role="tab"
          aria-selected={mode === 'plan'}
          className={mode === 'plan' ? 'is-active' : ''}
          onClick={() => changeMode('plan')}
        >
          Plan a load
        </button>

        <button
          type="button"
          role="tab"
          aria-selected={mode === 'trip'}
          className={mode === 'trip' ? 'is-active' : ''}
          onClick={() => changeMode('trip')}
        >
          Check a dispatched trip
        </button>
      </div>

      <div className="fleet-panel">
        {loading ? (
          <p className="capacity-muted">Loading...</p>
        ) : mode === 'plan' ? (
          <form
            className="fleet-form"
            onSubmit={handlePlanCheck}
          >
            <label className="field">
              Vehicle

              <select
                className="form-input"
                value={vehicleId}
                onChange={(event) => {
                  setVehicleId(event.target.value)
                  resetResult()
                }}
              >
                <option value="">Select a vehicle</option>

                {vehicles.map((vehicle) => (
                  <option key={vehicle.id} value={vehicle.id}>
                    {vehicle.registration_number}
                    {' — '}
                    {vehicle.vehicle_type}
                    {' — '}
                    {vehicle.capacity_kg} kg / {
                      vehicle.volume_capacity_m3 ?? 'no'
                    } m³
                  </option>
                ))}
              </select>
            </label>

            {selectedVehicle
              && selectedVehicle.volume_capacity_m3 == null && (
              <p className="notice notice-error">
                This vehicle has no volume capacity. Set it in
                Fleet Management, or every load will be
                rejected.
              </p>
            )}

            <div className="dispatch-orders-heading">
              <div>
                <h3>Warehouse orders ready for dispatch</h3>
                <p>Select up to {MAX_ORDERS} orders.</p>
              </div>

              <strong>{orderIds.length} selected</strong>
            </div>

            <div className="dispatch-order-list">
              {orders.length === 0 ? (
                <p className="dispatch-empty">
                  No Warehouse orders are waiting for dispatch.
                </p>
              ) : (
                orders.map((order) => (
                  <label
                    className="dispatch-order-option"
                    key={order.id}
                  >
                    <input
                      type="checkbox"
                      checked={orderIds.includes(order.id)}
                      disabled={
                        !orderIds.includes(order.id)
                        && orderIds.length >= MAX_ORDERS
                      }
                      onChange={() => toggleOrder(order.id)}
                    />

                    <span className="dispatch-order-content">
                      <strong>{order.reference_code}</strong>

                      <small>
                        {order.pickup_address}
                        {' → '}
                        {order.delivery_address}
                      </small>

                      <small>
                        {order.weight_kg} kg
                        {' | '}
                        {order.volume_m3} m³
                        {order.is_rush ? ' | Rush' : ''}
                      </small>
                    </span>
                  </label>
                ))
              )}
            </div>

            <div className="fleet-form-actions">
              <button
                type="submit"
                className="button button-primary"
                disabled={checking}
              >
                {checking ? 'Checking...' : 'Run capacity check'}
              </button>
            </div>
          </form>
        ) : (
          <form
            className="fleet-form"
            onSubmit={handleTripCheck}
          >
            <label className="field">
              Dispatched trip

              <select
                className="form-input"
                value={tripId}
                onChange={(event) => {
                  setTripId(event.target.value)
                  resetResult()
                }}
              >
                <option value="">Select a trip</option>

                {trips.map((trip) => (
                  <option key={trip.id} value={trip.id}>
                    {trip.vehicle_registration}
                    {' — '}
                    {trip.driver_name}
                    {' — '}
                    {trip.order_count}
                    {' order'}
                    {trip.order_count === 1 ? '' : 's'}
                  </option>
                ))}
              </select>
            </label>

            {trips.length === 0 && (
              <p className="capacity-muted">
                There are no dispatched trips right now.
              </p>
            )}

            <div className="fleet-form-actions">
              <button
                type="submit"
                className="button button-primary"
                disabled={checking || trips.length === 0}
              >
                {checking ? 'Checking...' : 'Check trip load'}
              </button>
            </div>
          </form>
        )}

        {checkError && (
          <p className="notice notice-error" role="alert">
            {checkError}
          </p>
        )}
      </div>

      <CapacityCheckPanel result={result} />
    </section>
  )
}

export default CapacityCheckPage