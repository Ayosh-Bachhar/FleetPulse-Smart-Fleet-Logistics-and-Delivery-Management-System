// Shows how a delivery charge was calculated.
// It only displays the backend result; it never does
// its own maths. Used by the order form, the order
// details and the Pricing page.

const WEATHER_LABELS = {
  none: 'Normal weather',
  adverse: 'Adverse weather (rain, drizzle or snow)',
  severe: 'Severe weather (storm or strong wind)',
  unavailable: 'Weather data unavailable',
}

const WEATHER_SOURCES = {
  openweather: 'live from OpenWeather',
  cache: 'OpenWeather reading from the last hour',
  unavailable: 'no surcharge applied',
}

const DISTANCE_SOURCES = {
  geoapify: 'road route from Geoapify',
  demo_estimate: 'approximate demo estimate, not a road route',
}


function money(value, currency) {
  return `${Number(value || 0).toFixed(2)} ${currency}`
}


function weatherDetails(price) {
  const parts = []

  if (price.weather_description) {
    parts.push(price.weather_description)
  }

  if (
    price.wind_speed_mps !== null
    && price.wind_speed_mps !== undefined
  ) {
    parts.push(`wind ${price.wind_speed_mps} m/s`)
  }

  parts.push(
    WEATHER_SOURCES[price.weather_source]
    || price.weather_source
  )

  return parts.join(', ')
}


function PriceBreakdownPanel({
  price,
  title = 'Delivery charge',
  note = '',
}) {
  if (!price) return null

  const currency = price.currency

  const lines = [
    {
      label: 'Distance',
      detail: (
        `${price.distance_km} km × `
        + `${money(price.rate_per_km, currency)}/km`
      ),
      help: (
        DISTANCE_SOURCES[price.distance_source]
        || price.distance_source
      ),
      amount: price.distance_charge,
    },
    {
      label: 'Weight charge',
      detail: (
        `${price.weight_kg} kg × `
        + `${money(price.rate_per_kg, currency)}/kg`
      ),
      amount: price.weight_charge,
    },
    {
      label: 'Rush fee',
      detail: price.is_rush
        ? 'Rush delivery'
        : 'Not a rush order',
      amount: price.rush_fee,
    },
    {
      label: 'Weather surcharge',
      detail: (
        WEATHER_LABELS[price.weather_level]
        || price.weather_level
      ),
      help: weatherDetails(price),
      amount: price.weather_surcharge,
    },
  ]

  return (
    <section
      className="price-panel"
      aria-label={title}
    >
      <div className="price-panel-header">
        <h3>{title}</h3>

        <strong className="price-total-badge">
          {money(price.total, currency)}
        </strong>
      </div>

      {price.is_distance_estimate && (
        <p className="notice price-warning">
          The distance is an approximate demo estimate
          because a live road route was not available.
        </p>
      )}

      <table className="price-table">
        <tbody>
          {lines.map((line) => (
            <tr key={line.label}>
              <th scope="row">
                {line.label}

                <small>{line.detail}</small>

                {line.help && (
                  <small className="price-help">
                    {line.help}
                  </small>
                )}
              </th>

              <td>{money(line.amount, currency)}</td>
            </tr>
          ))}
        </tbody>

        <tfoot>
          <tr>
            <th scope="row">Total</th>
            <td>{money(price.total, currency)}</td>
          </tr>
        </tfoot>
      </table>

      <p className="price-formula">
        Total = distance × rate + weight charge
        + rush fee + weather surcharge.
        {' '}
        Calculated
        {' '}
        {new Date(price.calculated_at).toLocaleString()}
        .
        {note && ` ${note}`}
      </p>
    </section>
  )
}

export default PriceBreakdownPanel