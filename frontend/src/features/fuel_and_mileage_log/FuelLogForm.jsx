import { useEffect, useMemo, useState } from 'react'

import {
  createFuelLog,
  getEligibleTrips,
} from './fuelAndMileageLogApi'


function formatDateTime(value) {
  if (!value) return 'Not recorded'

  return new Date(value).toLocaleString()
}


function FuelLogForm({
  limits = [],
  currency = 'BDT',
  onSaved,
  onCancel,
}) {
  const [trips, setTrips] = useState([])
  const [loadingTrips, setLoadingTrips] = useState(true)

  const [form, setForm] = useState({
    trip_id: '',
    distance_km: '',
    fuel_litres: '',
    fuel_price_per_litre: '',
    notes: '',
  })

  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')


  useEffect(() => {
    const controller = new AbortController()

    async function loadTrips() {
      try {
        const data = await getEligibleTrips(controller.signal)

        if (!controller.signal.aborted) {
          setTrips(data)
        }
      } catch {
        if (!controller.signal.aborted) {
          setError('Unable to load completed trips.')
        }
      } finally {
        if (!controller.signal.aborted) {
          setLoadingTrips(false)
        }
      }
    }

    loadTrips()
    return () => controller.abort()
  }, [])


  const selectedTrip = trips.find(
    (trip) => trip.trip_id === form.trip_id
  )

  const selectedLimit = limits.find(
    (item) =>
      item.vehicle_type.toLowerCase()
      === selectedTrip?.vehicle_type?.trim().toLowerCase()
  )

  // Live preview only. The backend calculates the stored values.
  const preview = useMemo(() => {
    const distance = Number(
      form.distance_km || selectedTrip?.actual_distance_km || 0
    )
    const litres = Number(form.fuel_litres || 0)
    const price = Number(form.fuel_price_per_litre || 0)

    return {
      efficiency: litres > 0 ? distance / litres : 0,
      cost: litres * price,
    }
  }, [form, selectedTrip])


  function handleChange(event) {
    const { name, value } = event.target

    setForm((previous) => ({
      ...previous,
      [name]: value,
    }))
  }


  async function handleSubmit(event) {
    event.preventDefault()
    setError('')

    if (!form.trip_id) {
      setError('Select a completed trip.')
      return
    }

    const payload = {
      trip_id: form.trip_id,
      distance_km: form.distance_km
        ? Number(form.distance_km)
        : null,
      fuel_litres: Number(form.fuel_litres),
      fuel_price_per_litre: Number(form.fuel_price_per_litre),
      notes: form.notes.trim() || null,
    }

    if (
      payload.distance_km === null
      && !selectedTrip?.actual_distance_km
    ) {
      setError('Enter the trip distance in kilometres.')
      return
    }

    if (!(payload.fuel_litres > 0)) {
      setError('Fuel used must be greater than zero.')
      return
    }

    if (!(payload.fuel_price_per_litre > 0)) {
      setError('Fuel price must be greater than zero.')
      return
    }

    setSaving(true)

    try {
      const saved = await createFuelLog(payload)
      onSaved(saved)
    } catch (err) {
      const status = err.response?.status
      const detail = err.response?.data?.detail

      if (typeof detail === 'string') {
        setError(detail)
      } else if (status === 422) {
        setError('Check the distance, fuel and price values.')
      } else if (status === 403) {
        setError('You are not authorized to log this trip.')
      } else {
        setError('Unable to save the fuel log. Please try again.')
      }
    } finally {
      setSaving(false)
    }
  }


  return (
    <section className="fleet-panel">
      <div className="fleet-panel-header">
        <div>
          <h2>Record fuel and mileage</h2>
          <p>
            Log fuel use for a completed trip. The distance is
            also added to the vehicle odometer for maintenance.
          </p>
        </div>
      </div>

      <form onSubmit={handleSubmit} className="fleet-form">
        <div className="fleet-form-grid">
          <label className="field driver-form-full">
            Completed trip
            <select
              className="form-input"
              name="trip_id"
              value={form.trip_id}
              onChange={handleChange}
              disabled={loadingTrips}
              required
            >
              <option value="">
                {loadingTrips
                  ? 'Loading trips...'
                  : trips.length === 0
                    ? 'No completed trips waiting for a log'
                    : 'Select trip'}
              </option>

              {trips.map((trip) => (
                <option key={trip.trip_id} value={trip.trip_id}>
                  {trip.vehicle_registration}
                  {' — '}
                  {trip.driver_name}
                  {' — completed '}
                  {formatDateTime(trip.completed_at)}
                </option>
              ))}
            </select>
          </label>

          {selectedTrip && (
            <p className="driver-field-hint driver-form-full">
              Vehicle type: {selectedTrip.vehicle_type || 'Unknown'}
              {' · '}
              Recorded distance:{' '}
              {selectedTrip.actual_distance_km ?? 'none'} km
              {' · '}
              Estimated route:{' '}
              {selectedTrip.estimated_distance_km ?? 'none'} km
              {selectedLimit && (
                <>
                  {' · '}
                  Normal range: {selectedLimit.min_km_per_l}
                  {'–'}
                  {selectedLimit.max_km_per_l} km/L
                </>
              )}
            </p>
          )}

          <label className="field">
            Distance (km)
            <input
              className="form-input"
              type="number"
              name="distance_km"
              min="0.1"
              max="5000"
              step="0.1"
              value={form.distance_km}
              onChange={handleChange}
              placeholder={
                selectedTrip?.actual_distance_km
                  ? `${selectedTrip.actual_distance_km} (from trip)`
                  : 'e.g. 120'
              }
            />
            <span className="driver-field-hint">
              Leave blank to use the trip&apos;s recorded distance.
            </span>
          </label>

          <label className="field">
            Fuel used (litres)
            <input
              className="form-input"
              type="number"
              name="fuel_litres"
              min="0.1"
              max="1000"
              step="0.01"
              value={form.fuel_litres}
              onChange={handleChange}
              required
            />
          </label>

          <label className="field">
            Fuel price per litre ({currency})
            <input
              className="form-input"
              type="number"
              name="fuel_price_per_litre"
              min="0.01"
              max="1000"
              step="0.01"
              value={form.fuel_price_per_litre}
              onChange={handleChange}
              required
            />
          </label>

          <label className="field">
            Notes (optional)
            <input
              className="form-input"
              name="notes"
              maxLength={500}
              value={form.notes}
              onChange={handleChange}
              placeholder="Fuel station, receipt number..."
            />
          </label>

          <div className="fuel-preview driver-form-full">
            <span>
              Efficiency:{' '}
              <strong>{preview.efficiency.toFixed(2)} km/L</strong>
            </span>
            <span>
              Cost:{' '}
              <strong>
                {preview.cost.toFixed(2)} {currency}
              </strong>
            </span>
          </div>
        </div>

        {error && (
          <p className="notice notice-error" role="alert">
            {error}
          </p>
        )}

        <div className="fleet-form-actions">
          <button
            className="button button-outline"
            type="button"
            onClick={onCancel}
            disabled={saving}
          >
            Cancel
          </button>

          <button
            className="button button-primary"
            type="submit"
            disabled={saving || trips.length === 0}
          >
            {saving ? 'Saving...' : 'Save fuel log'}
          </button>
        </div>
      </form>
    </section>
  )
}

export default FuelLogForm