import { useEffect, useState } from 'react'

import { useAuth } from '../../context/auth'

import {
  getPriceQuote,
  getPricingError,
  getPricingRules,
} from './pricingEngineApi'

import PriceBreakdownPanel from './PriceBreakdownPanel'


const INITIAL_FORM = {
  pickup_address: '',
  delivery_address: '',
  weight_kg: '',
  is_rush: false,
}


function money(value, currency) {
  return `${Number(value || 0).toFixed(2)} ${currency}`
}


function PricingEnginePage() {
  const { user } = useAuth()

  const canAccess = (
    user?.role === 'customer'
    || user?.role === 'dispatcher'
  )

  const [rules, setRules] = useState(null)
  const [rulesError, setRulesError] = useState('')

  const [form, setForm] = useState(INITIAL_FORM)
  const [quote, setQuote] = useState(null)
  const [quoting, setQuoting] = useState(false)
  const [error, setError] = useState('')


  useEffect(() => {
    if (!canAccess) return

    const controller = new AbortController()

    getPricingRules(controller.signal)
      .then((data) => setRules(data))
      .catch((err) => {
        if (!controller.signal.aborted) {
          setRulesError(
            getPricingError(err, 'Unable to load pricing rates.')
          )
        }
      })

    return () => controller.abort()
  }, [canAccess])


  function handleChange(event) {
    const {
      name,
      type,
      value,
      checked,
    } = event.target

    setForm((previous) => ({
      ...previous,
      [name]: type === 'checkbox' ? checked : value,
    }))

    // A quote only belongs to the values it was made for.
    setQuote(null)
  }


  async function handleSubmit(event) {
    event.preventDefault()
    setError('')

    const pickup = form.pickup_address.trim()
    const delivery = form.delivery_address.trim()
    const weight = Number(form.weight_kg)

    if (pickup.length < 5 || delivery.length < 5) {
      setError('Enter valid pickup and delivery addresses.')
      return
    }

    if (pickup.toLowerCase() === delivery.toLowerCase()) {
      setError('Pickup and delivery addresses must be different.')
      return
    }

    if (
      form.weight_kg === ''
      || !Number.isFinite(weight)
      || weight <= 0
    ) {
      setError('Enter a valid package weight.')
      return
    }

    setQuoting(true)

    try {
      const result = await getPriceQuote({
        pickup_address: pickup,
        delivery_address: delivery,
        weight_kg: weight,
        is_rush: form.is_rush,
      })

      setQuote(result)

    } catch (err) {
      setError(
        getPricingError(err, 'Unable to calculate the charge.')
      )

    } finally {
      setQuoting(false)
    }
  }


  if (!canAccess) {
    return (
      <section className="workspace-welcome">
        <h1 className="workspace-heading">
          Access restricted
        </h1>

        <p className="workspace-description">
          The Pricing Engine is available to
          Customers and Dispatchers.
        </p>
      </section>
    )
  }


  return (
    <section className="order-page pricing-page">
      <div className="fleet-header">
        <div>
          <p className="workspace-eyebrow">
            ORDERS AND PRICING
          </p>

          <h1 className="workspace-heading">
            Pricing Engine
          </h1>

          <p className="workspace-description">
            See how delivery charges are calculated and
            estimate a charge before placing an order.
          </p>
        </div>
      </div>

      <section className="fleet-panel">
        <div className="fleet-panel-header">
          <div>
            <h2>Current rates</h2>

            <p>
              {rules
                ? `Total = ${rules.formula}`
                : 'Loading rates...'}
            </p>
          </div>
        </div>

        {rulesError && (
          <p className="notice notice-error" role="alert">
            {rulesError}
          </p>
        )}

        {rules && (
          <div className="order-details-grid">
            <div>
              <span>Distance rate</span>
              <strong>
                {money(rules.rate_per_km, rules.currency)} per km
              </strong>
            </div>

            <div>
              <span>Weight charge</span>
              <strong>
                {money(rules.rate_per_kg, rules.currency)} per kg
              </strong>
            </div>

            <div>
              <span>Rush fee</span>
              <strong>
                {money(rules.rush_fee, rules.currency)}
              </strong>
            </div>

            <div>
              <span>Adverse weather (rain, drizzle, snow)</span>
              <strong>
                {money(
                  rules.adverse_weather_surcharge,
                  rules.currency
                )}
              </strong>
            </div>

            <div>
              <span>
                Severe weather (storm, or wind from
                {' '}
                {rules.severe_wind_speed_mps}
                {' '}
                m/s)
              </span>
              <strong>
                {money(
                  rules.severe_weather_surcharge,
                  rules.currency
                )}
              </strong>
            </div>

            <div>
              <span>Weather source</span>
              <strong>
                OpenWeather, at the pickup address
              </strong>
            </div>
          </div>
        )}
      </section>

      <section className="fleet-panel">
        <div className="fleet-panel-header">
          <div>
            <h2>Estimate a delivery charge</h2>

            <p>
              Nothing is saved. The final charge is
              calculated again when the order is placed.
            </p>
          </div>
        </div>

        {error && (
          <p className="notice notice-error" role="alert">
            {error}
          </p>
        )}

        <form className="order-form" onSubmit={handleSubmit}>
          <div className="order-form-grid">
            <label className="field">
              Pickup address

              <input
                className="form-input"
                name="pickup_address"
                value={form.pickup_address}
                onChange={handleChange}
                placeholder="Uttara, Dhaka"
                minLength={5}
                maxLength={500}
                required
              />
            </label>

            <label className="field">
              Delivery address

              <input
                className="form-input"
                name="delivery_address"
                value={form.delivery_address}
                onChange={handleChange}
                placeholder="Mirpur, Dhaka"
                minLength={5}
                maxLength={500}
                required
              />
            </label>

            <label className="field">
              Weight (kg)

              <input
                type="number"
                className="form-input"
                name="weight_kg"
                value={form.weight_kg}
                onChange={handleChange}
                min="0.001"
                max="50000"
                step="any"
                required
                placeholder="25"
              />
            </label>
          </div>

          <label className="order-rush-option">
            <input
              type="checkbox"
              name="is_rush"
              checked={form.is_rush}
              onChange={handleChange}
            />

            <span>
              <strong>Rush delivery</strong>

              <small>Adds the rush fee.</small>
            </span>
          </label>

          <div className="fleet-form-actions">
            <button
              type="submit"
              className="button button-primary"
              disabled={quoting}
            >
              {quoting
                ? 'Calculating...'
                : 'Calculate charge'}
            </button>
          </div>
        </form>

        <PriceBreakdownPanel
          price={quote}
          title="Estimated delivery charge"
        />
      </section>
    </section>
  )
}

export default PricingEnginePage