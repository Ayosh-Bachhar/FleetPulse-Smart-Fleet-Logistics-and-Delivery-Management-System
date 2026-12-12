import { useEffect, useState } from 'react'

import { useAuth } from '../../context/auth'
import { getVehicles } from '../fleet_management/fleetManagementApi'

import FuelLogForm from './FuelLogForm'

import {
  getFuelLimits,
  getFuelLog,
  getFuelLogs,
  getFuelSummary,
} from './fuelAndMileageLogApi'


const PAGE_SIZE = 10


function formatDateTime(value) {
  if (!value) return '—'

  return new Date(value).toLocaleString()
}


function formatNumber(value, digits = 2) {
  return Number(value || 0).toFixed(digits)
}


function FuelAndMileageLogPage() {
  const { user } = useAuth()

  const canUse = (
    user?.role === 'admin'
    || user?.role === 'dispatcher'
    || user?.role === 'driver'
  )

  const isStaff = (
    user?.role === 'admin'
    || user?.role === 'dispatcher'
  )

  const [logs, setLogs] = useState([])
  const [total, setTotal] = useState(0)
  const [page, setPage] = useState(1)

  const [summary, setSummary] = useState(null)
  const [limits, setLimits] = useState({ currency: 'BDT', limits: [] })
  const [vehicles, setVehicles] = useState([])

  const [vehicleFilter, setVehicleFilter] = useState('')
  const [unusualOnly, setUnusualOnly] = useState(false)

  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [success, setSuccess] = useState('')

  const [creating, setCreating] = useState(false)
  const [selectedLog, setSelectedLog] = useState(null)

  const [reloadKey, setReloadKey] = useState(0)


  useEffect(() => {
    if (!canUse) return

    const controller = new AbortController()

    async function loadLimits() {
      try {
        const data = await getFuelLimits(controller.signal)

        if (!controller.signal.aborted) {
          setLimits(data)
        }
      } catch {
        // The page still works without the limits table.
      }
    }

    loadLimits()
    return () => controller.abort()
  }, [canUse])


  useEffect(() => {
    if (!isStaff) return

    const controller = new AbortController()

    async function loadVehicles() {
      try {
        const data = await getVehicles(
          { page_size: 100 },
          controller.signal
        )

        if (!controller.signal.aborted) {
          setVehicles(data.items)
        }
      } catch {
        if (!controller.signal.aborted) {
          setVehicles([])
        }
      }
    }

    loadVehicles()
    return () => controller.abort()
  }, [isStaff])


  useEffect(() => {
    if (!canUse) return

    const controller = new AbortController()

    async function loadLogs() {
      setLoading(true)
      setError('')

      try {
        const [listData, summaryData] = await Promise.all([
          getFuelLogs(
            {
              vehicle_id: vehicleFilter || undefined,
              unusual_only: unusualOnly || undefined,
              page,
              page_size: PAGE_SIZE,
            },
            controller.signal
          ),
          getFuelSummary(
            { vehicle_id: vehicleFilter || undefined },
            controller.signal
          ),
        ])

        if (!controller.signal.aborted) {
          setLogs(listData.items)
          setTotal(listData.total)
          setSummary(summaryData)
        }
      } catch (err) {
        if (!controller.signal.aborted) {
          setError(
            err.response?.status === 403
              ? 'You are not authorized to view fuel logs.'
              : 'Unable to load fuel logs.'
          )
        }
      } finally {
        if (!controller.signal.aborted) {
          setLoading(false)
        }
      }
    }

    loadLogs()
    return () => controller.abort()
  }, [canUse, vehicleFilter, unusualOnly, page, reloadKey])


  function handleSaved(saved) {
    setCreating(false)
    setSelectedLog(saved)
    setSuccess(
      saved.is_unusual
        ? 'Fuel log saved. Unusual consumption was flagged.'
        : 'Fuel log saved successfully.'
    )
    setReloadKey((previous) => previous + 1)
  }


  async function handleView(logId) {
    setError('')

    try {
      setSelectedLog(await getFuelLog(logId))
      setCreating(false)
    } catch {
      setError('Unable to load fuel log details.')
    }
  }


  const totalPages = Math.max(
    1,
    Math.ceil(total / PAGE_SIZE)
  )

  const currency = limits.currency || 'BDT'


  if (!canUse) {
    return (
      <section className="workspace-welcome">
        <h1 className="workspace-heading">
          Access restricted
        </h1>

        <p className="workspace-description">
          Fuel and Mileage Log is available to Admin,
          Dispatcher and Driver accounts.
        </p>
      </section>
    )
  }


  return (
    <section className="driver-page">
      <div className="driver-header">
        <div>
          <p className="workspace-eyebrow">
            FUEL AND MILEAGE
          </p>

          <h1 className="workspace-heading">
            Fuel and Mileage Log
          </h1>

          <p className="workspace-description">
            Record each completed trip&apos;s fuel use and mileage,
            check fuel efficiency, and review unusual consumption.
          </p>
        </div>

        <button
          className="button button-primary"
          type="button"
          onClick={() => {
            setCreating(true)
            setSelectedLog(null)
            setSuccess('')
            setError('')
          }}
        >
          + Record fuel
        </button>
      </div>

      {success && (
        <p className="notice notice-success" role="status">
          {success}
        </p>
      )}

      {error && (
        <p className="notice notice-error" role="alert">
          {error}
        </p>
      )}

      {creating && (
        <FuelLogForm
          limits={limits.limits}
          currency={currency}
          onSaved={handleSaved}
          onCancel={() => setCreating(false)}
        />
      )}

      {summary && (
        <div className="fuel-summary">
          <div>
            <span>Logged trips</span>
            <strong>{summary.log_count}</strong>
          </div>

          <div>
            <span>Total distance</span>
            <strong>{formatNumber(summary.total_distance_km, 1)} km</strong>
          </div>

          <div>
            <span>Total fuel</span>
            <strong>{formatNumber(summary.total_fuel_litres, 1)} L</strong>
          </div>

          <div>
            <span>Total fuel cost</span>
            <strong>
              {formatNumber(summary.total_fuel_cost)} {summary.currency}
            </strong>
          </div>

          <div>
            <span>Average efficiency</span>
            <strong>
              {formatNumber(summary.average_efficiency_km_per_l)} km/L
            </strong>
          </div>

          <div>
            <span>Unusual logs</span>
            <strong
              className={
                summary.unusual_count > 0 ? 'driver-ineligible' : ''
              }
            >
              {summary.unusual_count}
            </strong>
          </div>
        </div>
      )}

      <div className="fleet-panel">
        <div className="fleet-panel-header">
          <div>
            <h2>Fuel logs</h2>
            <p>
              {total} matching log{total === 1 ? '' : 's'}
            </p>
          </div>
        </div>

        <div className="driver-toolbar">
          {isStaff && (
            <select
              className="form-input driver-filter"
              aria-label="Filter by vehicle"
              value={vehicleFilter}
              onChange={(event) => {
                setVehicleFilter(event.target.value)
                setPage(1)
              }}
            >
              <option value="">All vehicles</option>

              {vehicles.map((vehicle) => (
                <option key={vehicle.id} value={vehicle.id}>
                  {vehicle.registration_number}
                  {' — '}
                  {vehicle.vehicle_type}
                </option>
              ))}
            </select>
          )}

          <label className="fuel-checkbox">
            <input
              type="checkbox"
              checked={unusualOnly}
              onChange={(event) => {
                setUnusualOnly(event.target.checked)
                setPage(1)
              }}
            />
            {' '}Unusual consumption only
          </label>
        </div>

        <div className="fleet-table-container">
          <table className="fleet-table">
            <thead>
              <tr>
                <th>Vehicle</th>
                <th>Driver</th>
                <th>Distance</th>
                <th>Fuel</th>
                <th>Efficiency</th>
                <th>Cost</th>
                <th>Consumption</th>
                <th>Actions</th>
              </tr>
            </thead>

            <tbody>
              {loading ? (
                <tr>
                  <td colSpan={8} className="fleet-empty">
                    Loading fuel logs...
                  </td>
                </tr>
              ) : logs.length === 0 ? (
                <tr>
                  <td colSpan={8} className="fleet-empty">
                    No fuel logs found.
                  </td>
                </tr>
              ) : (
                logs.map((log) => (
                  <tr key={log.id}>
                    <td>
                      <strong>{log.vehicle_registration}</strong>
                      <span className="driver-field-hint">
                        {log.vehicle_type}
                      </span>
                    </td>

                    <td>{log.driver_name}</td>

                    <td>{formatNumber(log.distance_km, 1)} km</td>

                    <td>{formatNumber(log.fuel_litres)} L</td>

                    <td>
                      {formatNumber(log.efficiency_km_per_l)} km/L
                    </td>

                    <td>
                      {formatNumber(log.fuel_cost)} {log.currency}
                    </td>

                    <td>
                      <span
                        className={
                          log.is_unusual
                            ? 'driver-ineligible'
                            : 'driver-eligible'
                        }
                      >
                        {log.is_unusual ? 'Unusual' : 'Normal'}
                      </span>
                    </td>

                    <td>
                      <div className="fleet-actions">
                        <button
                          type="button"
                          onClick={() => handleView(log.id)}
                        >
                          View
                        </button>
                      </div>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>

        <div className="fleet-pagination">
          <span>
            Page {page} of {totalPages}
          </span>

          <div className="fleet-pagination-buttons">
            <button
              className="button button-outline"
              type="button"
              disabled={loading || page <= 1}
              onClick={() => setPage((p) => p - 1)}
            >
              Previous
            </button>

            <button
              className="button button-outline"
              type="button"
              disabled={loading || page >= totalPages}
              onClick={() => setPage((p) => p + 1)}
            >
              Next
            </button>
          </div>
        </div>
      </div>

      {selectedLog && (
        <div className="fleet-panel">
          <div className="fleet-panel-header">
            <div>
              <h2>Fuel log details</h2>
              <p>
                {selectedLog.vehicle_registration}
                {' — '}
                {selectedLog.driver_name}
              </p>
            </div>

            <button
              className="button button-outline"
              type="button"
              onClick={() => setSelectedLog(null)}
            >
              Close
            </button>
          </div>

          <div
            className={
              selectedLog.is_unusual
                ? 'driver-result driver-result-blocked'
                : 'driver-result driver-result-ok'
            }
            role="status"
          >
            <strong>
              {selectedLog.is_unusual
                ? 'Unusual consumption'
                : 'Normal consumption'}
            </strong>
            <p>{selectedLog.consumption_note}</p>
          </div>

          <div className="fleet-details">
            <div>
              <span>Trip completed</span>
              <strong>
                {formatDateTime(selectedLog.trip_completed_at)}
              </strong>
            </div>

            <div>
              <span>Distance</span>
              <strong>{formatNumber(selectedLog.distance_km, 1)} km</strong>
            </div>

            <div>
              <span>Fuel used</span>
              <strong>{formatNumber(selectedLog.fuel_litres)} L</strong>
            </div>

            <div>
              <span>Price per litre</span>
              <strong>
                {formatNumber(selectedLog.fuel_price_per_litre)}
                {' '}
                {selectedLog.currency}
              </strong>
            </div>

            <div>
              <span>Total cost</span>
              <strong>
                {formatNumber(selectedLog.fuel_cost)}
                {' '}
                {selectedLog.currency}
              </strong>
            </div>

            <div>
              <span>Efficiency</span>
              <strong>
                {formatNumber(selectedLog.efficiency_km_per_l)} km/L
              </strong>
            </div>

            <div>
              <span>Normal range</span>
              <strong>
                {selectedLog.expected_min_km_per_l === null
                  ? 'No limits for this type'
                  : `${selectedLog.expected_min_km_per_l}–`
                    + `${selectedLog.expected_max_km_per_l} km/L`}
              </strong>
            </div>

            <div>
              <span>Recorded at</span>
              <strong>{formatDateTime(selectedLog.created_at)}</strong>
            </div>

            <div className="driver-form-full">
              <span>Notes</span>
              <strong>{selectedLog.notes || 'None'}</strong>
            </div>
          </div>
        </div>
      )}

      {limits.limits.length > 0 && (
        <div className="fleet-panel">
          <div className="fleet-panel-header">
            <div>
              <h2>Normal efficiency ranges</h2>
              <p>
                Logs outside these ranges are flagged as unusual.
              </p>
            </div>
          </div>

          <div className="fleet-details">
            {limits.limits.map((item) => (
              <div key={item.vehicle_type}>
                <span>{item.vehicle_type}</span>
                <strong>
                  {item.min_km_per_l}–{item.max_km_per_l} km/L
                </strong>
              </div>
            ))}
          </div>
        </div>
      )}
    </section>
  )
}

export default FuelAndMileageLogPage